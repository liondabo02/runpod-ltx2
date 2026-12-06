"""Gerçek keyframe uygulaması: analiz + cues → jaw/shape-key animasyonu ve ölçüm.

    blender -b <model.blend> --factory-startup --python retarget_apply.py -- \
        <analysis.json> <cues.json> <out.json> [jaw_sign]

Analizin ürettiği alias haritasını kullanır; karakter adına bakmaz.
Eksik kanal varsa sessizce atlamaz, `missing` alanına yazar.
"""
from __future__ import annotations

import json
import math
import os
import sys

import bpy

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "ahos_core"))
from ahos import character_engine as CE  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
analysis_path, cues_path, out_path = argv[0], argv[1], argv[2]
sign_override = float(argv[3]) if len(argv) > 3 else None
FPS = 24

analysis = json.loads(open(analysis_path, encoding="utf-8").read())
profile = analysis.get("profile") or {}
cues = json.loads(open(cues_path, encoding="utf-8").read())
if isinstance(cues, dict):
    cues = cues.get("cues") or next(iter(cues.values()), [])
aliases = {bone: standard for bone, standard in (profile.get("bone_aliases") or {}).items()}
calibration = profile.get("calibration") or {}
sign = float(sign_override if sign_override is not None
             else calibration.get("jaw_sign", 1.0))

armatures = [obj for obj in bpy.data.objects if obj.type == "ARMATURE"]
if not armatures:
    print("RETARGET_FAILED:no armature")
    raise SystemExit(3)
arm = armatures[0]
jaw_name = next((bone for bone, standard in aliases.items() if standard == "jaw"), None)
jaw_bone = arm.pose.bones.get(jaw_name) if jaw_name else None

mouth_blocks = []
for obj in bpy.data.objects:
    if obj.type == "MESH" and obj.data.shape_keys:
        block = obj.data.shape_keys.key_blocks.get("mouth_open")
        if block is not None:
            mouth_blocks.append(block)
missing = []
if jaw_bone is None:
    missing.append("jaw")
if not mouth_blocks:
    missing.append("mouth_open")

frames = [max(1, int(round(float(cue["t"]) * FPS)) + 1) for cue in cues] or [1]
last = max(frames) + FPS
if jaw_bone is not None:
    jaw_bone.rotation_mode = "XYZ"
    jaw_bone.rotation_euler = (0.0, 0.0, 0.0)
    jaw_bone.keyframe_insert("rotation_euler", index=0, frame=1)
for block in mouth_blocks:
    block.value = 0.0
    block.keyframe_insert("value", frame=1)
for cue in cues:
    frame = max(1, int(round(float(cue["t"]) * FPS)) + 1)
    value = max(0.0, min(1.0, float(cue.get("v") or 0.0)))
    for block in mouth_blocks:
        block.value = round(min(1.0, value * float(calibration.get("mouth_gain", 1.0))), 4)
        block.keyframe_insert("value", frame=frame)
    if jaw_bone is not None:
        jaw_bone.rotation_euler.x = sign * 0.26 * value
        jaw_bone.keyframe_insert("rotation_euler", index=0, frame=frame)
for block in mouth_blocks:
    block.value = 0.0
    block.keyframe_insert("value", frame=last)
if jaw_bone is not None:
    jaw_bone.rotation_euler.x = 0.0
    jaw_bone.keyframe_insert("rotation_euler", index=0, frame=last)

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, last
scene.render.fps = FPS
aperture, envelope = [], []
by_frame = {}
for cue in cues:
    by_frame[int(round(float(cue["t"]) * FPS)) + 1] = max(
        by_frame.get(int(round(float(cue["t"]) * FPS)) + 1, 0.0),
        float(cue.get("v") or 0.0))
for frame in range(1, last + 1):
    scene.frame_set(frame)
    mouth_value = max((block.value for block in mouth_blocks), default=0.0)
    jaw_deg = math.degrees(abs(jaw_bone.rotation_euler.x)) if jaw_bone else 0.0
    aperture.append(CE.mesh_space_aperture(mouth_value, jaw_deg,
                                           {"jaw_gain": 1.0 / 25.0}))
    envelope.append(by_frame.get(frame, 0.0))

mean = sum(aperture) / len(aperture)
std = math.sqrt(sum((v - mean) ** 2 for v in aperture) / len(aperture))
speech = [(a, e) for a, e in zip(aperture, envelope) if e > 0.05]
corr = CE.plan_acting  # placeholder to avoid unused import lint; replaced below
def _pearson(xs, ys):
    n = min(len(xs), len(ys))
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs[:n], ys[:n]))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs[:n]) * sum((y - my) ** 2 for y in ys[:n]))
    return round(num / den, 3) if den else 0.0

r = _pearson([a for a, _ in speech], [e for _, e in speech]) if len(speech) > 2 else 0.0
status = "READY" if std > 0.01 and r > 0.5 and not missing else "FAILED"
report = {"schema": "ahos.retarget-report.v1", "character_id": profile.get("character_id"),
          "jaw_bone": jaw_name, "jaw_sign": sign, "shape_key_blocks": len(mouth_blocks),
          "missing_channels": missing, "frames": last, "fps": FPS,
          "aperture": {"min": round(min(aperture), 4), "max": round(max(aperture), 4),
                       "mean": round(mean, 4), "std": round(std, 4)},
          "lip_sync_correlation": r, "status": status,
          "series_sample": [round(v, 4) for v in aperture[::12]]}
with open(out_path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, ensure_ascii=False, indent=2)
print("RETARGET_%s jaw=%s sign=%s blocks=%d aperture_std=%.4f r=%s missing=%s"
      % (status, jaw_name, sign, len(mouth_blocks), std, r, missing))
