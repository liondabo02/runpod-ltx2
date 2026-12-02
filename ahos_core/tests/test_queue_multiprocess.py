"""Cok surecli kuyruk: atomik claim + gercek surec olumu sonrasi kurtarma."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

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
    out = first.communicate(timeout=30)[0] + second.communicate(timeout=30)[0]
    lines = [l for l in out.splitlines() if l.startswith("CLAIMED")]
    winners = [l for l in lines if "NONE" not in l]
    assert len(winners) == 1, lines


def test_crash_then_lease_recovery(tmp_path):
    py_root = str(Path(__file__).resolve().parents[1])
    root = tmp_path / "q"
    _enqueue_one(root)
    child = _spawn(py_root, str(root), "w-crash", "30", "1")
    time.sleep(1.2)
    child.kill()
    child.wait(timeout=10)
    state = json.loads((root / "p1" / "state.json").read_text(encoding="utf-8"))
    assert state["tasks"]["p1:s1:sh1:animation"]["status"] == "RUNNING"
    time.sleep(1.2)
    queue = StudioQueue(root, lease_seconds=1)
    recovered = queue.claim("p1", "w-recover")
    assert recovered is not None and recovered["attempts"] == 2