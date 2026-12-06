"""Universal production direction cues for existing AHOS music/SFX/VFX workers.

No assets are generated here. Explicit screenplay instructions become a
validated, deterministic timeline. Incomplete instructions remain PENDING.
The existing tools/music_worker.py and tools/sfx_events.py are media producers;
this adapter does not replace them or claim their outputs were rendered.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from .studio_production_spec import validate_duration

# Production-facing labels; open vocabulary is intentionally NOT classified
# by keyword guesses. A real director/model may submit a reviewed value.
MUSIC_MOODS = frozenset({
    "joyful", "sad", "tense", "mysterious", "calm", "excited",
    "hopeful", "dramatic", "comedic", "neutral", "none",
})
ACTING_EMOTIONS = frozenset({
    "neutral", "joy", "sadness", "anger", "fear", "surprise",
    "disgust", "curiosity", "pride", "shame", "affection",
})
CAMERA_MOVES = frozenset({
    "static", "pan", "tilt", "dolly", "tracking", "zoom",
    "crane", "handheld", "orbit",
})
_CUE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$")


class DirectionError(ValueError):
    pass


def _seconds(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DirectionError(name + "_INVALID")
    if not math.isfinite(value) or value < 0:
        raise DirectionError(name + "_INVALID")
    return float(value)


def _events(scene: dict, category: str, duration: float) -> list[dict]:
    items = scene.get(category, [])
    if items is None:
        items = []
    if not isinstance(items, list) or len(items) > 80:
        raise DirectionError("DIRECTION_" + category.upper() + "_INVALID")
    result = []
    for index, event in enumerate(items):
        if not isinstance(event, dict):
            raise DirectionError("DIRECTION_EVENT_INVALID")
        offset = _seconds(event.get("offset_seconds", 0), "CUE_OFFSET")
        length = _seconds(event.get("duration_seconds", 0), "CUE_DURATION")
        if offset > duration + 0.001 or offset + length > duration + 0.001:
            raise DirectionError("DIRECTION_CUE_OUTSIDE_SCENE")
        descriptor = event.get("description", "")
        if not isinstance(descriptor, str) or not descriptor.strip() or len(descriptor) > 500:
            raise DirectionError("DIRECTION_DESCRIPTION_INVALID")
        result.append({
            "cue_index": index, "offset_seconds": offset,
            "duration_seconds": length, "description": descriptor.strip(),
            "required_asset": event.get("asset_id") if isinstance(event.get("asset_id"), str) else None,
            "production_status": "PLANNED_NOT_RENDERED",
        })
    return result


def build_direction_plan(story: dict, *, universe_id: str,
                         production_id: str) -> dict:
    """Produce explicit cross-department cue sheet, with no fabricated media.

    Stable thematic identities are scoped to (universe_id, theme_id), not an
    individual episode, while scene cue IDs are scoped to production_id.
    """
    if not isinstance(story, dict) or not isinstance(story.get("scenes"), list):
        raise DirectionError("DIRECTION_STORY_INVALID")
    for value, label in ((universe_id, "UNIVERSE"), (production_id, "PRODUCTION")):
        if not isinstance(value, str) or not _CUE_ID.fullmatch(value):
            raise DirectionError("DIRECTION_" + label + "_ID_INVALID")
    target = validate_duration(story.get("target_duration_seconds"))
    scenes = story["scenes"]
    if not 1 <= len(scenes) <= 100:
        raise DirectionError("DIRECTION_SCENE_COUNT_INVALID")
    cues: list[dict] = []
    timeline = []
    scene_ids = set()
    cursor = 0.0
    for scene in scenes:
        if not isinstance(scene, dict):
            raise DirectionError("DIRECTION_SCENE_INVALID")
        scene_id = scene.get("scene_id")
        if not isinstance(scene_id, str) or not _CUE_ID.fullmatch(scene_id) or scene_id in scene_ids:
            raise DirectionError("DIRECTION_SCENE_ID_INVALID")
        scene_ids.add(scene_id)
        duration = _seconds(scene.get("duration_seconds"), "SCENE_DURATION")
        if duration == 0:
            raise DirectionError("DIRECTION_SCENE_DURATION_ZERO")
        scene_start = cursor
        cursor += duration
        if cursor > target + 0.001:
            raise DirectionError("DIRECTION_STORY_DURATION_MISMATCH")

        direction = scene.get("direction") or {}
        if not isinstance(direction, dict):
            raise DirectionError("DIRECTION_SCENE_DIRECTION_INVALID")
        music = direction.get("music") or {}
        if not isinstance(music, dict):
            raise DirectionError("DIRECTION_MUSIC_INVALID")
        mood = music.get("mood", "neutral")
        if mood not in MUSIC_MOODS:
            raise DirectionError("DIRECTION_MUSIC_MOOD_INVALID")
        theme_id = music.get("theme_id", "main")
        if not isinstance(theme_id, str) or not _CUE_ID.fullmatch(theme_id):
            raise DirectionError("DIRECTION_THEME_ID_INVALID")
        stable_theme = hashlib.sha256(
            (universe_id + ":music:" + theme_id).encode("utf-8")).hexdigest()
        camera = direction.get("camera", "static")
        if camera not in CAMERA_MOVES:
            raise DirectionError("DIRECTION_CAMERA_INVALID")
        actors = direction.get("acting") or []
        if not isinstance(actors, list) or len(actors) > 32:
            raise DirectionError("DIRECTION_ACTING_INVALID")
        scene_actors = []
        cast = set(story.get("cast_ids") or [])
        for actor in actors:
            if not isinstance(actor, dict):
                raise DirectionError("DIRECTION_ACTOR_INVALID")
            character = actor.get("character_id")
            emotion = actor.get("emotion")
            if character not in cast or emotion not in ACTING_EMOTIONS:
                raise DirectionError("DIRECTION_ACTOR_ID_OR_EMOTION_INVALID")
            scene_actors.append({"character_id": character, "emotion": emotion,
                                 "status": "PLANNED_NOT_ANIMATED"})
        timeline.append({
            "scene_id": scene_id, "start_seconds": scene_start,
            "end_seconds": cursor, "music_theme_sha256": stable_theme,
            "music_theme_id": theme_id, "music_mood": mood, "camera": camera,
            "acting": scene_actors,
        })
        for category in ("sfx", "vfx", "ambience"):
            for event in _events(direction, category, duration):
                key = f"{production_id}|{scene_id}|{category}|{event['cue_index']}"
                cue_id = hashlib.sha256(key.encode("utf-8")).hexdigest()[:20]
                cues.append({
                    "cue_id": cue_id, "scene_id": scene_id,
                    "department": "sound" if category in ("sfx", "ambience") else "vfx",
                    "kind": category, "start_seconds": scene_start + event["offset_seconds"],
                    "duration_seconds": event["duration_seconds"],
                    "description": event["description"],
                    "required_asset": event["required_asset"],
                    "status": event["production_status"],
                })
    if abs(cursor - target) > 0.001:
        raise DirectionError("DIRECTION_STORY_DURATION_MISMATCH")
    cues.sort(key=lambda cue: (cue["start_seconds"], cue["cue_id"]))
    result = {
        "schema": "ahos-production-direction/1",
        "production_id": production_id, "universe_id": universe_id,
        "target_duration_seconds": target, "scenes": timeline,
        "cues": cues, "media_rendered": False,
        "music_generated": False, "sound_effects_generated": False,
        "visual_effects_generated": False, "creative_approved": False,
        "rights_verified": False,
        "existing_workers": ["tools/music_worker.py", "tools/sfx_events.py"],
    }
    return result


def direction_issues(story: dict, plan: dict, *,
                     universe_id: str, production_id: str) -> list[str]:
    """Independent recomputation, blocks plan tampering during Studio QA."""
    try:
        if not isinstance(plan, dict):
            return ["DIRECTION_PLAN_INVALID"]
        expected = build_direction_plan(story, universe_id=universe_id,
                                        production_id=production_id)
        if json.dumps(plan, sort_keys=True, ensure_ascii=False) != json.dumps(
                expected, sort_keys=True, ensure_ascii=False):
            return ["DIRECTION_PLAN_MISMATCH"]
    except (DirectionError, ValueError, TypeError, KeyError) as exc:
        return [str(exc)[:160]]
    return []


# Existing tools/music_worker.py + tools/score_engine.py take this beat-sheet
# shape. The adapter only prepares the contract; producing audio remains a
# separate licensed/QA-gated operation performed by that existing worker.
_MUSIC_VALUES = {
    "joyful": (0.85, 0.65), "sad": (-0.75, 0.25),
    "tense": (-0.65, 0.85), "mysterious": (-0.15, 0.45),
    "calm": (0.35, 0.15), "excited": (0.75, 0.9),
    "hopeful": (0.65, 0.4), "dramatic": (-0.3, 0.8),
    "comedic": (0.8, 0.75), "neutral": (0.3, 0.35),
    "none": (0.0, 0.0),
}


def music_worker_sheet(story: dict, plan: dict, *,
                       universe_id: str, production_id: str) -> dict:
    """Bridge the universal scene timeline to existing music/SFX worker beats.

    The output has no WAVs, composed score or rights approval.
    """
    errors = direction_issues(story, plan, universe_id=universe_id,
                              production_id=production_id)
    if errors:
        raise DirectionError("MUSIC_WORKER_DIRECTION_MISMATCH:" + ";".join(errors))
    rows = []
    scene_plan = plan["scenes"]
    for scene, timing in zip(story["scenes"], scene_plan):
        direction = scene.get("direction") or {}
        music = direction.get("music") or {}
        mood = timing["music_mood"]
        descriptions = [x.get("description", "") for x in (direction.get("sfx") or [])]
        ambience = [x.get("description", "") for x in (direction.get("ambience") or [])]
        rows.append({
            "id": timing["scene_id"], "scene_id": timing["scene_id"],
            "t_start": timing["start_seconds"], "t_end": timing["end_seconds"],
            "action": str(scene.get("action_summary") or "")[:1000],
            "music": str(music.get("description") or "")[:500],
            "sound": "; ".join(descriptions + ambience)[:1000],
            "emotion": {"valence": _MUSIC_VALUES[mood][0],
                         "arousal": _MUSIC_VALUES[mood][1]},
            "theme_id": timing["music_theme_id"],
            "theme_sha256": timing["music_theme_sha256"],
        })
    return {
        "schema": "ahos-legacy-audio-beats/1",
        "beats": rows, "universe_id": universe_id,
        "production_id": production_id,
        "status": "PLANNED_NOT_RENDERED", "rights_verified": False,
    }
