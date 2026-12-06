"""Roster işçilerini **mevcut** motorlara bağlar ve gerçek işçi görevini merkezi kuyrukta yürütür.

Kurallar:
* Yeni agent framework / yeni kuyruk yok: tek otorite `PersistentMissionQueue` (`central_bridge`).
* Bir işçi yalnız gerçek bir motor giriş noktası varsa ``ACTIVE``; aksi hâlde ``BLOCKED`` + gerekçe.
* Üretim ve QA farklı süreçlerde çalışır (`qa_worker.py`); QA dosyaları kendi okuyup hash'i yeniden hesaplar.
* COMPLETED yalnız QA kanıtı geçerliyse yazılır (`central_bridge.finish` sözleşmesi).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import central_bridge as B

ROSTER_PATH = Path(__file__).resolve().parents[2] / "studio" / "agents" / "studio-roster.json"
QA_WORKER_SCRIPT = Path(__file__).resolve().with_name("qa_worker.py")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_roster(path: str | Path | None = None) -> dict:
    """Roster dosyasını okur (varsayılan: `studio/agents/studio-roster.json`)."""
    target = Path(path) if path else ROSTER_PATH
    if not target.is_file():
        raise FileNotFoundError(f"ROSTER_MISSING: {target}")
    return json.loads(target.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Gerçek motor giriş noktaları (CPU, ücretsiz, mevcut bileşenler)
# --------------------------------------------------------------------------- #
def _run_rig(*, character_id: str, action_id: str, out_dir, frames: int, fps: int,
             params: dict | None = None) -> dict:
    """Rig işçisi: rig2d iskeleti + layers.json + tek poz PNG üretir."""
    from . import rig2d as R
    from . import rig_render as RR

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    rig, layers = RR.test_puppet(character_id)
    actions = R.builtin_actions()
    if action_id not in actions:
        raise ValueError(f"ACTION_UNKNOWN: {action_id}")
    actions[action_id].apply(rig, 0.0)
    image = RR.render_frame(rig, layers, size=(120, 160))
    png = root / "rig-pose.png"
    image.save(png)
    layers_json = RR.save_layers(layers, root / "layers.json", character_id=character_id,
                                 rig_id=rig.rig_id)
    return {"engine": "rig2d.Rig2D.standard + rig_render.save_layers",
            "kind": "image", "video": None,
            "files": [str(layers_json), str(png)],
            "facts": {"controls": len(rig.controls), "layers": len(layers),
                      "rig_id": rig.rig_id, "pose": action_id}}


def _run_animation(*, character_id: str, action_id: str, out_dir, frames: int, fps: int,
                   params: dict | None = None) -> dict:
    """Animasyon işçisi: rig_render kareleri + ffmpeg mp4 (gerçek hareket)."""
    from . import studio_executor as SE

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    frames = int((params or {}).get("frames", frames) or frames)
    fps = int((params or {}).get("fps", fps) or fps)
    result = SE.execute_task("rig2d-test", character_id=character_id, action_id=action_id,
                             out_dir=root, frames=frames)
    clip = SE.make_video(result["files"], root / "animation.mp4", fps=fps)
    return {"engine": "rig_render.render_action + ffmpeg make_video",
            "kind": "video", "video": clip["video"],
            "files": list(result["files"]) + [clip["video"]],
            "facts": {"action": action_id, "frames": len(result["files"]),
                      "fps": fps, "visible_motion": result["visible_motion"],
                      "max_frame_diff": result["max_frame_diff"]},
            "expected_seconds": round(len(result["files"]) / fps, 3)}


def _run_render(*, character_id: str, action_id: str, out_dir, frames: int, fps: int,
                params: dict | None = None) -> dict:
    """Render işçisi: verilen kare dizinini mevcut `make_video` ile mp4'e çevirir."""
    from . import studio_executor as SE

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    frames_dir = Path(str((params or {}).get("frames_dir") or ""))
    if not frames_dir.is_dir():
        raise ValueError(f"FRAMES_DIR_MISSING: {frames_dir}")
    found = sorted(str(p) for p in frames_dir.glob("*.png"))
    if not found:
        raise ValueError(f"FRAMES_EMPTY: {frames_dir}")
    clip = SE.make_video(found, root / "render.mp4", fps=fps)
    return {"engine": "studio_executor.make_video (ffmpeg)",
            "kind": "video", "video": clip["video"],
            "files": [clip["video"]],
            "facts": {"frames": len(found), "fps": fps, "bytes": clip["bytes"]},
            "expected_seconds": round(len(found) / fps, 3)}


