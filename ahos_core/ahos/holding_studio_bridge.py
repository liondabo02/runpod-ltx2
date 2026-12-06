"""Connect the EXISTING Holding workforce/orchestrator to real Studio workers.

No second queue, no synthetic success, no live database or external provider.
Studio owns persistent mission/QA evidence; Holding adds manager assignment,
capability routing and a second fail-closed verification of the same artifacts.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from . import central_bridge, studio_workforce
from .mission_orchestrator import MissionStepSpec, MultiWorkerMissionOrchestrator
from .virtual_workforce import (
    VirtualWorkforceRegistry, WorkerProfile, WorkerRole, default_virtual_workforce,
)
from .worker_runtime import WorkerExecutionResult, QaExecutionResult

# Use existing Holding worker IDs where they already match the capabilities.
# New registrations are ONLY aliases for existing Studio specialist roles.
WORKERS = {
    "rig": ("studio-rig-01", "creative", "studio.rig", WorkerRole.DESIGNER),
    "animation": ("studio-animation-01", "creative", "studio.animation", WorkerRole.DESIGNER),
    "render": ("studio-render-01", "creative", "studio.render", WorkerRole.DESIGNER),
    "distribution": ("studio-distribution-01", "creative",
                     "studio.delivery.stage", WorkerRole.DESIGNER),
    "security": ("studio-rights-01", "creative",
                 "studio.rights.audit", WorkerRole.QA_ENGINEER),
    "finance": ("finance-01", "finance", "budgeting", WorkerRole.FINANCE_SPECIALIST),
    "data": ("data-01", "data", "analytics", WorkerRole.DATA_ANALYST),
}
_ID = re.compile(r"^[A-Za-z0-9_.-]+$")


@dataclass(frozen=True)
class StudioStep:
    step_id: str
    worker: str
    scene_id: str
    shot_id: str
    stage: str
    objective: str
    character_id: str = "test-puppet"
    action_id: str = "walk"
    frames: int = 12
    fps: int = 12
    params: Mapping[str, object] = field(default_factory=dict)
    depends_on: tuple[str, ...] = ()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_holding_studio_mission(
    *, db_path: str | Path, output_root: str | Path, mission_id: str,
    production_id: str, steps: tuple[StudioStep, ...],
) -> dict:
    """Run planned cross-department work via the existing Holding orchestrator.

    The caller must provide an isolated/non-live database and output directory.
    No activity occurs until an eligible worker is assigned and the central
    mission is successfully claimed. All outputs are backed by Studio QA.
    """
    if not steps:
        raise ValueError("STUDIO_STEPS_EMPTY")
    if not _ID.fullmatch(mission_id) or not _ID.fullmatch(production_id):
        raise ValueError("MISSION_ID_INVALID")
    ids = [step.step_id for step in steps]
    if len(set(ids)) != len(ids):
        raise ValueError("STEP_ID_DUPLICATE")
    for step in steps:
        if step.worker not in WORKERS or studio_workforce.worker_binding(step.worker)["status"] != "ACTIVE":
            raise ValueError(f"STUDIO_WORKER_NOT_ACTIVE:{step.worker}")
        for value in (step.step_id, step.scene_id, step.shot_id, step.stage):
            if not _ID.fullmatch(value):
                raise ValueError("STEP_ID_INVALID")

    root = Path(output_root)
    queue = central_bridge.open_queue(db_path)
    registry = VirtualWorkforceRegistry(default_virtual_workforce())
    for name in ("rig", "animation", "render", "distribution", "security"):
        worker_id, department, capability, role = WORKERS[name]
        registry.register(WorkerProfile(
            worker_id=worker_id, name=f"Studio {name}", role=role,
            department=department, capabilities=frozenset({capability}),
        ))

    work_by_id = {f"{mission_id}:{step.step_id}": step for step in steps}
    observed: dict[str, dict] = {}
    executors = {}

    def execute(item, assigned_worker):
        step = work_by_id[item.task_id]
        owner_id = WORKERS[step.worker][0]
        if assigned_worker != owner_id:
            raise RuntimeError("HOLDING_WORKER_ID_MISMATCH")
        out = root / step.step_id
        options = dict(step.params)
        # Actual artifact handoff, not merely a dependency label. Render may
        # consume the PNG sequence made by an earlier animation worker.
        if step.worker == "render" and not options.get("frames_dir"):
            candidates = []
            for predecessor in step.depends_on:
                prior = observed.get(f"{mission_id}:{predecessor}") or {}
                pngs = [Path(p) for p in (prior.get("expected_hashes") or {})
                        if str(p).lower().endswith(".png")]
                if pngs and len({p.parent for p in pngs}) == 1:
                    candidates.append(pngs[0].parent)
            if len(candidates) != 1:
                raise RuntimeError("RENDER_INPUT_HANDOFF_MISSING_OR_AMBIGUOUS")
            options["frames_dir"] = str(candidates[0])
        if step.worker == "distribution" and not options.get("source_video"):
            candidates = []
            for predecessor in step.depends_on:
                prior = observed.get(f"{mission_id}:{predecessor}") or {}
                for name, digest in (prior.get("expected_hashes") or {}).items():
                    video = Path(name)
                    if video.suffix.lower() == ".mp4":
                        candidates.append((video, digest))
            if len(candidates) != 1:
                raise RuntimeError("DELIVERY_SOURCE_HANDOFF_MISSING_OR_AMBIGUOUS")
            options["source_video"] = str(candidates[0][0])
            options["source_sha256"] = candidates[0][1]
        record = studio_workforce.run_worker_task(
            db_path, worker_id=step.worker, production_id=production_id,
            scene_id=step.scene_id, shot_id=step.shot_id, stage=step.stage,
            objective=step.objective, out_dir=out,
            character_id=step.character_id, action_id=step.action_id,
            frames=step.frames, fps=step.fps, params=options,
            tasks_log=root / "tasks.jsonl",
        )
        observed[item.task_id] = record
        ok = record.get("status") == "COMPLETED" and record.get("evidence_ok") is True
        return WorkerExecutionResult(
            task_id=item.task_id, worker_id=assigned_worker, success=ok,
            summary=f"studio:{step.worker}:{record.get('status')}",
            artifacts=tuple((record.get("expected_hashes") or {}).keys()) if ok else (),
            tests_run=("studio-independent-qa",) if ok else (),
        )

    for step in steps:
        executors[WORKERS[step.worker][0]] = execute

    def qa_verify(item, produced, qa_id):
        step = work_by_id[item.task_id]
        record = observed.get(item.task_id) or {}
        evidence_path = root / step.step_id / "qa-evidence.json"
        passed = qa_id == "qa-01" and produced.success and bool(produced.artifacts)
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            passed = passed and evidence.get("valid") is True
            passed = passed and evidence.get("mission_id") == record.get("mission_id")
            passed = passed and evidence.get("producer_worker") == step.worker
            passed = passed and evidence.get("qa_worker") == "qa-01"
            passed = passed and record.get("qa_claim", {}).get("status") == "COMPLETED"
            passed = passed and record.get("qa_claim", {}).get("lead_valid") is True
            state = central_bridge.read_state(queue, record["mission_id"])
            passed = passed and state.get("status") == "COMPLETED"
            hashes = evidence.get("artifact_hashes") or {}
            expected = record.get("expected_hashes") or {}
            passed = passed and set(produced.artifacts) == set(expected) == set(hashes)
            for name in produced.artifacts:
                file = Path(name)
                passed = passed and file.is_file() and _sha(file) == hashes[name] == expected[name]
        except (OSError, ValueError, KeyError, TypeError):
            passed = False
        return QaExecutionResult(
            task_id=item.task_id, qa_worker_id=qa_id, passed=bool(passed),
            summary="holding evidence verified" if passed else "HOLDING_STUDIO_QA_REJECTED",
        )

    def manager_planner(planned_mid, objective, manager):
        return tuple(
            MissionStepSpec(
                step_id=step.step_id, title=step.objective,
                department=WORKERS[step.worker][1],
                required_capabilities=frozenset({WORKERS[step.worker][2]}),
                depends_on=step.depends_on,
            ) for step in steps
        )

    runner = MultiWorkerMissionOrchestrator(
        registry, manager_planner=manager_planner,
        executors=executors, qa_executor=qa_verify,
    )
    result = runner.run(
        mission_id=mission_id, objective="Holding Studio integrated production",
        primary_department=WORKERS[steps[0].worker][1],
    )
    # Reuse the EXISTING Holding memory and message bus. Only observed outcomes
    # are recorded; reflections are rule-based, never claimed as model learning.
    from . import message_bus, worker_mind
    memory_errors = []
    for outcome in result.steps:
        step = work_by_id.get(f"{mission_id}:{outcome.step.step_id}")
        record = observed.get(f"{mission_id}:{outcome.step.step_id}")
        if step is None or record is None:
            continue
        wid, department, _, _ = WORKERS[step.worker]
        verified = (
            outcome.stage.value == "completed"
            and record.get("evidence_ok") is True
            and record.get("status") == "COMPLETED"
            and outcome.qa_worker_id == "qa-01"
        )
        try:
            mind = worker_mind.load(root, wid, department, role=step.worker)
            mind.events.append({
                "kind": "mission", "mission_id": record.get("mission_id"),
                "step_id": step.step_id, "ok": verified,
                "qa_worker_id": outcome.qa_worker_id,
                "detail": outcome.reason[:160],
            })
            worker_mind.reflect(mind)
            worker_mind.save(root, mind)
            if verified:
                message_bus.send(
                    root, from_worker="qa-01", to_worker=wid,
                    mission_id=record["mission_id"], message_type="review_result",
                    payload={"verified": True, "step_id": step.step_id,
                             "qa_worker_id": "qa-01"},
                )
        except (OSError, ValueError, PermissionError) as exc:
            memory_errors.append({"worker_id": wid, "error": type(exc).__name__})
    return {
        "memory_errors": memory_errors,
        "mission_id": mission_id, "status": result.status.value,
        "manager_id": result.manager_id, "reason": result.reason,
        "steps": [
            {"step_id": r.step.step_id, "status": r.stage.value,
             "worker_id": r.worker_id, "qa_worker_id": r.qa_worker_id,
             "reason": r.reason,
             "studio_mission_id": observed.get(f"{mission_id}:{r.step.step_id}", {}).get("mission_id")}
            for r in result.steps
        ],
    }
