"""Regression tests for the cartoon-only roadmap tracker."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "cartoon_roadmap_status", ROOT / "tools" / "cartoon_roadmap_status.py")
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


def test_all_27_unique_ids_and_no_unearned_pass():
    report = MOD.audit()
    assert report["total"] == 27
    assert report["verified"] == 1
    assert report["items"][0]["status"] == "VERIFIED"
    assert report["items"][0]["title"].startswith("✓ ")
    assert sum(report["counts"].values()) == 27
    assert report["items"][0]["id"] == "C00"
    assert report["items"][-1]["id"] == "C26"


def test_verified_without_evidence_is_rejected(tmp_path):
    source = MOD.ROADMAP.read_text(encoding="utf-8")
    path = tmp_path / "roadmap.md"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="VERIFIED_EVIDENCE_MISSING:C00"):
        MOD.audit(path)


def test_invalid_status_fails(tmp_path):
    source = MOD.ROADMAP.read_text(encoding="utf-8")
    path = tmp_path / "bad.md"
    path.write_text(source.replace("| C05 | Dinamik Shotlist -> Blender yönetmeni | BLOCKED |",
                                   "| C05 | Dinamik Shotlist -> Blender yönetmeni | MAGIC |"),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_STATUS"):
        MOD.audit(path)


def test_missing_heading_fails(tmp_path):
    source = MOD.ROADMAP.read_text(encoding="utf-8")
    path = tmp_path / "missing.md"
    path.write_text("\n".join(line for line in source.splitlines()
                              if not line.startswith("| C26 |")), encoding="utf-8")
    with pytest.raises(ValueError, match="MILESTONE_LIST_INCOMPLETE"):
        MOD.audit(path)
