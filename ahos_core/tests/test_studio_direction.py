"""Universal cinematic cue planning (no mock media claimed rendered)."""
import copy
import hashlib
import json

import pytest

from ahos.studio_direction import (
    DirectionError, build_direction_plan, direction_issues,
)


def _story():
    return {
        "target_duration_seconds": 60,
        "cast_ids": ["protagonist", "companion"],
        "scenes": [
            {
                "scene_id": "opening", "duration_seconds": 30,
                "direction": {
                    "music": {"theme_id": "hero_theme", "mood": "mysterious"},
                    "camera": "tracking",
                    "acting": [{"character_id": "protagonist", "emotion": "curiosity"}],
                    "sfx": [{"offset_seconds": 3, "description": "wooden door closes"}],
                    "ambience": [{"duration_seconds": 30, "description": "soft wind"}],
                    "vfx": [{"offset_seconds": 15, "duration_seconds": 3,
                             "description": "dust in sunbeam"}],
                },
            },
            {
                "scene_id": "ending", "duration_seconds": 30,
                "direction": {
                    "music": {"theme_id": "hero_theme", "mood": "hopeful"},
                    "acting": [{"character_id": "companion", "emotion": "joy"}],
                },
            },
        ],
    }


def test_universal_production_and_series_theme_continuity():
    story = _story()
    first = build_direction_plan(story, universe_id="universe-41",
                                 production_id="episode-01")
    next_ep = build_direction_plan(story, universe_id="universe-41",
                                   production_id="episode-02")
    new_universe = build_direction_plan(story, universe_id="other-universe",
                                        production_id="episode-01")
    assert len(first["scenes"]) == 2
    assert len(first["cues"]) == 3
    assert [x["start_seconds"] for x in first["cues"]] == [0, 3, 15]
    assert first["scenes"][0]["music_theme_sha256"] == next_ep["scenes"][0]["music_theme_sha256"]
    assert first["scenes"][0]["music_theme_sha256"] != new_universe["scenes"][0]["music_theme_sha256"]
    assert first["cues"][0]["cue_id"] != next_ep["cues"][0]["cue_id"]
    assert first["scenes"][0]["acting"][0]["emotion"] == "curiosity"
    assert first["scenes"][0]["camera"] == "tracking"
    assert all(cue["status"] == "PLANNED_NOT_RENDERED" for cue in first["cues"])
    assert not first["media_rendered"] and not first["rights_verified"]
    assert first == build_direction_plan(story, universe_id="universe-41",
                                         production_id="episode-01")
    assert direction_issues(story, first, universe_id="universe-41",
                            production_id="episode-01") == []


@pytest.mark.parametrize("mutate,error", [
    (lambda x: x["scenes"][0].update(duration_seconds=50), "DIRECTION_STORY_DURATION_MISMATCH"),
    (lambda x: x["scenes"][0]["direction"]["sfx"][0].update(offset_seconds=31), "DIRECTION_CUE_OUTSIDE_SCENE"),
    (lambda x: x["scenes"][0]["direction"]["acting"][0].update(character_id="unknown"), "DIRECTION_ACTOR_ID_OR_EMOTION_INVALID"),
    (lambda x: x["scenes"][0]["direction"]["music"].update(mood="imaginary"), "DIRECTION_MUSIC_MOOD_INVALID"),
    (lambda x: x["scenes"][0]["direction"].update(camera="teleport"), "DIRECTION_CAMERA_INVALID"),
    (lambda x: x["scenes"][1].update(scene_id="opening"), "DIRECTION_SCENE_ID_INVALID"),
    (lambda x: x["scenes"][0]["direction"]["vfx"][0].update(duration_seconds=float("nan")), "CUE_DURATION_INVALID"),
])
def test_bad_direction_fail_closed(mutate, error):
    story = _story()
    mutate(story)
    with pytest.raises(DirectionError, match=error):
        build_direction_plan(story, universe_id="universe-41", production_id="episode-01")


def test_tampering_with_ready_rights_or_cue_is_detected():
    story = _story()
    correct = build_direction_plan(story, universe_id="world", production_id="ep01")
    for changed in (
        {"rights_verified": True},
        {"music_generated": True},
        {"media_rendered": True},
    ):
        altered = copy.deepcopy(correct)
        altered.update(changed)
        assert direction_issues(story, altered, universe_id="world", production_id="ep01") == [
            "DIRECTION_PLAN_MISMATCH"
        ]
    altered = copy.deepcopy(correct)
    altered["cues"][0]["start_seconds"] = 25
    assert direction_issues(story, altered, universe_id="world", production_id="ep01") == [
        "DIRECTION_PLAN_MISMATCH"
    ]


def test_empty_explicit_direction_preserves_timeline_without_fake_effects():
    story = {"target_duration_seconds": 3600, "cast_ids": [],
             "scenes": [{"scene_id": f"scene_{i}", "duration_seconds": 300}
                        for i in range(12)]}
    result = build_direction_plan(story, universe_id="history", production_id="doc-01")
    assert len(result["scenes"]) == 12
    assert result["scenes"][-1]["end_seconds"] == 3600
    assert result["cues"] == []
    assert not result["music_generated"] and not result["visual_effects_generated"]


