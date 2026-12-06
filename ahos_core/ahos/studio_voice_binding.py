"""Bind actual approved voice artifacts to scene shots without generating new TTS.

Uses voices.json's identity and SHA. One voiced shot per dialogue line;
multi-speaker scenes must not silently collapse onto the first speaker.
"""
from __future__ import annotations

import hashlib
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
                    start < 0 or duration <= 0):
                raise VoiceBindingError("VOICE_TIMELINE_INVALID")
            result.append({
                **shot, "shot_id": f"{scene['scene_id']}-line-{index:04d}",
                "text": text, "character_id": speaker,
                "voice_wav": str(wav), "voice_wav_sha256": source_hash,
                "start_seconds": start, "voice_duration_seconds": duration,
            })
    if len(used) != len(voices):
        raise VoiceBindingError("VOICE_RECORDS_UNUSED_OR_DUPLICATED")
    if not result:
        raise VoiceBindingError("VOICED_SHOTS_EMPTY")
    return result
