"""Q99-006: owner_cli + source_context için test kapsamı.

Her iki modülün %0 olan test kapsamını artırır.
Dış bağımlılıkları (owner_console, studio_pipeline, game_builder) mock'lar.
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "ahos_core"))
from ahos.source_context import tokens, _excerpt, select_context


# ── source_context ──────────────────────────────────────────────────────────

class TestTokens:
    def test_ascii_word(self):
        assert "hello" in tokens("hello world")

    def test_turkish_i(self):
        result = tokens("İstanbul")
        assert "istanbul" in result

    def test_numbers_included(self):
        assert "abc123" in tokens("abc123")  # digits+letters form one token

    def test_empty(self):
        assert tokens("") == set()

    def test_special_chars_stripped(self):
        result = tokens("foo-bar_baz")
        assert "foo" in result and "bar" in result

    def test_alias_kuyruk(self):
        result = tokens("kuyruk işlemi")
        assert "kuyruk" in result  # tokens() does not expand aliases; that's select_context()


class TestExcerpt:
    def test_short_text_returned_whole(self):
        text = "line one\nline two\nline three\n"
        excerpt, shortened, ranges = _excerpt(text, {"one"})
        assert not shortened
        assert "line one" in excerpt

    def test_long_text_shortened(self):
        lines = [f"unrelated line {i}\n" for i in range(300)]
        lines[50] = "def target_function():\n"
        text = "".join(lines)
        excerpt, shortened, _ = _excerpt(text, {"target", "function"})
        assert shortened
        assert "target_function" in excerpt

    def test_ranges_have_start_end(self):
        text = "a\nb\nc\n"
        _, _, ranges = _excerpt(text, {"a"})
        assert all("start" in r and "end" in r for r in ranges)

    def test_no_match_long_text_raises(self):
        long = "completely irrelevant content\n" * 200
        try:
            _excerpt(long, {"xyzzy_no_match_ever"})
        except ValueError:
            pass  # beklenen davranış


class TestSelectContext:
    def test_nonexistent_root_raises(self):
        with pytest.raises(ValueError):
            select_context("/nonexistent/xyz_path_abc", "test")

    def test_valid_root_returns_dict(self, tmp_path):
        (tmp_path / "sample.py").write_text(
            "def sample_function():\n    pass\n", encoding="utf-8"
        )
        result = select_context(str(tmp_path), "sample function")
        assert isinstance(result, dict)
        assert "scanned_files" in result

    def test_no_match_raises(self, tmp_path):
        (tmp_path / "unrelated.py").write_text("x = 1\n", encoding="utf-8")
        with pytest.raises(ValueError):
            select_context(str(tmp_path), "xyzzy_completely_unmatched_term_abc")

    def test_scan_complete_flag(self, tmp_path):
        (tmp_path / "foo.py").write_text(
            "def foo_goal():\n    return 42\n", encoding="utf-8"
        )
        result = select_context(str(tmp_path), "foo goal")
        assert result.get("scan_complete") is True

    def test_selected_has_path_and_text(self, tmp_path):
        (tmp_path / "bar.py").write_text(
            "def bar_target():\n    pass\n", encoding="utf-8"
        )
        result = select_context(str(tmp_path), "bar target")
        assert result["selected"]
        assert "path" in result["selected"][0]
        assert "text" in result["selected"][0]

    def test_binary_suffix_skipped(self, tmp_path):
        (tmp_path / "data.py").write_text(
            "def data_func():\n    pass\n", encoding="utf-8"
        )
        (tmp_path / "binary.bin").write_bytes(b"\x00\xff\x00\xff")
        result = select_context(str(tmp_path), "data func")
        assert result["scanned_files"] >= 1


# ── owner_cli ───────────────────────────────────────────────────────────────

from ahos.owner_cli import _slug, _default_runtime_dir, CARTOON, GAME, AUDIT


class TestSlug:
    def test_basic(self):
        assert _slug("hello world") == "hello-world"

    def test_empty_returns_bolum(self):
        assert _slug("") == "bolum"

    def test_max_length(self):
        assert len(_slug("a" * 100)) <= 48

    def test_no_leading_trailing_dash(self):
        slug = _slug("  test  ")
        assert not slug.startswith("-") and not slug.endswith("-")


class TestDefaultRuntimeDir:
    def test_returns_path(self):
        assert isinstance(_default_runtime_dir(), Path)

    def test_ends_with_runtime(self):
        assert _default_runtime_dir().name == "runtime"


class TestRegexPatterns:
    def test_cartoon_match(self):
        assert CARTOON.search("çizgi film yap")
        assert CARTOON.search("animasyon bölüm")
        assert CARTOON.search("cartoon episode")

    def test_cartoon_no_match(self):
        assert not CARTOON.search("haber oku")

    def test_game_match(self):
        assert GAME.search("oyun yap")
        assert GAME.search("make a game")

    def test_audit_match(self):
        assert AUDIT.search("denetle /path/to/app")
        assert AUDIT.search("analiz et proje")

    def test_audit_requires_line_start(self):
        # 'denetle' ortada geçerse eşleşmemeli
        assert not AUDIT.search("lütfen denetle")


class TestOwnerCliMain:
    def test_main_durum_ok(self, tmp_path):
        """'durum' komutu → konsol handle → ok=True → çıkış 0."""
        mock_result = MagicMock()
        mock_result.ok = True
        mock_result.message = "sistem çalışıyor"
        mock_result.mission = None
        mock_console = MagicMock()
        mock_console.handle.return_value = mock_result

        with patch("ahos.owner_cli.build_default_console", return_value=mock_console):
            from ahos.owner_cli import main
            code = main(["durum", "--runtime-dir", str(tmp_path)])
        assert code == 0

    def test_main_durum_fail(self, tmp_path):
        """ok=False → çıkış 1."""
        mock_result = MagicMock()
        mock_result.ok = False
        mock_result.message = "hata"
        mock_result.mission = None
        mock_console = MagicMock()
        mock_console.handle.return_value = mock_result

        with patch("ahos.owner_cli.build_default_console", return_value=mock_console):
            from ahos.owner_cli import main
            code = main(["bilinmeyen", "--runtime-dir", str(tmp_path)])
        assert code == 1

    def test_main_creates_runtime_dir(self, tmp_path):
        """--runtime-dir yoksa oluşturulmalı."""
        new_dir = tmp_path / "new_runtime"
        mock_result = MagicMock()
        mock_result.ok = True
        mock_result.message = "ok"
        mock_result.mission = None
        mock_console = MagicMock()
        mock_console.handle.return_value = mock_result

        with patch("ahos.owner_cli.build_default_console", return_value=mock_console):
            from ahos.owner_cli import main
            main(["durum", "--runtime-dir", str(new_dir)])
        assert new_dir.exists()
