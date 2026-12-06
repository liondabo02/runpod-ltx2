"""Riglenmiş .blend'den aksiyon karelerini render eder (Workbench, CPU, hızlı).

    blender -b rigged.blend --factory-startup --python render_rig_action.py -- \
        <out_dir> <action_name> <frames> <size>

Kamera/ışık dosyada yoksa üretir. Kareler `000.png` biçiminde yazılır.
"""
from __future__ import annotations

import math
import os
import sys

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
out_dir = argv[0] if argv else "frames"
action_name = argv[1] if len(argv) > 1 else ""
frames = int(argv[2]) if len(argv) > 2 else 24
size = int(argv[3]) if len(argv) > 3 else 512
os.makedirs(out_dir, exist_ok=True)

armature = next((obj for obj in bpy.data.objects if obj.type == "ARMATURE"), None)
if armature is None:
    print("RENDER_FAILED: no armature")
    raise SystemExit(3)

action = bpy.data.actions.get(action_name) if action_name else None
if action is None:
    action = next(iter(bpy.data.actions), None)
if action is None:
    print("RENDER_FAILED: no action")
    raise SystemExit(4)
armature.animation_data_create()
armature.animation_data.action = action
start, end = action.frame_range

meshes = [obj for obj in bpy.data.objects if obj.type == "MESH"]
points = []
for obj in meshes:
    for corner in obj.bound_box:
        points.append(obj.matrix_world @ Vector(corner))
if not points:
    print("RENDER_FAILED: no mesh")
    raise SystemExit(5)
low = Vector((min(p.x for p in points), min(p.y for p in points), min(p.z for p in points)))
high = Vector((max(p.x for p in points), max(p.y for p in points), max(p.z for p in points)))
centre = (low + high) / 2
extent = max(high.x - low.x, high.y - low.y, high.z - low.z)

scene = bpy.context.scene
camera = bpy.data.objects.get("AHOS_CAM")
if camera is None:
    data = bpy.data.cameras.new("AHOS_CAM")
    camera = bpy.data.objects.new("AHOS_CAM", data)
    scene.collection.objects.link(camera)
distance = extent * 2.1
camera.location = (centre.x, centre.y - distance, centre.z + extent * 0.12)
camera.rotation_euler = (math.radians(90), 0, 0)
camera.data.lens = 50
scene.camera = camera

if "AHOS_SUN" not in bpy.data.objects:
    light_data = bpy.data.lights.new("AHOS_SUN", type="SUN")
    light_data.energy = 3.0
    light = bpy.data.objects.new("AHOS_SUN", light_data)
    light.rotation_euler = (math.radians(55), 0, math.radians(30))
    scene.collection.objects.link(light)

scene.render.engine = "BLENDER_WORKBENCH"
scene.display.shading.light = "STUDIO"
scene.display.shading.color_type = "MATERIAL"
scene.display.shading.show_shadows = False
scene.display.shading.show_cavity = True
scene.render.resolution_x = size
scene.render.resolution_y = size
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.film_transparent = False
world = scene.world or bpy.data.worlds.new("AHOS_WORLD")
scene.world = world
world.use_nodes = True
background = world.node_tree.nodes.get("Background")
if background:
    background.inputs[0].default_value = (0.93, 0.93, 0.95, 1.0)

written = 0
for index in range(frames):
    frame = start + (end - start) * index / max(1, frames - 1)
    scene.frame_set(int(round(frame)))
    scene.render.filepath = os.path.join(out_dir, f"{index:03d}.png")
    bpy.ops.render.render(write_still=True)
    written += 1

print(f"RENDER_OK action={action.name} frames={written} size={size} "
      f"range={int(start)}-{int(end)}")
