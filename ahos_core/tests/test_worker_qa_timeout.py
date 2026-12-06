"""QA subprocess errors must not strand producer missions in RUNNING."""
import subprocess

import pytest

from ahos import central_bridge as B, studio_workforce as W


@pytest.mark.parametrize("error", [
    subprocess.TimeoutExpired(cmd=["qa_worker"], timeout=5),
    OSError("QA interpreter unavailable"),
])
def test_qa_crash_or_timeout_releases_producer_lease(tmp_path, monkeypatch, error):
    def failure(*args, **kwargs):
        raise error
    monkeypatch.setattr(W.subprocess, "run", failure)
    db = tmp_path / "queue.sqlite"
    record = W.run_worker_task(
        db, worker_id="finance", production_id="qa-unavailable",
        scene_id="scene", shot_id="shot", stage="budget",
        objective="do not fabricate QA approval",
        out_dir=tmp_path / "out", character_id="none", timeout=5,
    )
    state = B.read_state(B.open_queue(db), record["mission_id"])
    assert state["status"] != "COMPLETED"
    assert state["status"] != "RUNNING"
    assert state["lease_owner"] is None
    assert record["evidence_ok"] is False
    assert record["reason"].startswith("QA_PROCESS_FAILED:")


def test_producer_lease_exceeds_qa_timeout(tmp_path, monkeypatch):
    original = W.B.claim
    seen = []

    def spy(*args, **kwargs):
        seen.append(kwargs["lease_seconds"])
        return original(*args, **kwargs)

    def failure(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=["qa_worker"], timeout=5)

    monkeypatch.setattr(W.B, "claim", spy)
    monkeypatch.setattr(W.subprocess, "run", failure)
    record = W.run_worker_task(
        tmp_path / "q.sqlite", worker_id="finance", production_id="qa-lease",
        scene_id="s", shot_id="sh", stage="budget", objective="lease check",
        out_dir=tmp_path / "out", character_id="none", timeout=900,
    )
    assert seen == [960]
    assert record["status"] != "RUNNING"


def test_invalid_qa_timeout_does_not_create_pending_mission(tmp_path):
    db = tmp_path / "q.sqlite"
    with pytest.raises(ValueError, match="WORKER_TIMEOUT_INVALID"):
        W.run_worker_task(
            db, worker_id="finance", production_id="invalid-timeout",
            scene_id="s", shot_id="sh", stage="budget", objective="invalid",
            out_dir=tmp_path / "out", character_id="none", timeout=0,
        )
    assert not db.exists()
