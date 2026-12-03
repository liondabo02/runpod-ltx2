"""Holding studio_runtime → Universal Studio köprüsü (config-gated, geriye uyumlu)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ahos.studio_executor import TalkingSceneBackend

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")


def test_backend_produces_real_signed_mp4(tmp_path):
    backend = TalkingSceneBackend({"text": "Merhaba, kopru testi.", "idle_frames": 8,
                                   "walk_frames": 12, "fps": 24})
    checks = {"n": 0}

    def check():
        checks["n"] += 1

    output = backend.produce("video", "[]", tmp_path / "render-job", check)
    assert isinstance(output, Path) and output.is_file() and output.stat().st_size > 0
    assert checks["n"] >= 2, "check() üretim öncesi ve sonrası çağrılmalı"


def test_backend_rejects_unknown_kind(tmp_path):
    backend = TalkingSceneBackend({})
    with pytest.raises(Exception, match="TALKING_BACKEND_KIND_UNSUPPORTED"):
        backend.produce("audio", "[]", tmp_path / "x", lambda: None)


def test_runtime_animation_stage_is_config_gated():
    """Varsayılan motor 'comfy' kalmalı; 'universal' yalnız açık yapılandırmayla seçilir."""
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    assert "config.get('studio',{}).get('engine','comfy')" in source
    assert "if engine=='universal':" in source
    assert "from .studio_executor import TalkingSceneBackend" in source
