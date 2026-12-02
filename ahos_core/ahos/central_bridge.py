"""Stüdyo görevlerini merkezi SQLite kuyruğuna (PersistentMissionQueue) bağlayan adaptör.

Tek otorite: `autonomous_company.PersistentMissionQueue` (enqueue/claim_next/complete).
`registry.release` yalnız kira bırakır; görev tamamlama **değildir** — burada kullanılmaz.
COMPLETED yalnız gerçek artefakt + bağımsız QA kanıtı varsa yazılır.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from .autonomous_company import (MissionResult, MissionStatus, PersistentMissionQueue,
                                 QueuedMission)


def open_queue(db_path: str | Path) -> PersistentMissionQueue:
    """Merkezi kuyruğu verilen (test) veritabanı üzerinde açar."""
    return PersistentMissionQueue(str(db_path))


def mission_id(production_id: str, scene_id: str, shot_id: str, stage: str) -> str:
    return f"{production_id}:{scene_id}:{shot_id}:{stage}"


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
    return {"submitted": True, "mission_id": queued.mission_id, "status": queued.status.name
            if hasattr(queued.status, "name") else str(queued.status)}


def claim(queue: PersistentMissionQueue, *, owner: str, lease_seconds: int = 30,
          mission_id_filter: str | None = None) -> QueuedMission | None:
    """Merkezi worker gibi davranır: sıradaki görevi kiralar (lease sahipliği)."""
    return queue.claim_next(owner=owner, lease_seconds=lease_seconds,
                            mission_id=mission_id_filter)


def finish(queue: PersistentMissionQueue, job: QueuedMission, *, owner: str,
           artifacts: Iterable[str] = (), qa: dict | None = None,
           reason: str = "", manager_id: str = "studio-director") -> dict:
    """Görevi tamamlar. Artefakt veya QA kanıtı yoksa COMPLETED **yazılmaz**."""
    artifacts = [str(a) for a in artifacts]
    qa = qa or {}
    ok = bool(artifacts) and bool(qa.get("called"))
    status = MissionStatus.COMPLETED if ok else MissionStatus.BLOCKED
    steps = [{"artifacts": artifacts, "qa": qa}]
    result = MissionResult(mission_id=job.mission_id, objective=job.objective,
                           manager_id=manager_id, status=status, steps=steps,
                           reason=reason or ("kanıt tam" if ok else "ARTIFACT_OR_QA_MISSING"),
                           qa_worker_id=qa.get("worker", "studio-qa"))
    queue.complete(job.mission_id, owner=owner, result=result)
    return {"mission_id": job.mission_id, "status": status.name,
            "evidence_ok": ok, "artifacts": artifacts}


def read_state(queue: PersistentMissionQueue, mid: str) -> dict:
    """Merkezi kayıttan görev durumunu okur (tek otorite kanıtı)."""
    import sqlite3

    with sqlite3.connect(queue.path) as conn:  # type: ignore[attr-defined]
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM missions WHERE mission_id = ?", (mid,)).fetchone()
    return dict(row) if row else {}
