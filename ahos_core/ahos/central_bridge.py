"""Stüdyo görevlerini merkezi SQLite kuyruğuna (PersistentMissionQueue) bağlayan adaptör.

Tek otorite: `autonomous_company.PersistentMissionQueue` (enqueue/claim_next/complete).
`registry.release` yalnız kira bırakır; görev tamamlama **değildir** — burada kullanılmaz.
COMPLETED yalnız gerçek artefakt + bağımsız QA kanıtı varsa yazılır.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .autonomous_company import MissionResult, MissionStatus, PersistentMissionQueue, QueuedMission
from .mission_orchestrator import MissionStepResult, MissionStepSpec
from .workforce_execution import WorkStage


def open_queue(db_path: str | Path) -> PersistentMissionQueue:
    """Merkezi kuyruğu verilen (test) veritabanı üzerinde açar."""
    return PersistentMissionQueue(str(db_path))


def mission_id(production_id: str, scene_id: str, shot_id: str, stage: str) -> str:
    return f"{production_id}:{scene_id}:{shot_id}:{stage}"


def parse_mission_id(mid: str) -> dict:
    """Sürümlü eşleme: `<production>:<scene>:<shot>:<stage>` (başka biçim reddedilir)."""
    parts = mid.split(":")
    if len(parts) != 4 or not all(parts):
        raise ValueError(f"MISSION_ID_SCHEMA: {mid}")
    production_id, scene_id, shot_id, stage = parts
    return {"schema": "mission/1", "production_id": production_id, "scene_id": scene_id,
            "shot_id": shot_id, "stage": stage}


def submit(queue: PersistentMissionQueue, *, production_id: str, scene_id: str, shot_id: str,
           stage: str, objective: str, max_attempts: int = 3) -> dict:
    """Görevi merkezi kuyruğa bırakır; aynı kimlik ikinci kez yürütülmez."""
    mid = mission_id(production_id, scene_id, shot_id, stage)
    try:
        queued = queue.enqueue(mission_id=mid, objective=objective,
                               primary_department="studio", max_attempts=max_attempts,
                               replace_existing=False)
    except Exception as exc:  # noqa: BLE001 - kuyruk kendi kuralını uygular
        return {"submitted": False, "mission_id": mid, "reason": f"{type(exc).__name__}: {exc}"}
    status = getattr(queued, "status", None)
    return {"submitted": True, "mission_id": mid,
            "status": getattr(status, "name", str(status))}


def claim(queue: PersistentMissionQueue, *, owner: str, lease_seconds: int = 30,
          mission_id_filter: str | None = None, now: float | None = None) -> dict | None:
    """Merkezi worker gibi davranır; lease>=1 kuralı korunur, zaman `now` ile simüle edilir."""
    job = queue.claim_next(owner=owner, lease_seconds=lease_seconds,
                           mission_id=mission_id_filter, now=now)
    if job is None:
        return None
    return {"mission_id": job.mission_id, "objective": job.objective,
            "lease_owner": job.lease_owner, "lease_until": job.lease_until,
            "attempts": job.attempts, "map": parse_mission_id(job.mission_id)}


def build_qa_evidence(*, production_id: str, mission_id_value: str, artifacts,
                      expected_hashes: dict[str, str], qa_worker: str, producer_worker: str,
                      checks: list[dict]) -> dict:
    """Bağımsız QA kanıtı üretir: hash eşleşmesi + ayrı yürütücü + alt kontroller.

    Sadece `independent=True` bayrağına güvenilmez; hash ve kontrol listesi zorunludur.
    """
    import hashlib
    from datetime import datetime, timezone
    from pathlib import Path

    problems: list[str] = []
    hashes: dict[str, str] = {}
    if not qa_worker.strip():
        problems.append("QA_WORKER_MISSING")
    if qa_worker.strip() and qa_worker.strip() == producer_worker.strip():
        problems.append("QA_NOT_INDEPENDENT")
    artifact_list = [str(a) for a in artifacts]
    if not artifact_list:
        problems.append("NO_ARTIFACTS")
    for path in artifact_list:
        target = Path(path)
        if not target.is_file():
            problems.append(f"ARTIFACT_MISSING:{target.name}")
            continue
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        hashes[str(target)] = digest
        expected = expected_hashes.get(str(target)) or expected_hashes.get(target.name)
        if expected is None:
            problems.append(f"EXPECTED_HASH_MISSING:{target.name}")
        elif digest != expected:
            problems.append(f"HASH_MISMATCH:{target.name}")
    if not checks:
        problems.append("NO_SUBCHECKS")
    for check in checks:
        if not check.get("name") or "ok" not in check:
            problems.append(f"SUBBCHECK_INVALID:{check.get('name')}")
    failed = [c["name"] for c in checks if c.get("ok") is not True]
    evidence = {
        "schema": "qa-evidence/1",
        "production_id": production_id,
        "mission_id": mission_id_value,
        "qa_worker": qa_worker,
        "producer_worker": producer_worker,
        "artifact_hashes": hashes,
        "checks": [{"name": c.get("name"), "ok": bool(c.get("ok")),
                    "value": c.get("value")} for c in checks],
        "failed_checks": failed,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "problems": problems,
    }
    evidence["valid"] = not problems and not failed
    return evidence

# (eski finish imzası kaldırıldı)
QA_CHECK_VALUE = {"duration_ok": ("duration_delta", None), "motion_ok": ("motion_score", None),
                  "cuts_ok": ("cut_count", None), "audio_ok": ("audio_present", None),
                  "loudness_ok": ("loudness_dbfs", None),
                  "style_outline_ok": ("style", "style_outline_ok"),
                  "style_contrast_ok": ("style", "style_contrast_ok")}


def qa_from_media(video: str | Path, *, production_id: str, mission_id_value: str,
                  artifacts, expected_hashes: dict[str, str], qa_worker: str,
                  producer_worker: str, expected_seconds: float,
                  expects_voice: bool = False, profile: str = "multi-shot") -> dict:
    """`studio_qa.verify_production`'ı çalıştırır ve **gerçek** kontrollerden kanıt üretir.

    Kontrol listesi çağırandan gelmez; QA motorunun kendi `checks` sözlüğünden türetilir.
    `profile="single-shot"` yalnız tek planlı üretim için `min_cuts=0` uygular;
    global çok planlı eşik (min_cuts=1) korunur.
    """
    from . import studio_qa

    kwargs = {"expected_seconds": expected_seconds, "expects_voice": expects_voice}
    if profile == "single-shot":
        kwargs["min_cuts"] = 0
    raw = studio_qa.verify_production(str(video), **kwargs)
    measurements = raw.get("measurements", {})
    checks = []
    for name, ok in (raw.get("checks") or {}).items():
        source, nested = QA_CHECK_VALUE.get(name, (None, None))
        value = measurements.get(source) if source else None
        if nested and isinstance(value, dict):
            value = value.get(nested)
        checks.append({"name": name, "ok": bool(ok), "value": value})
    evidence = build_qa_evidence(production_id=production_id, mission_id_value=mission_id_value,
                                 artifacts=artifacts, expected_hashes=expected_hashes,
                                 qa_worker=qa_worker, producer_worker=producer_worker,
                                 checks=checks)
    evidence["qa_passed"] = bool(raw.get("passed"))
    evidence["qa_engine"] = "studio_qa.verify_production"
    evidence["violations"] = raw.get("violations") if isinstance(raw, dict) else None
    if not evidence["qa_passed"]:
        evidence["valid"] = False
        evidence.setdefault("problems", []).append("QA_ENGINE_FAILED")
    return evidence


def finish(queue: PersistentMissionQueue, job: dict, *, owner: str, artifacts=(),
           evidence: dict | None = None, reason: str = "") -> dict:
    """Kanıt geçerliyse `complete`, değilse mevcut `fail` yolu (BLOCKED). SQL yok."""
    artifacts = [str(a) for a in artifacts]
    mid = job["mission_id"]
    evidence = evidence or {}
    evidence_ok = bool(evidence.get("valid")) and evidence.get("mission_id") == mid \
        and evidence.get("qa_worker") != owner
    qa = {"called": bool(evidence), "independent": evidence_ok,
          "worker": evidence.get("qa_worker", "studio-qa"),
          "summary": f"{len(evidence.get('checks', []))} alt kontrol"}
    if evidence_ok:
        step = MissionStepResult(
            step=MissionStepSpec(step_id=job["map"]["stage"], title=job["objective"],
                                 department="studio", required_capabilities=frozenset()),
            stage=WorkStage.COMPLETED, worker_id=owner, worker_summary="artefakt üretildi",
            qa_summary=str(qa.get("summary", "qa çağrıldı")), reason="kanıt tam",
            qa_worker_id=str(qa.get("worker", "studio-qa")))
        result = MissionResult(mission_id=mid, objective=job["objective"], manager_id=owner,
                               status=MissionStatus.COMPLETED, steps=[step], reason="kanıt tam",
                               qa_worker_id=step.qa_worker_id)
        queue.complete(mid, owner=owner, result=result)
    else:
        queue.fail(mid, owner=owner, error=reason or "ARTIFACT_OR_QA_MISSING",
                   retry_delay_seconds=0)
    state = read_state(queue, mid)
    return {"mission_id": mid, "evidence_ok": evidence_ok,
            "status": state.get("status"), "artifacts": artifacts}


def read_state(queue: PersistentMissionQueue, mid: str) -> dict:
    """Merkezi kayıttan durum okur (API üzerinden; doğrudan SQL yok)."""
    job = queue.get(mid)
    if job is None:
        return {}
    status = getattr(job.status, "name", str(job.status))
    return {"mission_id": job.mission_id, "status": status, "attempts": job.attempts,
            "lease_owner": job.lease_owner, "last_error": getattr(job, "last_error", None)}
