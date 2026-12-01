"""Kuyruk + gerçek motor yürütücüsü: Rig2D render backend'i ile TEST_ONLY çıktı üretir."""
from __future__ import annotations

from pathlib import Path

from . import rig2d as R
from . import rig_render as RR
from .production_registry import Production, ProductionError
from .scene_contract import Scene, Shot, qa_decision
from .studio_queue import StudioQueue

# Gerçek çalışan backend'ler (CPU). Diğerleri yoktur → BLOCKED_DEPENDENCY.
BACKENDS = {"rig2d-test": "Rig2D test render (CPU, TEST_ONLY)"}


def execute_task(backend: str, *, character_id: str, action_id: str,
                 out_dir: str | Path, frames: int = 8) -> dict:
    """Backend'i gerçekten çalıştırır; üretilen dosyaları döndürür."""
    if backend not in BACKENDS:
        raise ProductionError(f"BACKEND_NOT_AVAILABLE: {backend}")
    actions = R.builtin_actions()
    if action_id not in actions:
        raise ProductionError(f"ACTION_UNKNOWN: {action_id}")
    rig, layers = RR.test_puppet(character_id)
    result = RR.render_action(rig, actions[action_id], layers, out_dir, frames=frames,
                              size=(120, 160))
    qa = RR.qa_motion(result)
    files = sorted(str(p) for p in Path(out_dir).glob("*.png"))
    return {"backend": backend, "action": action_id, "files": files, "qa": qa,
            "visible_motion": result["visible_motion"],
            "max_frame_diff": result["max_frame_diff"], "frames": len(files)}


def run_production_tasks(production: Production, scene: Scene, *, queue_root,
                         artifacts_root, report: dict | None = None,
                         worker: str = "anim-worker") -> dict:
    """Sahnelerin görevlerini kuyruğa koyar, işçi alır, gerçek motoru çalıştırır."""
    queue = StudioQueue(queue_root)
    submitted, executed, blocked = [], [], []
    for shot in scene.shots:
        for stage in ("animation",):
            task = {
                "task_id": f"{production.id}:{scene.id}:{shot.id}:{stage}",
                "production": production.id, "scene": scene.id, "shot": shot.id,
                "stage": stage, "status": "PENDING", "action": shot.action,
                "render_backend": shot.render_backend, "source": scene.source,
            }
            submitted.append(queue.enqueue(task))
    while True:
        claimed = queue.claim(production.id, worker)
        if claimed is None:
            break
        task = claimed
        backend = (task["payload"] or {}).get("render_backend")
        action_id = (task["payload"] or {}).get("action")
        if not backend or backend not in BACKENDS or not action_id:
            queue.finish(production.id, task["task_id"], status="BLOCKED_DEPENDENCY",
                         artifacts=[], reason="RENDER_BACKEND_NOT_AVAILABLE"
                         if backend not in BACKENDS else "ACTION_MISSING")
            blocked.append({"task_id": task["task_id"],
                            "reason": "RENDER_BACKEND_NOT_AVAILABLE"})
            continue
        shot_id = (task.get("payload") or {}).get("shot", "sh1")
        out_dir = Path(artifacts_root) / production.id / scene.id / shot_id / task["stage"]
        try:
            result = execute_task(backend, character_id=scene.characters[0], action_id=action_id,
                                  out_dir=out_dir, frames=8)
        except ProductionError as exc:
            queue.finish(production.id, task["task_id"], status="FAILED", artifacts=[],
                         reason=str(exc))
            blocked.append({"task_id": task["task_id"], "reason": str(exc)})
            continue
        facts = qa_decision(production, {**(report or {}), "source": scene.source})
        finished = queue.finish(production.id, task["task_id"], status="COMPLETED",
                                artifacts=result["files"], verdict=facts["verdict"])
        executed.append({"task": finished, "render": result["qa"], "verdict": facts["verdict"],
                         "commercial_ok": facts["commercial_ok"]})
    return {"production": production.id, "submitted": submitted, "executed": executed,
            "blocked": blocked}
