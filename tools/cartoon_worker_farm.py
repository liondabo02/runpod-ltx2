"""AHOS cartoon specialist farm: isolated worktrees, parallel read-only checks.

This does not pretend that test probes are LLM coding agents. Three real OS
processes check different subsystems in separate Git worktrees. Code-writing
agents require an authenticated/local model, resource budget and a review gate.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PARENT = REPO.parent
WORKERS = {
    "director": {
        "folder": "AHOS-CARTOON-WORKER-DIRECTOR",
        "branch": "feature/ahos-cartoon-worker-director",
        "source": "ahos_core/ahos/production_engine.py",
        "task_ids": ["C04", "C05", "C06", "C11", "C12", "C23"],
    },
    "rig": {
        "folder": "AHOS-CARTOON-WORKER-RIG",
        "branch": "feature/ahos-cartoon-worker-rig",
        "source": "ahos_core/ahos/character_engine.py",
        "task_ids": ["C01", "C02", "C03", "C07", "C08", "C16", "C17"],
    },
    "qa": {
        "folder": "AHOS-CARTOON-WORKER-QA",
        "branch": "feature/ahos-cartoon-worker-qa",
        "source": "tools/scene3d/qa_p5.py",
        "task_ids": ["C00", "C09", "C20", "C21", "C22", "C26"],
    },
}


def _git(root: Path, *args: str) -> str:
    completed = subprocess.run(["git", "-C", str(root), *args],
                               capture_output=True, text=True, timeout=30)
    if completed.returncode:
        raise RuntimeError(f"GIT_CHECK_FAILED:{root.name}:{completed.stderr[-250:]}")
    return completed.stdout.strip()


def inspect_worker(name: str, root: Path | None = None) -> dict:
    if name not in WORKERS:
        raise ValueError(f"UNKNOWN_SPECIALIST:{name}")
    spec = WORKERS[name]
    root = root or PARENT / spec["folder"]
    branch = _git(root, "branch", "--show-current")
    if branch != spec["branch"]:
        raise RuntimeError(f"BRANCH_MISMATCH:{name}:{branch}")
    head = _git(root, "rev-parse", "HEAD")
    source = root / spec["source"]
    data = source.read_bytes()
    ast.parse(data.decode("utf-8"), filename=str(source))
    return {"worker": name, "status": "READ_ONLY_CHECK_PASSED",
            "branch": branch, "head": head, "source": str(source),
            "source_sha256": hashlib.sha256(data).hexdigest(),
            "task_ids": spec["task_ids"], "pid": os.getpid()}


def _check_child(name: str, root: Path) -> dict:
    # Each worker runs in its own Python interpreter and working directory.
    command = [sys.executable, str(Path(__file__).resolve()), "--child",
               name, "--root", str(root)]
    started = time.monotonic()
    try:
        process = subprocess.run(command, cwd=root, capture_output=True,
                                 text=True, timeout=90)
    except subprocess.TimeoutExpired:
        return {"worker": name, "status": "TIMEOUT", "exit_code": None}
    try:
        payload = json.loads(process.stdout)
    except ValueError:
        payload = {"worker": name, "status": "FAILED",
                   "stderr": process.stderr[-350:],
                   "stdout": process.stdout[-350:]}
    payload["exit_code"] = process.returncode
    payload["wall_seconds"] = round(time.monotonic() - started, 3)
    return payload


def run_smoke(*, base: Path = PARENT, workers: dict | None = None,
              parallel: int = 3) -> dict:
    worker_specs = WORKERS if workers is None else workers
    if not 1 <= parallel <= 3:
        raise ValueError("WORKER_CONCURRENCY_INVALID")
    names = list(worker_specs)
    if any(name not in WORKERS for name in names):
        raise ValueError("UNKNOWN_WORKER")
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        futures = {name: pool.submit(_check_child, name, base / worker_specs[name]["folder"])
                   for name in names}
        results = [futures[name].result() for name in names]
    return {"schema": "ahos.cartoon-specialists.smoke.v1",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "process_count": len(results), "parallel_limit": parallel,
            "coding_agents_verified": False,
            "results": results,
            "status": "PASS" if all(row["status"] == "READ_ONLY_CHECK_PASSED"
                                    and row["exit_code"] == 0 for row in results) else "FAIL"}


def model_budget(available_bytes: int, *, required_gib: float = 6.0) -> dict:
    allowed = available_bytes >= required_gib * 1024 ** 3
    return {"status": "READY" if allowed else "BLOCKED",
            "reason": None if allowed else "INSUFFICIENT_AVAILABLE_RAM",
            "required_gib": required_gib,
            "available_gib": round(available_bytes / 1024 ** 3, 2)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--child", choices=tuple(WORKERS))
    parser.add_argument("--root", type=Path)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.child:
        print(json.dumps(inspect_worker(args.child, args.root), ensure_ascii=True))
        return 0
    if args.smoke:
        report = run_smoke()
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=True, indent=2),
                                encoding="utf-8")
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 0 if report["status"] == "PASS" else 1
    parser.error("Use --smoke or --child")


if __name__ == "__main__":
    raise SystemExit(main())
