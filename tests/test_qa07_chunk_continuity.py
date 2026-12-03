"""QA-07: Parçalı üretimde ses/kare sürekliliği — birim testler.

ffprobe veya gerçek video dosyası gerektirmeyen, bağımlılıksız testler.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))

from chunk_continuity import (
    check_chunks,
    get_duration,
    get_fps,
    main,
    probe,
)


# --- probe() ---

def test_probe_exception_returns_empty():
    """probe() bir istisna fırlatırsa boş dict döner, çökmez."""
    with patch("subprocess.run", side_effect=RuntimeError("ffprobe yok")):
        result = probe("dosya_yok.mp4")
    assert result == {}


def test_probe_nonzero_returncode_returns_empty():
    """ffprobe sıfır dışı dönüş kodu verince boş dict döner."""
    class FakeResult:
        returncode = 1
        stdout = ""
    with patch("subprocess.run", return_value=FakeResult()):
        result = probe("hata.mp4")
    assert result == {}


# --- get_duration() ---

def test_get_duration_reads_video_stream():
    """get_duration() video stream'inden süreyi doğru okur."""
    fake_info = {"streams": [{"codec_type": "video", "duration": "5.0"}]}
    with patch("chunk_continuity.probe", return_value=fake_info):
        assert get_duration("clip.mp4") == 5.0


def test_get_duration_missing_stream_returns_zero():
    """Video stream yoksa 0.0 döner."""
    with patch("chunk_continuity.probe", return_value={"streams": []}):
        assert get_duration("clip.mp4") == 0.0


# --- get_fps() ---

def test_get_fps_reads_frame_rate():
    """get_fps() r_frame_rate'i doğru böler."""
    fake_info = {"streams": [{"codec_type": "video", "r_frame_rate": "30/1"}]}
    with patch("chunk_continuity.probe", return_value=fake_info):
        assert get_fps("clip.mp4") == 30.0


def test_get_fps_default_24():
    """Video stream yoksa varsayılan 24 fps döner."""
    with patch("chunk_continuity.probe", return_value={}):
        assert get_fps("clip.mp4") == 24.0


# --- check_chunks() ---

def test_check_chunks_missing_file():
    """Var olmayan dosya DOSYA_YOK hatasını üretir."""
    errors, warnings, frames = check_chunks(["hayalet.mp4"])
    assert any("DOSYA_YOK" in e for e in errors)
    assert frames == 0


def test_check_chunks_empty_list():
    """Boş parça listesi hata üretmez, 0 kare döner."""
    errors, warnings, frames = check_chunks([])
    assert errors == []
    assert frames == 0


# --- main() ---

def test_main_passed_exit_code_zero(tmp_path):
    """Var olmayan dosya yoksa (boş liste olmaz ama mock ile geçen senaryo) → PASSED."""
    # Gerçek dosya oluştur (boş, 0 B); get_duration → 0.0 döner, hata yok
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"")
    out = tmp_path / "report.json"

    with patch("chunk_continuity.get_duration", return_value=1.0), \
         patch("chunk_continuity.get_fps", return_value=24.0):
        code = main(["--chunks", str(clip), "--out", str(out)])

    assert code == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["status"] == "PASSED"


def test_main_error_exit_code_one():
    """Var olmayan dosya → çıkış kodu 1, PARCA_SINIRI_KOPUK."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        out_path = f.name
    try:
        code = main(["--chunks", "hayalet_1.mp4", "hayalet_2.mp4", "--out", out_path])
        assert code == 1
        data = json.loads(Path(out_path).read_text(encoding="utf-8"))
        assert data["status"] == "PARCA_SINIRI_KOPUK"
        assert any("DOSYA_YOK" in e for e in data["errors"])
    finally:
        os.unlink(out_path)