def _run_finance(*, character_id: str, action_id: str, out_dir, frames: int, fps: int,
                 params: dict | None = None) -> dict:
    """Finance: `costs.estimate` + `costs.guard` ile gerçek bütçe raporu (harcama yok)."""
    from . import costs

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    options = dict(params or {})
    plan = options.get("job_plan") or [
        {"stage": "voice", "provider": "runpod-voice", "units": 12.5},
        {"stage": "render", "provider": "runpod-video", "units": 30.0},
        {"stage": "music", "provider": "local-music-bed", "units": 20.0},
    ]
    cap = float(options.get("episode_cap", 1.0))
    estimate = costs.estimate(plan)
    guard = costs.guard(estimate, episode_cap=cap,
                        provider_caps=options.get("provider_caps"))
    payload = {"schema": "budget-report/1", "generated_at": _now(),
               "estimate_only": True, "spent_eur": 0.0, "job_plan": plan,
               "episode_cap": cap, "estimate": estimate, "guard": guard}
    target = root / "budget-report.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"engine": "costs.estimate + costs.guard", "kind": "budget", "video": None,
            "files": [str(target)],
            "facts": {"total_cost": estimate["total_cost"],
                      "currency": estimate["currency"],
                      "lines": len(estimate["lines"]), "episode_cap": cap,
                      "spent_eur": 0.0}}


def _run_data(*, character_id: str, action_id: str, out_dir, frames: int, fps: int,
              params: dict | None = None) -> dict:
    """Data: sentetik görev geçmişi üzerinde `failure_analytics.analyse` raporu."""
    from . import failure_analytics as FA

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    options = dict(params or {})
    runtime = root / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    missions = options.get("missions") or [
        {"mission_id": "syn-1", "status": "routed", "changed_files": 2},
        {"mission_id": "syn-2", "status": "routed", "changed_files": 0},
        {"mission_id": "syn-3", "status": "cancelled", "changed_files": 0},
        {"mission_id": "syn-4", "status": "routed", "changed_files": 1},
    ]
    errors = options.get("errors") or [
        {"error": "FileNotFoundError: eksik dosya"},
        {"error": "timeout while rendering"},
    ]
    sources = {"daemon-missions.jsonl": missions, "errors.jsonl": errors}
    for name, rows in sources.items():
        (runtime / name).write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8")
    window = int(options.get("window", 200))
    report = FA.analyse(runtime, window=window)
    payload = {"schema": "analytics-report/1", "generated_at": _now(),
               "runtime_dir": str(runtime), "window": window, "synthetic": True,
               "source_hashes": {name: _sha256(runtime / name) for name in sources},
               "source_records": {"missions": len(missions), "errors": len(errors)},
               "report": report}
    target = root / "analytics-report.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"engine": "failure_analytics.analyse", "kind": "analytics", "video": None,
            "files": [str(target)],
            "facts": {"missions": report.get("missions"),
                      "delivered": report.get("delivered"),
                      "error_signals": report.get("error_signals"),
                      "synthetic": True}}


def _run_security(*, character_id: str, action_id: str, out_dir,
                  frames: int, fps: int, params: dict | None = None) -> dict:
    """Audit supplied asset/proof hashes. Never assert commercial rights."""
    from .studio_rights import audit_assets

    assets = (params or {}).get("assets")
    return audit_assets(assets, out_dir)


def _run_distribution(*, character_id: str, action_id: str, out_dir,
                      frames: int, fps: int, params: dict | None = None) -> dict:
    """Real local packaging only; no upload, no commercial rights assertion."""
    from .studio_delivery import stage_delivery
    options = dict(params or {})
    source = options.get("source_video")
    if not source:
        raise ValueError("DELIVERY_SOURCE_VIDEO_REQUIRED")
    return stage_delivery(source, out_dir,
                          expected_sha256=options.get("source_sha256"))


