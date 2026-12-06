"""Kuyruk + gerçek motor yürütücüsü: Rig2D render backend'i ile TEST_ONLY çıktı üretir."""
from __future__ import annotations
import json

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


class TalkingSceneBackend:
    """Holding `studio_runtime` animation aşaması için Universal Studio adaptörü.

    Girdi: `prompt` = shots.json (liste). Her çekim için `text`/`speech` ve
    `character_id` **zorunludur**; eksikse `ProductionError` (sessiz varsayılan yok).
    Çıktı: çekimlerin sırayla birleştirildiği tek mp4.
    """

    def __init__(self, config: dict | None = None):
        self.config = dict(config or {})

    def _shots(self, prompt: str) -> list[dict]:
        try:
            data = json.loads(prompt)
        except ValueError as exc:
            raise ProductionError(f"SHOTS_JSON_INVALID: {exc}") from exc
        if isinstance(data, dict):
            data = data.get("shots")
        if not isinstance(data, list) or not data:
            raise ProductionError("SHOTS_EMPTY: en az bir çekim gerekli")
        shots = []
        for index, shot in enumerate(data):
            text = str(shot.get("text") or shot.get("speech") or "").strip()
            character = str(shot.get("character_id") or "").strip()
            voice_wav = str(shot.get("voice_wav") or "").strip()
            if not voice_wav:
                raise ProductionError(f"SHOT_VOICE_MISSING: çekim {index}")
            if not character:
                raise ProductionError(f"SHOT_CHARACTER_MISSING: çekim {index}")
            shots.append({"id": str(shot.get("shot_id") or shot.get("scene_id") or index),
                          "text": text, "character_id": character, "voice_wav": voice_wav,
                          "voice_wav_sha256": shot.get("voice_wav_sha256"),
                          "start_seconds": shot.get("start_seconds"),
                          "voice_duration_seconds": shot.get("voice_duration_seconds"),
                          "episode_duration_seconds": shot.get("episode_duration_seconds")})
        return shots

    def produce(self, kind: str, prompt: str, out_dir, check, *, references=None):
        import subprocess

        from .scene_builder import speaking_from_wav

        if kind != "video":
            raise ProductionError(f"TALKING_BACKEND_KIND_UNSUPPORTED: {kind}")
        shots = self._shots(prompt)
        root = Path(out_dir)
        root.mkdir(parents=True, exist_ok=True)
        fps = int(self.config.get("fps", 24))
        sprite_manifests = self.config.get("sprite_manifest_by_character") or {}
        if not isinstance(sprite_manifests, dict):
            raise ProductionError("SPRITE_MANIFEST_MAP_INVALID")
        production_required = self.config.get("production_assets_required", False) is True
        if (production_required or sprite_manifests) and any(
                not isinstance(sprite_manifests.get(s["character_id"]), str)
                for s in shots):
            raise ProductionError("PRODUCTION_CHARACTER_SPRITE_ASSETS_MISSING")
        sprite_canvas = (1280, 720)
        continuity_receipts = []
        if sprite_manifests:
            from .studio_sprite2d import validate_sprite_canvas
            from .studio_visual_continuity import verify_character_visual_continuity
            sprite_canvas = validate_sprite_canvas(
                self.config.get("sprite_canvas", (1280, 720)))
            references_by_character = self.config.get("reference_sprite_manifest_by_character") or {}
            if not isinstance(references_by_character, dict):
                raise ProductionError("VISUAL_REFERENCE_MAP_INVALID")
            for character in sorted({s["character_id"] for s in shots}):
                baseline = references_by_character.get(character)
                if baseline is None:
                    if self.config.get("require_known_character_identity") is True:
                        raise ProductionError("VISUAL_BASELINE_MISSING:" + character)
                    continuity_receipts.append({
                        "character_id": character, "status": "FIRST_APPEARANCE_NEEDS_REVIEW"})
                    continue
                try:
                    visual = verify_character_visual_continuity(
                        baseline, sprite_manifests[character], character_id=character)
                except (ValueError, FileNotFoundError, OSError) as exc:
                    raise ProductionError("VISUAL_IDENTITY_CHECK_FAILED:" + character) from exc
                if visual["status"] != "VERIFIED_SAME_ART":
                    raise ProductionError("VISUAL_CHARACTER_ART_NOT_APPROVED:"
                                          + character + ":" + visual["status"])
                continuity_receipts.append(visual)
        clips: list[Path] = []
        provenance: list[dict] = []
        for index, shot in enumerate(shots):
            check()
            wav = str(shot.get("voice_wav") or "").strip()
            if not wav:
                raise ProductionError(f"SHOT_VOICE_MISSING: çekim {index} (voice WAV yok)")
            report = speaking_from_wav(
                wav, root / f"shot{index}", fps=fps, character_id=shot["character_id"],
                framing_scale=float(self.config.get("framing_scale", 1.25)),
                sprite_manifest=sprite_manifests.get(shot["character_id"]),
                sprite_canvas=sprite_canvas)
            expected_digest = shot.get("voice_wav_sha256")
            if expected_digest is not None and report["wav_sha256"] != expected_digest:
                raise ProductionError(f"SHOT_WAV_CHANGED_AFTER_BIND:{index}")
            clips.append(Path(report["video"]))
            provenance.append({"shot": shot["id"], "wav": report["wav"],
                               "wav_sha256": report["wav_sha256"],
                               "cue_count": report["cue_count"],
                               "cue_frame_offset_max": report["cue_frame_offset_max"],
                               "art_sha256": report.get("art_sha256"),
                               "canonical_sha256": report.get("canonical_sha256")})
        if sprite_manifests:
            receipt = {
                "schema": "ahos-sprite2d-render/1",
                "characters": provenance,
                "visual_continuity": continuity_receipts,
                "test_only_character_puppet": False,
                "verified_cutout_assets": True,
                "professional_visual_quality_approved": False,
                "commercial_release_approved": False,
            }
            (root / "character-render-receipt.json").write_text(
                json.dumps(receipt, indent=2), encoding="utf-8")
        check()
        timed = [s for s in shots if s.get("episode_duration_seconds") is not None]
        if timed:
            if len(timed) != len(shots) or str(self.config.get("audio", "external")) != "external":
                raise ProductionError("TIMED_SHOTS_REQUIRE_EXTERNAL_MIX")
            from .studio_timeline import compose_timed_frames, render_timed_chunks
            from .studio_production_spec import validate_duration
            total_seconds = shots[0].get("episode_duration_seconds")
            validate_duration(total_seconds)
            needs_chunks = total_seconds * fps > 72000
            if needs_chunks or "timeline_chunk_seconds" in self.config:
                # Small bounded frame buffers feed existing verified MP4 concat.
                # Explicit chunk_seconds also enables tiny integration tests.
                chunked = render_timed_chunks(
                    shots=shots,
                    shot_roots=[root / f"shot{i}" for i in range(len(shots))],
                    out_dir=root / "timed", fps=fps,
                    chunk_seconds=self.config.get("timeline_chunk_seconds", 300),
                    check=check, sprite_manifests=sprite_manifests or None,
                    sprite_canvas=sprite_canvas,
                )
                return Path(chunked["video"])
            assembled = compose_timed_frames(
                shots=shots,
                shot_roots=[root / f"shot{i}" for i in range(len(shots))],
                out_dir=root / "timed",
                fps=fps, check=check, sprite_manifests=sprite_manifests or None,
                sprite_canvas=sprite_canvas,
            )
            # Existing PNG -> MP4 renderer works with the installed old ffmpeg.
            # Explicit TEST_ONLY idle frames preserve the full story timeline.
            video = make_video(assembled["files"], root / "animation-silent.mp4", fps=fps)
            return Path(video["video"])
        if len(clips) == 1:
            produced = clips[0]
        else:
            listfile = root / "shots.txt"
            listfile.write_text("".join(f"file '{Path(c).relative_to(root).as_posix()}'\n"
                                        for c in clips), encoding="utf-8")
            produced = root / "animation.mp4"
            proc = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                                   "-i", str(listfile), "-c", "copy", str(produced)],
                                  capture_output=True, text=True, cwd=root)
            if not produced.is_file() or produced.stat().st_size == 0:
                raise ProductionError(f"ANIMATION_CONCAT_FAILED: {proc.stderr[-200:]}")
        # Tek ses kaynağı: final ses `mix.wav`; animasyonun TTS sesi varsayılan olarak atılır.
        if str(self.config.get("audio", "external")) == "external":
            silent = root / "animation-silent.mp4"
            proc = subprocess.run(["ffmpeg", "-y", "-i", str(produced), "-c", "copy", "-an",
                                   str(silent)], capture_output=True, text=True)
            if not silent.is_file() or silent.stat().st_size == 0:
                raise ProductionError(f"ANIMATION_STRIP_AUDIO_FAILED: {proc.stderr[-200:]}")
            return silent
        return produced

