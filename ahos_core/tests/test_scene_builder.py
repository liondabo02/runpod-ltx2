"""Çok planlı + sesli teknik sahne ve görsel güvenlik testleri (test puppet)."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from ahos import scene_builder as SB
from ahos import studio_av

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg yok")


def _probe(path: str | Path) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", "-show_format", str(path)],
                          capture_output=True, text=True)
    return __import__("json").loads(proc.stdout)


def test_three_distinct_shots_with_real_cuts(tmp_path):
    shots = [{"id": "sh1", "action": "idle", "frames": 8},
             {"id": "sh2", "action": "wave", "frames": 8},
             {"id": "sh3", "action": "walk", "frames": 8}]
    report = SB.build_multishot_scene(shots, tmp_path / "scene", fps=24)
    assert report["shot_count"] == 3
    assert report["distinct_shots"] == 3, "aynı klip tekrar edilmemeli"
    assert report["seconds"] == pytest.approx(1.0, abs=0.05)
    assert Path(report["scene"]).is_file()
    probe = _probe(report["scene"])
    assert any(s["codec_type"] == "video" for s in probe["streams"])
    # her çekim için güvenlik ölçümü kaydedildi
    for shot in report["shots"]:
        assert shot["safety"]["metrics"]["overflow_frames"] == 0
        assert shot["safety"]["checks"]["no_overflow"] is True
        assert len(shot["sha256"]) == 64


def test_visual_safety_detects_overflow(tmp_path):
    """Kadrajı taşan kareler ölçümle yakalanmalı (metin raporuyla değil)."""
    from PIL import Image, ImageDraw

    folder = tmp_path / "over"
    folder.mkdir()
    for index in range(4):
        image = Image.new("RGB", (240, 320), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([0, 0, 239, 319], fill=(200, 60, 60))  # tam kadraj
        image.save(folder / f"f{index:03d}.png")
    facts = SB.visual_safety(folder)
    assert facts["checks"]["no_overflow"] is False
    assert facts["metrics"]["overflow_frames"] == 4
    assert "no_overflow" in facts["problems"]


def test_multishot_with_real_tts_audio(tmp_path):
    wav = tmp_path / "voice.wav"
    from ahos.studio_voice import synthesize
    try:
        synthesize("Merhaba, bu cok planli sahne testidir.", wav)
    except Exception as exc:  # noqa: BLE001 - ses motoru yok
        pytest.skip(f"ses motoru yok: {exc}")
    shots = [{"id": "sh1", "action": "idle", "frames": 8},
             {"id": "sh2", "action": "wave", "frames": 8},
             {"id": "sh3", "action": "walk", "frames": 8}]
    report = SB.build_multishot_scene(shots, tmp_path / "scene", fps=24)
    muxed = SB.mux_audio(report["scene"], wav, tmp_path / "scene-audio.mp4")
    probe = _probe(muxed["video"])
    kinds = [s["codec_type"] for s in probe["streams"]]
    assert "video" in kinds and "audio" in kinds
    assert float(probe["format"]["duration"]) > 0.0
    assert hashlib.sha256(Path(muxed["video"]).read_bytes()).hexdigest()
    # QA ses bekliyorsa gerçek ses akışını görmeli
    qa = studio_av.run_studio_qa(muxed["video"], expected_seconds=1.0, expects_voice=True)
    assert qa["called"] is True
