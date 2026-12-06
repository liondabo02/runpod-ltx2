"""Synthetic bytes below are TEST ONLY, never real model/voice/license claims."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from ahos.character_memory import CharacterBibleStore, CharacterProfile
from ahos.series_direction import DirectionError, lock_series, load_series, plan_episode


@pytest.fixture
def setup(tmp_path):
    store = CharacterBibleStore(tmp_path / "series-a" / "bible.db")
    store.upsert_profile(CharacterProfile("hero", "Hero", "lead",
                         visual_anchors=("blue eyes",), voice_anchors=("soft",)),
                         author="test", reason="synthetic test")
    assets = {}
    for kind in ("model", "rig", "voice"):
        path = tmp_path / kind
        path.write_bytes(b"TEST_ONLY_SYNTHETIC_" + kind.encode())
        assets[kind] = str(path)
    lock = tmp_path / "series-a" / "identity.json"
    lock_series(lock, series_id="a", store=store, characters={"hero": assets})
    media = tmp_path / "media.bin"
    media.write_bytes(b"TEST_ONLY_SYNTHETIC_MEDIA")
    evidence = tmp_path / "evidence.txt"
    evidence.write_text("TEST ONLY: not a real licence", encoding="utf-8")
    cue = {"cue_id": "rain", "kind": "ambience", "start_seconds": 1,
           "duration_seconds": 2, "direction": "rain under dialogue",
           "asset_path": str(media), "license_evidence_path": str(evidence)}
    script = {"target_duration_seconds": 8, "scenes": [
        {"scene_id": "one", "duration_seconds": 3, "cast_ids": ["hero"],
         "acting": "sad", "emotion": {"valence": -0.5, "arousal": 0.3},
         "character_state": {"hero": {"costume": "coat", "emotion": "sad"}}},
        {"scene_id": "two", "duration_seconds": 5, "cast_ids": ["hero"],
         "acting": "smiles", "cues": [cue]}]}
    return store, assets, lock, script


def plan(setup, **kwargs):
    store, _, lock, script = setup
    return plan_episode(lock_path=lock, series_id="a", episode_id="ep2",
                        store=store, screenplay=kwargs.get("script", script))


def test_restart_episode_state_and_absolute_cues(setup):
    store, _, lock, _ = setup
    before = lock.read_bytes()
    first = plan(setup)
    reopened = CharacterBibleStore(store.path)
    second = plan((reopened, setup[1], lock, setup[3]))
    assert first == second
    assert lock.read_bytes() == before
    assert first["technical_plan_passed"]
    assert first["scenes"][1]["cues"][0]["start_seconds"] == 4
    assert first["scenes"][0]["identity_refs"] == first["scenes"][1]["identity_refs"]
    assert first["scenes"][0]["acting"]["actors"]["hero"]["phases"][0]["face"] == "sad"
    assert first["commercial_release_approved"] is False
    assert first["rendered"] is False


def test_lock_exclusive_and_series_namespaced(setup, tmp_path):
    store, assets, lock, _ = setup
    with pytest.raises(FileExistsError):
        lock_series(lock, series_id="a", store=store, characters={"hero": assets})
    with pytest.raises(DirectionError, match="SERIES_LOCK_INVALID"):
        load_series(lock, "b")
    other = tmp_path / "b" / "identity.json"
    lock_series(other, series_id="b", store=store, characters={"hero": assets})
    assert load_series(lock, "a")["content_hash"] != load_series(other, "b")["content_hash"]


@pytest.mark.parametrize("kind", ["model", "rig", "voice"])
def test_changed_asset_blocks(setup, kind):
    from pathlib import Path
    Path(setup[1][kind]).write_bytes(b"CHANGED_TEST_ONLY")
    result = plan(setup)
    assert not result["technical_plan_passed"]
    assert result["issues"][0]["code"] == "CHARACTER_IDENTITY_DRIFT"


def test_profile_drift_blocks_even_with_owner_override(setup):
    store = setup[0]
    profile = replace(store.get_profile("hero"), visual_anchors=("green eyes",))
    store.upsert_profile(profile, author="test", reason="test drift", owner_override=True)
    assert plan(setup)["issues"][0]["code"] == "CHARACTER_IDENTITY_DRIFT"


def test_missing_identity_asset_blocks(setup):
    from pathlib import Path
    Path(setup[1]["rig"]).unlink()
    assert plan(setup)["issues"][0]["code"] == "CHARACTER_ASSET_UNAVAILABLE"


def test_tampered_lock_rejected(setup):
    lock = setup[2]
    payload = json.loads(lock.read_text(encoding="utf-8"))
    payload["characters"]["hero"]["version"] = 99
    lock.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(DirectionError, match="SERIES_LOCK_INVALID"):
        plan(setup)


@pytest.mark.parametrize("field", ["asset_path", "license_evidence_path"])
def test_missing_cue_evidence_blocks(setup, field):
    setup[3]["scenes"][1]["cues"][0].pop(field)
    result = plan(setup)
    assert not result["technical_plan_passed"]
    assert result["scenes"][1]["cues"][0]["status"] == "BLOCKED"


@pytest.mark.parametrize("value", [-1, True, float("nan"), float("inf"), "1"])
def test_invalid_cue_time_rejected(setup, value):
    setup[3]["scenes"][1]["cues"][0]["start_seconds"] = value
    with pytest.raises(DirectionError, match="TIME_INVALID"):
        plan(setup)


def test_scene_boundary_duplicate_and_dialogue_checks(setup):
    script = deepcopy(setup[3])
    script["scenes"][1]["cues"][0]["duration_seconds"] = 5
    with pytest.raises(DirectionError, match="CUE_OUTSIDE_SCENE"):
        plan(setup, script=script)
    script = deepcopy(setup[3])
    script["scenes"][1]["cues"] *= 2
    with pytest.raises(DirectionError, match="CUE_DUPLICATE"):
        plan(setup, script=script)
    script = deepcopy(setup[3])
    script["scenes"][0]["dialogue"] = [{"speaker_character_id": "stranger"}]
    with pytest.raises(DirectionError, match="DIALOGUE_CAST_MISMATCH"):
        plan(setup, script=script)


def test_scene_state_cannot_replace_identity(setup):
    setup[3]["scenes"][0]["character_state"]["hero"]["voice"] = "different"
    with pytest.raises(DirectionError, match="STATE_CANNOT_REPLACE_IDENTITY"):
        plan(setup)


def test_unknown_character_and_episode_duration_rejected(setup):
    script = deepcopy(setup[3])
    script["scenes"][0]["cast_ids"] = ["stranger"]
    with pytest.raises(DirectionError, match="CHARACTER_NOT_IN_SERIES"):
        plan(setup, script=script)
    script = deepcopy(setup[3])
    script["target_duration_seconds"] = 9
    with pytest.raises(DirectionError, match="EPISODE_DURATION_MISMATCH"):
        plan(setup, script=script)


def test_unresolved_acting_is_a_gate(setup):
    setup[3]["scenes"][0]["acting"] = "does an unsupported backflip"
    assert any(i["code"] == "ACTING_UNRESOLVED" for i in plan(setup)["issues"])


def test_music_theme_stable_across_episodes(setup):
    one = plan(setup)
    two = plan_episode(lock_path=setup[2], series_id="a", episode_id="ep100",
                       store=setup[0], screenplay=setup[3])
    assert one["series_music_theme"] == two["series_music_theme"]
    assert one["canon_hash"] == two["canon_hash"]


@pytest.mark.parametrize("kind", ["music", "sfx", "ambience", "vfx"])
def test_all_media_kinds_preserve_direction_and_hashes(setup, kind):
    setup[3]["scenes"][1]["cues"][0]["kind"] = kind
    setup[3]["scenes"][1]["camera"] = "close-up"
    result = plan(setup)
    assert result["technical_plan_passed"]
    scene = result["scenes"][1]
    assert scene["screenplay_direction"]["camera"] == "close-up"
    cue = scene["cues"][0]
    assert cue["kind"] == kind
    assert len(cue["asset"]["sha256"]) == 64
    assert len(cue["license_evidence"]["sha256"]) == 64
    assert cue["status"] == "EVIDENCE_PRESENT_REQUIRES_HUMAN_REVIEW"


def test_decimal_scene_and_cue_boundaries(setup):
    script = setup[3]
    script["scenes"][0]["duration_seconds"] = 0.1
    script["scenes"][1]["duration_seconds"] = 0.2
    script["scenes"][1]["cues"][0].update(start_seconds=0.1, duration_seconds=0.1)
    script["target_duration_seconds"] = 0.3
    assert plan(setup)["technical_plan_passed"]


@pytest.mark.parametrize("emotion", [
    {"valence": 2, "arousal": 0.4},
    {"valence": 0, "arousal": float("nan")},
    {"valence": True, "arousal": 0.4},
])
def test_bad_emotion_rejected(setup, emotion):
    setup[3]["scenes"][0]["emotion"] = emotion
    with pytest.raises(DirectionError, match="EMOTION_INVALID"):
        plan(setup)
