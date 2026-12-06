"""AHOS karakter rig sözleşmesi (spec doğrulama) — motor-bağımsız, saf Python.

Sözleşme `tools/studio_backends/rig_factory.py` derive çıktısından alınmıştır:
24 kemik, 6 shape key, 3 test action. Yeni karakterler aynı sözleşmeyi kullanır.
"""
from __future__ import annotations

import json
from pathlib import Path

SPEC_SCHEMA = "ahos.character-rig-spec.v1"

# name, parent, deform
_BONE_TABLE = (
    ("root", None, False),
    ("hips", "root", True),
    ("spine", "hips", True),
    ("neck", "spine", True),
    ("head", "neck", True),
    ("jaw", "head", True),
    ("eye.L", "head", True),
    ("eyelid.L", "head", True),
    ("shoulder.L", "spine", False),
    ("upper_arm.L", "shoulder.L", True),
    ("forearm.L", "upper_arm.L", True),
    ("hand.L", "forearm.L", True),
    ("thigh.L", "hips", True),
    ("shin.L", "thigh.L", True),
    ("foot.L", "shin.L", True),
    ("eye.R", "head", True),
    ("eyelid.R", "head", True),
    ("shoulder.R", "spine", False),
    ("upper_arm.R", "shoulder.R", True),
    ("forearm.R", "upper_arm.R", True),
    ("hand.R", "forearm.R", True),
    ("thigh.R", "hips", True),
    ("shin.R", "thigh.R", True),
    ("foot.R", "shin.R", True),
)

REQUIRED_BONES: tuple[str, ...] = tuple(row[0] for row in _BONE_TABLE)
BONE_PARENT: dict[str, str | None] = {row[0]: row[1] for row in _BONE_TABLE}
DEFORM_BONES: frozenset[str] = frozenset(row[0] for row in _BONE_TABLE if row[2])
CONNECTED_BONES: frozenset[str] = frozenset({
    "spine", "neck", "head", "forearm.L", "hand.L", "shin.L", "foot.L",
    "forearm.R", "hand.R", "shin.R", "foot.R",
})

SHAPE_KEYS: tuple[str, ...] = ("blink.L", "blink.R", "brow_up",
                               "mouth_open", "mouth_width_m", "smile")
# action -> kare sayısı (24 fps varsayımı rig_factory ile aynı)
ACTIONS: dict[str, int] = {"idle_wave": 48, "blink_smile": 24, "walk_cycle": 32}


class SpecError(ValueError):
    """Sözleşmeye uymayan spec dosyası."""


def load_spec(path: str | Path) -> dict:
    target = Path(path)
    if not target.is_file():
        raise SpecError(f"SPEC_MISSING: {target}")
    try:
        spec = json.loads(target.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SpecError(f"SPEC_JSON_INVALID: {exc}") from exc
    if not isinstance(spec, dict):
        raise SpecError("SPEC_NOT_OBJECT")
    return spec


def bone_names(spec: dict) -> list[str]:
    return [str(row.get("name")) for row in (spec.get("bones") or []) if row.get("name")]


def shape_key_names(spec: dict) -> list[str]:
    keys = spec.get("shape_keys") or {}
    if isinstance(keys, dict):
        return sorted(str(name) for name in keys.keys())
    if isinstance(keys, list):
        names = []
        for row in keys:
            names.append(str(row.get("name") if isinstance(row, dict) else row))
        return sorted(name for name in names if name and name != "None")
    return []


def action_names(spec: dict) -> list[str]:
    actions = spec.get("actions") or {}
    if isinstance(actions, dict):
        return sorted(str(name) for name in actions.keys())
    if isinstance(actions, list):
        return sorted(str(row.get("name")) for row in actions
                      if isinstance(row, dict) and row.get("name"))
    return []


def validate_spec(spec: dict) -> dict:
    """Spec'i sözleşmeye göre denetler; sorun listesi boşsa `ok`."""
    problems: list[str] = []
    if spec.get("schema") != SPEC_SCHEMA:
        problems.append(f"SCHEMA_MISMATCH:{spec.get('schema')}")
    names = bone_names(spec)
    missing = [bone for bone in REQUIRED_BONES if bone not in names]
    extra = [name for name in names if name not in REQUIRED_BONES]
    if missing:
        problems.append("BONES_MISSING:" + ",".join(missing))
    if extra:
        problems.append("BONES_UNEXPECTED:" + ",".join(extra))

    parent_by_name = {str(row.get("name")): row.get("parent")
                      for row in (spec.get("bones") or []) if row.get("name")}
    for bone in REQUIRED_BONES:
        if bone in parent_by_name and parent_by_name[bone] != BONE_PARENT[bone]:
            problems.append(f"PARENT_MISMATCH:{bone}:{parent_by_name[bone]}")

    deform_by_name = {str(row.get("name")): bool(row.get("deform"))
                      for row in (spec.get("bones") or []) if row.get("name")}
    for bone in sorted(DEFORM_BONES):
        if bone in deform_by_name and deform_by_name[bone] is not True:
            problems.append(f"DEFORM_FLAG_MISSING:{bone}")

    keys = shape_key_names(spec)
    missing_keys = [key for key in SHAPE_KEYS if key not in keys]
    if missing_keys:
        problems.append("SHAPE_KEYS_MISSING:" + ",".join(missing_keys))

    actions = action_names(spec)
    missing_actions = [name for name in ACTIONS if name not in actions]
    if missing_actions:
        problems.append("ACTIONS_MISSING:" + ",".join(missing_actions))

    if spec.get("units") not in (None, "meters"):
        problems.append(f"UNITS_NOT_METERS:{spec.get('units')}")

    return {"ok": not problems, "problems": problems,
            "bones": len(names), "required_bones": len(REQUIRED_BONES),
            "shape_keys": keys, "actions": actions,
            "schema": spec.get("schema"), "units": spec.get("units")}
