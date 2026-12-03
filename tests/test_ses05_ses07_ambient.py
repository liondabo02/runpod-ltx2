"""SES-05 ortam sesi + SES-07 tepki sesi testleri."""
import pytest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from ambient_sound import (
    get_ambient_profile,
    get_reaction_sound,
    build_ambient_cue,
    build_reaction_cues,
    AMBIENT_PROFILES,
    REACTION_SOUNDS,
)


def test_all_locations_defined():
    expected = {"okul", "park", "ev", "kafe", "orman", "sokak", "sahne", "default"}
    assert expected.issubset(set(AMBIENT_PROFILES.keys()))


def test_all_reactions_defined():
    expected = {"gulme", "ic_cekme", "sasirma", "nefes", "agiz_ac", "fisilti"}
    assert expected.issubset(set(REACTION_SOUNDS.keys()))


def test_get_ambient_profile_known():
    p = get_ambient_profile("okul")
    assert p["label"] == "Okul"
    assert isinstance(p["layers"], list)
    assert "base_db" in p
    assert "reverb" in p


def test_get_ambient_profile_unknown_returns_default():
    p = get_ambient_profile("uzay_istasyonu")
    assert p == AMBIENT_PROFILES["default"]


def test_get_reaction_sound_known():
    s = get_reaction_sound("gulme")
    assert s is not None
    assert "file_hint" in s
    assert "duration_s" in s


def test_get_reaction_sound_unknown_returns_none():
    s = get_reaction_sound("bilinmeyen_tepki")
    assert s is None


def test_build_ambient_cue_schema():
    cue = build_ambient_cue("park", 10.0, 20.0)
    assert cue["schema"] == "ahos.ambient_cue.v1"
    assert cue["duration_s"] == pytest.approx(10.0)
    assert cue["location"] == "park"


def test_build_ambient_cue_invalid_time_raises():
    with pytest.raises(ValueError):
        build_ambient_cue("ev", 20.0, 10.0)


def test_build_reaction_cues_basic():
    cues = build_reaction_cues(["gulme", "sasirma"], [5.0, 12.0])
    assert len(cues) == 2
    assert cues[0]["schema"] == "ahos.reaction_cue.v1"
    assert cues[0]["reaction"] == "gulme"
    assert cues[1]["start_s"] == 12.0


def test_build_reaction_cues_unknown_skipped():
    cues = build_reaction_cues(["gulme", "bilinmeyen"], [5.0, 8.0])
    assert len(cues) == 1
    assert cues[0]["reaction"] == "gulme"
