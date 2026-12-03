"""MEK-02 paralaks + MEK-04 renk dereceleme + KAM-08 derinlik + EFX-03 hız efekti testleri."""
import pytest
import math
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from scene_fx import (
    parallax_offset,
    color_grade,
    depth_staging,
    speed_effect,
    PARALLAX_LAYERS,
    COLOR_MOODS,
    EFFECT_TEMPLATES,
)


# --- MEK-02 paralaks ---

def test_parallax_layers_defined():
    expected = {"sky", "background", "midground", "foreground", "character", "ui"}
    assert expected.issubset(set(PARALLAX_LAYERS.keys()))


def test_ui_layer_has_zero_factor():
    assert PARALLAX_LAYERS["ui"] == 0.0


def test_character_layer_has_full_factor():
    assert PARALLAX_LAYERS["character"] == pytest.approx(1.0)


def test_parallax_offset_sky_moves_least():
    r = parallax_offset("sky", 100.0)
    assert r["offset_x"] == pytest.approx(100.0 * PARALLAX_LAYERS["sky"])


def test_parallax_offset_foreground_moves_more_than_background():
    rf = parallax_offset("foreground", 100.0)
    rb = parallax_offset("background", 100.0)
    assert rf["offset_x"] > rb["offset_x"]


def test_parallax_offset_schema():
    r = parallax_offset("midground", 50.0, 20.0)
    assert r["schema"] == "ahos.parallax.v1"
    assert "offset_y" in r


def test_parallax_ui_always_zero():
    r = parallax_offset("ui", 500.0, 300.0)
    assert r["offset_x"] == 0.0
    assert r["offset_y"] == 0.0


# --- MEK-04 renk dereceleme ---

def test_all_moods_defined():
    expected = {"neseli", "huzunlu", "gerilim", "romantik", "korku", "komedi", "nostalji", "normal"}
    assert expected.issubset(set(COLOR_MOODS.keys()))


def test_color_grade_normal_is_neutral():
    r = color_grade("normal")
    assert r["saturation"] == pytest.approx(1.0)
    assert r["brightness"] == pytest.approx(1.0)
    assert r["hue_shift"] == 0


def test_color_grade_korku_dark():
    r = color_grade("korku")
    assert r["brightness"] < 0.8
    assert r["vignette"] > 0.5


def test_color_grade_unknown_falls_back_to_normal():
    r = color_grade("bilinmeyen_duygu")
    assert r["saturation"] == pytest.approx(1.0)


def test_color_grade_schema():
    r = color_grade("neseli")
    assert r["schema"] == "ahos.color_grade.v1"
    assert r["mood"] == "neseli"


# --- KAM-08 derinlik ---

def test_depth_staging_empty():
    assert depth_staging([]) == []


def test_depth_staging_assigns_layer():
    chars = [{"id": "kahraman", "depth": 0.1, "x": 0.5}]
    result = depth_staging(chars)
    assert result[0]["layer"] == "foreground"
    assert result[0]["scale"] > 0.9


def test_depth_staging_far_character_smaller():
    chars_near = [{"id": "a", "depth": 0.1, "x": 0.5}]
    chars_far = [{"id": "b", "depth": 0.9, "x": 0.5}]
    near_scale = depth_staging(chars_near)[0]["scale"]
    far_scale = depth_staging(chars_far)[0]["scale"]
    assert near_scale > far_scale


def test_depth_staging_schema():
    chars = [{"id": "test", "depth": 0.5, "x": 0.3}]
    r = depth_staging(chars)
    assert r[0]["schema"] == "ahos.depth_stage.v1"


# --- EFX-03 hız efekti ---

def test_all_effects_defined():
    expected = {"speed_lines", "impact", "zoom_blur", "dust_cloud"}
    assert expected.issubset(set(EFFECT_TEMPLATES.keys()))


def test_speed_effect_schema():
    r = speed_effect("speed_lines", 960.0, 540.0)
    assert r["schema"] == "ahos.speed_effect.v1"
    assert r["effect_type"] == "speed_lines"


def test_speed_effect_direction_vector():
    r = speed_effect("impact", 100.0, 200.0, direction_deg=90.0)
    dx, dy = r["direction_vec"]
    assert abs(dx) < 0.001
    assert abs(dy - 1.0) < 0.001


def test_speed_effect_unknown_raises():
    with pytest.raises(ValueError):
        speed_effect("bilinmeyen", 0.0, 0.0)
