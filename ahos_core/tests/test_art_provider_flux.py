"""FLUX sağlayıcı kapısı: görsel doğrulama, sahte READY yok, kota hatası açık."""
from __future__ import annotations

import io
import sys
from pathlib import Path

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))

from ahos import art_provider_flux as FLUX  # noqa: E402


def _png(size=(320, 320), color=(40, 120, 200), gradient=False) -> bytes:
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    pad = max(4, min(size) // 8)
    draw.ellipse([pad, pad, size[0] - pad, size[1] - pad], fill=color)
    if gradient:
        for x in range(size[0]):
            draw.line([(x, 0), (x, size[1])], fill=(x % 255, 80, 200 - x % 200))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_valid_png_passes_validation():
    result = FLUX.validate_image_bytes(_png())
    assert result["ok"] is True, result["problems"]
    assert result["size"] == [320, 320]
    assert result["stddev"] > 6.0


def test_blank_and_single_color_images_are_rejected():
    blank = Image.new("RGB", (320, 320), (250, 250, 250))
    buffer = io.BytesIO()
    blank.save(buffer, format="PNG")
    result = FLUX.validate_image_bytes(buffer.getvalue())
    assert result["ok"] is False
    assert any(problem.startswith("BLANK_IMAGE") or problem == "SINGLE_COLOR"
               for problem in result["problems"])


def test_tiny_corrupt_and_short_payloads_are_rejected():
    small = FLUX.validate_image_bytes(_png(size=(64, 64)))
    assert small["ok"] is False and any("TOO_SMALL" in p for p in small["problems"])
    corrupt = FLUX.validate_image_bytes(b"\x89PNG\r\n\x1a\n" + b"broken" * 400)
    assert corrupt["ok"] is False
    assert any(problem.startswith("UNREADABLE") for problem in corrupt["problems"])
    short = FLUX.validate_image_bytes(b"x" * 100)
    assert short["ok"] is False and any("TOO_SMALL" in p for p in short["problems"])


def test_provider_is_untested_without_network_permission():
    status = FLUX.probe(allow_network=False)
    assert status["status"] == "UNTESTED"
    assert status["provider"] == FLUX.SPACE
    assert status["reason"].startswith("allow_network=False")


def test_generated_image_meta_carries_license_and_hash():
    payload = _png()
    image = FLUX.GeneratedImage(prompt="p", png=payload, width=320, height=320, seed=3)
    meta = image.meta()
    assert meta["model_license"] == "Apache-2.0"
    assert len(meta["sha256"]) == 64 and meta["provider"] == FLUX.SPACE
