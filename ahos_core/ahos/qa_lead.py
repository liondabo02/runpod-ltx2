"""QA raporunun bağımsız ikinci gözü (qa-lead).

`qa-01` medyayı denetler; `qa-lead` **ayrı süreçte** QA raporunu ve artefaktları
yeniden açar: şema, hash bütünlüğü ve tüm alt kontrollerin PASS olduğunu doğrular.
Bu, QA görevinin merkezi kuyrukta kapanabilmesi için bağımsız ikinci imzadır.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

if __package__ in (None, ""):  # dosya olarak çalıştırıldığında
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def review(evidence_path: str | Path) -> dict:
    evidence = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
    problems: list[str] = []
    if evidence.get("schema") != "qa-evidence/1":
        problems.append("SCHEMA_INVALID")
    if evidence.get("valid") is not True:
        problems.append("EVIDENCE_INVALID")
    if evidence.get("failed_checks"):
        problems.append("FAILED_CHECKS")
    hashes = evidence.get("artifact_hashes") or {}
    if not hashes:
        problems.append("NO_ARTIFACT_HASHES")
    rechecked = 0
    for path, digest in hashes.items():
        target = Path(path)
        if not target.is_file():
            problems.append(f"MISSING:{target.name}")
            continue
        if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
            problems.append(f"HASH_DRIFT:{target.name}")
        rechecked += 1
    checks = evidence.get("checks") or []
    if not checks:
        problems.append("NO_CHECKS")
    if any(check.get("ok") is not True for check in checks):
        problems.append("CHECK_NOT_OK")
    return {"leader": "qa-lead", "pid": os.getpid(), "reviewed": str(evidence_path),
            "qa_worker": evidence.get("qa_worker"),
            "mission_id": evidence.get("mission_id"),
            "artifacts_rechecked": rechecked, "checks_reviewed": len(checks),
            "problems": problems, "valid": not problems}


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("kullanım: qa_lead.py <evidence.json> <vote.json>", file=sys.stderr)
        return 2
    vote = review(args[0])
    Path(args[1]).write_text(json.dumps(vote, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    print(json.dumps({"leader": vote["leader"], "valid": vote["valid"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
