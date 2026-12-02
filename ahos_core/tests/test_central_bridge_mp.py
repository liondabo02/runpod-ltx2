"""Merkezi kuyruk: iki gerçek süreçle eşzamanlı claim + child kill sonrası lease kurtarma."""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest

from ahos import central_bridge as B

CHILD = """
import sys, time
sys.path.insert(0, sys.argv[1])
from ahos import central_bridge as B
q = B.open_queue(sys.argv[2])
job = B.claim(q, owner=sys.argv[3], lease_seconds=1, mission_id_filter=sys.argv[4])
print("CLAIMED", "YES" if job else "NO", flush=True)
time.sleep(30)
"""


def _spawn(py_root: str, db: str, owner: str, mid: str):
    return subprocess.Popen([sys.executable, "-c", CHILD, py_root, db, owner, mid],
                            stdout=subprocess.PIPE, text=True)


@pytest.fixture()
def mission(tmp_path):
    db = str(tmp_path / "central.db")
    queue = B.open_queue(db)
    sub = B.submit(queue, production_id="film-mp", scene_id="s1", shot_id="sh1",
                   stage="animation", objective="mp claim")
    assert sub["submitted"] is True
    return db, sub["mission_id"]


def test_two_processes_only_one_claims(mission):
    db, mid = mission
    py_root = str(Path(__file__).resolve().parents[1])
    first = _spawn(py_root, db, "w1", mid)
    second = _spawn(py_root, db, "w2", mid)
    try:
        out1 = first.stdout.readline().strip()
        out2 = second.stdout.readline().strip()
    finally:
        for proc in (first, second):
            proc.kill()
            proc.wait(timeout=10)
    winners = [line for line in (out1, out2) if line == "CLAIMED YES"]
    assert len(winners) == 1, (out1, out2)


def test_crash_then_lease_recovery(mission):
    db, mid = mission
    py_root = str(Path(__file__).resolve().parents[1])
    child = _spawn(py_root, db, "w-crash", mid)
    try:
        line = child.stdout.readline().strip()
        assert line == "CLAIMED YES"
    finally:
        child.kill()          # gerçek süreç ölümü
        child.wait(timeout=10)
    queue = B.open_queue(db)
    state = B.read_state(queue, mid)
    assert state["status"] == "RUNNING"
    # lease 1 sn; gerçek zaman geçmesini bekle (now= yerine gerçek kill senaryosu)
    time.sleep(1.4)
    recovered = B.claim(queue, owner="w-recover", lease_seconds=5, mission_id_filter=mid)
    assert recovered is not None and recovered["lease_owner"] == "w-recover"