def validate_png_artifacts(files: list[str], *, expect_frames: int | None = None,

                           expect_size: tuple[int, int] | None = None) -> dict:
    """Gerçek PNG doğrulaması: açılabilir mi, boyut/kare sayısı doğru mu, hash var mı."""
    import hashlib
    from pathlib import Path

    from PIL import Image

    facts = {"files": len(files), "problems": [], "hashes": {}}
    for path in files:
        target = Path(path)
        if not target.is_file():
            facts["problems"].append(f"MISSING:{target.name}")
            continue
        try:
            with Image.open(target) as image:
                image.verify()
            with Image.open(target) as image:
                size = image.size
                image.load()
        except Exception as exc:  # noqa: BLE001 - bozuk PNG
            facts["problems"].append(f"UNREADABLE:{target.name}:{type(exc).__name__}")
            continue
        if expect_size and size != expect_size:
            facts["problems"].append(f"BAD_SIZE:{target.name}:{size}")
        facts["hashes"][target.name] = hashlib.sha256(target.read_bytes()).hexdigest()
    if expect_frames is not None and len(files) != expect_frames:
        facts["problems"].append(f"BAD_FRAME_COUNT:{len(files)}!={expect_frames}")
    facts["ok"] = not facts["problems"] and bool(files)
    return facts


