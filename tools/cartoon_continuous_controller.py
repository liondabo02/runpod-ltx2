"""Minute-tick controller for AHOS cartoon specialist worktrees.

Windows Task Scheduler invokes one bounded tick per minute. At most one process
can own the interprocess lock, and no coding agent starts under memory pressure.
Specialists propose changes in isolated worktrees; no automatic commit/merge/push.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
STATE = ROOT / "runtime" / "cartoon-continuous"
WORKERS = {
    "rig": ("AHOS-CARTOON-WORKER-RIG", "feature/ahos-cartoon-worker-rig",
            "tools/worker_prompts/rig.txt"),
    "director": ("AHOS-CARTOON-WORKER-DIRECTOR", "feature/ahos-cartoon-worker-director",
                 "tools/worker_prompts/director.txt"),
    "qa": ("AHOS-CARTOON-WORKER-QA", "feature/ahos-cartoon-worker-qa",
           "tools/worker_prompts/qa.txt"),
}
RAM_GIB_MIN = 3.0
DISK_GIB_MIN = 8.0
COOLDOWN_SECONDS = 3600


def git(root: Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                       text=True, timeout=20)
    if p.returncode:
        raise RuntimeError(f"GIT_CHECK_FAILED:{root.name}:{p.stderr[-150:]}")
    return p.stdout.strip()


def eligibility(name: str, *, free_gib: float, disk_gib: float,
                active_agents: int, last_run: float | None = None,
                now: float | None = None) -> str:
    if name not in WORKERS:
        return "UNKNOWN_WORKER"
    if free_gib < RAM_GIB_MIN:
        return "RAM_TOO_LOW"
    if disk_gib < DISK_GIB_MIN:
        return "DISK_TOO_LOW"
    if active_agents:
        return "AGENT_ALREADY_RUNNING"
    if last_run is not None and (now or time.time()) - last_run < COOLDOWN_SECONDS:
        return "COOLDOWN"
    return "ELIGIBLE"


def resources() -> tuple[float, float, int]:
    import psutil
    import shutil
    available = round(psutil.virtual_memory().available / 2**30, 3)
    disk = round(shutil.disk_usage(str(ROOT)).free / 2**30, 3)
    active = 0
    for p in psutil.process_iter(["name", "cmdline"]):
        try:
            if "codex" in str(p.info.get("name", "")).lower() and any(
                "AHOS-CARTOON-WORKER-" in str(arg).upper()
                for arg in (p.info.get("cmdline") or [])
            ):
                active += 1
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            pass
    return available, disk, active


def tick(*, execute: bool = False, state_dir: Path = STATE) -> dict:
    import msvcrt
    state_dir.mkdir(parents=True, exist_ok=True)
    fd = (state_dir / "controller.lock").open("a+b")
    try:
        try:
            fd.seek(0)
            if fd.read(1) == b"":
                fd.seek(0)
                fd.write(b"0")
                fd.flush()
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return {"status": "SKIPPED", "reason": "ANOTHER_TICK_RUNNING"}
        try:
            free_gib, disk_gib, active = resources()
            previous = {}
            state_file = state_dir / "state.json"
            if state_file.exists():
                try:
                    previous = json.loads(state_file.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    previous = {}
            last = previous.get("last_agent_attempts", {})
            now = time.time()
            rows = []
            for name, (directory, branch, prompt) in WORKERS.items():
                root = PARENT / directory
                try:
                    actual = git(root, "branch", "--show-current")
                    dirty = bool(git(root, "status", "--porcelain"))
                    if actual != branch:
                        reason = "BRANCH_MISMATCH"
                    elif dirty:
                        reason = "WORKTREE_DIRTY_REVIEW_REQUIRED"
                    else:
                        reason = eligibility(name, free_gib=free_gib, disk_gib=disk_gib,
                                             active_agents=active,
                                             last_run=last.get(name), now=now)
                except (OSError, RuntimeError, subprocess.TimeoutExpired):
                    reason = "WORKTREE_UNAVAILABLE"
                rows.append({"worker": name, "status": reason, "branch": branch})
            executed = None
            if execute:
                selected = next((r for r in rows if r["status"] == "ELIGIBLE"), None)
                if selected:
                    name = selected["worker"]
                    directory, branch, prompt = WORKERS[name]
                    prompt_path = ROOT / prompt
                    if not prompt_path.is_file():
                        selected["status"] = "PROMPT_MISSING"
                    else:
                        last[name] = now
                        # Write attempt timestamp BEFORE spawn; no retry storm after failures.
                        state_file.write_text(json.dumps({"last_agent_attempts": last}),
                                              encoding="utf-8")
                        output = state_dir / f"{name}-latest.log"
                        cmd = ["codex", "exec", "-s", "workspace-write", "--ephemeral",
                               "-C", str(PARENT / directory), "-"]
                        try:
                            with output.open("w", encoding="utf-8") as log:
                                result = subprocess.run(
                                    cmd, input=prompt_path.read_text(encoding="utf-8"),
                                    text=True, stdout=log, stderr=subprocess.STDOUT,
                                    timeout=900, cwd=PARENT / directory)
                            executed = {"worker": name, "exit_code": result.returncode,
                                        "log": str(output), "result": "REVIEW_REQUIRED"}
                        except (OSError, subprocess.TimeoutExpired) as exc:
                            executed = {"worker": name, "result": "FAILED_OR_TIMED_OUT",
                                        "detail": type(exc).__name__}
            report = {"schema": "ahos.cartoon-continuous.tick.v1",
                      "at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                      "status": "CHECKED", "mode": "bounded_one_at_a_time",
                      "free_ram_gib": free_gib, "free_disk_gib": disk_gib,
                      "active_coding_agents": active, "workers": rows,
                      "coding_attempt": executed,
                      "note": "No automatic merge, push or VERIFIED milestone"}
            tmp = state_dir / f"status-{os.getpid()}.json"
            tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
            os.replace(tmp, state_dir / "status.json")
            return report
        finally:
            fd.seek(0)
            msvcrt.locking(fd.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        fd.close()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--execute", action="store_true")
    args = p.parse_args()
    result = tick(execute=args.execute)
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["status"] in ("CHECKED", "SKIPPED") else 2


if __name__ == "__main__":
    raise SystemExit(main())
