"""Read-only AHOS cartoon hourly task dispatcher. Roadmap is the acceptance authority.

Never schedules parallel repository writers or equates PENDING with a failed job.
Use --json for automation output; this script does not mutate tasks or run commands.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "AHOS_CARTOON_HOURLY_TASKS.json"
ROADMAP = ROOT / "AHOS_CARTOON_STUDIO_ROADMAP.md"
STATES = {"VERIFIED", "PARTIAL", "MISSING", "UNVERIFIED", "BLOCKED"}
ROW = re.compile(r"^\|\s*(C\d{2})\s*\|\s*[^|]*\|\s*([^|]*)\|")


def dispatch(tasks_path: Path = TASKS, roadmap_path: Path = ROADMAP) -> dict:
    data = json.loads(tasks_path.read_text(encoding="utf-8"))
    items = data.get("items")
    if data.get("schema") != "ahos.cartoon.hourly-work-items.v1" or not isinstance(items, list):
        raise ValueError("TASK_SCHEMA_INVALID")
    ids = [row["id"] for row in items]
    if ids != [f"C{i:02}" for i in range(27)]:
        raise ValueError("TASK_IDS_INVALID")
    states = {}
    for line in roadmap_path.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if match:
            state = match.group(2).strip()
            if state not in STATES:
                raise ValueError("ROADMAP_STATUS_INVALID:" + match.group(1))
            states[match.group(1)] = state
    if set(states) != set(ids):
        raise ValueError("ROADMAP_TASK_IDS_MISMATCH")
    if data.get("policy", {}).get("max_concurrent_writers") != 1:
        raise ValueError("UNSAFE_PARALLEL_WRITERS")
    finished = {cid for cid, status in states.items() if status == "VERIFIED"}
    ready = []
    waiting = []
    for row in items:
        if row["id"] in finished:
            continue
        deps = row.get("depends_on", [])
        if any(dep not in states for dep in deps):
            raise ValueError("UNKNOWN_DEPENDENCY:" + row["id"])
        pending = [dep for dep in deps if dep not in finished]
        if pending:
            waiting.append({"id": row["id"], "waiting_for": pending})
        else:
            ready.append(row)
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    ready.sort(key=lambda row: (rank.get(row.get("priority"), 9), row["id"]))
    return {"total": len(items), "verified": len(finished),
            "ready": [row["id"] for row in ready], "blocked_by_dependencies": waiting,
            "next_task": ready[0]["id"] if ready else None,
            "write_concurrency": 1,
            "note": "One hourly scheduler can process one safe code change; no 27-fold speed claim."}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", type=Path, default=TASKS)
    parser.add_argument("--roadmap", type=Path, default=ROADMAP)
    options = parser.parse_args()
    print(json.dumps(dispatch(options.tasks, options.roadmap), ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
