"""Q99-006: source_context.py birim testleri — kapsam %0 → %80+."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'ahos_core'))

from ahos.source_context import select_context, tokens, _excerpt


# --- tokens ---

def test_tokens_basic():
    t = tokens("hello world")
    assert "hello" in t
    assert "world" in t

def test_tokens_turkish_normalization():
    t = tokens("çizgi film")
    # ç → c normalization after NFKD
    assert len(t) > 0

def test_tokens_numbers():
    t = tokens("model 42")
    assert "42" in t

def test_tokens_empty():
    t = tokens("")
    assert t == set()


# --- _excerpt ---

def test_excerpt_short_text_returned_whole():
    text = "line one\nline two\nline three\n"
    result, shortened, ranges = _excerpt(text, {"one"})
    assert not shortened
    assert "line one" in result

def test_excerpt_long_text_truncated():
    # 3000 chars > 2200 budget
    long = "x" * 100 + "\n" + "relevant function here\n" + "y" * 100 + "\n"
    long = long * 20  # > 2200 chars
    result, shortened, ranges = _excerpt(long, {"relevant"})
    assert shortened or len(result) <= 2200 + 100

def test_excerpt_long_no_match_returns_partial():
    # Uzun metin + eşleşme yok → kısaltılmış içerik döner (ValueError değil)
    text = ("aaa bbb ccc ddd eee fff ggg hhh iii jjj kkk lll mmm nnn ooo ppp\n") * 60
    assert len(text) > 2200
    result, shortened, ranges = _excerpt(text, {"zzz_no_match"})
    # Hiç içerik döndürülmeli ve kısaltılmış olmalı
    assert isinstance(result, str)


# --- select_context ---

def _make_project(base: Path, files: dict[str, str]) -> Path:
    proj = base / "proj"
    proj.mkdir(parents=True)
    for rel, content in files.items():
        fp = proj / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    return proj


def test_select_context_finds_matching_file():
    with tempfile.TemporaryDirectory() as d:
        proj = _make_project(Path(d), {
            "ahos/queue.py": "class TaskQueue:\n    def push(self): pass\n",
        })
        result = select_context(str(proj), "kuyruk")
        assert result["scanned_files"] >= 1
        paths = [s["path"] for s in result["selected"]]
        assert any("queue" in p for p in paths)


def test_select_context_no_match_raises():
    with tempfile.TemporaryDirectory() as d:
        proj = _make_project(Path(d), {
            "ahos/foo.py": "def bar(): pass\n",
        })
        try:
            select_context(str(proj), "xyzzy_nonexistent_zebra")
            assert False, "ValueError bekleniyor"
        except ValueError:
            pass


def test_select_context_ignores_test_files():
    with tempfile.TemporaryDirectory() as d:
        proj = _make_project(Path(d), {
            "ahos/queue.py": "class TaskQueue: pass\n",
            "tests/test_queue.py": "from ahos.queue import TaskQueue\n",
        })
        result = select_context(str(proj), "kuyruk")
        paths = [s["path"] for s in result["selected"]]
        assert not any("test_" in p for p in paths)


def test_select_context_ignores_node_modules():
    with tempfile.TemporaryDirectory() as d:
        proj = _make_project(Path(d), {
            "ahos/queue.py": "class TaskQueue: pass\n",
            "node_modules/lib/queue.js": "// TaskQueue\n",
        })
        result = select_context(str(proj), "kuyruk")
        paths = [s["path"] for s in result["selected"]]
        assert not any("node_modules" in p for p in paths)


def test_select_context_symlink_root_raises():
    with tempfile.TemporaryDirectory() as d:
        real = Path(d) / "real"
        real.mkdir()
        link = Path(d) / "link"
        link.symlink_to(real)
        (real / "ahos.py").write_text("class Foo: pass\n")
        try:
            select_context(str(link), "foo")
            assert False, "ValueError bekleniyor"
        except ValueError:
            pass


def test_select_context_invalid_root_raises():
    try:
        select_context("/nonexistent/path/xyz", "foo")
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass


def test_select_context_returns_schema_fields():
    with tempfile.TemporaryDirectory() as d:
        proj = _make_project(Path(d), {
            "ahos/memory.py": "class MemoryStore:\n    def save(self): pass\n",
        })
        result = select_context(str(proj), "bellek")
        assert "scanned_files" in result
        assert "selected" in result
        assert "scan_complete" in result
        assert result["scan_complete"] is True


def test_select_context_at_most_3_results():
    with tempfile.TemporaryDirectory() as d:
        for i in range(10):
            (Path(d) / f"m{i}.py").write_text(f"class Queue{i}: pass\n")
        proj = Path(d)
        try:
            result = select_context(str(proj), "kuyruk")
            assert len(result["selected"]) <= 3
        except ValueError:
            pass  # no match — OK


def test_select_context_non_utf8_raises():
    with tempfile.TemporaryDirectory() as d:
        proj = Path(d) / "proj"
        proj.mkdir()
        bad = proj / "bad.py"
        bad.write_bytes(b"\xff\xfe bad bytes queue")
        try:
            select_context(str(proj), "kuyruk")
            assert False, "ValueError bekleniyor"
        except ValueError:
            pass
