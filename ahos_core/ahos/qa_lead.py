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


def review_with_lease(evidence_path: str | Path, db_path: str | Path,
                      lead_mission_id: str) -> dict:
    """QA lead claims its OWN central mission before reviewing evidence.

    This is distinct from the original QA lease. A lead review cannot be
    counted as accepted if the lease is missing or completion fails.
    """
    from ahos import central_bridge as B

    vote = {"leader": "qa-lead", "pid": os.getpid(),
            "lead_mission_id": lead_mission_id, "valid": False}
    claimed = False
    queue = None
    try:
        queue = B.open_queue(db_path)
        claim = B.claim(queue, owner="qa-lead", lease_seconds=600,
                        mission_id_filter=lead_mission_id)
        if claim is None:
            vote["problems"] = ["QA_LEAD_LEASE_DENIED"]
            return vote
        claimed = True
        vote["claim"] = {"lease_owner": claim["lease_owner"],
                          "attempts": claim["attempts"]}
        verified = review(evidence_path)
        vote.update(verified)
        if vote.get("qa_worker") != "qa-01" or vote.get("valid") is not True:
            vote["valid"] = False
            vote.setdefault("problems", []).append("QA_LEAD_REJECTED")
            queue.fail(lead_mission_id, owner="qa-lead",
                       error="QA_LEAD_REJECTED", retry_delay_seconds=0)
        else:
            step = B.MissionStepResult(
                step=B.MissionStepSpec(
                    step_id="lead-review", title="Independent QA lead review",
                    department="studio", required_capabilities=frozenset()),
                stage=B.WorkStage.COMPLETED, worker_id="qa-lead",
                worker_summary="QA evidence independently rechecked",
                qa_summary="upstream QA worker's verified inspection",
                reason="lead mission leased and checks passed",
                qa_worker_id="qa-01",
            )
            result = B.MissionResult(
                mission_id=lead_mission_id, objective="QA lead validation",
                manager_id="qa-lead", status=B.MissionStatus.COMPLETED,
                steps=[step], reason="lead lease accepted", qa_worker_id="qa-01",
            )
            queue.complete(lead_mission_id, owner="qa-lead", result=result)
        vote["lead_status"] = B.read_state(queue, lead_mission_id).get("status")
        vote["valid"] = (vote.get("valid") is True
                         and vote.get("lead_status") == "COMPLETED")
    except Exception as exc:
        vote["valid"] = False
        vote.setdefault("problems", []).append(f"QA_LEAD_ERROR:{type(exc).__name__}")
        if claimed and queue is not None:
            try:
                queue.fail(lead_mission_id, owner="qa-lead",
                           error="QA_LEAD_INSPECTION_ERROR", retry_delay_seconds=0)
            except Exception:
                vote["problems"].append("QA_LEAD_LEASE_RECOVERY_REQUIRED")
    return vote


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 4:
        print("usage: qa_lead.py <evidence.json> <vote.json> <queue.db> <lead_mission_id>",
              file=sys.stderr)
        return 2
    vote = review_with_lease(args[0], args[2], args[3])
    Path(args[1]).write_text(json.dumps(vote, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    print(json.dumps({"leader": vote["leader"], "valid": vote["valid"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
