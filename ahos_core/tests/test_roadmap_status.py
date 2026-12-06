"""Roadmap is parseable and cannot silently inflate milestone completion."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("roadmap_status", ROOT / "tools" / "roadmap_status.py")
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


def test_current_roadmap_has_twenty_unique_milestones():
    report = MOD.parse_roadmap(ROOT / "AHOS_MASTER_ROADMAP.md")
    assert report["total"] == 20
    assert report["verified"] + sum(
        value for key, value in report["counts"].items() if key != "VERIFIED"
    ) == report["total"]
    assert report["items"][0]["id"] == "00"
    assert report["items"][-1]["id"] == "19"


def test_invalid_status_is_rejected(tmp_path):
    source = (ROOT / "AHOS_MASTER_ROADMAP.md").read_text(encoding="utf-8")
    path = tmp_path / "invalid.md"
    path.write_text(source.replace("| 00 | Repo, kanıt ve tek kaynaklı ilerleme defteri | PARTIAL |",
                                   "| 00 | Repo, kanıt ve tek kaynaklı ilerleme defteri | DONE |"),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_STATUS"):
        MOD.parse_roadmap(path)


def test_missing_milestone_is_rejected(tmp_path):
    source = (ROOT / "AHOS_MASTER_ROADMAP.md").read_text(encoding="utf-8")
    path = tmp_path / "missing.md"
    path.write_text("\n".join(line for line in source.splitlines()
                              if not line.startswith("| 19 |")), encoding="utf-8")
    with pytest.raises(ValueError, match="ROADMAP_IDS_INVALID"):
        MOD.parse_roadmap(path)
