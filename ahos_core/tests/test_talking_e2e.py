"""Üç planlı konuşan sahne → merkezi kuyruk → ayrı QA subprocess → COMPLETED."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from ahos import central_bridge as B
from ahos import scene_builder as SB

QA_SCRIPT = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from ahos.studio_qa import verify_production
video, seconds, out_json = sys.argv[2], float(sys.argv[3]), sys.argv[4]
payload = json.loads(sys.stdin.read())
raw = verify_production(video, expected_seconds=seconds, expects_voice=True, min_cuts=1)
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


@pytest.fixture(scope="module")
def talking(tmp_path_factory):
    out = tmp_path_factory.mktemp("talking-e2e")
    try:
        report = SB.build_talking_scene("Merhaba, bu merkezi gorev testidir.", out,
                                        idle_frames=12, walk_frames=24, fps=24)
    except Exception as exc:  # noqa: BLE001 - TTS/Rhubarb/ffmpeg yok
        pytest.skip(f"talking scene üretilemedi: {exc}")
    hashes = {report["scene"]: hashlib.sha256(Path(report["scene"]).read_bytes()).hexdigest()}
    return report, hashes, out


def _qa(tmp_path: Path, video: str, seconds: float, payload: dict) -> dict:
    out_json = tmp_path / "qa.json"
    proc = subprocess.run([sys.executable, "-c", QA_SCRIPT, str(Path(__file__).resolve().parents[1]),
                           video, str(seconds), str(out_json)],
                          input=json.dumps(payload), capture_output=True, text=True, timeout=240)
    assert proc.returncode == 0, proc.stderr[-400:]
    return json.loads(out_json.read_text(encoding="utf-8"))


def test_talking_scene_central_completion(talking, tmp_path):
    report, hashes, _ = talking
    queue = B.open_queue(tmp_path / "central.db")
    sub = B.submit(queue, production_id="film-talk", scene_id="s1", shot_id="sh2",
                   stage="animation", objective="talking scene")
    assert sub["submitted"] is True
    job = B.claim(queue, owner="producer-w", lease_seconds=60,
                  mission_id_filter=sub["mission_id"])
    assert job is not None and job["map"]["shot_id"] == "sh2"
    seconds = float(report["timeline"][-1]["end"])
    raw = _qa(tmp_path, report["scene"], seconds, {"mission_id": sub["mission_id"]})
    evidence = B.build_qa_evidence(production_id="film-talk",
                                   mission_id_value=sub["mission_id"],
                                   artifacts=[report["scene"]], expected_hashes=hashes,
                                   qa_worker=raw["qa_worker"], producer_worker="producer-w",
                                   checks=raw["checks"])
    evidence["qa_passed"] = raw["passed"]
    if not raw["passed"]:
        evidence["valid"] = False
    done = B.finish(queue, job, owner="producer-w", artifacts=[report["scene"]],
                    evidence=evidence)
    assert set(c["name"] for c in raw["checks"]) >= {"duration_ok", "motion_ok", "cuts_ok"}
    # Kapı davranışı: QA geçerse COMPLETED, geçmezse COMPLETED YOK (uydurma yok).
    assert (done["status"] == "COMPLETED") == bool(raw["passed"]), raw["checks"]
    assert done["status"] == "COMPLETED"
    assert B.read_state(queue, sub["mission_id"])["status"] == "COMPLETED"


def test_tampered_artifact_blocks_completion(talking, tmp_path):
    report, hashes, _ = talking
    queue = B.open_queue(tmp_path / "central2.db")
    sub = B.submit(queue, production_id="film-talk2", scene_id="s1", shot_id="sh2",
                   stage="animation", objective="tampered")
    job = B.claim(queue, owner="producer-w", lease_seconds=60,
                  mission_id_filter=sub["mission_id"])
    tampered = dict(hashes)
    tampered[report["scene"]] = "0" * 64
    evidence = B.build_qa_evidence(production_id="film-talk2",
                                   mission_id_value=sub["mission_id"],
                                   artifacts=[report["scene"]], expected_hashes=tampered,
                                   qa_worker="qa-proc-9", producer_worker="producer-w",
                                   checks=[{"name": "motion_ok", "ok": True, "value": 0.05}])
    done = B.finish(queue, job, owner="producer-w", artifacts=[report["scene"]],
                    evidence=evidence)
    assert done["status"] != "COMPLETED"
    assert B.read_state(queue, sub["mission_id"])["status"] != "COMPLETED"
