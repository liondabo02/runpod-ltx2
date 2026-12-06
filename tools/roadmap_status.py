"""Machine-checkable AHOS roadmap status: no inferred completion percentages."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

DEFAULT_ROADMAP = Path(__file__).resolve().parents[1] / "AHOS_MASTER_ROADMAP.md"
STATES = {"VERIFIED", "PARTIAL", "MISSING", "UNVERIFIED", "BLOCKED"}
ROW = re.compile(r"^\|\s*(\d{2})\s*\|\s*([^|]+)\|\s*([^|]+)\|")


def parse_roadmap(path: Path) -> dict:
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ROW.match(line)
        if not match:
            continue
        key, title, status = match.groups()
        status = status.strip()
        if status not in STATES:
            raise ValueError(f"INVALID_STATUS:{key}:{status}")
        entries.append({"id": key, "title": title.strip(), "status": status})
    ids = [row["id"] for row in entries]
    if ids != [f"{i:02}" for i in range(20)]:
        raise ValueError("ROADMAP_IDS_INVALID")
    counts = Counter(row["status"] for row in entries)
    return {
        "schema": "ahos.roadmap-status.v1",
        "total": len(entries),
        "verified": counts["VERIFIED"],
        "counts": {name: counts[name] for name in sorted(STATES)},
        "items": entries,
        "warning": "Not a percentage of system completeness; only strict acceptance milestones.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AHOS verifiable milestone status")
    parser.add_argument("--roadmap", type=Path, default=DEFAULT_ROADMAP)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = parse_roadmap(args.roadmap)
    if args.json:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    else:
        print(f"AHOS milestone status: VERIFIED {result['verified']}/{result['total']}")
        print(" | ".join(f"{key}={value}" for key, value in result["counts"].items()))
        print(result["warning"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
