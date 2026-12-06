"""Ses sözleşmesi: episode.mp4 yalnız video(animasyon) + mix.wav alır; çift ses yok."""
from __future__ import annotations

from pathlib import Path

SOURCE = (Path(__file__).resolve().parents[1] / "ahos" / "studio_runtime.py").read_text(
    encoding="utf-8")


def test_episode_mux_maps_video_only_from_animation():
    """Animasyon MP4'ünün sesi final mux'a **alınmaz** (çift konuşma engeli)."""
    marker = "'-map','0:v:0','-map','1:a:0'"
    assert marker in SOURCE, "episode mux video-only + mix.wav olmalı"
    assert "'-map','0:a' " not in SOURCE and '"0:a"' not in SOURCE


def test_mix_wav_is_the_single_audio_source():
    """Final ses kaynağı mix/mix.wav olmalı (voice aşamasının çıktısı)."""
    assert "sound_path=root/'mix/mix.wav'" in SOURCE
    assert "folder/'mix.wav'" in SOURCE
    # Studio mix may be dialogue-only or explicitly music/SFX ducked;
    # neither path may add a second audio stream to the final MP4.
    assert "add_verified_soundbed(" in SOURCE
    assert "write_dialogue_mix(" in SOURCE


def test_animation_stage_engine_is_config_gated():
    assert "config.get('studio',{}).get('engine','comfy')" in SOURCE
    assert "if engine=='universal':" in SOURCE


def test_talking_backend_audio_is_not_used_downstream():
    """TalkingSceneBackend kendi sesini üretir; final mux onu kullanmaz → tekrar eklenmez."""
    backend_source = (Path(__file__).resolve().parents[1] / "ahos" / "studio_executor.py").read_text(
        encoding="utf-8")
    assert "class TalkingSceneBackend" in backend_source
    assert "speaking_from_wav" in backend_source
    assert "-an" in backend_source  # animasyon sesi atilir
    # Final mux animasyonun sesini almıyor: yukarıdaki test bunu garanti eder.
