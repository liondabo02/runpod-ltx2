from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("cartoon_safety_audit", ROOT / "tools" / "cartoon_safety_audit.py")
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


def test_git_preserves_porcelain_leading_space(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setattr(MOD.subprocess, "run", lambda *a, **k:
        subprocess.CompletedProcess(a, 0, stdout=" M artifacts/scene-p4/EVIDENCE.json" + chr(10), stderr=""))
    assert MOD.git(tmp_path, "status", "--porcelain") == " M artifacts/scene-p4/EVIDENCE.json"


def test_same_sha_clean_sources_pass(monkeypatch, tmp_path):
    for part in ("AHOS_CARTOON_STUDIO_ROADMAP.md", "AHOS_CARTOON_HOURLY_TASKS.json",
                 "tools/cartoon_hourly_dispatch.py"):
        target = tmp_path / part
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("test data", encoding="utf-8")
    commit = "a" * 40
    commands = {
        ("rev-parse", "HEAD"): commit,
        ("branch", "--show-current"): "feature/test",
        ("ls-remote", "origin", "refs/heads/feature/test"): commit + "\trefs/heads/feature/test",
        ("status", "--porcelain", "--untracked-files=normal"): " M artifacts/scene-p4/EVIDENCE.json\n?? runtime/qa-run.json",
    }
    monkeypatch.setattr(MOD, "git", lambda repo, *args: commands[args])
    result = MOD.audit(tmp_path)
    assert result["status"] == "PASS"
    assert result["preserved_dirty_artifacts_count"] == 2
    assert result["other_dirty_paths"] == []


def test_remote_mismatch_fails(monkeypatch, tmp_path):
    p = tmp_path / "ok.txt"
    p.write_text("ok", encoding="utf-8")
    values = {("rev-parse", "HEAD"): "a"*40, ("branch", "--show-current"): "feature/test",
              ("ls-remote", "origin", "refs/heads/feature/test"): "b"*40 + "\trefs/heads/feature/test",
              ("status", "--porcelain", "--untracked-files=normal"): ""}
    monkeypatch.setattr(MOD, "git", lambda repo, *args: values[args])
    result = MOD.audit(tmp_path, required_paths=("ok.txt",))
    assert result["status"] == "FAIL"
    assert result["checks"]["local_remote_equal"] is False


def test_dirty_source_fails_without_deleting_it(monkeypatch, tmp_path):
    p = tmp_path / "ok.txt"
    p.write_text("ok", encoding="utf-8")
    values = {("rev-parse", "HEAD"): "a"*40, ("branch", "--show-current"): "feature/test",
              ("ls-remote", "origin", "refs/heads/feature/test"): "a"*40 + "\trefs/heads/feature/test",
              ("status", "--porcelain", "--untracked-files=normal"): " M tools/editor.py"}
    monkeypatch.setattr(MOD, "git", lambda repo, *args: values[args])
    result = MOD.audit(tmp_path, required_paths=("ok.txt",))
    assert result["status"] == "FAIL"
    assert result["other_dirty_paths"] == ["tools/editor.py"]
    assert p.read_text(encoding="utf-8") == "ok"


def test_rejects_expected_branch_mismatch(monkeypatch, tmp_path):
    monkeypatch.setattr(MOD, "git", lambda repo, *args:
                        "a"*40 if args == ("rev-parse", "HEAD") else "feature/other")
    with pytest.raises(ValueError, match="BRANCH_MISMATCH"):
        MOD.audit(tmp_path, expected_branch="feature/wrong", required_paths=())