# --------------------------------------------------------------------------- #
# Roster işçisi -> motor bağı (yeni işçi tanımı yok; yalnız eşleme)
# --------------------------------------------------------------------------- #
BINDINGS: dict[str, dict] = {
    "rig": {"status": "ACTIVE", "entry": _run_rig, "task_types": ["rig.build"],
            "engine": "rig2d.Rig2D.standard + rig_render.save_layers",
            "reason": ""},
    "animation": {"status": "ACTIVE", "entry": _run_animation, "task_types": ["animation.play"],
                  "engine": "rig_render.render_action + ffmpeg", "reason": ""},
    "render": {"status": "ACTIVE", "entry": _run_render, "task_types": ["render.montage"],
               "engine": "studio_executor.make_video", "reason": ""},
    "qa": {"status": "ACTIVE", "entry": None, "task_types": ["qa.inspect"],
           "engine": "studio_qa.verify_production (ayrı süreç: qa_worker.py)", "reason": ""},
    "lipsync": {"status": "BLOCKED", "entry": None, "task_types": ["lipsync.align"],
                "engine": "lipsync + Rhubarb",
                "reason": "onaylı/izinli konuşma WAV yok (voice aşaması BLOCKED)"},
    "voice": {"status": "BLOCKED", "entry": None, "task_types": ["voice.synthesize"],
              "engine": "studio_voice (edge-tts)",
              "reason": "ticari kullanım onaylı ses bankası yok; sahte onay üretilmiyor"},
    "director": {"status": "BLOCKED", "entry": None, "task_types": ["story.plan"],
                 "engine": "series (şablon) / LLM adaptörü",
                 "reason": "offline story backend ve canlı LLM bağlantısı yok"},
    "character_model": {"status": "BLOCKED", "entry": None, "task_types": ["character.build"],
                        "engine": "blender mesh_factory (CPU)",
                        "reason": "mevcut .blend varlıkları armature'sız (49 mesh, 0 armature)"},
    "scene": {"status": "BLOCKED", "entry": None, "task_types": ["scene.build"],
              "engine": "scene_builder (yalnız kamera/ölçek)",
              "reason": "ortam/asset hattı yok; yalnız test puppet çizimi mevcut"},
    "edit": {"status": "BLOCKED", "entry": None, "task_types": ["edit.assemble"],
             "engine": "episode_assembly (bu hatta bağlı değil)",
             "reason": "çok sahneli montaj bu hatta bağlanmadı"},
    "finance": {"status": "ACTIVE", "entry": _run_finance, "task_types": ["budget.report"],
                "engine": "costs.estimate + costs.guard", "reason": ""},
    "security": {"status": "ACTIVE", "entry": _run_security,
                 "task_types": ["rights.report"],
                 "engine": "studio_rights.audit_assets (hash-only; release blocked)",
                 "reason": "Human legal review required; no automatic commercial clearance"},
    "research": {"status": "BLOCKED", "entry": None, "task_types": ["capability.propose"],
                 "engine": "yok", "reason": "yetenek tarama motoru implementasyonu bulunamadı"},
    "data": {"status": "ACTIVE", "entry": _run_data, "task_types": ["analytics.report"],
             "engine": "failure_analytics.analyse", "reason": ""},
    "distribution": {"status": "ACTIVE", "entry": _run_distribution,
                     "task_types": ["delivery.package"],
                     "engine": "studio_delivery.stage_delivery (local staging ONLY)",
                     "reason": "No platform upload; rights remain UNVERIFIED"},
}


def worker_binding(worker_id: str, roster: dict | None = None) -> dict:
    """Tek işçi için gerçek bağ kaydı; roster'da olmayan kimlik reddedilir."""
    data = roster or load_roster()
    row = next((w for w in data.get("workers", []) if w.get("id") == worker_id), None)
    if row is None:
        raise KeyError(f"WORKER_UNKNOWN: {worker_id}")
    binding = BINDINGS.get(worker_id) or {"status": "BLOCKED", "entry": None,
                                          "task_types": [], "engine": "yok",
                                          "reason": "bu işçi için motor bağı tanımlı değil"}
    return {"worker_id": worker_id, "role": row.get("role"), "stage": row.get("stage"),
            "roster_status": row.get("status"), "status": binding["status"],
            "engine": binding["engine"], "task_types": list(binding["task_types"]),
            "entry": binding["entry"], "reason": binding["reason"],
            "outputs": list(row.get("outputs") or [])}


