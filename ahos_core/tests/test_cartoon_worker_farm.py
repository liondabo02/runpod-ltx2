from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("cartoon_worker_farm",
        ROOT / "tools" / "cartoon_worker_farm.py")
FARM = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(FARM)


def test_three_distinct_specialists_have_branches_and_focused_tasks():
    assert set(FARM.WORKERS) == {"director", "rig", "qa"}
    assert len({v["folder"] for v in FARM.WORKERS.values()}) == 3
    assert len({v["branch"] for v in FARM.WORKERS.values()}) == 3
    assert all(v["task_ids"] and v["source"] for v in FARM.WORKERS.values())


def test_model_budget_refuses_insufficient_memory():
    assert FARM.model_budget(512 * 1024 ** 2)["status"] == "BLOCKED"
    assert FARM.model_budget(8 * 1024 ** 3)["status"] == "READY"


def test_invalid_worker_does_not_run():
    with pytest.raises(ValueError, match="UNKNOWN_SPECIALIST"):
        FARM.inspect_worker("unknown")


def test_no_unsafe_degree_of_parallelism():
    with pytest.raises(ValueError, match="WORKER_CONCURRENCY_INVALID"):
        FARM.run_smoke(parallel=27)


def test_wrong_worktree_branch_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(FARM, "_git", lambda root, *args: "main")
    with pytest.raises(RuntimeError, match="BRANCH_MISMATCH"):
        FARM.inspect_worker("director", tmp_path)


def test_synthetic_three_processes_run_without_editing_repository(monkeypatch):
    seen = []

    def fake_child(name, root):
        seen.append((name, root.name))
        return {"worker": name, "status": "READ_ONLY_CHECK_PASSED", "exit_code": 0}
    monkeypatch.setattr(FARM, "_check_child", fake_child)
    report = FARM.run_smoke(base=Path("/safe"), parallel=3)
    assert report["status"] == "PASS"
    assert {name for name, _ in seen} == {"director", "rig", "qa"}
    assert report["coding_agents_verified"] is False
