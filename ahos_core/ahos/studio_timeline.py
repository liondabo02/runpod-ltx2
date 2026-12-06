"""Frame-accurate offline timeline for the EXISTING rig2d/rig_render engine.

Voiced shots keep their real frames; gaps use subtle TEST_ONLY idle motion.
No modern ffmpeg filters, second TTS, release authorization or parallel queue.
Only a technical 2D fallback: not a claim of professional character fidelity.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
from pathlib import Path


class TimelineError(ValueError):
    pass


def _frame_index(seconds: float, fps: int) -> int:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise TimelineError("TIMELINE_SECONDS_INVALID")
    if not math.isfinite(seconds) or seconds < 0:
        raise TimelineError("TIMELINE_SECONDS_INVALID")
    return round(seconds * fps)


def _idle_cycle(root: Path, character: str, fps: int) -> list[Path]:
    """Draw actual low-amplitude idle movement for unvoiced intervals."""
    from . import rig_render as RR
    rig, layers = RR.test_puppet(character, scale=1.25)
    folder = root / ("idle-" + hashlib.sha256(character.encode()).hexdigest()[:14])
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i in range(fps):
        t = i / fps
        rig.set("mouth", 0.0)
        rig.set("torso", 1.4 * math.sin(2 * math.pi * t))
        rig.set("head", 1.9 * math.sin(2 * math.pi * t))
        blink = 1.0 if i == 0 else 0.0
        rig.set("eye.blink.L", blink)
        rig.set("eye.blink.R", blink)
        image = folder / f"idle-{i:03}.png"
        RR.render_frame(rig, layers, size=(320, 400)).save(image)
        out.append(image)
    return out


def _link_or_copy(source: Path, target: Path) -> None:
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def compose_timed_frames(*, shots: list[dict], shot_roots: list[str | Path],
                         out_dir: str | Path, fps: int = 24,
                         check=None) -> dict:
    """Place produced speaking frames at specified global offsets.

    source_frames and time offsets are mandatory; silent gaps are real idle
    frames of the corresponding existing 2D character. Never silently trim
    voiced frames, overlap voices or shrink the full episode timeline.
    """
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 60:
        raise TimelineError("TIMELINE_FPS_INVALID")
    if not shots or len(shots) != len(shot_roots) or len(shots) > 200:
        raise TimelineError("TIMELINE_SHOTS_INVALID")
    targets = {s.get("episode_duration_seconds") for s in shots}
    if len(targets) != 1:
        raise TimelineError("TIMELINE_TARGET_MISMATCH")
    target_seconds = targets.pop()
    total_frames = _frame_index(target_seconds, fps)
    if not 1 <= total_frames <= 72000:
        raise TimelineError("TIMELINE_TARGET_INVALID")
    if abs(total_frames / fps - float(target_seconds)) > 1 / fps:
        raise TimelineError("TIMELINE_TARGET_UNREPRESENTABLE")

    slots: list[Path | None] = [None] * total_frames
    occupants: list[str | None] = [None] * total_frames
    character_by_frame: list[str | None] = [None] * total_frames
    last_start = -1
    spoken = 0
    for shot, source_root in zip(shots, shot_roots):
        character = str(shot.get("character_id") or "").strip()
        if not character:
            raise TimelineError("TIMELINE_CHARACTER_MISSING")
        start = _frame_index(shot.get("start_seconds"), fps)
        duration = shot.get("voice_duration_seconds")
        seconds = _frame_index(duration, fps)
        if seconds < 1:
            raise TimelineError("TIMELINE_VOICE_TOO_SHORT")
        if start < last_start:
            raise TimelineError("TIMELINE_SHOT_ORDER_INVALID")
        last_start = start
        frames = sorted((Path(source_root) / "frames").glob("mouth-*.png"))
        if not frames:
            raise TimelineError("TIMELINE_SPEECH_FRAMES_MISSING")
        if abs(len(frames) - seconds) > 1:
            raise TimelineError("TIMELINE_VOICE_FRAME_LENGTH_MISMATCH")
        if start + len(frames) > total_frames:
            raise TimelineError("TIMELINE_SPEECH_EXCEEDS_TARGET")
        for idx, source in enumerate(frames):
            pos = start + idx
            if slots[pos] is not None:
                raise TimelineError("TIMELINE_SPEECH_OVERLAP")
            slots[pos] = source
            occupants[pos] = "speech"
            character_by_frame[pos] = character
        spoken += len(frames)

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    frames_root = root / "timeline-frames"
    frames_root.mkdir(parents=True, exist_ok=True)
    idle_cache: dict[str, list[Path]] = {}
    timeline_files = []
    fill_character = str(shots[0]["character_id"])
    idle = 0
    for pos, source in enumerate(slots):
        if check is not None and pos % max(1, fps) == 0:
            check()
        if source is not None:
            fill_character = str(character_by_frame[pos])
        else:
            cycle = idle_cache.get(fill_character)
            if cycle is None:
                cycle = _idle_cycle(root, fill_character, fps)
                idle_cache[fill_character] = cycle
            source = cycle[pos % len(cycle)]
            idle += 1
        dest = frames_root / f"frame-{pos:03d}.png"
        if dest.exists():
            raise TimelineError("TIMELINE_OUTPUT_EXISTS")
        _link_or_copy(source, dest)
        timeline_files.append(str(dest))
    report = {
        "schema": "studio-timeline/1",
        "target_seconds": float(target_seconds), "fps": fps,
        "frames": len(timeline_files), "speaking_frames": spoken,
        "idle_motion_frames": idle, "test_only_character_puppet": True,
        "commercial_release_approved": False,
        "speech_segments": len(shots),
        "sources": [str(Path(p)) for p in shot_roots],
    }
    (root / "timeline-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"files": timeline_files, "report": report}
