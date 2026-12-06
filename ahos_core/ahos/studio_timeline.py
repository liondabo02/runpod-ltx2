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


def _ordered_speech_frames(root: str | Path) -> list[Path]:
    """Numerically ordered sequential mouth frames, even after frame 999."""
    folder = Path(root) / "frames"
    indexed: list[tuple[int, Path]] = []
    for path in folder.glob("mouth-*.png"):
        number = path.stem.removeprefix("mouth-")
        if not number.isdigit():
            raise TimelineError("TIMELINE_SPEECH_FRAME_NAME_INVALID")
        indexed.append((int(number), path))
    indexed.sort(key=lambda pair: pair[0])
    return [path for _, path in indexed]


def _assert_frame_sequence(frames: list[Path]) -> None:
    if any(int(path.stem.removeprefix("mouth-")) != expected
           for expected, path in enumerate(frames)):
        raise TimelineError("TIMELINE_SPEECH_FRAME_SEQUENCE_INVALID")


def _idle_cycle(root: Path, character: str, fps: int,
                sprite_manifest: str | Path | None = None,
                sprite_canvas=(1280, 720)) -> list[Path]:
    """Draw idle motion with the SAME cutout assets as the speaking shot."""
    from . import rig_render as RR
    sprite = None
    if sprite_manifest is None:
        rig, layers = RR.test_puppet(character, scale=1.25)
    else:
        from .studio_sprite2d import load_sprite_character
        sprite = load_sprite_character(sprite_manifest, character_id=character)
        rig, layers = sprite.rig, list(sprite.layers)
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
        if sprite is None:
            frame = RR.render_frame(rig, layers, size=(320, 400))
        else:
            from .studio_sprite2d import render_sprite_frame
            frame = render_sprite_frame(sprite, size=sprite_canvas)
        frame.save(image)
        out.append(image)
    return out


def _link_or_copy(source: Path, target: Path) -> None:
    try:
        os.link(source, target)
    except OSError:
        shutil.copyfile(source, target)


