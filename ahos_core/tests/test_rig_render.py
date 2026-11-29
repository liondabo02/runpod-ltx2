"""Rig2D → PNG render testleri (test puppet'ı; gerçek 16 karakter DEĞİL)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from ahos import rig2d as R
from ahos import rig_render as RR


def test_layers_contract_roundtrip(tmp_path: Path) -> None:
    rig, layers = RR.test_puppet()
    path = RR.save_layers(layers, tmp_path / "layers.json", character_id=rig.character_id)
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["version"] == RR.LAYERS_VERSION
    assert len(raw["layers"]) == len(layers)
    for row in raw["layers"]:
        assert row["control"] in rig.controls
    loaded = RR.load_layers(path, rig)
    assert [l.id for l in loaded] == [l.id for l in sorted(layers, key=lambda l: l.z)]


def test_layers_fail_closed(tmp_path: Path) -> None:
    rig, layers = RR.test_puppet()
    path = RR.save_layers(layers, tmp_path / "layers.json", character_id=rig.character_id)
    # yanlış karakter
    other = R.Rig2D.standard("baska-karakter")
    with pytest.raises(R.RigError, match="LAYERS_CHARACTER_MISMATCH"):
        RR.load_layers(path, other)
    # eksik kontrol
    data = json.loads(path.read_text(encoding="utf-8"))
    data["layers"][0]["control"] = "tail"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(R.RigError, match="LAYERS_UNKNOWN_CONTROL"):
        RR.load_layers(bad, rig)
    # eksik asset
    data = json.loads(path.read_text(encoding="utf-8"))
    data["layers"][0]["file"] = "yok.png"
    missing = tmp_path / "missing.json"
    missing.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(R.RigError, match="LAYERS_ASSET_MISSING"):
        RR.load_layers(missing, rig)


@pytest.mark.parametrize("action_id", ["idle", "blink", "wave", "walk"])
def test_action_renders_24_real_pngs_with_visible_motion(tmp_path: Path, action_id: str) -> None:
    rig, layers = RR.test_puppet()
    action = R.builtin_actions()[action_id]
    result = RR.render_action(rig, action, layers, tmp_path / action_id, frames=24)
    files = sorted((tmp_path / action_id).glob("*.png"))
    assert len(files) == 24
    assert files[0].stat().st_size > 0
    image = Image.open(files[0])
    assert image.size == (240, 320)
    qa = RR.qa_motion(result)
    assert result["visible_motion"] > 0.0, result
    assert qa["verdict"] == "PASS", qa


def test_static_action_is_not_motion(tmp_path: Path) -> None:
    rig, layers = RR.test_puppet()
    static = R.Action("static", keys=[R.Keyframe(0.0, {"torso": 0.0}),
                                      R.Keyframe(1.0, {"torso": 0.0})])
    result = RR.render_action(rig, static, layers, tmp_path / "static", frames=24)
    assert result["visible_motion"] == 0.0
    assert RR.qa_motion(result)["verdict"] == "FAIL"


def test_mouth_sync_changes_pixels_and_returns_neutral(tmp_path: Path) -> None:
    rig, layers = RR.test_puppet()
    cues = [{"start": 0.0, "end": 0.15, "value": "X"},
            {"start": 0.15, "end": 0.45, "value": "A"},
            {"start": 0.45, "end": 0.65, "value": "B"},
            {"start": 0.65, "end": 0.9, "value": "X"}]
    result = RR.render_mouth(rig, cues, layers, tmp_path / "mouth", fps=24)
    assert result["frames"] >= 21
    assert result["visible_changes"] >= 2, result
    assert result["final_neutral"] is True
    # son kare nötr kareye çok yakın olmalı (ağız kapalı)
    assert result["neutral_matches"] <= 0.01, result["neutral_matches"]


def test_camera_is_not_moved_by_actions(tmp_path: Path) -> None:
    """Kamera sabitken görünür hareket yalnız katmanlardan gelir."""
    rig, layers = RR.test_puppet()
    wave = R.builtin_actions()["wave"]
    wave.apply(rig, 0.0)
    first = RR.render_frame(rig, layers)
    wave.apply(rig, 0.5)
    second = RR.render_frame(rig, layers)
    diff = ImageChops.difference(first, second).getbbox()
    assert diff is not None, "wave hareketi görünür olmalı"
    # arka plan (sol üst köşe) değişmemeli → kamera kaymadı
    assert first.getpixel((2, 2)) == second.getpixel((2, 2))
