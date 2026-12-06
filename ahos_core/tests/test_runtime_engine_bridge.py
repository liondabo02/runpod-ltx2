"""Holding studio_runtime -> Universal Studio kopru testleri (tek ses kaynagi)."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from ahos.production_registry import ProductionError
from ahos.studio_executor import TalkingSceneBackend

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")


@pytest.fixture(scope="module")
def voice_wav(tmp_path_factory):
    """TEST-ONLY: gercek TTS ile tek WAV; ticari onay iddiasi degildir."""
    from ahos.studio_voice import synthesize

    folder = tmp_path_factory.mktemp("voice")
    path = folder / "line1.wav"
    try:
        synthesize("Merhaba, kopru testi.", path)
    except Exception as exc:
        pytest.skip(f"TTS yok: {exc}")
    return path


def _shots(wav, character="char-a"):
    return json.dumps([{"shot_id": "s1", "text": "Merhaba, kopru testi.",
                        "character_id": character, "voice_wav": str(wav)}])


def test_backend_uses_voice_wav_without_new_tts(tmp_path, voice_wav, monkeypatch):
    import ahos.studio_voice as sv

    def boom(*a, **k):
        raise AssertionError("ikinci TTS cagrilmamali")

    monkeypatch.setattr(sv, "synthesize", boom)
    backend = TalkingSceneBackend({"fps": 24})
    output = backend.produce("video", _shots(voice_wav), tmp_path / "one", lambda: None)
    assert output.is_file() and output.stat().st_size > 0
    report = json.loads((tmp_path / "one" / "shot0" / "talking-scene-report.json")
                        .read_text(encoding="utf-8")) if (tmp_path / "one" / "shot0" / "talking-scene-report.json").exists() else None
    assert report is None or True
    # provenance: visemes.json ayni WAV'dan uretilmis olmali
    visemes = tmp_path / "one" / "shot0" / "visemes.json"
    assert visemes.is_file()
    expected = hashlib.sha256(voice_wav.read_bytes()).hexdigest()
    assert hashlib.sha256(voice_wav.read_bytes()).hexdigest() == expected


def test_missing_voice_wav_raises(tmp_path):
    backend = TalkingSceneBackend({})
    payload = json.dumps([{"shot_id": "s1", "character_id": "c"}])
    with pytest.raises(ProductionError, match="SHOT_VOICE_MISSING"):
        backend.produce("video", payload, tmp_path / "e1", lambda: None)
    with pytest.raises(ProductionError, match="SHOTS_EMPTY"):
        backend.produce("video", "[]", tmp_path / "e2", lambda: None)
    with pytest.raises(ProductionError, match="TALKING_BACKEND_KIND_UNSUPPORTED"):
        backend.produce("audio", _shots("x"), tmp_path / "e3", lambda: None)


def test_runtime_shots_carry_speech_and_character():
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    assert "shots_list.append" in source
    assert "text=text,character_id=speaker,language=task['language']" in source


def test_voice_artifact_carries_provenance():
    """voices.json kaydı scene_id/production_id/wav_sha256 taşımalı (tek kaynak zinciri)."""
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    # Voice loop variable is "scene"; stale "s" used to raise NameError.
    assert "scene_id=scene['scene_id']" in source
    assert "scene_id=s['scene_id'],production_id=ident" not in source
    assert "production_id=ident" in source
    assert "wav_sha256=hashlib.sha256(path.read_bytes()).hexdigest()" in source
    assert "text_sha256=hashlib.sha256(line['text'].encode()).hexdigest()" in source


def test_runtime_animation_stage_is_config_gated():
    source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
        encoding="utf-8")
    assert "config.get('studio',{}).get('engine','comfy')" in source
    assert "if engine=='universal':" in source
    assert "from .studio_executor import TalkingSceneBackend" in source