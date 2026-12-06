"""İki karakterli, iki çekimli sahne: mevcut rigli .blend'leri birleştirir ve render eder.

    blender -b aden-rigged.blend --factory-startup --python build_two_shot.py -- \
        <kaan-rigged.blend> <cues.json> <out_dir>

Çekim 1 (kare 1-192): geniş plan, aden yürür, kaan el sallar + konuşur.
Çekim 2 (kare 193-384): aden orta plan, konuşur; kaan arkada yürür.
"""
from __future__ import annotations

import json
import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
second_blend = argv[0]
cues_path = argv[1]
out_dir = argv[2]
if len(argv) != 5 or not argv[3] or not argv[4] or argv[3] == argv[4]:
    raise SystemExit("SCENE_CHARACTER_IDS_INVALID")
first_id, second_id = argv[3], argv[4]
os.makedirs(out_dir, exist_ok=True)

FPS = 24
WIDTH, HEIGHT = 640, 360
SHOT_FRAMES = 192  # 8 sn x 24 fps


def log(msg: str) -> None:
    print("[SCENE] " + msg)


def pick_action(base: str, suffixed: bool):
    if suffixed:
        for action in bpy.data.actions:
            if action.name.startswith(base + "."):
                return action
        return None
    return bpy.data.actions.get(base)


def assign_action(arm, action) -> str | None:
    if arm is None or action is None:
        return None
    arm.animation_data_create()
    arm.animation_data.action = action
    return action.name


# --- 1) ikinci karakteri kütüphaneden yükle ---------------------------------
before = {obj.name for obj in bpy.data.objects}
with bpy.data.libraries.load(str(second_blend)) as (src, dst):
    dst.objects = list(src.objects)
    dst.actions = list(src.actions)
new_objects = [obj for obj in bpy.data.objects if obj.name not in before]
for obj in new_objects:
    if obj.name not in bpy.context.scene.collection.objects:
        try:
            bpy.context.scene.collection.objects.link(obj)
        except RuntimeError:
            pass
log(f"appended {len(new_objects)} objects from {os.path.basename(second_blend)}")

roots = [obj for obj in new_objects if obj.parent is None]
for obj in roots:
    obj.location.x += 1.75
    obj.rotation_euler.z += math.radians(-22.0)
second_arm = next((obj for obj in new_objects if obj.type == "ARMATURE"), None)
first_arm = next((obj for obj in bpy.data.objects
                  if obj.type == "ARMATURE" and obj not in new_objects), None)
if first_arm is None or second_arm is None:
    print("SCENE_FAILED: armature missing")
    raise SystemExit(3)
first_arm.location.x -= 0.55
first_arm.rotation_euler.z += math.radians(18.0)
log(f"{first_id}={first_arm.name} {second_id}={second_arm.name}")


# --- 2) ağız animasyonu (ses zarfından gelen ipuçları) ----------------------
cues = {}
if os.path.isfile(cues_path):
    with open(cues_path, encoding="utf-8") as handle:
        cues = json.load(handle)


def mouth_meshes(character_objects):
    rows = []
    for obj in character_objects:
        if obj.type != "MESH" or not obj.data.shape_keys:
            continue
        if "mouth_open" in obj.data.shape_keys.key_blocks:
            rows.append(obj.data.shape_keys.key_blocks["mouth_open"])
    return rows


first_mouths = mouth_meshes([obj for obj in bpy.data.objects if obj not in new_objects])
second_mouths = mouth_meshes(new_objects)


def keyframe_mouths(blocks, cues_rows, label: str) -> int:
    if not blocks or not cues_rows:
        return 0
    for block in blocks:
        block.value = 0.0
        block.keyframe_insert("value", frame=1)
    for row in cues_rows:
        frame = max(1, int(round(float(row["t"]) * FPS)) + 1)
        value = max(0.0, min(1.0, float(row["v"])))
        for block in blocks:
            block.value = value
            block.keyframe_insert("value", frame=frame)
    for block in blocks:
        block.value = 0.0
        block.keyframe_insert("value", frame=SHOT_FRAMES * 2)
    log(f"mouth cues {label}: {len(cues_rows)}")
    return len(cues_rows)


count_a = keyframe_mouths(first_mouths, cues.get(first_id, []), first_id)
count_b = keyframe_mouths(second_mouths, cues.get(second_id, []), second_id)

# --- 3) kameralar -----------------------------------------------------------
def look_at(camera, target: Vector) -> None:
    direction = target - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


scene = bpy.context.scene
scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.show_cavity = True
scene.render.resolution_x, scene.render.resolution_y = WIDTH, HEIGHT
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.fps = FPS
world = scene.world or bpy.data.worlds.new("AHOS_WORLD")
scene.world = world
world.use_nodes = True
background = world.node_tree.nodes.get("Background")
if background:
    background.inputs[0].default_value = (0.92, 0.93, 0.96, 1.0)
if "AHOS_SUN" not in bpy.data.objects:
    light_data = bpy.data.lights.new("AHOS_SUN", type="SUN")
    light_data.energy = 3.2
    light = bpy.data.objects.new("AHOS_SUN", light_data)
    light.rotation_euler = (math.radians(58), 0, math.radians(28))
    scene.collection.objects.link(light)

