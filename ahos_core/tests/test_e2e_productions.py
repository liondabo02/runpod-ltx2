"""Uçtan uca: film + dizi merkezi kuyrukta, QA **ayrı süreçte**, kanıtlı COMPLETED."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ahos import central_bridge as B
from ahos import rig2d as R
from ahos import rig_render as RR
from ahos.studio_executor import make_video

QA_SCRIPT = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from ahos.studio_qa import verify_production
video, seconds, out_json = sys.argv[2], float(sys.argv[3]), sys.argv[4]
payload = json.loads(sys.stdin.read())
raw = verify_production(video, expected_seconds=seconds, expects_voice=False, min_cuts=0)
checks = []
for name, ok in (raw.get("checks") or {}).items():
    src = {"duration_ok": "duration_delta", "motion_ok": "motion_score", "cuts_ok": "cut_count",
           "audio_ok": "audio_present", "loudness_ok": "loudness_dbfs"}.get(name)
    value = raw["measurements"].get(src) if src else raw["measurements"]["style"].get(name)
    checks.append({"name": name, "ok": bool(ok), "value": value})
payload.update({"checks": checks, "passed": bool(raw["passed"]),
                "qa_worker": "qa-proc-%d" % __import__("os").getpid()})
open(out_json, "w", encoding="utf-8").write(json.dumps(payload, ensure_ascii=False))
print("QA_DONE", payload["passed"], flush=True)
"""


def _produce(root: Path, prod_id: str, character: str) -> dict:
    rig, layers = RR.test_puppet(character)
    RR.render_action(rig, R.builtin_actions()["walk"], layers, root / "frames",
                     frames=12, size=(240, 320))
    frames = sorted((root / "frames").glob("*.png"))
    video = make_video([str(p) for p in frames], root / "clip.mp4", fps=24)
    hashes = {str(video["video"]): hashlib.sha256(
        Path(video["video"]).read_bytes()).hexdigest()}
    for frame in frames:
        hashes[str(frame)] = hashlib.sha256(frame.read_bytes()).hexdigest()
    return {"video": video["video"], "frames": [str(p) for p in frames], "hashes": hashes,
            "seconds": 12 / 24}


def _qa_in_subprocess(tmp_path: Path, payload: dict) -> dict:
    out_json = tmp_path / "qa.json"
    proc = subprocess.run([sys.executable, "-c", QA_SCRIPT, str(Path(__file__).resolve().parents[1]),
                           payload["video"], str(payload["seconds"]), str(out_json)],
                          input=json.dumps({k: payload[k] for k in ("mission_id", "production_id",
                                                                     "artifacts", "hashes")}),
                          capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr[-400:]
    return json.loads(out_json.read_text(encoding="utf-8"))


@pytest.mark.parametrize("prod_id,kind", [("film-qa", "film"), ("dizi-qa", "series")])
def test_end_to_end_two_productions(tmp_path, prod_id, kind):
    queue = B.open_queue(tmp_path / f"{prod_id}.db")
    media = _produce(tmp_path / prod_id, prod_id, f"char-{prod_id}")
    sub = B.submit(queue, production_id=prod_id, scene_id="s1", shot_id="sh1",
                   stage="animation", objective="e2e")
    assert sub["submitted"] is True
    job = B.claim(queue, owner="producer-w", lease_seconds=30,
                  mission_id_filter=sub["mission_id"])
    raw = _qa_in_subprocess(tmp_path, {**media, "mission_id": sub["mission_id"],
                                       "production_id": prod_id,
                                       "artifacts": [media["video"]]})
    evidence = B.build_qa_evidence(production_id=prod_id,
                                   mission_id_value=sub["mission_id"],
                                   artifacts=[media["video"]],
                                   expected_hashes=media["hashes"],
                                   qa_worker=raw["qa_worker"], producer_worker="producer-w",
                                   checks=raw["checks"])
    evidence["qa_passed"] = raw["passed"]
    if not raw["passed"]:
        evidence["valid"] = False
    done = B.finish(queue, job, owner="producer-w", artifacts=[media["video"]],
                    evidence=evidence)
    assert raw["passed"] is True, raw["checks"]
    assert done["status"] == "COMPLETED"
    state = B.read_state(queue, sub["mission_id"])
    assert state["status"] == "COMPLETED"
    assert Path(media["video"]).is_file()


def test_failed_qa_blocks_central_completion(tmp_path):
    queue = B.open_queue(tmp_path / "fail.db")
    media = _produce(tmp_path / "fail", "film-fail", "char-fail")
    sub = B.submit(queue, production_id="film-fail", scene_id="s1", shot_id="sh1",
                   stage="animation", objective="e2e-fail")
    job = B.claim(queue, owner="producer-w", lease_seconds=30,
                  mission_id_filter=sub["mission_id"])
    tampered = dict(media["hashes"])
    tampered[media["video"]] = "0" * 64          # hash uyuşmazlığı
    evidence = B.build_qa_evidence(production_id="film-fail",
                                   mission_id_value=sub["mission_id"],
                                   artifacts=[media["video"]], expected_hashes=tampered,
                                   qa_worker="qa-proc-1", producer_worker="producer-w",
                                   checks=[{"name": "motion_ok", "ok": True, "value": 0.05}])
    done = B.finish(queue, job, owner="producer-w", artifacts=[media["video"]],
                    evidence=evidence)
    assert done["status"] != "COMPLETED"
    assert B.read_state(queue, sub["mission_id"])["status"] != "COMPLETED"
