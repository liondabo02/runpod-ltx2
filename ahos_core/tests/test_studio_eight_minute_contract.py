"""Native AHOS episode contract defaults to eight minutes, not 180 seconds."""
import json

import pytest

from ahos.studio_offline_story_fixture import TestOnlyStory
from ahos.studio_runtime import produce
from ahos.studio_department import story_issues


def _runtime(tmp_path, *, configured=None):
    ident = "abcabcabcabc"
    (tmp_path / "ideas").mkdir()
    idea = {
        "text": "8 dakikalık AHOS çocuk çizgi filmi teknik testi",
        "department_id": "studio",
        "tasks": [
            {"task_id": "brief-test", "workflow": "studio-production-v1",
             "stage": "brief", "worker_id": "test-brief",
             "language": "tr", "depends_on": [], "status": "running"},
            {"task_id": "story-test", "workflow": "studio-production-v1",
             "stage": "story", "worker_id": "test-story",
             "language": "tr", "depends_on": [], "status": "running"},
        ],
    }
    (tmp_path / "ideas" / f"{ident}.json").write_text(
        json.dumps(idea, ensure_ascii=False), encoding="utf-8")
    if configured is not None:
        (tmp_path / "studio-production-config.json").write_text(
            json.dumps({"paid_usd": 0, "studio": {
                "target_duration_seconds": configured,
            }}), encoding="utf-8")
    return ident


def test_native_brief_defaults_to_480_and_story_matches(tmp_path):
    ident = _runtime(tmp_path)
    assert produce(tmp_path, ident, "brief-test")["stage"] == "brief"
    root = tmp_path / "studio-production" / ident
    brief = json.loads((root / "brief" / "brief.json").read_text(encoding="utf-8"))
    assert brief["target_duration_seconds"] == 480
    assert brief["owner_approved"] is False
    result = produce(tmp_path, ident, "story-test",
                     story_backend=TestOnlyStory())
    assert result["stage"] == "story"
    story = json.loads((root / "story" / "story.json").read_text(encoding="utf-8"))
    assert story["target_duration_seconds"] == 480
    assert sum(scene["duration_seconds"] for scene in story["scenes"]) == 480
    assert story["owner_approved"] is False
    assert story["test_only"] is True
    assert story_issues(story, "tr") == []


def test_explicit_180_second_technical_test_is_still_supported(tmp_path):
    ident = _runtime(tmp_path, configured=180)
    produce(tmp_path, ident, "brief-test")
    brief = json.loads((tmp_path / "studio-production" / ident /
                        "brief" / "brief.json").read_text(encoding="utf-8"))
    assert brief["target_duration_seconds"] == 180


@pytest.mark.parametrize("configured", [0, -1, 1201, True, "480", 1.5])
def test_bad_episode_duration_rejected(tmp_path, configured):
    ident = _runtime(tmp_path, configured=configured)
    with pytest.raises(ValueError, match="EPISODE_TARGET_DURATION_INVALID"):
        produce(tmp_path, ident, "brief-test")
    assert not (tmp_path / "studio-production" / ident /
                "brief" / "brief.json").exists()