wide = bpy.data.objects.new("CAM_WIDE", bpy.data.cameras.new("CAM_WIDE"))
wide.data.lens = 42
wide.location = (0.35, -5.4, 1.75)
look_at(wide, Vector((0.35, 0, 1.05)))
scene.collection.objects.link(wide)

medium = bpy.data.objects.new("CAM_MED", bpy.data.cameras.new("CAM_MED"))
medium.data.lens = 62
medium.location = (-0.55, -2.25, 1.35)
look_at(medium, Vector((-0.5, 0, 1.02)))
scene.collection.objects.link(medium)

# --- 4) iki çekim ----------------------------------------------------------
def keyframe_jaw(arm, cues_rows) -> int:
    bone = arm.pose.bones.get("jaw")
    if bone is None or not cues_rows:
        return 0
    bone.rotation_mode = "XYZ"
    bone.rotation_euler = (0.0, 0.0, 0.0)
    bone.keyframe_insert("rotation_euler", index=0, frame=1)
    for row in cues_rows:
        frame = max(1, int(round(float(row["t"]) * FPS)) + 1)
        bone.rotation_euler.x = -0.22 * max(0.0, min(1.0, float(row["v"])))
        bone.keyframe_insert("rotation_euler", index=0, frame=frame)
    bone.rotation_euler.x = 0.0
    bone.keyframe_insert("rotation_euler", index=0, frame=SHOT_FRAMES * 2)
    return len(cues_rows)


def render_shot(camera, start: int, end: int, folder: str, shot_name: str) -> None:
    scene.camera = camera
    scene.frame_start, scene.frame_end = start, end
    target = os.path.join(out_dir, folder)
    os.makedirs(target, exist_ok=True)
    scene.render.filepath = os.path.join(target, "")
    bpy.ops.render.render(animation=True)
    log(f"shot {shot_name}: frames {start}-{end} -> {target}")
    with open(os.path.join(out_dir, f"mouth-track-{shot_name}.json"), "w",
              encoding="utf-8") as handle:
        json.dump(sample_mouth(camera, start, end), handle)
    with open(os.path.join(out_dir, f"feet-{shot_name}.json"), "w",
              encoding="utf-8") as handle:
        json.dump(sample_feet(start, end), handle)



log(f"actions: {first_id} walk=" + str(assign_action(first_arm, pick_action("walk_cycle", False))) +
    f" {second_id} wave=" + str(assign_action(second_arm, pick_action("idle_wave", True))))


# --- 4a) ağız ve ayak izleme (kamera uzayında) ------------------------------
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402


def mouth_object(character_objects):
    for obj in character_objects:
        if obj.type == "MESH" and obj.data.shape_keys and \
                "mouth_open" in obj.data.shape_keys.key_blocks:
            return obj
    return None


first_mouth_obj = mouth_object([obj for obj in bpy.data.objects if obj not in new_objects])
second_mouth_obj = mouth_object(new_objects)


def project_box(obj, camera) -> list[float] | None:
    if obj is None:
        return None
    scene = bpy.context.scene
    xs, ys = [], []
    for corner in obj.bound_box:
        co = world_to_camera_view(scene, camera, obj.matrix_world @ Vector(corner))
        xs.append(co.x)
        ys.append(co.y)
    return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]


def sample_mouth(camera, start: int, end: int) -> list[dict]:
    rows = []
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        rows.append({"f": frame, first_id: project_box(first_mouth_obj, camera),
                     second_id: project_box(second_mouth_obj, camera)})
    return rows


def feet_world(arm) -> dict:
    out = {}
    for name in ("foot.L", "foot.R"):
        bone = arm.pose.bones.get(name)
        if bone:
            head = arm.matrix_world @ bone.head
            out[name] = [round(head.x, 4), round(head.y, 4), round(head.z, 4)]
    return out


def sample_feet(start: int, end: int) -> list[dict]:
    rows = []
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        rows.append({"f": frame, first_id: feet_world(first_arm),
                     second_id: feet_world(second_arm)})
    return rows

keyframe_jaw(second_arm, cues.get(second_id, []))
render_shot(wide, 1, SHOT_FRAMES, "shot1", "wide")

log(f"actions: {first_id} wave=" + str(assign_action(first_arm, pick_action("idle_wave", False))) +
    f" {second_id} walk=" + str(assign_action(second_arm, pick_action("walk_cycle", True))))
keyframe_jaw(first_arm, cues.get(first_id, []))
render_shot(medium, SHOT_FRAMES + 1, SHOT_FRAMES * 2, "shot2", "medium")

with open(os.path.join(out_dir, "scene-manifest.json"), "w", encoding="utf-8") as handle:
    json.dump({"fps": FPS, "width": WIDTH, "height": HEIGHT,
               "shots": [{"name": "wide", "start": 1, "end": SHOT_FRAMES},
                         {"name": "medium", "start": SHOT_FRAMES + 1,
                          "end": SHOT_FRAMES * 2}],
               "characters": {first_id: first_arm.name, second_id: second_arm.name},
               "mouth_cues": {first_id: count_a, second_id: count_b},
               "actions": sorted(action.name for action in bpy.data.actions)}, handle, indent=2)
print("SCENE_OK shots=2 frames=%d cues=%d/%d" % (SHOT_FRAMES * 2, count_a, count_b))

