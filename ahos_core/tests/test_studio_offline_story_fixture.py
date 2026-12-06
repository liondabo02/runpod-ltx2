"""Native story-stage offline contract without pretending it is a film."""
import json

import pytest

from ahos.studio_department import story_issues
from ahos.studio_offline_story_fixture import TestOnlyStory
from ahos.studio_runtime import produce


def _prompt(cast=("first-character", "second-character")):
    context = {
        "brief": {"cast_ids": list(cast), "language": "tr",
                  "target_duration_seconds": 180},
    }
    return "Senaryo yazarı olarak yalnız JSON döndür. " + json.dumps(context)


def test_deterministic_story_uses_cast_and_passes_real_acceptance():
    backend = TestOnlyStory()
    first = backend.generate(_prompt(), lambda: None)
    second = backend.generate(_prompt(), lambda: None)
    assert first == second
    assert story_issues(first, "tr") == []
    assert first["test_only"] is True
    assert first["owner_approved"] is False
    assert len(first["scenes"]) == 3
    assert {line["speaker_character_id"] for scene in first["scenes"]
            for line in scene["dialogue"]} == {"first-character", "second-character"}
    assert backend.metrics["paid_usd"] == 0


def test_native_studio_produce_story_stage_accepts_offline_fixture(tmp_path):
    ident = "abcd1234abcd"
    task_id = "story-task"
    runtime = tmp_path
    ideas = runtime / "ideas"
    ideas.mkdir()
    idea = {
        "tasks": [{"task_id": task_id, "workflow": "studio-production-v1",
                   "stage": "story", "worker_id": "test-story-worker",
                   "language": "tr", "depends_on": [], "status": "running"}],
        "department_id": "studio", "text": "Test",
    }
    (ideas / f"{ident}.json").write_text(json.dumps(idea), encoding="utf-8")
    brief = runtime / "studio-production" / ident / "brief"
    brief.mkdir(parents=True)
    (brief / "brief.json").write_text(
        json.dumps({"cast_ids": ["a", "b"], "language": "tr",
                    "target_duration_seconds": 180}),
        encoding="utf-8",
    )
    result = produce(runtime, ident, task_id, story_backend=TestOnlyStory())
    assert result["stage"] == "story"
    output = runtime / "studio-production" / ident / "story"
    packet = json.loads((output / "story.json").read_text(encoding="utf-8"))
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert story_issues(packet, "tr") == []
    assert manifest["production_kind"] is None
    assert manifest["owner_approved"] is False
    assert manifest["paid_usd"] == 0


def test_offline_fixture_refuses_non_turkish_mode():
    with pytest.raises(ValueError, match="OFFLINE_STORY_TEST_ONLY_TR"):
        TestOnlyStory().generate(_prompt().replace('"tr"', '"en"'), lambda: None)
