"""MEK-02 / MEK-04 / KAM-08 / EFX-03: Kamera, renk, storyboard, efekt testleri."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.cartoon_bridge import (
    parallax_layers, color_script, color_moods,
    storyboard_frame, shot_types, fx_effect, fx_presets,
)


# --- MEK-02: Paralaks ---

def test_parallax_sorted_by_z():
    layers = parallax_layers(camera_dx=10.0)
    z_vals = [l["z_index"] for l in layers]
    assert z_vals == sorted(z_vals)

def test_parallax_sky_offset_less_than_fg():
    layers = parallax_layers(camera_dx=100.0)
    by_layer = {l["layer"]: l for l in layers}
    assert abs(by_layer["sky"]["offset_x"]) < abs(by_layer["foreground"]["offset_x"])

def test_parallax_zero_camera():
    layers = parallax_layers(camera_dx=0.0, camera_dy=0.0)
    for l in layers:
        assert l["offset_x"] == 0.0
        assert l["offset_y"] == 0.0

def test_parallax_custom_layer_list():
    layers = parallax_layers(camera_dx=50.0, layers=["sky", "characters"])
    assert len(layers) == 2


# --- MEK-04: Renk betiği ---

def test_color_script_happy():
    r = color_script("happy", duration_frames=48)
    assert r["schema"] == "ahos.color_script.v1"
    assert r["color_temp_k"] > 5500  # sıcak/parlak
    assert r["saturation_mult"] > 1.0

def test_color_script_sad():
    r = color_script("sad")
    assert r["color_temp_k"] < 5000  # soğuk
    assert r["saturation_mult"] < 1.0

def test_color_script_unknown_raises():
    try:
        color_script("bored")
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_color_moods_list():
    moods = color_moods()
    for m in ("happy", "sad", "tense", "calm", "neutral"):
        assert m in moods

def test_color_script_duration_clamped():
    r = color_script("neutral", duration_frames=0)
    assert r["duration_frames"] >= 1


# --- KAM-08: Storyboard ---

def test_storyboard_close_up():
    r = storyboard_frame("close_up", subject_z=0.5)
    assert r["schema"] == "ahos.storyboard_frame.v1"
    assert r["focal_length_mm"] >= 85

def test_storyboard_wide_focal_short():
    r = storyboard_frame("wide", subject_z=0.8)
    assert r["focal_length_mm"] <= 35

def test_storyboard_tilt_pan():
    r = storyboard_frame("medium", tilt_deg=5.0, pan_deg=-10.0)
    assert r["tilt_deg"] == 5.0
    assert r["pan_deg"] == -10.0

def test_storyboard_unknown_raises():
    try:
        storyboard_frame("drone_shot")
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_shot_types_list():
    types = shot_types()
    for t in ("wide", "medium", "close_up", "extreme_wide"):
        assert t in types


# --- EFX-03: Efektler ---

def test_fx_speed_lines():
    r = fx_effect("speed_lines", frame_start=10)
    assert r["schema"] == "ahos.fx.v1"
    assert r["frame_end"] > r["frame_start"]
    assert r["direction"] == "radial"

def test_fx_impact_burst():
    r = fx_effect("impact_burst")
    assert r["intensity"] > 0

def test_fx_scale_affects_intensity():
    r1 = fx_effect("shockwave", scale=1.0)
    r2 = fx_effect("shockwave", scale=2.0)
    assert abs(r2["intensity"] - 2 * r1["intensity"]) < 1e-6

def test_fx_zero_scale_raises():
    try:
        fx_effect("speed_lines", scale=0.0)
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_fx_unknown_raises():
    try:
        fx_effect("lightning_bolt")
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_fx_presets_list():
    presets = fx_presets()
    for p in ("speed_lines", "impact_burst", "motion_blur"):
        assert p in presets
