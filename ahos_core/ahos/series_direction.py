"""Local planning foundation; no rendering, identity proof or release clearance.

Uses CharacterBibleStore versions, studio_rights evidence and existing acting/
music helpers. Canon locks are explicit, immutable files, separate from scene state.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
from functools import lru_cache
from pathlib import Path

from .character_memory import CharacterBibleStore
from .studio_rights import MAX_FILE, digest


class DirectionError(ValueError):
    pass


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise DirectionError(label)
    return value


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DirectionError("TIME_INVALID")
    if not math.isfinite(value) or value < 0:
        raise DirectionError("TIME_INVALID")
    return float(value)


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _file(value):
    path = Path(_text(value, "ASSET_PATH_REQUIRED")).resolve(strict=True)
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_FILE:
        raise DirectionError("ASSET_EMPTY_OR_TOO_LARGE")
    return {"path": str(path), "sha256": digest(path)}


@lru_cache(maxsize=2)
def _tool(name):
    path = Path(__file__).resolve().parents[2] / "tools" / (name + ".py")
    spec = importlib.util.spec_from_file_location("_direction_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _identity(store, character_id, assets):
    history = store.version_history(character_id)
    if not history:
        raise DirectionError("CHARACTER_UNKNOWN:" + character_id)
    if set(assets) != {"model", "rig", "voice"}:
        raise DirectionError("MODEL_RIG_VOICE_REQUIRED")
    version = history[-1]
    return {"profile_hash": version.content_hash, "version": version.version,
            "assets": {kind: _file(path) for kind, path in sorted(assets.items())}}


def lock_series(path, *, series_id, store: CharacterBibleStore, characters):
    """Explicit first registration only; never overwrites an existing canon."""
    _text(series_id, "SERIES_ID_REQUIRED")
    if not isinstance(characters, dict) or not characters:
        raise DirectionError("CAST_REQUIRED")
    entries = {}
    for cid, assets in characters.items():
        _text(cid, "CHARACTER_ID_REQUIRED")
        entries[cid] = _identity(store, cid, assets)
    payload = {"schema": "series-identity/1", "series_id": series_id,
               "characters": entries}
    payload["content_hash"] = _hash(payload)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents a second writer from silently replacing canon.
    with target.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return payload


def load_series(path, series_id):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    unsigned = {k: v for k, v in payload.items() if k != "content_hash"}
    if (payload.get("schema") != "series-identity/1"
            or payload.get("series_id") != series_id
            or payload.get("content_hash") != _hash(unsigned)
            or not payload.get("characters")):
        raise DirectionError("SERIES_LOCK_INVALID")
    return payload


def plan_episode(*, lock_path, series_id, episode_id, store: CharacterBibleStore,
                 screenplay):
    """Scene times are relative; returned cue times are episode absolute.

    Missing cues are permitted (a scene can be silent). Supplied cues require
    actual bytes and a license evidence file before technical planning passes.
    Evidence presence is never interpreted as legal clearance.
    """
    _text(episode_id, "EPISODE_ID_REQUIRED")
    canon = load_series(lock_path, series_id)
    scenes = screenplay.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise DirectionError("SCENES_REQUIRED")
    acting = _tool("acting_notes")
    music = _tool("music_worker")
    issues, result, cue_ids, scene_ids = [], [], set(), set()
    offset = 0.0
    checked = set()
    for scene in scenes:
        sid = _text(scene.get("scene_id"), "SCENE_ID_REQUIRED")
        if sid in scene_ids:
            raise DirectionError("SCENE_DUPLICATE")
        scene_ids.add(sid)
        duration = _number(scene.get("duration_seconds"))
        if duration == 0:
            raise DirectionError("SCENE_DURATION_INVALID")
        cast = scene.get("cast_ids")
        if (not isinstance(cast, list) or not cast
                or any(not isinstance(c, str) or not c for c in cast)
                or len(cast) != len(set(cast))):
            raise DirectionError("SCENE_CAST_INVALID")
        for cid in cast:
            if cid not in canon["characters"]:
                raise DirectionError("CHARACTER_NOT_IN_SERIES:" + cid)
            if cid not in checked:
                pinned = canon["characters"][cid]
                try:
                    current = _identity(store, cid, {k: v["path"] for k, v in pinned["assets"].items()})
                    if current != pinned:
                        issues.append({"code": "CHARACTER_IDENTITY_DRIFT", "character_id": cid})
                except (OSError, DirectionError):
                    issues.append({"code": "CHARACTER_ASSET_UNAVAILABLE", "character_id": cid})
                checked.add(cid)
        for line in scene.get("dialogue", []):
            if line.get("speaker_character_id") not in cast:
                raise DirectionError("DIALOGUE_CAST_MISMATCH")
        state = scene.get("character_state", {})
        if not isinstance(state, dict) or set(state) - set(cast):
            raise DirectionError("STATE_CAST_MISMATCH")
        for values in state.values():
            if not isinstance(values, dict) or set(values) - {"costume", "emotion", "pose", "condition"}:
                raise DirectionError("STATE_CANNOT_REPLACE_IDENTITY")
        emotion = scene.get("emotion", {"valence": 0.3, "arousal": 0.4})
        if not isinstance(emotion, dict):
            raise DirectionError("EMOTION_INVALID")
        for key, low in (("valence", -1), ("arousal", 0)):
            value = emotion.get(key)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or not low <= value <= 1):
                raise DirectionError("EMOTION_INVALID")
        performance = acting.parse(scene.get("acting", ""), cast)
        if performance["unmatched"]:
            issues.append({"code": "ACTING_UNRESOLVED", "scene_id": sid,
                           "details": performance["unmatched"]})
        cues = []
        for cue in scene.get("cues", []):
            key = _text(cue.get("cue_id"), "CUE_ID_REQUIRED")
            if key in cue_ids:
                raise DirectionError("CUE_DUPLICATE")
            cue_ids.add(key)
            kind = cue.get("kind")
            if kind not in {"music", "sfx", "ambience", "vfx"}:
                raise DirectionError("CUE_KIND_INVALID")
            start = _number(cue.get("start_seconds"))
            length = _number(cue.get("duration_seconds"))
            if length == 0 or start + length - duration > 1e-9:
                raise DirectionError("CUE_OUTSIDE_SCENE")
            item = {"cue_id": key, "scene_id": sid, "kind": kind,
                    "start_seconds": offset + start, "duration_seconds": length,
                    "direction": _text(cue.get("direction"), "CUE_DIRECTION_REQUIRED"),
                    "status": "BLOCKED"}
            try:
                item["asset"] = _file(cue.get("asset_path"))
                item["license_evidence"] = _file(cue.get("license_evidence_path"))
                item["status"] = "EVIDENCE_PRESENT_REQUIRES_HUMAN_REVIEW"
            except (OSError, DirectionError):
                issues.append({"code": "CUE_ASSET_OR_RIGHTS_MISSING",
                               "scene_id": sid, "cue_id": key})
            cues.append(item)
        result.append({"scene_id": sid, "start_seconds": offset,
                       "duration_seconds": duration, "cast_ids": list(cast),
                       "identity_refs": {cid: canon["characters"][cid] for cid in cast},
                       "character_state": state, "emotion": emotion,
                       "screenplay_direction": {key: scene.get(key) for key in
                           ("setting", "objective", "action_summary", "camera", "lighting")},
                       "acting": performance, "cues": cues})
        offset += duration
    if not math.isclose(offset, _number(screenplay.get("target_duration_seconds")),
                        rel_tol=0, abs_tol=1e-9):
        raise DirectionError("EPISODE_DURATION_MISMATCH")
    return {"schema": "scene-direction-plan/1", "series_id": series_id,
            "episode_id": episode_id, "canon_hash": canon["content_hash"],
            "duration_seconds": offset, "scenes": result,
            "series_music_theme": music.theme(series_id),
            "issues": issues, "technical_plan_passed": not issues,
            "rendered": False, "commercial_release_approved": False,
            "legal_review_required": True}