def compose_timed_frames(*, shots: list[dict], shot_roots: list[str | Path],
                         out_dir: str | Path, fps: int = 24,
                         check=None, sprite_manifests: dict[str, str] | None = None,
                         sprite_canvas=(1280, 720)) -> dict:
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
        frames = _ordered_speech_frames(source_root)
        if not frames:
            raise TimelineError("TIMELINE_SPEECH_FRAMES_MISSING")
        if abs(len(frames) - seconds) > 1:
            raise TimelineError("TIMELINE_VOICE_FRAME_LENGTH_MISMATCH")
        _assert_frame_sequence(frames)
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
                selected = (sprite_manifests or {}).get(fill_character)
                if sprite_manifests is not None and not selected:
                    raise TimelineError("TIMELINE_CHARACTER_ART_MISSING")
                cycle = _idle_cycle(root, fill_character, fps, selected,
                                    sprite_canvas=sprite_canvas)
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
        "idle_motion_frames": idle,
        "test_only_character_puppet": sprite_manifests is None,
        "sprite_asset_backed": sprite_manifests is not None,
        "commercial_release_approved": False,
        "speech_segments": len(shots),
        "sources": [str(Path(p)) for p in shot_roots],
    }
    (root / "timeline-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"files": timeline_files, "report": report}


def render_timed_chunks(*, shots: list[dict], shot_roots: list[str | Path],
                        out_dir: str | Path, fps: int = 24, chunk_seconds: int = 300,
                        check=None, sprite_manifests: dict[str, str] | None = None,
                        sprite_canvas=(1280, 720)) -> dict:
    """Render real timeline chunks with bounded frame buffers and verified concat.

    Existing speaking PNGs and TEST_ONLY idle puppets are reused. The caller
    owns each generated shot. Each chunk has at most 300 seconds of frames;
    no 72,000-frame in-memory/global timeline allocation is performed.
    This is not a professional 3D/AI character renderer.
    """
    import hashlib
    from .studio_executor import make_video
    from .studio_segment_assembly import assemble_segments
    from .studio_production_spec import validate_duration

    if type(fps) is not int or not 1 <= fps <= 60:
        raise TimelineError("CHUNK_FPS_INVALID")
    if type(chunk_seconds) is not int or not 1 <= chunk_seconds <= 300:
        raise TimelineError("CHUNK_SECONDS_INVALID")
    if not isinstance(shots, list) or not 1 <= len(shots) <= 200 or len(shots) != len(shot_roots):
        raise TimelineError("CHUNK_SHOTS_INVALID")
    targets = {s.get("episode_duration_seconds") for s in shots}
    if len(targets) != 1:
        raise TimelineError("CHUNK_TARGET_MISMATCH")
    target = targets.pop()
    try:
        validate_duration(target)
    except ValueError as exc:
        raise TimelineError("CHUNK_TARGET_INVALID") from exc
    total_frames = target * fps
    segments: list[tuple[int, int, str, list[Path]]] = []
    last_start, last_end = -1, 0
    for shot, source_root in zip(shots, shot_roots):
        character = shot.get("character_id")
        if not isinstance(character, str) or not character.strip():
            raise TimelineError("CHUNK_CHARACTER_MISSING")
        start = _frame_index(shot.get("start_seconds"), fps)
        duration = _frame_index(shot.get("voice_duration_seconds"), fps)
        files = _ordered_speech_frames(source_root)
        if not files:
            raise TimelineError("CHUNK_SPEECH_FRAMES_MISSING")
        if duration < 1:
            raise TimelineError("CHUNK_VOICE_TOO_SHORT")
        if abs(len(files) - duration) > 1:
            raise TimelineError("CHUNK_SPEECH_FRAME_COUNT_MISMATCH")
        _assert_frame_sequence(files)
        end = start + len(files)
        if start < last_start or start < last_end:
            raise TimelineError("CHUNK_SPEECH_OVERLAP_OR_UNSORTED")
        if end > total_frames:
            raise TimelineError("CHUNK_SPEECH_OUTSIDE_EPISODE")
        if any(not f.is_file() for f in files):
            raise TimelineError("CHUNK_FRAME_MISSING")
        segments.append((start, end, character, files))
        last_start, last_end = start, end

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    segment_root = root / "segments"
    segment_root.mkdir(parents=True, exist_ok=True)
    idle_cache: dict[str, list[Path]] = {}
    manifest_rows = []
    spoken_total, idle_total = 0, 0
    per_chunk = chunk_seconds * fps
    for chunk_number, begin in enumerate(range(0, total_frames, per_chunk)):
        if check:
            check()
        end = min(total_frames, begin + per_chunk)
        frame_paths: list[Path | None] = [None] * (end - begin)
        owners: list[str | None] = [None] * (end - begin)
        for start, finish, character, files in segments:
            if finish <= begin or start >= end:
                continue
            lo, hi = max(begin, start), min(end, finish)
            for pos in range(lo, hi):
                index = pos - begin
                if frame_paths[index] is not None:
                    raise TimelineError("CHUNK_OVERLAP")
                frame_paths[index] = files[pos - start]
                owners[index] = character
        # The last preceding speaker keeps the stage during silent intervals.
        active_character = str(shots[0]["character_id"])
        for start, _, character, _ in segments:
            if start >= begin:
                break
            active_character = character
        frame_dir = root / f"frames-{chunk_number:04d}"
        frame_dir.mkdir(parents=True, exist_ok=True)
        for offset, frame in enumerate(frame_paths):
            global_pos = begin + offset
            if check and global_pos % max(1, fps) == 0:
                check()
            if frame is None:
                cycle = idle_cache.get(active_character)
                if cycle is None:
                    selected = (sprite_manifests or {}).get(active_character)
                    if sprite_manifests is not None and not selected:
                        raise TimelineError("CHUNK_CHARACTER_ART_MISSING")
                    cycle = _idle_cycle(root, active_character, fps, selected,
                                        sprite_canvas=sprite_canvas)
                    idle_cache[active_character] = cycle
                frame = cycle[global_pos % len(cycle)]
                idle_total += 1
            else:
                active_character = owners[offset]
                spoken_total += 1
            target_frame = frame_dir / f"frame-{offset:03d}.png"
            if target_frame.exists():
                raise TimelineError("CHUNK_OUTPUT_FRAME_EXISTS")
            _link_or_copy(frame, target_frame)
        video_path = segment_root / f"chunk-{chunk_number:03d}.mp4"
        if video_path.exists():
            raise TimelineError("CHUNK_OUTPUT_VIDEO_EXISTS")
        video = make_video(
            [str(frame_dir / f"frame-{n:03d}.png") for n in range(end - begin)],
            video_path, fps=fps)
        with Path(video["video"]).open("rb") as handle:
            source_hash = hashlib.file_digest(handle, "sha256").hexdigest()
        manifest_rows.append({
            "file": video_path.name,
            "start_seconds": begin / fps,
            "duration_seconds": (end - begin) / fps,
            "sha256": source_hash,
        })
    source_plan = {"target_duration_seconds": target, "segments": manifest_rows}
    plan_path = root / "segment-plan.json"
    plan_path.write_text(json.dumps(source_plan, indent=2), encoding="utf-8")
    assembled = assemble_segments(
        source_dir=segment_root, manifest=source_plan,
        out_dir=root / "joined", check=check)
    return {
        "video": assembled["video"], "plan": source_plan,
        "speaking_frames": spoken_total, "idle_motion_frames": idle_total,
        "test_only_character_puppet": sprite_manifests is None,
        "sprite_asset_backed": sprite_manifests is not None,
        "commercial_release_approved": False,
        "assembly_report": assembled["report"],
    }
