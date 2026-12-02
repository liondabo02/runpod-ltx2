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


def finish(queue: PersistentMissionQueue, job: dict, *, owner: str, artifacts=(),
           qa: dict | None = None, reason: str = "") -> dict:
    """Kanıt varsa `complete`, yoksa mevcut `fail` yolu (BLOCKED). SQL'e dokunulmaz."""
    artifacts = [str(a) for a in artifacts]
    qa = qa or {}
    mid = job["mission_id"]
    evidence_ok = bool(artifacts) and bool(qa.get("called")) and bool(qa.get("independent"))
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