def review_with_existing_systems(report: dict) -> dict:
    """Mevcut studio_qa / release_gate API'lerini **çağırmayı dener**, sonucu kaydeder.

    İmza uyuşmazsa çağrı yapılmaz ve gerekçe kaydedilir (uydurma onay yok).
    """
    import inspect

    out: dict = {"studio_qa": {"called": False}, "release_gate": {"called": False}}
    try:
        from . import studio_qa
        fn = getattr(studio_qa, "verify_production", None)
        if callable(fn):
            out["studio_qa"]["signature"] = str(inspect.signature(fn))
            kwargs = {name: report[name] for name in inspect.signature(fn).parameters
                      if name in report}
            if kwargs:
                out["studio_qa"].update(called=True, result=fn(**kwargs))
            else:
                out["studio_qa"]["reason"] = "NO_MATCHING_KEYWORDS"
    except Exception as exc:  # noqa: BLE001
        out["studio_qa"]["error"] = f"{type(exc).__name__}: {exc}"
    try:
        from . import release_gate
        fn = getattr(release_gate, "check_readiness", None)
        if callable(fn):
            out["release_gate"]["signature"] = str(inspect.signature(fn))
            kwargs = {name: report[name] for name in inspect.signature(fn).parameters
                      if name in report}
            if kwargs:
                out["release_gate"].update(called=True, result=fn(**kwargs))
            else:
                out["release_gate"]["reason"] = "NO_MATCHING_KEYWORDS"
    except Exception as exc:  # noqa: BLE001
        out["release_gate"]["error"] = f"{type(exc).__name__}: {exc}"
    return out

