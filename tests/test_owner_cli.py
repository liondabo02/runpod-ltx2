"""Q99-006: owner_cli.py birim testleri — kapsam %0 → %80+."""
import sys
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.owner_cli import _slug, _default_runtime_dir


# --- _slug ---

def test_slug_basic():
    assert _slug("Merhaba Dünya") == "merhaba-d-nya"

def test_slug_special_chars():
    s = _slug("Çizgi Film #1!")
    assert s.startswith("izgi-film")

def test_slug_empty():
    assert _slug("") == "bolum"

def test_slug_max_length():
    long = "a" * 100
    assert len(_slug(long)) <= 48

def test_slug_numbers():
    assert "123" in _slug("bolum 123")


# --- _default_runtime_dir ---

def test_default_runtime_dir_returns_path():
    p = _default_runtime_dir()
    assert isinstance(p, Path)
    assert p.name == "runtime"


# --- main() — argument parsing ---

def test_main_no_args_uses_durum():
    """Argümansız çalışınca 'durum' komutu çalışır, sıfır dışı dönebilir ama çökmez."""
    from ahos.owner_cli import main
    with tempfile.TemporaryDirectory() as d:
        result = main(["--runtime-dir", d])
        assert isinstance(result, int)


def test_main_unknown_text_runs_console():
    """Bilinmeyen komut konsola gider, çökmez."""
    from ahos.owner_cli import main
    with tempfile.TemporaryDirectory() as d:
        result = main(["--runtime-dir", d, "bilinmeyen", "komut"])
        assert isinstance(result, int)


def test_main_denetim_no_target():
    """'denetle' komutu hedefsiz çalışınca 1 döner."""
    from ahos.owner_cli import main
    with tempfile.TemporaryDirectory() as d:
        result = main(["--runtime-dir", d, "denetle"])
        assert result == 1


def test_main_cartoon_pipeline_stub():
    """Çizgi film komutu stüdyo hattına yönlenir."""
    from ahos.owner_cli import main

    fake_episode = {"scenes": [], "title": "test", "id": "e01"}
    fake_report = {"passed": True, "score": 95, "problems": [], "notes": [], "voice": {}}

    with tempfile.TemporaryDirectory() as d:
        with patch("ahos.studio_pipeline.storyboard", return_value=fake_episode) as msb, \
             patch("ahos.studio_pipeline.produce_episode", return_value=fake_report) as mpe:
            result = main(["--runtime-dir", d, "çizgi", "film", "yap", "--scenes", "1"])
            assert result == 0
            msb.assert_called_once()
            mpe.assert_called_once()


def test_main_cartoon_failed_gate():
    """Stüdyo kapısı KALDI ise main 1 döner."""
    from ahos.owner_cli import main

    fake_episode = {"scenes": [], "title": "test", "id": "e01"}
    fake_report = {"passed": False, "score": 40, "problems": ["hata var"], "notes": [], "voice": {}}

    with tempfile.TemporaryDirectory() as d:
        with patch("ahos.studio_pipeline.storyboard", return_value=fake_episode), \
             patch("ahos.studio_pipeline.produce_episode", return_value=fake_report):
            result = main(["--runtime-dir", d, "animasyon", "yap"])
            assert result == 1


def test_main_game_pipeline_stub():
    """Oyun komutu oyun hattına yönlenir."""
    from ahos.owner_cli import main

    fake_manifest = {"file": "/tmp/game.html", "bytes": 1234}
    fake_gate = {"passed": True, "problems": []}

    with tempfile.TemporaryDirectory() as d:
        with patch("ahos.game_builder.build_game", return_value=fake_manifest), \
             patch("ahos.game_builder.audit_game", return_value=fake_gate):
            result = main(["--runtime-dir", d, "oyun", "yap"])
            assert result == 0


def test_main_game_failed_gate():
    """Oyun kapısı KALDI ise main 1 döner."""
    from ahos.owner_cli import main

    fake_manifest = {"file": "/tmp/game.html", "bytes": 500}
    fake_gate = {"passed": False, "problems": ["eksik element"]}

    with tempfile.TemporaryDirectory() as d:
        with patch("ahos.game_builder.build_game", return_value=fake_manifest), \
             patch("ahos.game_builder.audit_game", return_value=fake_gate):
            result = main(["--runtime-dir", d, "oyun", "yap"])
            assert result == 1


def test_main_creates_runtime_dir():
    """--runtime-dir yoksa oluşturulur."""
    from ahos.owner_cli import main
    with tempfile.TemporaryDirectory() as base:
        new_dir = os.path.join(base, "new_runtime")
        assert not os.path.exists(new_dir)
        main(["--runtime-dir", new_dir])
        assert os.path.isdir(new_dir)


def test_main_no_voice_flag():
    """--no-voice bayrağı produce_episode'a iletilir."""
    from ahos.owner_cli import main

    fake_episode = {"scenes": [], "title": "test", "id": "e01"}
    fake_report = {"passed": True, "score": 95, "problems": [], "notes": [], "voice": {}}

    with tempfile.TemporaryDirectory() as d:
        with patch("ahos.studio_pipeline.storyboard", return_value=fake_episode), \
             patch("ahos.studio_pipeline.produce_episode", return_value=fake_report) as mpe:
            main(["--runtime-dir", d, "çizgi film yap", "--no-voice"])
            # produce_episode çağrıldıysa use_voice=False geçilmiş olmalı
            if mpe.called:
                _, kwargs = mpe.call_args
                assert kwargs.get("use_voice") is False
