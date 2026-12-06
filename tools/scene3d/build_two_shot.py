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
QA_ONLY = "--qa-only" in argv[3:]
MOUTH_PROBE = "--mouth-probe" in argv[3:]
os.makedirs(out_dir, exist_ok=True)
sys.path.insert(0, os.path.dirname(__file__))
from lipsync_contract import sparse_scene_cues_to_values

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
log(f"aden={first_arm.name} kaan={second_arm.name}")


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
    if not blocks:
        log("NO_MOUTH_SHAPE_KEY:" + label)
        return 0
    total = SHOT_FRAMES * 2
    values = sparse_scene_cues_to_values(cues_rows, total_frames=total, fps=FPS)
    for block in blocks:
        for index, value in enumerate(values):
            block.value = value
            block.keyframe_insert("value", frame=index + 1)
    log(f"mouth cues {label}: {len(cues_rows)} active_frames={sum(v>0 for v in values)}")
    return len(cues_rows)


count_a = keyframe_mouths(first_mouths, cues.get("aden", []), "aden")
count_b = keyframe_mouths(second_mouths, cues.get("kaan", []), "kaan")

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
def render_shot(camera, start: int, end: int, folder: str, shot_name: str) -> None:
    if QA_ONLY:
        log(f"shot {shot_name}: render skipped in QA_ONLY mode")
        return
    scene.camera = camera
    scene.frame_start, scene.frame_end = start, end
    target = os.path.join(out_dir, folder)
    os.makedirs(target, exist_ok=True)
    scene.render.filepath = os.path.join(target, "")
    bpy.ops.render.render(animation=True)
    log(f"shot {shot_name}: frames {start}-{end} -> {target}")


log("actions: aden walk=" + str(assign_action(first_arm, pick_action("walk_cycle", False))) +
    " kaan wave=" + str(assign_action(second_arm, pick_action("idle_wave", True))))
render_shot(wide, 1, SHOT_FRAMES, "shot1", "wide")

log("actions: aden wave=" + str(assign_action(first_arm, pick_action("idle_wave", False))) +
    " kaan walk=" + str(assign_action(second_arm, pick_action("walk_cycle", True))))
render_shot(medium, SHOT_FRAMES + 1, SHOT_FRAMES * 2, "shot2", "medium")

# Independent Blender-evaluated mouth curves are sampled across the
# full scene timeline; no guessed image ROI or off-by-shot indexing.
curve_frames = {"aden": [], "kaan": []}
for global_frame in range(1, SHOT_FRAMES * 2 + 1):
    scene.frame_set(global_frame)
    for label, blocks in (("aden", first_mouths), ("kaan", second_mouths)):
        curve_frames[label].append(
            round(sum(float(block.value) for block in blocks) / len(blocks), 5)
            if blocks else 0.0)
with open(os.path.join(out_dir, "mouth-curves.json"), "w", encoding="utf-8") as handle:
    json.dump({"fps": FPS, "total_frames": SHOT_FRAMES * 2,
               "source": "Blender evaluated shape-key property per frame",
               "curves": curve_frames,
               "shape_key_counts": {"aden": len(first_mouths),
                                    "kaan": len(second_mouths)},
               "visual_lipsync_verified": False}, handle, indent=2)

# Render pairs at identical frames, cameras and poses with only the mouth
# openness changed. This measures actual visible shape-key deformation
# independently of audio timing; it cannot prove phoneme articulation.
if MOUTH_PROBE:
    from bpy_extras.object_utils import world_to_camera_view

    probe_rows = []
    for label, frame, camera, mouth_blocks, character_objects in (
        ("kaan", 43, wide, second_mouths, new_objects),
        ("aden", 229, medium, first_mouths,
         [obj for obj in bpy.data.objects if obj not in new_objects]),
    ):
        scene.camera = camera
        scene.frame_set(frame)
        mouth_objects = [obj for obj in character_objects if obj.type == "MESH"
                         and obj.data.shape_keys
                         and "mouth_open" in obj.data.shape_keys.key_blocks]
        projected = []
        for obj in mouth_objects:
            for corner in obj.bound_box:
                uv = world_to_camera_view(scene, camera, obj.matrix_world @ Vector(corner))
                projected.append((uv.x * WIDTH, (1.0 - uv.y) * HEIGHT))
        region = None
        if projected:
            xs = [p[0] for p in projected]
            ys = [p[1] for p in projected]
            region = [
                max(0, int(min(xs)) - 12), max(0, int(min(ys)) - 12),
                min(WIDTH, int(max(xs)) + 13), min(HEIGHT, int(max(ys)) + 13),
            ]
        filenames = {}
        original_values = [block.value for block in mouth_blocks]
        for tag, openness in (("closed", 0.0), ("open", 1.0)):
            for block in mouth_blocks:
                block.value = openness
                block.keyframe_insert("value", frame=frame)
            scene.frame_set(frame)
            log(f"probe {label} {tag}: evaluated="+repr(
                [round(block.value,4) for block in mouth_blocks]))
            filename = f"mouth-probe-{label}-{tag}.png"
            scene.render.filepath = os.path.join(out_dir, filename)
            bpy.ops.render.render(write_still=True)
            filenames[tag] = filename
        for block, value in zip(mouth_blocks, original_values):
            block.value = value
        probe_rows.append({"character_id": label, "global_frame": frame,
                           "camera": camera.name, "mouth_roi": region,
                           "mouth_shape_keys": len(mouth_blocks),
                           "images": filenames, "visual_motion_pass": False})
    with open(os.path.join(out_dir, "mouth-probes.json"), "w", encoding="utf-8") as handle:
        json.dump({"schema": "ahos-mouth-render-probes/1",
                   "characters": probe_rows,
                   "visual_lipsync_approved": False}, handle, indent=2)

with open(os.path.join(out_dir, "scene-manifest.json"), "w", encoding="utf-8") as handle:
    json.dump({"fps": FPS, "width": WIDTH, "height": HEIGHT,
               "shots": [{"name": "wide", "start": 1, "end": SHOT_FRAMES},
                         {"name": "medium", "start": SHOT_FRAMES + 1,
                          "end": SHOT_FRAMES * 2}],
               "characters": [first_arm.name, second_arm.name],
               "mouth_cues": {"aden": count_a, "kaan": count_b},
               "actions": sorted(action.name for action in bpy.data.actions)}, handle, indent=2)
print("SCENE_OK shots=2 frames=%d cues=%d/%d" % (SHOT_FRAMES * 2, count_a, count_b))