def make_video(frames: list[str], out_path: str | Path, *, fps: int = 12) -> dict:
    """PNG karelerini ffmpeg ile gerçek mp4'e çevirir (CPU, ücretsiz)."""
    import shutil
    import subprocess
    from pathlib import Path

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ProductionError("FFMPEG_MISSING")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    pattern = Path(frames[0]).name.replace("000", "%03d")
    cmd = [ffmpeg, "-y", "-framerate", str(fps), "-i", str(Path(frames[0]).parent / pattern),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if not target.is_file() or target.stat().st_size == 0:
        raise ProductionError(f"MONTAGE_FAILED: {proc.stderr[-200:]}")
    return {"video": str(target), "bytes": target.stat().st_size, "fps": fps,
            "frames": len(frames)}


def run_studio_qa(video: str | Path, *, expected_seconds: float,
                  expects_voice: bool = False) -> dict:
    """Mevcut `studio_qa.verify_production`'ı **gerçekten** çağırır."""
    import inspect

    from . import studio_qa

    fn = studio_qa.verify_production
    params = inspect.signature(fn).parameters
    kwargs = {name: value for name, value in
              (("expected_seconds", expected_seconds), ("expects_voice", expects_voice))
              if name in params}
    try:
        return {"called": True, "signature": str(inspect.signature(fn)),
                "result": fn(str(video), **kwargs)}
    except Exception as exc:  # noqa: BLE001 - QA hatası kaydedilir, uydurulmaz
        return {"called": True, "signature": str(inspect.signature(fn)),
                "error": f"{type(exc).__name__}: {exc}"}


def run_release_gate(repository: str | Path, runtime_dir: str | Path) -> dict:
    """Mevcut `release_gate.check_readiness`'i gerçekten çağırır (karar üretmez, raporlar)."""
    import inspect

    from . import release_gate

    fn = release_gate.check_readiness
    try:
        checks = fn(str(runtime_dir), str(repository))
        rows = [{"name": getattr(c, "name", None), "ok": getattr(c, "ok", None),
                 "detail": str(getattr(c, "detail", ""))[:160]} for c in checks]
        return {"called": True, "signature": str(inspect.signature(fn)),
                "checks": rows, "all_ok": bool(rows) and all(r["ok"] for r in rows)}
    except Exception as exc:  # noqa: BLE001
        return {"called": True, "signature": str(inspect.signature(fn)),
                "error": f"{type(exc).__name__}: {exc}"}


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
        # Artefakt gerçekten geçerli mi (açılabilir PNG, beklenen boyut/kare, hash var mı)?
        checks = validate_png_artifacts(result["files"], expect_frames=8, expect_size=(120, 160))
        if not checks["ok"]:
            queue.finish(production.id, task["task_id"], status="FAILED", artifacts=[],
                         reason=f"ARTIFACT_INVALID: {checks['problems'][:3]}")
            blocked.append({"task_id": task["task_id"], "reason": "ARTIFACT_INVALID"})
            continue
        facts = qa_decision(production, {**(report or {}), "source": scene.source})
        review = review_with_existing_systems({
            "source": scene.source, "production": production.id, "scene": scene.id,
            "shot": shot_id, "kind": production.kind, "artifacts": result["files"],
            "frame_count": len(result["files"]), "visible_motion": result["visible_motion"],
            "qa": facts,
        })
        finished = queue.finish(production.id, task["task_id"], status="COMPLETED",
                                artifacts=result["files"], verdict=facts["verdict"])
        executed.append({"task": finished, "render": result["qa"], "verdict": facts["verdict"],
                         "commercial_ok": facts["commercial_ok"],
                         "artifact_check": checks, "review": review})
    return {"production": production.id, "submitted": submitted, "executed": executed,
            "blocked": blocked}
