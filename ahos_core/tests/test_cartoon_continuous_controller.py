"""Safety regressions for minute cadence and specialist isolation."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "cartoon_continuous_controller", ROOT / "tools" / "cartoon_continuous_controller.py")
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


def test_refuses_low_memory_even_when_other_limits_ready():
    assert MOD.eligibility("rig", free_gib=0.1, disk_gib=80,
                           active_agents=0, now=4000) == "RAM_TOO_LOW"


def test_refuses_low_disk():
    assert MOD.eligibility("qa", free_gib=10, disk_gib=2,
                           active_agents=0, now=4000) == "DISK_TOO_LOW"


def test_refuses_active_coding_agent():
    assert MOD.eligibility("director", free_gib=10, disk_gib=80,
                           active_agents=1, now=4000) == "AGENT_ALREADY_RUNNING"


def test_refuses_repeated_attempts_under_cooldown():
    assert MOD.eligibility("rig", free_gib=10, disk_gib=80,
                           active_agents=0, last_run=1000, now=1200) == "COOLDOWN"
    assert MOD.eligibility("rig", free_gib=10, disk_gib=80,
                           active_agents=0, last_run=1000, now=5000) == "ELIGIBLE"


def test_distinct_worktrees_and_no_unbounded_workers():
    assert len(MOD.WORKERS) == 3
    assert len({spec[0] for spec in MOD.WORKERS.values()}) == 3
    assert len({spec[1] for spec in MOD.WORKERS.values()}) == 3


def test_read_only_tick_never_runs_coding_agent(monkeypatch, tmp_path):
    monkeypatch.setattr(MOD, "PARENT", tmp_path)
    monkeypatch.setattr(MOD, "resources", lambda: (16.0, 100.0, 0))
    monkeypatch.setattr(MOD, "git", lambda root, *args:
                        MOD.WORKERS[root.name.split("AHOS-CARTOON-WORKER-")[-1].lower()][1]
                        if args[0] == "branch" else "")
    monkeypatch.setattr(MOD.subprocess, "run",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("CODING AGENT STARTED")))
    report = MOD.tick(execute=False, state_dir=tmp_path / "audit")
    assert report["status"] == "CHECKED"
    assert report["coding_attempt"] is None
    assert (tmp_path / "audit" / "status.json").exists()


def test_unknown_worker_never_runs():
    assert MOD.eligibility("missing", free_gib=20, disk_gib=100,
                           active_agents=0) == "UNKNOWN_WORKER"
