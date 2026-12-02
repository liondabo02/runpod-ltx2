"""Bağımsız QA kanıtı: hash bağlama, ayrı yürütücü, alt kontrol zorunluluğu."""
from __future__ import annotations

import hashlib

import pytest

from ahos import central_bridge as B
from ahos import rig2d as R
from ahos import rig_render as RR

CHECK = [{"name": "duration", "ok": True, "value": 1.0},
         {"name": "motion", "ok": True, "value": 0.012}]


@pytest.fixture()
def frames(tmp_path):
    rig, layers = RR.test_puppet("char-q")
    RR.render_action(rig, R.builtin_actions()["idle"], layers, tmp_path / "f", frames=2)
    files = sorted((tmp_path / "f").glob("*.png"))
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    return [str(p) for p in files], hashes


def _job(queue, mid="film-q: s1:sh1:animation".replace(" ", "")):
    sub = B.submit(queue, production_id="film-q", scene_id="s1", shot_id="sh1",
                   stage="animation", objective="qa evidence")
    job = B.claim(queue, owner="producer-w", lease_seconds=30,
                  mission_id_filter=sub["mission_id"])
    return sub["mission_id"], job


def test_valid_evidence_enables_completion(tmp_path, frames):
    files, hashes = frames
    queue = B.open_queue(tmp_path / "c.db")
    mid, job = _job(queue)
    ev = B.build_qa_evidence(production_id="film-q", mission_id_value=mid, artifacts=files,
                             expected_hashes=hashes, qa_worker="qa-w", producer_worker="producer-w",
                             checks=CHECK)
    assert ev["valid"] is True and ev["problems"] == []
    assert all(len(h) == 64 for h in ev["artifact_hashes"].values())
    done = B.finish(queue, job, owner="producer-w", artifacts=files, evidence=ev)
    assert done["status"] == "COMPLETED"


def test_self_approval_rejected(tmp_path, frames):
    files, hashes = frames
    ev = B.build_qa_evidence(production_id="p", mission_id_value="p:s:sh:a", artifacts=files,
                             expected_hashes=hashes, qa_worker="producer-w",
                             producer_worker="producer-w", checks=CHECK)
    assert "QA_NOT_INDEPENDENT" in ev["problems"] and ev["valid"] is False


def test_tampered_artifact_rejected(tmp_path, frames):
    files, hashes = frames
    tampered = dict(hashes)
    key = sorted(tampered)[0]
    tampered[key] = "0" * 64
    ev = B.build_qa_evidence(production_id="p", mission_id_value="p:s:sh:a", artifacts=files,
                             expected_hashes=tampered, qa_worker="qa-w",
                             producer_worker="producer-w", checks=CHECK)
    assert any(p.startswith("HASH_MISMATCH") for p in ev["problems"])
    assert ev["valid"] is False


def test_missing_subchecks_rejected(tmp_path, frames):
    files, hashes = frames
    ev = B.build_qa_evidence(production_id="p", mission_id_value="p:s:sh:a", artifacts=files,
                             expected_hashes=hashes, qa_worker="qa-w",
                             producer_worker="producer-w", checks=[])
    assert "NO_SUBCHECKS" in ev["problems"] and ev["valid"] is False


def test_failed_check_blocks_completion(tmp_path, frames):
    files, hashes = frames
    queue = B.open_queue(tmp_path / "c2.db")
    mid, job = _job(queue)
    ev = B.build_qa_evidence(production_id="film-q", mission_id_value=mid, artifacts=files,
                             expected_hashes=hashes, qa_worker="qa-w",
                             producer_worker="producer-w",
                             checks=[{"name": "motion", "ok": False, "value": 0.0}])
    assert ev["valid"] is False and ev["failed_checks"] == ["motion"]
    done = B.finish(queue, job, owner="producer-w", artifacts=files, evidence=ev)
    assert done["status"] != "COMPLETED"


def test_evidence_from_other_mission_rejected(tmp_path, frames):
    files, hashes = frames
    queue = B.open_queue(tmp_path / "c3.db")
    mid, job = _job(queue)
    ev = B.build_qa_evidence(production_id="film-q", mission_id_value="baska:mission",
                             artifacts=files, expected_hashes=hashes, qa_worker="qa-w",
                             producer_worker="producer-w", checks=CHECK)
    done = B.finish(queue, job, owner="producer-w", artifacts=files, evidence=ev)
    assert done["status"] != "COMPLETED"
