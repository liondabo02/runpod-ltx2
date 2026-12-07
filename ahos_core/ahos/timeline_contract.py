"""Shared timeline contract for AHOS scene planning and audio staging.

A timing contract is not proof of actual A/V synchronization; rendered media must
be checked independently. Times are integer video frames to avoid rounding drift.
"""
from __future__ import annotations

import math
from collections import Counter

FPS = 24


def _frames(seconds: float, fps: int) -> int:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("TIMELINE_TIME_INVALID")
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("TIMELINE_TIME_INVALID")
    return int(math.floor(seconds * fps + 0.5))


def make_timeline(shots: list[dict], dialogue: list[dict], *,
                  fps: int = FPS, expected_duration_s: float | None = None) -> dict:
    if not isinstance(fps, int) or isinstance(fps, bool) or fps <= 0:
        raise ValueError("TIMELINE_FPS_INVALID")
    if not shots or not isinstance(shots, list):
        raise ValueError("TIMELINE_SHOTS_EMPTY")
    output = []
    cursor = 0
    for number, shot in enumerate(shots):
        subject = str(shot.get("subject") or "").strip()
        kind = str(shot.get("kind") or "").strip()
        if not subject or not kind:
            raise ValueError(f"TIMELINE_SHOT_ID_INVALID:{number}")
        start = _frames(shot.get("start_s"), fps)
        end = _frames(float(shot.get("start_s")) + float(shot.get("duration_s")), fps)
        if start != cursor:
            raise ValueError(f"TIMELINE_SHOT_GAP_OR_OVERLAP:{number}:{cursor}:{start}")
        if end <= start:
            raise ValueError(f"TIMELINE_SHOT_EMPTY:{number}")
        camera = shot.get("camera")
        if camera is not None and not isinstance(camera, dict):
            raise ValueError(f"TIMELINE_CAMERA_INVALID:{number}")
        output.append({"index": number, "kind": kind, "subject": subject,
                       "start_frame": start, "end_frame_exclusive": end,
                        "start_s": round(start/fps, 6), "duration_s": round((end-start)/fps, 6),
                        "camera": dict(camera or {})})
        cursor = end
    dialogue_shots = [row for row in output if row["kind"] == "dialogue"]
    if len(dialogue_shots) != len(dialogue):
        raise ValueError("TIMELINE_DIALOGUE_SHOT_COUNT_MISMATCH")
    voice = []
    per_speaker = Counter()
    for number, (shot, line) in enumerate(zip(dialogue_shots, dialogue)):
        speaker = str(line.get("speaker") or "").strip()
        text = str(line.get("text") or "").strip()
        if not speaker or not text or speaker != shot["subject"]:
            raise ValueError(f"TIMELINE_SPEAKER_OR_TEXT_MISMATCH:{number}")
        duration = _frames(line.get("duration_s"), fps)
        if duration > shot["end_frame_exclusive"] - shot["start_frame"]:
            raise ValueError(f"TIMELINE_VOICE_EXCEEDS_SHOT:{number}")
        per_speaker[speaker] += 1
        voice.append({"speaker": speaker, "line_index": number, "text": text,
                      "start_frame": shot["start_frame"], "end_frame_exclusive": shot["start_frame"]+duration,
                      "start_s": shot["start_s"], "duration_s": round(duration/fps, 6),
                      "script_start_s": line.get("at_s"),
                      "script_start_matches": _frames(line.get("at_s"), fps) == shot["start_frame"]})
    if expected_duration_s is not None:
        requested = _frames(expected_duration_s, fps)
        if requested != cursor:
            raise ValueError(f"TIMELINE_DURATION_MISMATCH:{cursor}:{requested}")
    drift = [row for row in voice if not row["script_start_matches"]]
    return {"schema": "ahos.timeline.v1", "fps": fps, "total_frames": cursor,
            "total_seconds": round(cursor / fps, 6), "shots": output,
            "voice": voice, "speaker_counts": dict(per_speaker),
            "status": "CONSISTENT" if not drift else "SCRIPT_DRIFT",
            "mismatched_script_line_indices": [row["line_index"] for row in drift],
            "note": "Planning contract only; actual rendered A/V requires independent probe/QA."}


def compare_render_timing(timeline: dict, manifest: dict, *, video_seconds: float | None = None,
                          audio_seconds: float | None = None) -> dict:
    """Fail closed on mismatched media length and actual shot frame boundaries.

    Blender manifest uses inclusive 1-based start/end; timeline uses exclusive
    0-based ranges. Audio and video timings are separate independent evidence.
    """
    fps = timeline["fps"]
    expected_frames = timeline["total_frames"]
    shots = manifest.get("shots") if isinstance(manifest, dict) else None
    if not isinstance(shots, list) or not shots:
        return {"status": "UNVERIFIED", "reason": "RENDER_SHOTS_MISSING"}
    if len(shots) != len(timeline["shots"]):
        return {"status": "FAIL", "reason": "RENDER_SHOT_COUNT_MISMATCH",
                "planned": len(timeline["shots"]), "rendered": len(shots)}
    for i, (planned, actual) in enumerate(zip(timeline["shots"], shots)):
        if (not isinstance(actual, dict) or type(actual.get("start")) is not int
                or type(actual.get("end")) is not int):
            return {"status": "UNVERIFIED", "reason": f"RENDER_SHOT_FRAMES_MISSING:{i}"}
        if (actual["start"] != planned["start_frame"] + 1
                or actual["end"] != planned["end_frame_exclusive"]):
            return {"status": "FAIL", "reason": f"RENDER_SHOT_TIMING_MISMATCH:{i}",
                    "expected_start": planned["start_frame"] + 1,
                    "actual_start": actual["start"],
                    "expected_end": planned["end_frame_exclusive"],
                    "actual_end": actual["end"]}
        if actual.get("subject") != planned["subject"] or actual.get("kind") != planned["kind"]:
            return {"status": "UNVERIFIED", "reason": f"RENDER_SHOT_IDENTITY_MISSING:{i}"}
    if video_seconds is None or audio_seconds is None:
        return {"status": "UNVERIFIED", "reason": "INDEPENDENT_MEDIA_DURATION_MISSING"}
    try:
        video_frame_count = _frames(video_seconds, fps)
        audio_frame_count = _frames(audio_seconds, fps)
    except ValueError:
        return {"status": "FAIL", "reason": "MEDIA_DURATION_INVALID"}
    if abs(video_frame_count - expected_frames) > 1:
        return {"status": "FAIL", "reason": "VIDEO_TIMELINE_DRIFT",
                "expected_frames": expected_frames, "actual_frames": video_frame_count}
    if abs(audio_frame_count - expected_frames) > 1:
        return {"status": "FAIL", "reason": "AUDIO_TIMELINE_DRIFT",
                "expected_frames": expected_frames, "actual_frames": audio_frame_count}
    return {"status": "PASS", "total_frames": expected_frames,
            "video_frames": video_frame_count, "audio_frames": audio_frame_count}


def voice_map(timeline: dict, voices: dict[str, str]) -> dict:
    """Legacy two-line TTS adapter; refuses repeated speakers rather than overwriting."""
    rows = timeline.get("voice", [])
    if len({row["speaker"] for row in rows}) != len(rows):
        raise ValueError("TIMELINE_LEGACY_VOICE_MAP_REPEATED_SPEAKER")
    if set(voices) != {row["speaker"] for row in rows}:
        raise ValueError("TIMELINE_VOICE_MAPPING_MISMATCH")
    return {row["speaker"]: {"text": row["text"], "start": row["start_s"],
                              "voice": voices[row["speaker"]]} for row in rows}