def activation_matrix(roster: dict | None = None) -> list[dict]:
    """15 işçinin tamamı: bağlı motor, görev türü ve **dürüst** durum."""
    data = roster or load_roster()
    rows = []
    for row in data.get("workers", []):
        binding = worker_binding(row["id"], data)
        rows.append({"worker_id": row["id"], "role": row.get("role"),
                     "stage": row.get("stage"), "status": binding["status"],
                     "engine": binding["engine"], "task_types": binding["task_types"],
                     "reason": binding["reason"]})
    return rows


def worker_history(path: str | Path | None, worker_id: str) -> list[dict]:
    """İşçinin **kendi** geçmiş görev kayıtlarını okur (salt okunur, tasks.jsonl)."""
    if not path:
        return []
    target = Path(path)
    if not target.is_file():
        return []
    rows: list[dict] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("worker_id") == worker_id:
            rows.append(row)
    return rows


def append_task_log(path: str | Path | None, record: dict) -> str | None:
    """İşçi görev kaydını JSONL'e ekler (audit izi)."""
    if not path:
        return None
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return str(target)


def run_worker_task(db_path: str | Path, *, worker_id: str, production_id: str,
                    scene_id: str, shot_id: str, stage: str, objective: str,
                    out_dir: str | Path, character_id: str, action_id: str = "walk",
                    frames: int = 24, fps: int = 12, qa_worker: str = "qa-01",
                    expect_voice: bool = False, params: dict | None = None,
                    tasks_log: str | Path | None = None,
                    timeout: float = 900.0) -> dict:
    """Bir roster işçisini merkezi kuyrukta **gerçekten** çalıştırır.

    Akış: submit -> claim(worker_id) -> motor -> artefakt hash -> ayrı süreçte QA ->
    `central_bridge.finish` (kanıt yoksa COMPLETED yazılmaz) -> tasks.jsonl.
    """
    binding = worker_binding(worker_id)
    history = worker_history(tasks_log, worker_id)
    record: dict = {"recorded_at": _now(), "worker_id": worker_id, "stage": stage,
                    "production_id": production_id, "scene_id": scene_id,
                    "shot_id": shot_id, "engine": binding["engine"],
                    "producer_pid": os.getpid(),
                    "history_count": len(history),
                    "history_last_status": history[-1].get("status") if history else None}
    if binding["status"] == "BLOCKED" or binding["entry"] is None:
        record.update(status="BLOCKED_WORKER", reason=binding["reason"], evidence_ok=False)
        append_task_log(tasks_log, record)
        return record

    if not isinstance(timeout, (int, float)) or not 1 <= timeout <= 3600:
        raise ValueError("WORKER_TIMEOUT_INVALID")
    queue = B.open_queue(db_path)
    submission = B.submit(queue, production_id=production_id, scene_id=scene_id,
                          shot_id=shot_id, stage=stage, objective=objective)
    record["mission_id"] = submission["mission_id"]
    if not submission.get("submitted"):
        record.update(status="DUPLICATE_SUBMIT", reason=submission.get("reason"),
                      evidence_ok=False)
        append_task_log(tasks_log, record)
        return record
    # QA may itself run a bounded subprocess and a separately leased QA-lead.
    # A shorter producer lease can expire while independent inspection is live.
    job = B.claim(queue, owner=worker_id,
                  lease_seconds=max(600, int(timeout) + 60),
                  mission_id_filter=submission["mission_id"])
    if job is None:
        record.update(status="NOT_CLAIMED", evidence_ok=False)
        append_task_log(tasks_log, record)
        return record
    record["claim"] = {key: job[key] for key in ("lease_owner", "lease_until", "attempts")}

    started = time.time()
    try:
        production = binding["entry"](character_id=character_id, action_id=action_id,
                                      out_dir=out_dir, frames=frames, fps=fps,
                                      params=params or {})
    except Exception as exc:  # noqa: BLE001 - motor hatası kanıt değildir
        reason = f"ENGINE_FAILED:{type(exc).__name__}:{exc}"
        done = B.finish(queue, job, owner=worker_id, artifacts=[], evidence={}, reason=reason)
        record.update(status=done.get("status"), reason=reason, evidence_ok=False,
                      duration_seconds=round(time.time() - started, 3))
        append_task_log(tasks_log, record)
        return record

    files = [str(item) for item in production["files"]]
    missing = [item for item in files if not Path(item).is_file()]
    expected_hashes = {item: _sha256(item) for item in files if Path(item).is_file()}
    record.update(files=len(files), missing=missing, expected_hashes=expected_hashes,
                  facts=production.get("facts"),
                  duration_seconds=round(time.time() - started, 3))
    if missing:
        reason = f"ARTIFACT_MISSING:{missing[:3]}"
        done = B.finish(queue, job, owner=worker_id, artifacts=files, evidence={},
                        reason=reason)
        record.update(status=done.get("status"), reason=reason, evidence_ok=False)
        append_task_log(tasks_log, record)
        return record

    root = Path(out_dir)
    qa_submission = B.submit(queue, production_id=production_id, scene_id=scene_id,
                             shot_id=shot_id, stage="qa",
                             objective=f"QA inspection: {objective}")
    record["qa_mission_id"] = qa_submission.get("mission_id")
    video = production.get("video")
    kind = str(production.get("kind") or "")
    if kind in {"budget", "analytics", "delivery", "rights"}:
        profile = kind
    elif video:
        profile = "single-shot"
    else:
        profile = "image"
    request = {"production_id": production_id, "mission_id": job["mission_id"],
               "artifacts": files, "expected_hashes": expected_hashes,
               "qa_worker": qa_worker, "producer_worker": worker_id,
               "video": video, "expects_voice": bool(expect_voice),
               "profile": profile,
               "budget_cap": ((production.get("facts") or {}).get("episode_cap")
                              if kind == "budget" else None),
               "queue_db": str(db_path),
               "qa_mission_id": qa_submission.get("mission_id"),
               "candidate_path": str(root / "qa-evidence.candidate.json"),
               "expected_seconds": production.get("expected_seconds")
               or round(frames / max(1, fps), 3)}
    request_path = root / "qa-request.json"
    request_path.write_text(json.dumps(request, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    evidence_path = root / "qa-evidence.json"
    env = dict(os.environ)
    package_root = str(Path(__file__).resolve().parents[1])
    if env.get("PYTHONPATH"):
        env["PYTHONPATH"] = package_root + os.pathsep + env["PYTHONPATH"]
    else:
        env["PYTHONPATH"] = package_root
    try:
        proc = subprocess.run(
            [sys.executable, str(QA_WORKER_SCRIPT), str(request_path),
             str(evidence_path)], capture_output=True, text=True,
            timeout=timeout, env=env)
    except (subprocess.TimeoutExpired, OSError) as exc:
        # Never strand a production lease in RUNNING when QA cannot return.
        # Fail through the existing queue API, not direct SQLite mutations.
        reason = f"QA_PROCESS_FAILED:{type(exc).__name__}"
        done = B.finish(queue, job, owner=worker_id, artifacts=files,
                        evidence={}, reason=reason)
        record.update(status=done.get("status"), reason=reason,
                      evidence_ok=False,
                      qa={"exit_code": None, "error": reason})
        append_task_log(tasks_log, record)
        return record
    record["qa"] = {"exit_code": proc.returncode, "stdout": proc.stdout.strip()[:800],
                    "stderr": proc.stderr.strip()[-800:]}
    evidence: dict = {}
    if evidence_path.is_file():
        try:
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            record["qa"]["parse_error"] = str(exc)
    record["qa_pid"] = (evidence.get("qa_process") or {}).get("pid")
    record["qa_passed"] = evidence.get("qa_passed")
    record["qa_valid"] = evidence.get("valid")
    record["failed_checks"] = evidence.get("failed_checks")
    record["problems"] = evidence.get("problems")
    qa_claim = evidence.get("qa_claim") or {}
    lead = qa_claim.get("lead") or {}
    record["qa_claim"] = {"mission_id": qa_claim.get("mission_id"),
                          "claim": qa_claim.get("claim"),
                          "status": qa_claim.get("status"),
                          "lead_valid": lead.get("valid"),
                          "lead_pid": lead.get("pid")}
    if qa_claim.get("mission_id"):
        record["qa_mission_state"] = B.read_state(queue, qa_claim["mission_id"])
    done = B.finish(queue, job, owner=worker_id, artifacts=files, evidence=evidence,
                    reason="QA_REJECTED")
    record.update(status=done.get("status"), evidence_ok=done.get("evidence_ok"))
    append_task_log(tasks_log, record)
    return record

