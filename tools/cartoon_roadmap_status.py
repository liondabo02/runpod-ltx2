"""Machine-readable cartoon-studio milestone summary. Never infer delivery quality."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROADMAP = Path(__file__).resolve().parents[1] / "AHOS_CARTOON_STUDIO_ROADMAP.md"
STATES = {"VERIFIED", "PARTIAL", "MISSING", "UNVERIFIED", "BLOCKED"}
PATTERN = re.compile(r"^\|\s*(C\d{2})\s*\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|")


def audit(path: Path = ROADMAP) -> dict:
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = PATTERN.match(line)
        if not match:
            continue
        key, title, status, priority = (part.strip() for part in match.groups())
        if status not in STATES:
            raise ValueError(f"INVALID_STATUS:{key}:{status}")
        if priority not in {"P0", "P1", "P2", "P3"}:
            raise ValueError(f"INVALID_PRIORITY:{key}:{priority}")
        entries.append({"id": key, "title": title, "status": status, "priority": priority})
    if [row["id"] for row in entries] != [f"C{i:02}" for i in range(27)]:
        raise ValueError("MILESTONE_LIST_INCOMPLETE")
    # A green milestone must have a concrete, locally reviewable acceptance proof.
    for item in entries:
        if item["status"] != "VERIFIED":
            continue
        proof_path = path.parent / "studio" / "evidence" / (item["id"] + ".json")
        if not proof_path.is_file():
            raise ValueError(f"VERIFIED_EVIDENCE_MISSING:{item['id']}")
        try:
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            checks = proof["audit_snapshot"]["git_checks"]
            valid = (proof.get("schema") == "ahos.cartoon.milestone-evidence.v1"
                     and proof.get("milestone") == item["id"]
                     and proof.get("status") == "PASS"
                     and proof.get("baseline_remote_equal") is True
                     and proof.get("tests", {}).get("failed") == 0
                     and proof.get("tests", {}).get("exit_code") == 0
                     and all(checks.get(name) is True for name in
                             ("branch_ok", "local_remote_equal",
                              "tracked_source_clean", "required_paths_hashed")))
        except (ValueError, KeyError, TypeError):
            valid = False
        if not valid:
            raise ValueError(f"VERIFIED_EVIDENCE_INVALID:{item['id']}")
    counts = Counter(item["status"] for item in entries)
    return {
        "schema": "ahos.cartoon-roadmap.v1",
        "total": len(entries),
        "verified": counts["VERIFIED"],
        "counts": {name: counts[name] for name in sorted(STATES)},
        "items": entries,
        "warning": "Milestone completion is not an overall percentage of studio readiness.",
    }


if __name__ == "__main__":
    report = audit()
    print(json.dumps(report, ensure_ascii=True, indent=2))
