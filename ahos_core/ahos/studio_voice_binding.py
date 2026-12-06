"""Bind actual approved voice artifacts to scene shots without generating new TTS.

Uses voices.json's identity and SHA. One voiced shot per dialogue line;
multi-speaker scenes must not silently collapse onto the first speaker.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path


class VoiceBindingError(ValueError):
    pass


def bind_voice_to_shots(*, story: dict, shots: list[dict], voices: list[dict],
                        voice_dir: str | Path, production_id: str) -> list[dict]:
    root = Path(voice_dir).resolve()
    scene_by_id = {s["scene_id"]: s for s in story["scenes"]}
    if len(scene_by_id) != len(story["scenes"]):
        raise VoiceBindingError("STORY_SCENE_DUPLICATE")
    if len({s["scene_id"] for s in shots}) != len(shots):
        raise VoiceBindingError("SHOT_SCENE_DUPLICATE")
    if set(scene_by_id) != {s["scene_id"] for s in shots}:
        raise VoiceBindingError("SHOT_SCENE_SET_MISMATCH")
    if [shot["scene_id"] for shot in shots] != [s["scene_id"] for s in story["scenes"]]:
        raise VoiceBindingError("SHOT_SCENE_ORDER_MISMATCH")

    # Scene durations define the actual episode timeline. A valid WAV hash
    # cannot authorize dialogue that overlaps another line or spills into
    # the next scene. This protects the subsequent renderer and mix stage.
    windows: dict[str, tuple[float, float]] = {}
    cursor = 0.0
    for scene in story["scenes"]:
        value = scene.get("duration_seconds")
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0):
            raise VoiceBindingError("STORY_SCENE_DURATION_INVALID")
        windows[scene["scene_id"]] = (cursor, cursor + float(value))
        cursor += float(value)
    target = story.get("target_duration_seconds")
    if target is not None and (isinstance(target, bool)
            or not isinstance(target, (int, float))
            or not math.isfinite(target) or abs(float(target) - cursor) > 0.01):
        raise VoiceBindingError("STORY_TARGET_DURATION_MISMATCH")

    candidates: dict[tuple[str, str, str], list[dict]] = {}
    for voice in voices:
        if voice.get("production_id") != production_id:
            raise VoiceBindingError("VOICE_PRODUCTION_MISMATCH")
        key = (str(voice.get("scene_id") or ""),
               str(voice.get("character_id") or ""),
               str(voice.get("text_sha256") or ""))
        candidates.setdefault(key, []).append(voice)
    for values in candidates.values():
        values.sort(key=lambda v: float(v.get("start_seconds", 0)))

    result: list[dict] = []
    used: set[int] = set()
    last_voice_end = 0.0
    for shot in shots:
        scene = scene_by_id[shot["scene_id"]]
        for index, line in enumerate(scene.get("dialogue") or []):
            speaker = line["speaker_character_id"]
            text = line["text"]
            digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
            key = (scene["scene_id"], speaker, digest)
            matches = candidates.get(key, [])
            if not matches:
                raise VoiceBindingError(f"VOICE_DIALOGUE_UNMATCHED:{scene['scene_id']}:{index}")
            voice = matches.pop(0)
            used.add(id(voice))
            name = voice.get("file")
            if not isinstance(name, str) or not name:
                raise VoiceBindingError("VOICE_FILE_MISSING")
            wav = (root / name).resolve()
            if not wav.is_relative_to(root) or not wav.is_file() or wav.suffix.lower() != ".wav":
                raise VoiceBindingError("VOICE_FILE_UNSAFE_OR_MISSING")
            source_hash = hashlib.sha256(wav.read_bytes()).hexdigest()
            if source_hash != voice.get("wav_sha256"):
                raise VoiceBindingError("VOICE_WAV_HASH_MISMATCH")
            start = voice.get("start_seconds")
            duration = voice.get("duration_seconds")
            if (not isinstance(start, (int, float)) or isinstance(start, bool) or
                    not isinstance(duration, (int, float)) or isinstance(duration, bool) or
                    not math.isfinite(start) or not math.isfinite(duration) or
                    start < 0 or duration <= 0):
                raise VoiceBindingError("VOICE_TIMELINE_INVALID")
            scene_start, scene_end = windows[scene["scene_id"]]
            if start < scene_start - 0.001 or start + duration > scene_end + 0.001:
                raise VoiceBindingError("VOICE_OUTSIDE_SCENE_TIMELINE")
            if start < last_voice_end - 0.001:
                raise VoiceBindingError("VOICE_TIMELINE_OVERLAP")
            last_voice_end = start + duration
            result.append({
                **shot, "shot_id": f"{scene['scene_id']}-line-{index:04d}",
                "text": text, "character_id": speaker,
                "voice_wav": str(wav), "voice_wav_sha256": source_hash,
                "start_seconds": start, "voice_duration_seconds": duration,
                "episode_duration_seconds": cursor,
            })
    if len(used) != len(voices):
        raise VoiceBindingError("VOICE_RECORDS_UNUSED_OR_DUPLICATED")
    if not result:
        raise VoiceBindingError("VOICED_SHOTS_EMPTY")
    return result
