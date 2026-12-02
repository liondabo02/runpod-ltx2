"""Merkezi kuyruk köprüsü: gerçek SQLite, gerçek claim/complete/fail, gerçek artefakt."""
from __future__ import annotations

import hashlib

import pytest

from ahos import central_bridge as B
from ahos import rig2d as R
from ahos import rig_render as RR


@pytest.fixture()
def queue(tmp_path):
    return B.open_queue(tmp_path / "central.db")


def _artifact(tmp_path):
    rig, layers = RR.test_puppet("char-x")
    RR.render_action(rig, R.builtin_actions()["idle"], layers, tmp_path / "f", frames=3)
    files = sorted((tmp_path / "f").glob("*.png"))
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    return files, hashes


def test_enqueue_claim_complete_with_evidence(queue, tmp_path):
    sub = B.submit(queue, production_id="film-1", scene_id="s1", shot_id="sh1",
                   stage="animation", objective="panorama")
    assert sub["submitted"] is True
    assert B.submit(queue, production_id="film-1", scene_id="s1", shot_id="sh1",
                    stage="animation", objective="panorama")["submitted"] is False

    job = B.claim(queue, owner="w1", lease_seconds=30, mission_id_filter=sub["mission_id"])
    assert job is not None
    assert job["map"] == {"schema": "mission/1", "production_id": "film-1", "scene_id": "s1",
                          "shot_id": "sh1", "stage": "animation"}
    assert B.claim(queue, owner="w2", lease_seconds=30,
                   mission_id_filter=sub["mission_id"]) is None, "aynı görev iki kez verilmemeli"

    files, hashes = _artifact(tmp_path)
    assert len(hashes) == 3
    evidence = B.build_qa_evidence(production_id="film-1", mission_id_value=job["mission_id"],
                                   artifacts=list(hashes), expected_hashes=hashes,
                                   qa_worker="qa-2", producer_worker="w1",
                                   checks=[{"name": "motion", "ok": True, "value": 0.02},
                                           {"name": "duration", "ok": True, "value": 1.0}])
    done = B.finish(queue, job, owner="w1", artifacts=hashes.keys(), evidence=evidence)
    assert done["evidence_ok"] is True
    assert B.read_state(queue, sub["mission_id"])["status"] == "COMPLETED"


def test_completion_without_evidence_goes_fail_path(queue):
    sub = B.submit(queue, production_id="dizi-2", scene_id="s1", shot_id="sh1",
                   stage="render", objective="x")
    job = B.claim(queue, owner="w1", mission_id_filter=sub["mission_id"])
    done = B.finish(queue, job, owner="w1", artifacts=[], evidence={})
    assert done["evidence_ok"] is False
    assert done["status"] in {"FAILED", "BLOCKED", "PENDING"}


def test_lease_expiry_via_clock(queue):
    sub = B.submit(queue, production_id="film-1", scene_id="s1", shot_id="sh9",
                   stage="animation", objective="z")
    first = B.claim(queue, owner="w1", lease_seconds=5, mission_id_filter=sub["mission_id"],
                    now=1000.0)
    assert first is not None
    assert B.claim(queue, owner="w2", lease_seconds=5, mission_id_filter=sub["mission_id"],
                   now=1003.0) is None, "lease dolmadı"
    recovered = B.claim(queue, owner="w2", lease_seconds=5, mission_id_filter=sub["mission_id"],
                        now=1006.0)
    assert recovered is not None and recovered["lease_owner"] == "w2"


def test_mission_id_schema_enforced(queue):
    with pytest.raises(ValueError, match="MISSION_ID_SCHEMA"):
        B.parse_mission_id("bozuk-id")