def test_native_shots_stage_emits_and_independently_verifies_direction(tmp_path):
    from ahos import studio_runtime
    from ahos.studio_department import acceptance

    identity = "c0ffeec0ffee"
    story = _story()
    story["production"] = {"universe_id": "universe-41"}
    for index, scene in enumerate(story["scenes"]):
        scene["action_summary"] = f"Real action description {index}"
    root = tmp_path / "studio-production" / identity
    (root / "story").mkdir(parents=True)
    (root / "art").mkdir(parents=True)
    (tmp_path / "ideas").mkdir(parents=True)
    (root / "story" / "story.json").write_text(json.dumps(story), encoding="utf-8")
    (root / "art" / "art.json").write_text(
        json.dumps({"images": ["scene-000.png", "scene-001.png"]}), encoding="utf-8")
    task = {"task_id": "shots-test", "workflow": "studio-production-v1",
            "stage": "shots", "worker_id": "test-stage", "language": "tr",
            "status": "running", "depends_on": [],
            "expected_artifacts": ["shots.json"]}
    idea = {"tasks": [task]}
    (tmp_path / "ideas" / f"{identity}.json").write_text(json.dumps(idea),
                                                          encoding="utf-8")
    output = studio_runtime.produce(tmp_path, identity, "shots-test")
    assert output["stage"] == "shots"
    plan_path = root / "shots" / "direction.json"
    assert plan_path.exists()
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert plan["universe_id"] == "universe-41"
    assert plan["scenes"][1]["end_seconds"] == 60
    assert acceptance(tmp_path, identity, task) == []

    # Tampering must be rejected even if the outer SHA manifest is also forged.
    plan["rights_verified"] = True
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    manifest_path = root / "shots" / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["direction.json"] = hashlib.sha256(plan_path.read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert "DIRECTION_PLAN_MISMATCH" in acceptance(tmp_path, identity, task)


def test_missing_direction_cannot_be_removed_from_existing_directed_production(
        tmp_path):
    from ahos.studio_department import acceptance
    identity = "123456abcdef"
    root = tmp_path / "studio-production" / identity
    (root / "story").mkdir(parents=True)
    (root / "shots").mkdir(parents=True)
    story = _story()
    story["production"] = {"universe_id": "universe-41"}
    (root / "story" / "story.json").write_text(json.dumps(story), encoding="utf-8")
    (root / "shots" / "shots.json").write_text(
        json.dumps({"shots": [{"action": "test action", "visual_asset": "one.png"}]}),
        encoding="utf-8")
    digest = hashlib.sha256((root / "shots" / "shots.json").read_bytes()).hexdigest()
    (root / "shots" / "manifest.json").write_text(json.dumps({
        "language": "tr", "paid_usd": 0, "files": {"shots.json": digest},
    }), encoding="utf-8")
    task = {"stage": "shots", "language": "tr", "expected_artifacts": ["shots.json"]}
    assert "DIRECTION_PLAN_MISSING" in acceptance(tmp_path, identity, task)


def test_existing_music_worker_renders_universal_beat_sheet(tmp_path):
    import subprocess
    import sys
    import wave
    from pathlib import Path
    from ahos.studio_direction import music_worker_sheet

    story = {
        "target_duration_seconds": 2, "cast_ids": [],
        "scenes": [
            {"scene_id": "s1", "duration_seconds": 1,
             "action_summary": "footsteps", "direction": {
                "music": {"theme_id": "shared-theme", "mood": "calm"}}},
            {"scene_id": "s2", "duration_seconds": 1,
             "action_summary": "door closes", "direction": {
                "music": {"theme_id": "shared-theme", "mood": "tense"}}},
        ],
    }
    plan = build_direction_plan(story, universe_id="universal-world",
                                production_id="sample-episode")
    beats = music_worker_sheet(story, plan, universe_id="universal-world",
                               production_id="sample-episode")
    assert beats["status"] == "PLANNED_NOT_RENDERED"
    assert beats["beats"][0]["emotion"]["arousal"] < beats["beats"][1]["emotion"]["arousal"]
    assert beats["beats"][0]["theme_sha256"] == beats["beats"][1]["theme_sha256"]
    (tmp_path / "beat_sheet.json").write_text(json.dumps(beats), encoding="utf-8")
    tool = Path(__file__).resolve().parents[2] / "tools" / "music_worker.py"
    assert tool.is_file()
    completed = subprocess.run(
        [sys.executable, str(tool), "--episode-dir", str(tmp_path),
         "--series-id", "universal-world"],
        capture_output=True, text=True, timeout=60, cwd=tool.parent)
    assert completed.returncode == 0, completed.stderr[-800:]
    audio = tmp_path / "audio" / "bed.wav"
    with wave.open(str(audio), "rb") as sound:
        assert sound.getnframes() / sound.getframerate() >= 2.0
        assert sound.getnframes() / sound.getframerate() < 3.2
    assert audio.stat().st_size > 1000
    assert beats["rights_verified"] is False


@pytest.mark.parametrize("bad_universe", ["", "../secrets", "has spaces", True, 12])
def test_production_universe_scoping_rejects_invalid_id(bad_universe):
    from ahos.studio_production_spec import production_spec
    with pytest.raises(ValueError, match="PRODUCTION_UNIVERSE_ID_INVALID"):
        production_spec("an original 1-minute film", {"universe_id": bad_universe})


def test_production_universe_scoping_survives_brief_and_story_metadata():
    from ahos.studio_production_spec import production_spec
    first = production_spec("1 dakikalik dizi", {"universe_id": "shared-world"})
    second = production_spec("8 dakikalik dizi", {"universe_id": "shared-world"})
    separate = production_spec("8 dakikalik film", {"universe_id": "other-world"})
    assert first["universe_id"] == second["universe_id"]
    assert first["universe_id"] != separate["universe_id"]
    assert first["target_duration_seconds"] == 60
    assert second["target_duration_seconds"] == 480
