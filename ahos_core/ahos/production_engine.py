"""AHOS Production Engine çekirdeği: sözleşmeler + yönetmen + checkpoint + CLI.

Yeni kuyruk kurmaz; tek komutla pilot planı üretir, aşamaları checkpoint'ler ve
istenirse mevcut render hattını (tools/scene3d/pipeline_p4.py) çağırır.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RUNS = REPO / "artifacts" / "runs"
BLENDER_EXECUTABLE = Path(r"C:\actions-runner\_work\blender-4.5.16-windows-x64\blender.exe")
STAGES = ("script", "shotlist", "acting", "audio", "lipsync", "render", "edit", "qa", "evidence")
RUN_DIRECTORIES = ("scene", "profiles", "animation", "audio", "frames", "video", "qa", "evidence", "logs")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class EmotionState:
    name: str
    valence: float
    arousal: float
    intensity: float = 0.6

    def validate(self) -> list[str]:
        problems = []
        if not self.name.strip():
            problems.append("EMOTION_NAME_EMPTY")
        if not -1.0 <= self.valence <= 1.0:
            problems.append(f"VALENCE_RANGE:{self.valence}")
        if not 0.0 <= self.arousal <= 1.0:
            problems.append(f"AROUSAL_RANGE:{self.arousal}")
        if not 0.0 <= self.intensity <= 1.0:
            problems.append(f"INTENSITY_RANGE:{self.intensity}")
        return problems


@dataclass(frozen=True)
class GestureCue:
    at_s: float
    kind: str
    duration_s: float = 0.8
    amplitude: float = 1.0

    def validate(self) -> list[str]:
        problems = []
        if self.at_s < 0:
            problems.append("GESTURE_NEGATIVE_TIME")
        if self.kind not in {"wave", "point", "nod", "shrug", "step", "reach"}:
            problems.append(f"GESTURE_UNKNOWN:{self.kind}")
        if self.duration_s <= 0:
            problems.append("GESTURE_DURATION_INVALID")
        return problems


@dataclass(frozen=True)
class GazeCue:
    at_s: float
    target: str
    hold_s: float = 1.0

    def validate(self) -> list[str]:
        return ["GAZE_NEGATIVE_TIME"] if self.at_s < 0 else (
            ["GAZE_TARGET_EMPTY"] if not self.target.strip() else [])


@dataclass(frozen=True)
class ExpressionCue:
    at_s: float
    shape_keys: dict
    duration_s: float = 0.6

    def validate(self) -> list[str]:
        problems = []
        allowed = {"blink.L", "blink.R", "smile", "mouth_open", "brow_up"}
        for name, value in self.shape_keys.items():
            if name not in allowed:
                problems.append(f"EXPRESSION_KEY_UNKNOWN:{name}")
            if not 0.0 <= float(value) <= 1.0:
                problems.append(f"EXPRESSION_VALUE_RANGE:{name}")
        if self.at_s < 0:
            problems.append("EXPRESSION_NEGATIVE_TIME")
        return problems


@dataclass(frozen=True)
class DialogueLine:
    speaker: str
    text: str
    at_s: float
    emotion: EmotionState
    words_per_second: float = 2.6

    def duration(self) -> float:
        return round(max(1.0, len(self.text.split()) / max(0.5, self.words_per_second)), 2)

    def validate(self) -> list[str]:
        problems = list(self.emotion.validate())
        if not self.speaker.strip():
            problems.append("DIALOGUE_SPEAKER_EMPTY")
        if len(self.text.split()) < 2:
            problems.append("DIALOGUE_TOO_SHORT")
        if self.at_s < 0:
            problems.append("DIALOGUE_NEGATIVE_TIME")
        return problems


@dataclass(frozen=True)
class CharacterState:
    character_id: str
    emotion: EmotionState
    gestures: tuple[GestureCue, ...] = ()
    gaze: tuple[GazeCue, ...] = ()
    expressions: tuple[ExpressionCue, ...] = ()
    outfit: str = "canonical"

    def validate(self) -> list[str]:
        problems = [f"{self.character_id}:{p}" for p in self.emotion.validate()]
        for cue in self.gestures:
            problems += [f"{self.character_id}:{p}" for p in cue.validate()]
        for cue in self.gaze:
            problems += [f"{self.character_id}:{p}" for p in cue.validate()]
        for cue in self.expressions:
            problems += [f"{self.character_id}:{p}" for p in cue.validate()]
        if not self.character_id.strip():
            problems.append("CHARACTER_ID_EMPTY")
        return problems


@dataclass(frozen=True)
class ActingPlan:
    characters: tuple[CharacterState, ...]
    dialogue: tuple[DialogueLine, ...]

    def validate(self) -> dict:
        problems: list[str] = []
        ids = [row.character_id for row in self.characters]
        if len(set(ids)) != len(ids):
            problems.append("DUPLICATE_CHARACTER")
        speakers = {row.speaker for row in self.dialogue}
        for speaker in speakers:
            if speaker not in ids:
                problems.append(f"SPEAKER_NOT_IN_CAST:{speaker}")
        for line in self.dialogue:
            problems.extend(line.validate())
        for state in self.characters:
            problems.extend(state.validate())
        return {"ok": not problems, "problems": problems,
                "total_s": round(sum(line.duration() for line in self.dialogue), 2)}


@dataclass(frozen=True)
class Shot:
    index: int
    kind: str
    subject: str
    start_s: float
    duration_s: float
    camera: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"index": self.index, "kind": self.kind, "subject": self.subject,
                "start_s": self.start_s, "duration_s": self.duration_s,
                "camera": dict(self.camera)}


SHOT_CAMERA = {
    "wide": {"lens": 42, "height": 1.75, "distance": 5.4, "framing": "two-shot"},
    "medium": {"lens": 62, "height": 1.35, "distance": 2.25, "framing": "bust"},
    "close": {"lens": 85, "height": 1.45, "distance": 1.1, "framing": "face"},
    "reaction": {"lens": 62, "height": 1.4, "distance": 2.0, "framing": "listener"},
}


def build_shotlist(plan: ActingPlan, *, established: bool = True) -> list[Shot]:
    """Konuşana göre kadraj seçer; rastgele kesme yok."""
    shots: list[Shot] = []
    index = 0
    cursor = 0.0
    cast = [row.character_id for row in plan.characters]
    if established and cast:
        shots.append(Shot(0, "establishing", cast[0], 0.0, 2.0,
                          dict(SHOT_CAMERA["wide"], role="establishing")))
        index, cursor = 1, 2.0
    for line in plan.dialogue:
        duration = line.duration()
        shots.append(Shot(index, "dialogue", line.speaker, round(cursor, 2),
                          duration, dict(SHOT_CAMERA["medium"], role="speaker")))
        index += 1
        cursor += duration
        listeners = [cid for cid in cast if cid != line.speaker]
        if listeners:
            shots.append(Shot(index, "reaction", listeners[0], round(cursor, 2),
                              1.2, dict(SHOT_CAMERA["reaction"], role="listener")))
            index += 1
            cursor += 1.2
    return shots


def shotlist_problems(shots: list[Shot], *, cast: list[str]) -> list[str]:
    problems: list[str] = []
    if not shots:
        return ["SHOTLIST_EMPTY"]
    expected = 0.0
    for shot in shots:
        if abs(shot.start_s - expected) > 0.01:
            problems.append(f"SHOT_GAP:{shot.index}")
        if shot.duration_s <= 0.5:
            problems.append(f"SHOT_TOO_SHORT:{shot.index}")
        if shot.subject not in cast:
            problems.append(f"SHOT_SUBJECT_UNKNOWN:{shot.subject}")
        expected = round(shot.start_s + shot.duration_s, 2)
    return problems


class RunStore:
    """Checkpoint: benzersiz run_id, atomik durum yazımı, resume."""

    def __init__(self, run_id: str | None = None, root: Path | None = None):
        self.run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", self.run_id):
            raise ValueError(f"RUN_ID_INVALID:{self.run_id}")
        base = (root if root is not None else RUNS).resolve()
        self.root = (base / self.run_id).resolve()
        if self.root.parent != base:
            raise ValueError("RUN_PATH_OUTSIDE_ROOT")
        self.root.mkdir(parents=True, exist_ok=True)
        for name in RUN_DIRECTORIES:
            (self.root / name).mkdir(exist_ok=True)
        self.state_path = self.root / "run.json"

    def load(self) -> dict:
        if self.state_path.is_file():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        state = {"run_id": self.run_id, "created_at": _now(), "stages": {},
                 "artifacts": {}}
        for stage in STAGES:
            state["stages"][stage] = {"status": "PENDING"}
        self.save(state)
        return state

    def save(self, state: dict) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.state_path)

    def mark(self, stage: str, status: str, **facts) -> dict:
        if stage not in STAGES:
            raise ValueError(f"STAGE_UNKNOWN:{stage}")
        if status not in {"PENDING", "RUNNING", "COMPLETED", "FAILED", "BLOCKED"}:
            raise ValueError(f"STATUS_INVALID:{status}")
        state = self.load()
        state["stages"][stage] = dict(facts, status=status, at=_now())
        self.save(state)
        return state

    def resume_stage(self) -> str:
        """İlk tamamlanmamış aşamayı döndürür."""
        state = self.load()
        for stage in STAGES:
            if state["stages"].get(stage, {}).get("status") != "COMPLETED":
                return stage
        return "evidence"

    def artifact(self, name: str, path: Path) -> None:
        state = self.load()
        state["artifacts"][name] = {
            "path": str(path),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
            "bytes": path.stat().st_size if path.is_file() else 0}
        self.save(state)

    def artifact_valid(self, name: str) -> bool:
        """Only a file matching its recorded digest is a resumable checkpoint."""
        row = self.load().get("artifacts", {}).get(name, {})
        path = Path(str(row.get("path") or ""))
        expected = row.get("sha256")
        return bool(expected and path.is_file()
                    and hashlib.sha256(path.read_bytes()).hexdigest() == expected)


def probe_media(video: Path) -> dict:
    """FFprobe-backed release gate; do not infer codecs/duration from file names."""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels,duration,start_time",
             "-of", "json", str(video)], capture_output=True, text=True, timeout=60)
        payload = json.loads(proc.stdout) if proc.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"ok": False, "reason": "FFPROBE_FAILED"}
    streams = {row.get("codec_type"): row for row in payload.get("streams", []) if isinstance(row, dict)}
    try:
        duration = float(payload["format"]["duration"])
        video_stream, audio_stream = streams["video"], streams["audio"]
        width, height = int(video_stream["width"]), int(video_stream["height"])
        channels = int(audio_stream["channels"])
    except (KeyError, TypeError, ValueError):
        return {"ok": False, "reason": "FFPROBE_CONTRACT_INVALID", "raw": payload}
    if duration <= 0 or width <= 0 or height <= 0 or channels <= 0:
        return {"ok": False, "reason": "FFPROBE_MEDIA_INVALID", "raw": payload}
    def seconds(stream: dict, key: str) -> float | None:
        try:
            value = float(stream[key])
        except (KeyError, TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None

    return {"ok": True, "duration_s": duration, "bytes": int(payload["format"].get("size") or 0),
            "video": {**{key: video_stream.get(key) for key in
                         ("codec_name", "width", "height", "r_frame_rate")},
                      "duration_s": seconds(video_stream, "duration"),
                      "start_s": seconds(video_stream, "start_time")},
            "audio": {**{key: audio_stream.get(key) for key in
                         ("codec_name", "sample_rate", "channels")},
                      "duration_s": seconds(audio_stream, "duration"),
                      "start_s": seconds(audio_stream, "start_time")}}


def default_plan(episode: str, characters: list[str]) -> ActingPlan:
    """Pilot için gerçekçi, deterministik bir oyunculuk planı üretir."""
    lead = characters[0]
    other = characters[1] if len(characters) > 1 else characters[0]
    calm = EmotionState("curious", 0.3, 0.45, 0.6)
    happy = EmotionState("joy", 0.8, 0.6, 0.7)
    opening = DialogueLine(other, "Buraya gel! Işıklar hâlâ yanıyor.", 2.0, happy)
    second_start = round(opening.at_s + opening.duration() + 1.2, 2)
    lines = (
        opening,
        DialogueLine(lead, "Geliyorum! Burası gerçekten çok ilginç.", second_start, calm),
    )
    states = (
        CharacterState(lead, calm,
                       gestures=(GestureCue(4.6, "wave", 0.9),),
                       gaze=(GazeCue(0.5, other, 3.5), GazeCue(4.4, other, 2.0)),
                       expressions=(ExpressionCue(4.5, {"mouth_open": 0.6}),)),
        CharacterState(other, happy,
                       gestures=(GestureCue(0.4, "wave", 1.0),),
                       gaze=(GazeCue(0.2, lead, 4.0),),
                       expressions=(ExpressionCue(0.3, {"smile": 0.8}),)),
    )
    return ActingPlan(characters=states, dialogue=lines)


def plan_to_dict(plan: ActingPlan) -> dict:
    return {"characters": [{"character_id": row.character_id,
                            "emotion": vars(row.emotion),
                            "gestures": [vars(cue) for cue in row.gestures],
                            "gaze": [vars(cue) for cue in row.gaze],
                            "expressions": [vars(cue) for cue in row.expressions],
                            "outfit": row.outfit} for row in plan.characters],
            "dialogue": [{"speaker": line.speaker, "text": line.text,
                          "at_s": line.at_s, "duration_s": line.duration(),
                          "emotion": line.emotion.name} for line in plan.dialogue]}


def _rig_preflight(store: RunStore, characters: list[str], env: dict) -> dict:
    """Inspect actual Blender assets and fail closed on missing speech controls."""
    if any(not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", cid) for cid in characters):
        return {"status": "BLOCKED", "reason": "CHARACTER_ID_INVALID"}
    legacy = Path(r"C:\actions-runner\_work\AHOS-CLINE-ART-P3\artifacts\character3d")
    defaults = {
        "aden": legacy / "aden-rig" / "built" / "aden-rigged.blend",
        "kaan": legacy / "kaan-rig" / "built" / "kaan-rigged.blend",
    }
    spec = env.get("AHOS_CHARACTER_BLENDS", "").strip()
    if spec:
        pairs = [part.partition("=") for part in spec.split(",")]
        if any(not sep or not cid.strip() or not path.strip() for cid, sep, path in pairs):
            return {"status": "BLOCKED", "reason": "CHARACTER_ASSET_MAPPING_INVALID"}
        assets = {cid.strip(): Path(path.strip()) for cid, _, path in pairs}
        if len(assets) != len(pairs) or list(assets) != characters:
            return {"status": "BLOCKED", "reason": "CHARACTER_ASSET_MAPPING_MISMATCH"}
    else:
        if characters != list(defaults):
            return {"status": "BLOCKED", "reason": "CHARACTER_ASSET_MAPPING_REQUIRED"}
        assets = defaults
    if len(assets) != 2:
        return {"status": "BLOCKED", "reason": "TWO_CHARACTER_PILOT_ONLY"}
    tool = REPO / "tools" / "scene3d" / "rig_analyzer_blender.py"
    explicit = env.get("AHOS_BLENDER_EXE", "").strip()
    if explicit:
        blender = Path(explicit).expanduser().resolve()
        if not blender.is_file():
            return {"status": "BLOCKED", "reason": "BLENDER_EXECUTABLE_INVALID"}
    elif BLENDER_EXECUTABLE.is_file():
        blender = BLENDER_EXECUTABLE
    else:
        candidate = shutil.which("blender", path=env.get("PATH"))
        if not candidate:
            return {"status": "BLOCKED", "reason": "BLENDER_EXECUTABLE_MISSING"}
        blender = Path(candidate).resolve()
    if not tool.is_file():
        return {"status": "BLOCKED", "reason": "RIG_ANALYZER_MISSING"}
    target = store.root / "profiles"
    target.mkdir(parents=True, exist_ok=True)
    results = {}
    for cid, asset in assets.items():
        if not asset.is_file():
            return {"status": "BLOCKED", "reason": "CHARACTER_ASSET_MISSING", "character_id": cid}
        out = target / (cid + ".json")
        command = [str(blender), "-b", str(asset), "--factory-startup", "--python",
                   str(tool), "--", str(out), cid]
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"status": "BLOCKED", "reason": "RIG_ANALYZER_UNAVAILABLE",
                    "character_id": cid, "detail": str(exc)[:300]}
        if proc.returncode != 0 or not out.is_file():
            return {"status": "BLOCKED", "reason": "RIG_ANALYSIS_FAILED",
                    "character_id": cid, "returncode": proc.returncode,
                    "detail": (proc.stderr or proc.stdout)[-300:]}
        try:
            report = json.loads(out.read_text(encoding="utf-8"))
            speech = report["analysis"]["capabilities"]["speech"]
        except (KeyError, ValueError, TypeError) as exc:
            return {"status": "BLOCKED", "reason": "RIG_ANALYSIS_INVALID",
                    "character_id": cid, "detail": str(exc)[:300]}
        store.artifact("rig-profile-" + cid, out)
        results[cid] = {"status": report.get("status"), "speech": speech,
                        "unmapped_bones": len(report.get("unmapped_bones", []))}
        if not speech:
            return {"status": "BLOCKED", "reason": "SPEECH_CAPABILITY_MISSING",
                    "character_id": cid, "rigs": results}
    return {"status": "READY", "rigs": results, "blender": str(blender)}


def compare_render_to_shotlist(planned: list[Shot], manifest: dict) -> dict:
    """Prevent reporting a static two-shot renderer as a dynamic shot director."""
    actual = manifest.get("shots") if isinstance(manifest, dict) else None
    if not isinstance(actual, list) or not actual:
        return {"status": "UNVERIFIED", "reason": "RENDER_SHOT_MANIFEST_MISSING",
                "planned_shots": len(planned), "rendered_shots": None}
    valid = all(isinstance(item, dict) and isinstance(item.get("start"), int)
                and isinstance(item.get("end"), int) and item["end"] >= item["start"]
                for item in actual)
    if not valid:
        return {"status": "UNVERIFIED", "reason": "RENDER_SHOT_MANIFEST_INVALID",
                "planned_shots": len(planned), "rendered_shots": len(actual)}
    expected_frames = sum(item["end"] - item["start"] + 1 for item in actual)
    if len(actual) != len(planned):
        return {"status": "FAIL", "reason": "SHOTLIST_RENDER_COUNT_MISMATCH",
                "planned_shots": len(planned), "rendered_shots": len(actual),
                "rendered_frames": expected_frames}
    if any(item.get("kind") != shot.kind or item.get("subject") != shot.subject
           for item, shot in zip(actual, planned)):
        return {"status": "UNVERIFIED", "reason": "RENDER_SHOT_IDENTITY_UNVERIFIED",
                "planned_shots": len(planned), "rendered_shots": len(actual),
                "rendered_frames": expected_frames}
    return {"status": "PASS", "planned_shots": len(planned),
            "rendered_shots": len(actual), "rendered_frames": expected_frames}


def run_pipeline(episode: str, characters: list[str], *, quality: str = "preview",
                 render: bool = False, run_id: str | None = None,
                 root: Path | None = None) -> dict:
    store = RunStore(run_id, root)
    plan = default_plan(episode, characters)
    check = plan.validate()
    script_path = store.root / "script.json"
    script_path.write_text(json.dumps(plan_to_dict(plan), ensure_ascii=False, indent=2),
                           encoding="utf-8")
    if not check["ok"]:
        store.mark("script", "FAILED", problems=check["problems"])
        return {"run_id": store.run_id, "status": "FAILED",
                "stage": "script", "problems": check["problems"]}
    store.mark("script", "COMPLETED", lines=len(plan.dialogue))
    store.artifact("script", script_path)

    shots = build_shotlist(plan)
    problems = shotlist_problems(shots, cast=[row.character_id for row in plan.characters])
    shotlist_path = store.root / "shotlist.json"
    shotlist_path.write_text(json.dumps(
        {"episode": episode, "quality": quality,
         "shots": [shot.to_dict() for shot in shots], "problems": problems},
        ensure_ascii=False, indent=2), encoding="utf-8")
    store.artifact("shotlist", shotlist_path)
    if problems:
        store.mark("shotlist", "FAILED", problems=problems)
        return {"run_id": store.run_id, "status": "FAILED", "stage": "shotlist",
                "problems": problems}
    from .timeline_contract import make_timeline, voice_map

    try:
        timeline = make_timeline([shot.to_dict() for shot in shots],
                                 plan_to_dict(plan)["dialogue"])
    except ValueError as exc:
        store.mark("shotlist", "FAILED", reason=str(exc))
        return {"run_id": store.run_id, "status": "FAILED", "stage": "shotlist",
                "problems": [str(exc)]}
    timeline_path = store.root / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    store.artifact("timeline", timeline_path)
    if timeline["status"] != "CONSISTENT":
        store.mark("shotlist", "FAILED", reason="TIMELINE_SCRIPT_DRIFT",
                   mismatched_lines=timeline["mismatched_script_line_indices"])
        return {"run_id": store.run_id, "status": "FAILED", "stage": "shotlist",
                "problems": ["TIMELINE_SCRIPT_DRIFT"]}
    store.mark("shotlist", "COMPLETED", shots=len(shots),
               timeline_frames=timeline["total_frames"], fps=timeline["fps"])

    acting = {"gestures": sum(len(row.gestures) for row in plan.characters),
              "expressions": sum(len(row.expressions) for row in plan.characters),
              "gaze": sum(len(row.gaze) for row in plan.characters)}
    store.mark("acting", "COMPLETED", **acting)
    if not render:
        store.mark("audio", "PENDING", reason="TTS aşaması mevcut pipeline'da")
        store.mark("lipsync", "PENDING", reason="qa_p5 ile ölçülür")
        store.mark("render", "PENDING", reason="--render verilmedi")
        return {"run_id": store.run_id, "status": "PLAN_READY",
                "stages": store.load()["stages"], "shotlist": str(shotlist_path),
                "script": str(script_path)}

    pipeline = REPO / "tools" / "scene3d" / "pipeline_p4.py"
    if not pipeline.is_file():
        store.mark("render", "BLOCKED", reason="PIPELINE_MISSING")
        return {"run_id": store.run_id, "status": "BLOCKED", "stage": "render"}
    scene_dir = store.root / "scene"
    scene_dir.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    asset_spec = env.get("AHOS_CHARACTER_BLENDS", "").strip()
    if asset_spec:
        requested = [part.partition("=")[0].strip() for part in asset_spec.split(",")]
        if requested != characters or len(characters) != 2:
            store.mark("render", "BLOCKED", reason="CHARACTER_ASSET_MAPPING_MISMATCH")
            return {"run_id": store.run_id, "status": "BLOCKED", "stage": "render"}
    elif characters != ["aden", "kaan"]:
        store.mark("render", "BLOCKED", reason="CHARACTER_ASSET_MAPPING_REQUIRED")
        return {"run_id": store.run_id, "status": "BLOCKED", "stage": "render"}
    if len(characters) != 2:
        store.mark("render", "BLOCKED", reason="TWO_CHARACTER_PILOT_ONLY")
        return {"run_id": store.run_id, "status": "BLOCKED", "stage": "render"}
    preflight = _rig_preflight(store, characters, env)
    if preflight["status"] != "READY":
        store.mark("render", "BLOCKED", **{key: value for key, value in preflight.items()
                                          if key != "status"})
        return {"run_id": store.run_id, "status": "BLOCKED", "stage": "render",
                "reason": preflight["reason"]}
    store.mark("acting", "COMPLETED", **acting, rig_preflight=preflight["rigs"])
    voices = ("tr-TR-EmelNeural", "tr-TR-AhmetNeural")
    dialogue = voice_map(timeline, {characters[0]: voices[0], characters[1]: voices[1]})
    dialogue_path = store.root / "dialogue.json"
    dialogue_path.write_text(json.dumps(dialogue, ensure_ascii=False, indent=2), encoding="utf-8")
    store.artifact("dialogue", dialogue_path)
    env["AHOS_DIALOGUE_JSON"] = str(dialogue_path)
    env["AHOS_TIMELINE_JSON"] = str(timeline_path)
    if preflight.get("blender"):
        env["AHOS_BLENDER_EXE"] = preflight["blender"]
    log_path = store.root / "logs" / "render.log"
    video = scene_dir / "scene-p4.mp4"
    if store.artifact_valid("video"):
        media = probe_media(video)
        if not media["ok"]:
            store.mark("render", "FAILED", reason=media["reason"])
            return {"run_id": store.run_id, "status": "FAILED", "stage": "render"}
        store.mark("render", "COMPLETED", video=str(video), resumed=True, ffprobe=media)
    else:
        store.mark("render", "RUNNING", out_dir=str(scene_dir))
        proc = subprocess.run([sys.executable, str(pipeline), str(scene_dir)],
                              capture_output=True, text=True, timeout=3600, env=env)
        log_path.write_text((proc.stdout or "") + "\n" + (proc.stderr or ""),
                            encoding="utf-8")
        if proc.returncode != 0:
            store.mark("render", "FAILED", returncode=proc.returncode,
                       stderr=(proc.stderr or "")[-500:])
            return {"run_id": store.run_id, "status": "FAILED", "stage": "render",
                    "returncode": proc.returncode}
        if not video.is_file():
            store.mark("render", "FAILED", reason="VIDEO_MISSING")
            return {"run_id": store.run_id, "status": "FAILED", "stage": "render"}
        media = probe_media(video)
        if not media["ok"]:
            store.mark("render", "FAILED", reason=media["reason"])
            return {"run_id": store.run_id, "status": "FAILED", "stage": "render"}
        store.artifact("video", video)
        store.mark("render", "COMPLETED", video=str(video), resumed=False, ffprobe=media)
    export = store.root / "video" / "final.mp4"
    if not export.is_file() or hashlib.sha256(export.read_bytes()).hexdigest() != hashlib.sha256(video.read_bytes()).hexdigest():
        shutil.copy2(video, export)
    store.artifact("final-export", export)
    audio_path = scene_dir / "mix.wav"
    cues_path = scene_dir / "cues.json"
    rig_lipsync_path = scene_dir / "render" / "rig-lipsync.json"
    if audio_path.is_file() and cues_path.is_file():
        store.artifact("audio", audio_path)
        store.artifact("lipsync-cues", cues_path)
        if rig_lipsync_path.is_file():
            store.artifact("rig-lipsync", rig_lipsync_path)
        store.mark("audio", "COMPLETED", path=str(audio_path))
    else:
        store.mark("audio", "FAILED", reason="AUDIO_OR_CUES_MISSING")
    store.mark("edit", "COMPLETED", note="pipeline kendi montajını yapar")

    qa = {"status": "UNVERIFIED"}
    qa_script = REPO / "tools" / "scene3d" / "qa_p5.py"
    if qa_script.is_file():
        qa_run = subprocess.run(
            [sys.executable, "-c",
             "import json,sys;sys.path.insert(0, r'%s');import qa_p5 as Q;"
             "print(json.dumps(Q.run(r'%s'), ensure_ascii=False))"
             % (qa_script.parent, scene_dir)],
            capture_output=True, text=True, timeout=1800)
        if qa_run.returncode == 0 and qa_run.stdout.strip():
            try:
                qa = json.loads(qa_run.stdout.strip().splitlines()[-1])
            except ValueError:
                qa = {"status": "UNVERIFIED", "error": "QA_OUTPUT_INVALID"}
    manifest_path = scene_dir / "render" / "scene-manifest.json"
    try:
        render_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        render_manifest = {}
    shot_conformance = compare_render_to_shotlist(shots, render_manifest)
    from .timeline_contract import compare_render_timing

    # Probe the streams in the exported MP4, not the pre-encode WAV or the
    # container's overall duration. Either can conceal truncated/delayed AAC.
    timing_conformance = compare_render_timing(
        timeline, render_manifest,
        video_seconds=media["video"]["duration_s"],
        audio_seconds=media["audio"]["duration_s"],
    )
    if timing_conformance["status"] == "PASS":
        starts = (media["video"]["start_s"], media["audio"]["start_s"])
        if any(value is None for value in starts):
            timing_conformance = {"status": "UNVERIFIED", "reason": "MUXED_STREAM_START_MISSING"}
        elif max(abs(value) for value in starts) > 1 / timeline["fps"]:
            timing_conformance = {"status": "FAIL", "reason": "MUXED_STREAM_START_DRIFT",
                                  "video_start_s": starts[0], "audio_start_s": starts[1]}
    qa_status = qa.get("status", "UNVERIFIED")
    lip_states = {cid: row.get("lipsync", {}).get("status", "UNVERIFIED")
                  for cid, row in qa.get("characters", {}).items()}
    rig_lip_states = {cid: row.get("rig_lipsync", {}).get("status", "UNVERIFIED")
                      for cid, row in qa.get("characters", {}).items()}
    lips_pass = bool(lip_states) and all(state == "PASS" for state in lip_states.values())
    store.mark("lipsync", "COMPLETED" if lips_pass else "FAILED",
               character_statuses=lip_states, rig_character_statuses=rig_lip_states,
               verification="visual_proxy_secondary_rig_primary")
    audio_ok = audio_path.is_file() and cues_path.is_file()
    all_pass = (audio_ok and lips_pass and qa_status == "PASS"
                and shot_conformance["status"] == "PASS"
                and timing_conformance["status"] == "PASS")
    store.mark("qa", "COMPLETED" if all_pass else "FAILED",
               qa_status=qa_status, shot_conformance=shot_conformance,
               timing_conformance=timing_conformance)
    evidence = {"schema": "ahos.production-evidence.v1", "run_id": store.run_id,
                "video": str(video), "final_export": str(export),
                "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
                "ffprobe": media,
                "qa": qa, "shot_conformance": shot_conformance,
                "timing_conformance": timing_conformance,
                "rig_preflight": preflight, "stages": store.load()["stages"]}
    evidence_path = store.root / "evidence" / "evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    store.artifact("evidence", evidence_path)
    store.mark("evidence", "COMPLETED", path=str(evidence_path))
    status = "COMPLETED" if all_pass else "PARTIAL"
    return {"run_id": store.run_id, "status": status, "video": str(video),
            "evidence": str(evidence_path), "qa": qa.get("status"),
            "stages": store.load()["stages"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AHOS production CLI")
    parser.add_argument("--episode", required=True)
    parser.add_argument("--characters", default="aden,kaan")
    parser.add_argument("--quality", default="preview",
                        choices=["preview", "final"])
    parser.add_argument("--render", action="store_true")
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--root", default=None)
    args = parser.parse_args(argv)
    characters = [row.strip() for row in args.characters.split(",") if row.strip()]
    result = run_pipeline(args.episode, characters, quality=args.quality,
                          render=args.render, run_id=args.run_id,
                          root=Path(args.root) if args.root else None)
    summary = {key: result[key] for key in ("run_id", "status", "shotlist", "script",
                                            "stage", "problems", "reason", "video",
                                            "evidence", "qa") if key in result}
    print(json.dumps(summary, ensure_ascii=False))
    # A rendered video with failing QA is not a successful release.
    return 0 if result["status"] in {"PLAN_READY", "COMPLETED"} else 2 if result["status"] == "PARTIAL" else 1


if __name__ == "__main__":
    raise SystemExit(main())


