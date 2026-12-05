"""Holding studio_runtime -> Universal Studio kopru testleri (shots sozlesmesi)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from ahos.production_registry import ProductionError
from ahos.studio_executor import TalkingSceneBackend

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")

ONE = json.dumps([{"shot_id": "s1", "text": "Merhaba, kopru testi.",
                   "character_id": "char-a"}])


def test_backend_uses_shot_text_and_character(tmp_path):
    backend = TalkingSceneBackend({"idle_frames": 6, "walk_frames": 8, "fps": 24})
    calls = {"n": 0}

    def check():
        calls["n"] += 1

    output = backend.produce("video", ONE, tmp_path / "render-job", check)
    assert output.is_file() and output.stat().st_size > 0
    assert calls["n"] >= 2
    report = json.loads((tmp_path / "render-job" / "shot0" / "talking-scene-report.json")
                        .read_text(encoding="utf-8"))
    assert report["audio"]["uncut"] is True


def test_two_shots_are_concatenated_in_order(tmp_path):
    shots = json.dumps([{"shot_id": "s1", "text": "Birinci sahne.", "character_id": "char-a"},
                        {"shot_id": "s2", "text": "Ikinci sahne.", "character_id": "char-b"}])
    backend = TalkingSceneBackend({"idle_frames": 4, "walk_frames": 4, "fps": 24})
    output = backend.produce("video", shots, tmp_path / "multi", lambda: None)
    assert output.name == "animation-silent.mp4" and output.is_file()
    assert (tmp_path / "multi" / "shot0").is_dir() and (tmp_path / "multi" / "shot1").is_dir()


def test_missing_fields_raise_explicit_errors(tmp_path):
    backend = TalkingSceneBackend({})
    with pytest.raises(ProductionError, match="SHOTS_EMPTY"):
        backend.produce("video", "[]", tmp_path / "e1", lambda: None)
    with pytest.raises(ProductionError, match="SHOT_TEXT_MISSING"):
        backend.produce("video", json.dumps([{"character_id": "c"}]), tmp_path / "e2", lambda: None)
    with pytest.raises(ProductionError, match="SHOT_CHARACTER_MISSING"):
        backend.produce("video", json.dumps([{"text": "x"}]), tmp_path / "e3", lambda: None)
    with pytest.raises(ProductionError, match="TALKING_BACKEND_KIND_UNSUPPORTED"):
        backend.produce("audio", ONE, tmp_path / "e4", lambda: None)


def test_runtime_shots_carry_speech_and_character():
    """studio_runtime shots.json'a text/character_id/language yazmalı (backend sözleşmesi)."""
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    assert "shots_list.append" in source
    assert "text=text,character_id=speaker,language=task['language']" in source
    assert "visual_asset=art['images'][i]" in source


def test_runtime_animation_stage_is_config_gated():
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    assert "config.get('studio',{}).get('engine','comfy')" in source
    assert "if engine=='universal':" in source
    assert "from .studio_executor import TalkingSceneBackend" in source
def _streams(path):
    import subprocess
    import json as _json
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", str(path)], capture_output=True, text=True)
    return [s["codec_type"] for s in _json.loads(proc.stdout)["streams"]]


def test_single_audio_source_default(tmp_path):
    """Varsayilan: animasyon sessiz (tek ses kaynagi mix.wav)."""
    backend = TalkingSceneBackend({"idle_frames": 4, "walk_frames": 4, "fps": 24})
    out = backend.produce("video", ONE, tmp_path / "ext", lambda: None)
    assert "audio" not in _streams(out), "animasyonda ses olmamali"
    assert "video" in _streams(out)


def test_embedded_audio_mode_keeps_tts(tmp_path):
    backend = TalkingSceneBackend({"idle_frames": 4, "walk_frames": 4, "fps": 24,
                                   "audio": "embedded"})
    out = backend.produce("video", ONE, tmp_path / "emb", lambda: None)
    assert "audio" in _streams(out), "embedded modda TTS sesi korunmali"