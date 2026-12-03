"""SES-05 + SES-07: Ortam sesi ve tepki sesi testleri."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.audio_pipeline import ambient_layer, ambient_locations, reaction_sound, reaction_catalog


# --- SES-05: Ortam sesi ---

def test_ambient_known_location():
    r = ambient_layer("indoor_school", duration_s=30.0)
    assert r["schema"] == "ahos.ambient.v1"
    assert r["location"] == "indoor_school"
    assert r["duration_s"] == 30.0
    assert r["volume"] > 0

def test_ambient_unknown_falls_back():
    r = ambient_layer("space_station", duration_s=5.0)
    # Bilinmeyen mekân için label "bilinmiyor" dönmeli
    assert r["label"] == "bilinmiyor"

def test_ambient_locations_list():
    locs = ambient_locations()
    assert "indoor_school" in locs
    assert "outdoor_park" in locs
    assert len(locs) >= 7

def test_ambient_outdoor_park():
    r = ambient_layer("outdoor_park")
    assert r["noise_color"] == "pink"
    assert r["freq_hz"] > 0

def test_ambient_duration_zero_clamped():
    r = ambient_layer("indoor_home", duration_s=0.0)
    assert r["duration_s"] > 0


# --- SES-07: Tepki sesleri ---

def test_reaction_laugh():
    r = reaction_sound("laugh")
    assert r["schema"] == "ahos.reaction.v1"
    assert r["reaction"] == "laugh"
    assert r["duration_ms"] > 0

def test_reaction_sigh_with_character():
    r = reaction_sound("sigh", character_id="ali_01")
    assert r["character_id"] == "ali_01"

def test_reaction_intensity_scales_duration():
    r1 = reaction_sound("gasp", intensity=1.0)
    r2 = reaction_sound("gasp", intensity=2.0)
    assert r2["duration_ms"] == 2 * r1["duration_ms"]

def test_reaction_unknown_raises():
    try:
        reaction_sound("yawn")
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_reaction_bad_intensity_raises():
    try:
        reaction_sound("laugh", intensity=0.0)
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_reaction_catalog_completeness():
    cat = reaction_catalog()
    for key in ("laugh", "sigh", "gasp", "surprise", "breath_in", "breath_out"):
        assert key in cat
