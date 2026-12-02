"""Çok süreçli kuyruk testleri: atomik claim + gerçek süreç ölümü sonrası kurtarma."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ahos.studio_queue import StudioQueue

CLAIM_SCRIPT = """
import json, sys, time
sys.path.insert(0, sys.argv[1])
from ahos.studio_queue import StudioQueue
q = StudioQueue(sys.argv[2], lease_seconds=float(sys.argv[5]))
task = q.claim("p1", sys.argv[3])
print("CLAIMED", json.dumps(task["task_id"]) if task else "NONE", flush=True)
time.sleep(float(sys.argv[4]))
"""


def _enqueue_one(root: Path) -> None:
    queue = StudioQueue(root)
    queue.enqueue({"task_id": "p1:s1:sh1:animation", "production": "p1", "scene": "s1",
                   "shot": "sh1", "stage": "animation", "status": "PENDING"})


def _spawn(py_root: str, queue_root: str, worker: str, sleep_s: str, lease: str):
    return subprocess.Popen([sys.executable, "-c", CLAIM_SCRIPT, py_root, queue_root, worker,
                             sleep_s, lease], stdout=subprocess.PIPE, text=True)


def test_two_processes_cannot_claim_same_task(tmp_path):
    py_root = str(Path(__file__).resolve().parents[1])
    _enqueue_one(tmp_path / "q")
    first = _spawn(py_root, str(tmp_path / "q"), "w1", "1.5", "5")
    second = _spawn(py_root, str(tmp_path / "q"), "w2", "0", "5")
    out1 = first.communicate(timeout=30)[0]
    out2 = second.communicate(timeout=30)[0]
    claimed = [line for line in (out1 + out2).splitlines() if line.startswith("CLAIMED")]
    winners = [line for line in claimed if "NONE" not in line]
    assert len(winners) == 1, f"aynı görev birden fazla süreçte: {claimed}"


def test_crash_then_lease_recovery(tmp_path):
    py_root = str(Path(__file__).resolve().parents[1])
    queue_root = tmp_path / "q"
    _enqueue_one(queue_root)
    child = _spawn(py_root, str(queue_root), "w-crash", "30", "1")   # uzun lease, sonra öldür
    time.sleep(1.2)
    child.kill()
    child.wait(timeout=10)
    state = json.loads((queue_root / "p1" / "state.json").read_text(encoding="utf-8"))
    assert state["tasks"]["p1:s1:sh1:animation"]["status"] == "RUNNING"
    time.sleep(1.2)                                   # lease (1 s) doldu
    queue = StudioQueue(queue_root, lease_seconds=1)
    recovered = queue.claim("p1", "w-recover")
    assert recovered is not None and recovered["attempts"] == 2
    assert recovered["worker"] == "w-recover"
