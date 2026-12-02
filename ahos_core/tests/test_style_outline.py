"""Kontur ölçümü: gerçek PNG/MP4 karelerinden pozitif ve negatif testler."""
from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from ahos import rig2d as R
from ahos import rig_render as RR
from ahos.studio_executor import make_video
from ahos.studio_qa import verify_production


def _clip(tmp_path: Path, frames: int = 12) -> Path:
    rig, layers = RR.test_puppet("char-style")
    RR.render_action(rig, R.builtin_actions()["walk"], layers, tmp_path / "f",
                     frames=frames, size=(240, 320))
    video = make_video(sorted((tmp_path / "f").glob("*.png")), tmp_path / "v.mp4", fps=24)
    return Path(video["video"])


def test_outline_positive_real_measurement(tmp_path):
    video = _clip(tmp_path)
    result = verify_production(video, expected_seconds=12 / 24, expects_voice=False, min_cuts=0)
    ratio = result["measurements"]["style"]["style_outline_ok"]
    assert ratio > 0.0, "mp4 karelerinden kontur ölçülemedi"
    assert ratio >= 0.0015, ratio
    assert result["checks"]["style_outline_ok"] is True
    assert result["checks"]["motion_ok"] is True


def test_outline_negative_flat_image_fails(tmp_path):
    """Konturu olmayan düz görüntü stil kontrolünden geçmemeli."""
    folder = tmp_path / "flat"
    folder.mkdir()
    for index in range(6):
        image = Image.new("RGB", (240, 320), (200, 210, 220))
        draw = ImageDraw.Draw(image)
        draw.rectangle([60 + index * 6, 80, 180 + index * 6, 240], fill=(90, 120, 200))
        image.save(folder / f"flat-{index:03d}.png")
    video = make_video(sorted(str(p) for p in folder.glob("*.png")), tmp_path / "flat.mp4", fps=12)
    result = verify_production(Path(video["video"]), expected_seconds=6 / 12,
                               expects_voice=False, min_cuts=0)
    assert result["measurements"]["style"]["style_outline_ok"] < 0.0015
    assert result["checks"]["style_outline_ok"] is False
