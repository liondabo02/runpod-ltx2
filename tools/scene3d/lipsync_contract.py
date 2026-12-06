"""Deterministic scene lip-sync timing and independent per-frame QA.

Uses utterance-local PCM amplitudes projected to absolute scene time. This
is *envelope-based mouth motion*, not phoneme/viseme lip sync or proof that
the camera can actually see the mouth. The visual QA gate stays separate.
"""
from __future__ import annotations

import array
import math
import sys
import wave
from pathlib import Path


def wav_envelope_per_frame(path: str | Path, *, fps: int, threshold: float = .05) -> list[float]:
    """One normalized RMS sample per source frame; thresholded silence is zero."""
    if type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("LIPSYNC_FPS_INVALID")
    if not 0 <= threshold < 1:
        raise ValueError("LIPSYNC_THRESHOLD_INVALID")
    with wave.open(str(path), "rb") as handle:
        if (handle.getnchannels(), handle.getsampwidth(), handle.getcomptype()) != (1, 2, "NONE"):
            raise ValueError("LIPSYNC_PCM16_MONO_REQUIRED")
        rate = handle.getframerate()
        if rate < 8000:
            raise ValueError("LIPSYNC_SAMPLE_RATE_INVALID")
        raw = handle.readframes(handle.getnframes())
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    num_frames = math.ceil(len(samples) * fps / rate)
    amplitudes: list[float] = []
    for frame in range(num_frames):
        start = frame * rate // fps
        stop = min(len(samples), (frame + 1) * rate // fps)
        block = samples[start:stop]
        if not block:
            amplitudes.append(0.0)
            continue
        level = math.sqrt(sum(float(v) ** 2 for v in block) / len(block))
        amplitudes.append(level)
    peak = max(amplitudes, default=0.0)
    if not peak:
        return [0.0] * num_frames
    return [round(max(0.0, (v / peak - threshold) / (1 - threshold)), 5)
            if v / peak > threshold else 0.0 for v in amplitudes]


def absolute_frame_values(envelope: list[float], *, start_seconds: float,
                          total_frames: int, fps: int) -> list[float]:
    """A 0-based scene frame has timestamp index/fps; Blender frame=index+1."""
    if (type(total_frames) is not int or total_frames < 1 or total_frames > 4 * 3600 * fps
            or type(fps) is not int or not 1 <= fps <= 120
            or not math.isfinite(start_seconds) or start_seconds < 0):
        raise ValueError("LIPSYNC_TIMELINE_INVALID")
    if not isinstance(envelope, list) or not all(
            isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 1
            for v in envelope):
        raise ValueError("LIPSYNC_ENVELOPE_INVALID")
    output = [0.0] * total_frames
    offset = round(start_seconds * fps)
    if offset + len(envelope) > total_frames:
        raise ValueError("LIPSYNC_VOICE_EXCEEDS_SCENE")
    for frame, value in enumerate(envelope):
        output[offset + frame] = float(value)
    return output


def curve_alignment(sound_values: list[float], mouth_values: list[float],
                    *, min_active_frames: int = 4) -> dict:
    """Check independent sampled curve vs expected audio, not image visibility."""
    if len(sound_values) != len(mouth_values) or len(sound_values) < 3:
        return {"status": "UNVERIFIED", "reason": "LIPSYNC_SAMPLE_COUNT_INVALID"}
    if not all(math.isfinite(v) and 0 <= v <= 1 for v in sound_values + mouth_values):
        return {"status": "FAILED", "reason": "LIPSYNC_VALUE_INVALID"}
    active = sum(value > .1 for value in sound_values)
    if active < min_active_frames:
        return {"status": "UNVERIFIED", "reason": "LIPSYNC_SPEECH_TOO_SHORT"}
    if max(mouth_values) - min(mouth_values) < .05:
        return {"status": "FAILED", "reason": "LIPSYNC_MOUTH_STATIC",
                "active_audio_frames": active}
    sx = sum(sound_values) / len(sound_values)
    sy = sum(mouth_values) / len(mouth_values)
    num = sum((x - sx) * (y - sy) for x, y in zip(sound_values, mouth_values))
    denom = math.sqrt(sum((x - sx) ** 2 for x in sound_values) *
                      sum((y - sy) ** 2 for y in mouth_values))
    corr = num / denom if denom else 0.0
    outside_audio = sum(y > .15 for x, y in zip(sound_values, mouth_values) if x <= .05)
    return {"status": "TIMING_PASS_VISUAL_UNVERIFIED" if corr >= .65 and outside_audio <= 2
                       else "FAILED", "curve_audio_correlation": round(corr, 4),
            "mouth_active_in_silence": outside_audio, "active_audio_frames": active,
            "visual_lipsync_verified": False, "phoneme_viseme_verified": False,
            "professional_release_approved": False}


def diagnose_legacy_sample_window(*, global_speech_start_s: float,
                                  shot_start_s: float, shot_duration_s: float,
                                  fps: int, sample_stride: int) -> dict:
    """Detect the exact global/shot indexing bug in Phase 4 legacy QA."""
    if (fps <= 0 or sample_stride <= 0 or shot_duration_s <= 0):
        raise ValueError("LIPSYNC_WINDOW_INVALID")
    sample_count = math.ceil(shot_duration_s * fps / sample_stride)
    wrong = int(global_speech_start_s * fps / sample_stride)
    correct = int(max(0, global_speech_start_s - shot_start_s) * fps / sample_stride)
    return {"legacy_window_start_index": wrong, "correct_local_start_index": correct,
            "sample_count": sample_count,
            "legacy_window_was_empty": wrong >= sample_count,
            "proof_only": True}



def sparse_scene_cues_to_values(cues_rows: list[dict], *,
                                total_frames: int, fps: int) -> list[float]:
    """Quantize global timestamps into per-frame openness (zero for silence).

    Includes all frames, so the mouth never stays open across silent gaps.
    Each scene owns a separate speaker curve; no speaker identity guessed.
    """
    if not 1 <= fps <= 120 or not 1 <= total_frames <= 4 * 3600 * fps:
        raise ValueError("LIPSYNC_TIMELINE_INVALID")
    values = [0.0] * total_frames
    for cue in cues_rows:
        if not isinstance(cue, dict):
            raise ValueError("LIPSYNC_CUE_INVALID")
        t = cue.get("t")
        v = cue.get("v")
        if (not isinstance(t, (int, float)) or not isinstance(v, (int, float))
                or isinstance(t, bool) or isinstance(v, bool)
                or not math.isfinite(t) or not math.isfinite(v)
                or t < 0 or not 0 <= v <= 1):
            raise ValueError("LIPSYNC_CUE_INVALID")
        idx = round(t * fps)
        if idx >= total_frames:
            raise ValueError("LIPSYNC_CUE_OUTSIDE_SCENE")
        values[idx] = max(values[idx], float(v))
    return values
