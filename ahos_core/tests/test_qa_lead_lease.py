"""QA-lead must own a real central lease; no fake or stale signoff."""
from ahos import central_bridge as B
from ahos import qa_lead


def test_lead_cannot_approve_without_independent_mission(tmp_path):
    queue = B.open_queue(tmp_path / "central.db")
    vote = qa_lead.review_with_lease(
        tmp_path / "missing-evidence.json", tmp_path / "central.db",
        "prod:scene:shot:qa-lead",
    )
    assert vote["valid"] is False
    assert "QA_LEAD_LEASE_DENIED" in vote["problems"]
    assert B.read_state(queue, "prod:scene:shot:qa-lead") == {}


def test_lead_bad_evidence_does_not_complete_and_releases_lease(tmp_path):
    db = tmp_path / "central.db"
    queue = B.open_queue(db)
    submitted = B.submit(queue, production_id="prod", scene_id="scene",
                         shot_id="shot", stage="qa-lead",
                         objective="independent lead vote", max_attempts=1)
    assert submitted["submitted"]
    vote = qa_lead.review_with_lease(
        tmp_path / "not-present.json", db, submitted["mission_id"]
    )
    assert vote["valid"] is False
    assert "QA_LEAD_ERROR:FileNotFoundError" in vote["problems"]
    state = B.read_state(queue, submitted["mission_id"])
    assert state["status"] != "COMPLETED"
    assert state["lease_owner"] is None
