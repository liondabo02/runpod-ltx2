"""End-to-end integration: existing Holding manager -> studio worker -> real QA."""
import json

import pytest

from ahos import central_bridge
from ahos import holding_studio_bridge as H
from ahos import studio_workforce


def test_holding_finance_to_data_real_workers_and_qa(tmp_path):
    db = tmp_path / "central.db"
    result = H.run_holding_studio_mission(
        db_path=db, output_root=tmp_path / "output",
        mission_id="holding-test-1", production_id="studio-test-1",
        steps=(
            H.StudioStep("budget", "finance", "s1", "shot1", "budget", "estimate costs"),
            H.StudioStep("analytics", "data", "s1", "shot2", "analytics",
                         "analyse synthetic incidents", depends_on=("budget",)),
        ),
    )
    assert result["status"] == "completed", result
    assert result["manager_id"] == "mgr-finance-01"
    assert [r["worker_id"] for r in result["steps"]] == ["finance-01", "data-01"]
    assert all(r["qa_worker_id"] == "qa-01" for r in result["steps"])
    queue = central_bridge.open_queue(db)
    for step in result["steps"]:
        assert step["status"] == "completed"
        assert central_bridge.read_state(queue, step["studio_mission_id"])["status"] == "COMPLETED"
        assert (tmp_path / "output" / step["step_id"] / "qa-evidence.json").is_file()
    assert (tmp_path / "output" / "budget" / "budget-report.json").is_file()
    assert (tmp_path / "output" / "analytics" / "analytics-report.json").is_file()
    assert result["memory_errors"] == []
    from ahos import message_bus, worker_mind
    mind = worker_mind.load(tmp_path / "output", "finance-01")
    assert mind.success_rate == 1.0
    assert mind.events[-1]["mission_id"] == "studio-test-1:s1:shot1:budget"
    inbox = message_bus.inbox(tmp_path / "output", "finance-01")
    assert len(inbox) == 1
    assert inbox[0]["from_worker"] == "qa-01"
    assert inbox[0]["message_type"] == "review_result"


def test_holding_rejects_artifact_tamper_after_studio_qa(tmp_path, monkeypatch):
    original = studio_workforce.run_worker_task

    def tampered(*args, **kwargs):
        record = original(*args, **kwargs)
        assert record["status"] == "COMPLETED"
        target = tmp_path / "output" / "budget" / "budget-report.json"
        target.write_text('{"tampered": true}', encoding="utf-8")
        return record

    monkeypatch.setattr(studio_workforce, "run_worker_task", tampered)
    result = H.run_holding_studio_mission(
        db_path=tmp_path / "db.sqlite", output_root=tmp_path / "output",
        mission_id="holding-tamper", production_id="studio-tamper",
        steps=(H.StudioStep("budget", "finance", "s1", "sh1", "budget", "cost audit"),),
    )
    assert result["status"] == "blocked"
    assert result["steps"][0]["status"] == "blocked"
    assert result["steps"][0]["qa_worker_id"] == "qa-01"
    from ahos import message_bus, worker_mind
    mind = worker_mind.load(tmp_path / "output", "finance-01")
    assert mind.events[-1]["ok"] is False
    assert message_bus.inbox(tmp_path / "output", "finance-01") == []


def test_holding_rejects_unavailable_worker_without_queue_side_effect(tmp_path):
    db = tmp_path / "db.sqlite"
    with pytest.raises(ValueError, match="STUDIO_WORKER_NOT_ACTIVE"):
        H.run_holding_studio_mission(
            db_path=db, output_root=tmp_path / "out",
            mission_id="holding-voice", production_id="studio-voice",
            steps=(H.StudioStep("voice", "voice", "s1", "sh1", "voice", "speak"),),
        )
    assert not db.exists()


def test_holding_rejects_duplicate_step_before_queue(tmp_path):
    db = tmp_path / "db.sqlite"
    with pytest.raises(ValueError, match="STEP_ID_DUPLICATE"):
        H.run_holding_studio_mission(
            db_path=db, output_root=tmp_path / "out",
            mission_id="holding-dup", production_id="studio-dup",
            steps=(
                H.StudioStep("same", "data", "s1", "sh1", "analytics", "one"),
                H.StudioStep("same", "data", "s1", "sh2", "analytics", "two"),
            ),
        )
    assert not db.exists()


def test_holding_animation_to_render_actual_frame_handoff(tmp_path):
    result = H.run_holding_studio_mission(
        db_path=tmp_path / "studio.sqlite", output_root=tmp_path / "out",
        mission_id="holding-movie", production_id="movie-work",
        steps=(
            H.StudioStep("animate", "animation", "scene1", "shot1",
                         "animation", "render moving puppet",
                         character_id="char1", frames=12, fps=12),
            H.StudioStep("render", "render", "scene1", "shot2", "render",
                         "encode preceding animation frames",
                         character_id="char1", frames=12, fps=12,
                         depends_on=("animate",)),
        ),
    )
    assert result["status"] == "completed", result
    assert result["manager_id"] == "mgr-creative-01"
    assert [s["worker_id"] for s in result["steps"]] == [
        "studio-animation-01", "studio-render-01",
    ]
    assert (tmp_path / "out" / "animate" / "animation.mp4").stat().st_size > 0
    assert (tmp_path / "out" / "render" / "render.mp4").stat().st_size > 0
    assert all(s["qa_worker_id"] == "qa-01" for s in result["steps"])


def test_holding_render_requires_real_prior_frames(tmp_path):
    result = H.run_holding_studio_mission(
        db_path=tmp_path / "studio.sqlite", output_root=tmp_path / "out",
        mission_id="holding-no-frames", production_id="missing-frames",
        steps=(H.StudioStep("render", "render", "scene1", "shot1", "render",
                            "render with no source"),),
    )
    assert result["status"] == "blocked"
    assert result["steps"][0]["status"] == "blocked"
    assert not (tmp_path / "out" / "render" / "render.mp4").exists()
