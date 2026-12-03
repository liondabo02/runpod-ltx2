"""Yapım izolasyonlu görev kuyruğu (dosya tabanlı, atomik).

Kuyruk yapım başına ayrıdır; idempotency, lease/timeout ve retry sınırı uygular.
Yalnız gerçek çıktı üreten görev COMPLETED olur (artefakt yoksa hata).
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from .production_registry import ProductionError

QUEUE_SCHEMA = "queue/1"
STATES = ("PENDING", "RUNNING", "COMPLETED", "FAILED", "BLOCKED_DEPENDENCY")


@dataclass
class Task:
    task_id: str
    production: str
    stage: str
    payload: dict = field(default_factory=dict)
    status: str = "PENDING"
    attempts: int = 0
    lease_until: float = 0.0
    worker: str | None = None
    artifacts: list[str] = field(default_factory=list)
    verdict: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict:
        return {"task_id": self.task_id, "production": self.production, "stage": self.stage,
                "payload": self.payload, "status": self.status, "attempts": self.attempts,
                "lease_until": self.lease_until, "worker": self.worker,
                "artifacts": self.artifacts, "verdict": self.verdict, "reason": self.reason}


class StudioQueue:
    def __init__(self, root: str | Path, *, max_attempts: int = 2, lease_seconds: float = 30.0):
        self.root = Path(root)
        self.max_attempts = int(max_attempts)
        self.lease_seconds = float(lease_seconds)
        self.root.mkdir(parents=True, exist_ok=True)

    def _state_path(self, production: str) -> Path:
        return self.root / production / "state.json"

    def _load(self, production: str) -> dict[str, Task]:
        path = self._state_path(production)
        if not path.is_file():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("version") != QUEUE_SCHEMA:
            raise ProductionError(f"QUEUE_VERSION_MISMATCH: {raw.get('version')}")
        return {tid: Task(**row) for tid, row in raw["tasks"].items()}

    @contextmanager
    def _locked(self, production: str):
        """Kritik bölge: okuma-değiştirme-yazma **tamamı** kilit altındadır."""
        import os
        import time as _time

        path = self._state_path(production)
        path.parent.mkdir(parents=True, exist_ok=True)
        with (path.parent / ".lock").open("a+b") as handle:
            deadline = _time.monotonic() + 5.0
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if _time.monotonic() >= deadline:
                        raise ProductionError(f"QUEUE_LOCK_TIMEOUT: {production}")
                    _time.sleep(0.05)
            try:
                yield
            finally:
                try:
                    if os.name == "nt":
                        import msvcrt
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass

    def _save_unlocked(self, production: str, tasks: dict[str, Task]) -> None:
        path = self._state_path(production)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": QUEUE_SCHEMA, "production": production,
                   "tasks": {tid: t.to_dict() for tid, t in tasks.items()}}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _audit(self, production: str, row: dict) -> None:
        target = self.root / production / "tasks.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def enqueue(self, task: dict) -> dict:
        if task.get("status") != "PENDING":
            raise ProductionError(f"ENQUEUE_NOT_PENDING: {task.get('status')}")
        production = task["production"]
        tasks = self._load(production)
        if task["task_id"] in tasks:
            return {"enqueued": False, "reason": "DUPLICATE", "task_id": task["task_id"],
                    "status": tasks[task["task_id"]].status}
        tasks[task["task_id"]] = Task(task_id=task["task_id"], production=production,
                                      stage=task["stage"], payload=task)
        self._save(production, tasks)
        self._audit(production, {"event": "enqueued", "task_id": task["task_id"]})
        return {"enqueued": True, "task_id": task["task_id"], "status": "PENDING"}

    def claim(self, production: str, worker: str, *, now: float | None = None) -> dict | None:
        clock = time.time() if now is None else now
        tasks = self._load(production)
        for task in tasks.values():
            if task.status == "RUNNING" and task.lease_until <= clock:
                task.status = "PENDING"
                task.worker = None
                self._audit(production, {"event": "lease_expired", "task_id": task.task_id})
        for task in tasks.values():
            if task.status == "PENDING":
                task.status = "RUNNING"
                task.worker = worker
                task.attempts += 1
                task.lease_until = clock + self.lease_seconds
                self._save(production, tasks)
                self._audit(production, {"event": "claimed", "task_id": task.task_id,
                                         "worker": worker, "attempt": task.attempts})
                return task.to_dict()
        self._save(production, tasks)
        return None

    def finish(self, production: str, task_id: str, *, status: str, artifacts: list[str],
               verdict: str | None = None, reason: str | None = None) -> dict:
        if status not in STATES:
            raise ProductionError(f"QUEUE_BAD_STATUS: {status}")
        tasks = self._load(production)
        task = tasks.get(task_id)
        if task is None:
            raise ProductionError(f"QUEUE_TASK_NOT_FOUND: {task_id}")
        if task.status == "COMPLETED":
            raise ProductionError(f"QUEUE_ALREADY_COMPLETED: {task_id}")
        if status == "COMPLETED" and not artifacts:
            raise ProductionError("COMPLETED_WITHOUT_ARTIFACTS")
        if status == "FAILED" and task.attempts < self.max_attempts:
            status = "PENDING"
        task.status = status
        task.artifacts = list(artifacts)
        task.verdict = verdict
        task.reason = reason
        task.lease_until = 0.0
        self._save(production, tasks)
        self._audit(production, {"event": "finished", "task_id": task_id, "status": status,
                                 "verdict": verdict, "attempts": task.attempts})
        return task.to_dict()


def _locked_method(method):
    """enqueue/claim/finish: kilit **tüm** okuma-değiştirme-yazma boyunca tutulur."""

    def wrapper(self, production, *args, **kwargs):
        with self._locked(production):
            return method(self, production, *args, **kwargs)

    wrapper.__name__ = getattr(method, "__name__", "locked")
    return wrapper


StudioQueue._save = StudioQueue._save_unlocked   # geriye dönük ad


def _locked_enqueue(method):
    """enqueue(task) imzasına uygun kilit: yapım kimliği görevden okunur."""

    def wrapper(self, task, *args, **kwargs):
        production = task.get("production") if isinstance(task, dict) else None
        if not production:
            raise ProductionError("ENQUEUE_PRODUCTION_MISSING")
        with self._locked(production):
            return method(self, task, *args, **kwargs)

    wrapper.__name__ = getattr(method, "__name__", "enqueue")
    return wrapper


# Tek otorite: kilit SABİT lockfile üzerinde ve **tüm** RMW boyunca tutulur.
StudioQueue.enqueue = _locked_enqueue(StudioQueue.enqueue)
StudioQueue.claim = _locked_method(StudioQueue.claim)
StudioQueue.finish = _locked_method(StudioQueue.finish)
