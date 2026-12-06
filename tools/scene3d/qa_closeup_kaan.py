"""Kaan yakın plan QA render'ı: ağız animasyonu gerçekten çalışıyor mu?

    blender -b aden-rigged.blend --factory-startup --python qa_closeup_kaan.py -- \
        <kaan-rigged.blend> <cues.json> <out_dir> [amp]

Yalnız ölçüm çözünürlüğünü artırır; animasyon parametreleri ana sahneyle aynıdır.
Çıktı: closeup-frames/*.png + closeup-mouth-track.json
"""
from __future__ import annotations

import json
import math
import os
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
second_blend, cues_path, out_dir = argv[0], argv[1], argv[2]
amplitude = float(argv[3]) if len(argv) > 3 else -0.22
FPS = 24
WIDTH, HEIGHT = 480, 270
FRAMES = 168  # kaan repliği 1.3-5.0 s + pay
os.makedirs(out_dir, exist_ok=True)

with open(cues_path, encoding="utf-8") as handle:
    cues = json.load(handle).get("kaan", [])

before = {obj.name for obj in bpy.data.objects}
with bpy.data.libraries.load(str(second_blend)) as (src, dst):
    dst.objects = list(src.objects)
    dst.actions = list(src.actions)
new_objects = [obj for obj in bpy.data.objects if obj.name not in before]
for obj in new_objects:
    try:
        bpy.context.scene.collection.objects.link(obj)
    except RuntimeError:
        pass

arm = next((obj for obj in new_objects if obj.type == "ARMATURE"), None)
if arm is None:
    print("CLOSEUP_FAILED:no armature")
    raise SystemExit(3)
for obj in bpy.data.objects:
    if obj not in new_objects and obj.type != "CAMERA" and obj.type != "LIGHT":
        obj.hide_render = True
        obj.hide_viewport = True

action = None
mode = argv[4] if len(argv) > 4 else "idle_wave"
for candidate in bpy.data.actions:
    if candidate.name.startswith(mode):
        action = candidate
        break
if action:
    arm.animation_data_create()
    arm.animation_data.action = action

mouths = []
for obj in bpy.data.objects:
    if obj.type == "MESH" and obj.data.shape_keys and \
            "mouth_open" in obj.data.shape_keys.key_blocks:
        mouths.append(obj.data.shape_keys.key_blocks["mouth_open"])
for block in mouths:
    block.value = 0.0
    block.keyframe_insert("value", frame=1)
    for row in cues:
        frame = max(1, int(round(float(row["t"]) * FPS)) + 1)
        block.value = max(0.0, min(1.0, float(row["v"])))
        block.keyframe_insert("value", frame=frame)
    block.value = 0.0
    block.keyframe_insert("value", frame=FRAMES)

jaw = arm.pose.bones.get("jaw")
jaw_keys = 0
if jaw is not None:
    jaw.rotation_mode = "XYZ"
    jaw.rotation_euler = (0.0, 0.0, 0.0)
    jaw.keyframe_insert("rotation_euler", index=0, frame=1)
    for row in cues:
        frame = max(1, int(round(float(row["t"]) * FPS)) + 1)
        jaw.rotation_euler.x = amplitude * max(0.0, min(1.0, float(row["v"])))
        jaw.keyframe_insert("rotation_euler", index=0, frame=frame)
        jaw_keys += 1
    jaw.rotation_euler.x = 0.0
    jaw.keyframe_insert("rotation_euler", index=0, frame=FRAMES)

mouth_obj = next((obj for obj in new_objects if obj.type == "MESH"
                  and obj.data.shape_keys
                  and "mouth_open" in obj.data.shape_keys.key_blocks), None)
head_obj = next((obj for obj in new_objects if obj.type == "MESH"
                 and str(obj.name).startswith("Head")), mouth_obj)

scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
scene.render.image_settings.file_format = "PNG"
scene.render.fps = FPS
world = scene.world or bpy.data.worlds.new("W")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
if bg:
    bg.inputs[0].default_value = (0.92, 0.93, 0.96, 1.0)

centre = Vector((0.0, 0.0, 0.0))
head_size = 0.2
if head_obj is not None:
    points = [head_obj.matrix_world @ Vector(corner) for corner in head_obj.bound_box]
    centre = sum(points, Vector()) / len(points)
    head_size = max((max(p[i] for p in points) - min(p[i] for p in points))
                    for i in range(3))
# Kadraj garantisi: kafa boyutundan mesafe türet (bbox kadraj dışına taşmasın).
distance = max(0.55, head_size * 3.4)
camera = bpy.data.objects.new("QA_CAM", bpy.data.cameras.new("QA_CAM"))
camera.data.lens = 50
camera.location = (centre.x, centre.y - distance, centre.z)
look = centre - camera.location
camera.rotation_euler = look.to_track_quat("-Z", "Y").to_euler()
scene.collection.objects.link(camera)
scene.camera = camera

track = []
folder = os.path.join(out_dir, "closeup-frames")
os.makedirs(folder, exist_ok=True)
for frame in range(1, FRAMES + 1):
    scene.frame_set(frame)
    box = None
    if mouth_obj is not None:
        xs, ys = [], []
        for corner in mouth_obj.bound_box:
            co = world_to_camera_view(scene, camera,
                                      mouth_obj.matrix_world @ Vector(corner))
            xs.append(co.x)
            ys.append(co.y)
        box = [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]
    track.append({"f": frame, "kaan": box})
    scene.render.filepath = os.path.join(folder, f"{frame:04d}.png")
    bpy.ops.render.render(write_still=True)

with open(os.path.join(out_dir, "closeup-mouth-track.json"), "w", encoding="utf-8") as handle:
    json.dump(track, handle)
print(f"CLOSEUP_OK frames={FRAMES} cues={len(cues)} jaw_keys={jaw_keys} "
      f"mouth_meshes={len(mouths)} amp={amplitude} center={[round(v,3) for v in centre]}")
