"""Blender rig analyzer: .blend → CharacterProfile taslağı (karakter adı varsayımı yok).

    blender -b <model.blend> --factory-startup --python rig_analyzer_blender.py -- \
        <out.json> [character_id]

Kemikler ad kalıplarına göre **güven değeriyle** eşlenir; belirsizler raporlanır.
"""
from __future__ import annotations

import json
import os
import re
import sys

import bpy

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "ahos_core"))
from ahos import character_engine as CE  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_path = argv[0] if argv else "rig-analysis.json"
source = bpy.data.filepath or ""
fallback = re.sub(r"[^a-z0-9._-]", "-", os.path.splitext(os.path.basename(source))[0].lower())
character_id = (argv[1] if len(argv) > 1 else fallback).replace("-rigged", "").strip("-")
character_id = character_id or "unnamed-character"
PREFIXES = ("mixamorig:", "mixamorig", "bip01", "armature|", "def-", "org-", "mch-")
STANDARD_KEYS = {}


def normalize(name: str) -> str:
    text = name.lower()
    for prefix in PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix):]
    text = re.sub(r"[^a-z0-9]", "", text)
    return text.replace("left", "l").replace("right", "r")


for control in CE.STANDARD_CONTROLS:
    STANDARD_KEYS[normalize(control)] = control


def match_control(name: str) -> tuple[str | None, float]:
    if name in CE.STANDARD_CONTROLS:
        return name, 1.0
    key = normalize(name)
    if key in STANDARD_KEYS:
        return STANDARD_KEYS[key], 0.7
    for standard_key, standard in STANDARD_KEYS.items():
        if key.endswith(standard_key) or key.startswith(standard_key):
            return standard, 0.55
    return None, 0.0


def analyze() -> dict:
    armatures = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
    if not armatures:
        return {"status": "UNVERIFIED", "reason": "NO_ARMATURE",
                "character_id": character_id}
    arm = armatures[0]
    bones = [bone.name for bone in arm.data.bones]
    parents = {bone.name: (bone.parent.name if bone.parent else None)
               for bone in arm.data.bones}
    meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
    shape_keys = {obj.name: [block.name for block in obj.data.shape_keys.key_blocks
                             if block.name != "Basis"]
                  for obj in meshes if obj.data.shape_keys}
    shape_keys = {name: keys for name, keys in shape_keys.items() if keys}
    aliases: dict[str, str] = {}
    confidence: dict[str, float] = {}
    unmapped: list[str] = []
    for bone in bones:
        standard, score = match_control(bone)
        if standard and standard not in aliases.values():
            aliases[bone] = standard
            confidence[standard] = score
        elif standard is None:
            unmapped.append(bone)
    all_keys = sorted({key for keys in shape_keys.values() for key in keys})
    biped = {"thigh.L", "thigh.R"} <= set(aliases.values())
    profile = CE.CharacterProfile(
        character_id=character_id,
        species="humanoid" if biped else "creature",
        rig_type="biped" if biped else "static",
        bones=tuple(bones), shape_keys=tuple(all_keys),
        materials=tuple(sorted({slot.material.name for obj in meshes
                                for slot in obj.material_slots if slot.material})),
        bone_aliases=aliases,
        proportions={"scale": round(max(arm.dimensions), 4) or 1.0},
        movement=tuple(CE.SEMANTIC_ACTIONS))
    analysis = CE.analyze_rig(profile)
    low = sorted(name for name, score in confidence.items() if score < 0.7)
    notes = ([f"unmapped_bones={len(unmapped)}"] if unmapped else []) + \
            (["speech_capability_missing"] if not analysis["capabilities"]["speech"] else []) + \
            ([("low_confidence=" + ",".join(low))] if low else [])
    return {
        "schema": "ahos.rig-analysis.v1", "source": source,
        "character_id": character_id,
        "status": "OK" if analysis["status"] == "OK" and not low else "PARTIAL",
        "profile": profile.to_dict(), "analysis": analysis,
        "confidence": confidence, "unmapped_bones": unmapped,
        "armature": {"name": arm.name, "bone_count": len(bones),
                     "parents": parents,
                     "scale": [round(v, 4) for v in arm.scale],
                     "location": [round(v, 4) for v in arm.location]},
        "meshes": [{"name": obj.name, "vertices": len(obj.data.vertices),
                    "dimensions": [round(v, 4) for v in obj.dimensions]}
                   for obj in meshes],
        "shape_keys": shape_keys,
        "actions": [{"name": a.name, "frames": [round(v, 2) for v in a.frame_range]}
                    for a in bpy.data.actions],
        "nla_tracks": [t.name for t in (arm.animation_data.nla_tracks
                                        if arm.animation_data else [])],
        "notes": notes,
    }


report = analyze()
os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
with open(out_path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)
print("RIG_ANALYSIS_%s character=%s bones=%d shape_keys=%d actions=%d unmapped=%d"
      % (report.get("status", "FAILED"), report.get("character_id"),
         report.get("armature", {}).get("bone_count", 0),
         len(report.get("profile", {}).get("shape_keys", [])),
         len(report.get("actions", [])), len(report.get("unmapped_bones", []))))
