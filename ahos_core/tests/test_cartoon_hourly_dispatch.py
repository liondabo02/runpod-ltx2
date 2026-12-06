from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("cartoon_hourly_dispatch",
        ROOT / "tools" / "cartoon_hourly_dispatch.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_all_27_tasks_are_mapped_and_dependencies_do_not_invent_progress():
    report = MODULE.dispatch()
    assert report["total"] == 27
    assert report["verified"] == 0
    assert report["ready"] == ["C00"]
    assert report["write_concurrency"] == 1
    assert all(row["id"] != "C00" for row in report["blocked_by_dependencies"])


def test_first_verified_gate_unlocks_independent_tasks(tmp_path):
    roadmap = (ROOT / "AHOS_CARTOON_STUDIO_ROADMAP.md").read_text(encoding="utf-8")
    roadmap = roadmap.replace(
        "| C00 | Git güvenliği, kanıt deposu, kabul kriterleri | PARTIAL |",
        "| C00 | Git güvenliği, kanıt deposu, kabul kriterleri | VERIFIED |")
    path = tmp_path / "roadmap.md"
    path.write_text(roadmap, encoding="utf-8")
    report = MODULE.dispatch(roadmap_path=path)
    assert report["verified"] == 1
    assert "C04" in report["ready"]
    assert "C01" in report["ready"]
    assert "C11" in report["ready"]
    assert "C05" not in report["ready"]


def test_rejects_unknown_dependency(tmp_path):
    data = json.loads((ROOT / "AHOS_CARTOON_HOURLY_TASKS.json").read_text(encoding="utf-8"))
    data["items"][0]["depends_on"] = ["C99"]
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="UNKNOWN_DEPENDENCY"):
        MODULE.dispatch(tasks_path=path)


def test_rejects_parallel_writers(tmp_path):
    data = json.loads((ROOT / "AHOS_CARTOON_HOURLY_TASKS.json").read_text(encoding="utf-8"))
    data["policy"]["max_concurrent_writers"] = 27
    path = tmp_path / "tasks.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="UNSAFE_PARALLEL_WRITERS"):
        MODULE.dispatch(tasks_path=path)
