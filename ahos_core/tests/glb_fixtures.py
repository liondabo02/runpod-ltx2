"""Test için sentetik GLB üretir (gerçek ikili yapı; sahte JSON değil).

Üretilen dosyalar `glb_inspect` tarafından gerçekten parse edilir.
"""
from __future__ import annotations

import json
import struct
from pathlib import Path

REQUIRED_BONES = (
    "root", "hips", "spine", "neck", "head", "jaw", "eye.L", "eyelid.L",
    "shoulder.L", "upper_arm.L", "forearm.L", "hand.L", "thigh.L", "shin.L", "foot.L",
    "eye.R", "eyelid.R", "shoulder.R", "upper_arm.R", "forearm.R", "hand.R",
    "thigh.R", "shin.R", "foot.R",
)


class _Bin:
    def __init__(self) -> None:
        self.data = bytearray()
        self.views: list[dict] = []
        self.accessors: list[dict] = []

    def _view(self, payload: bytes) -> int:
        while len(self.data) % 4:
            self.data.append(0)
        offset = len(self.data)
        self.data.extend(payload)
        self.views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(payload)})
        return len(self.views) - 1

    def add(self, rows, component: str, type_name: str, count: int) -> int:
        values = []
        for row in rows:
            values.extend(row if isinstance(row, (tuple, list)) else (row,))
        fmt = {"f": "f", "H": "H", "B": "B"}[component]
        payload = struct.pack("<" + fmt * len(values), *values)
        accessor = {"bufferView": self._view(payload), "componentType":
                    {"f": 5126, "H": 5123, "B": 5121}[component],
                    "count": len(rows), "type": type_name}
        self.accessors.append(accessor)
        return len(self.accessors) - 1


def build_glb(path: str | Path, *, with_skin: bool = True,
              with_skinning_attributes: bool = True, zero_weights: bool = False,
              out_of_range: bool = False, bone_names: tuple[str, ...] = REQUIRED_BONES,
              animations: tuple[str, ...] = ("idle_wave", "blink_smile", "walk_cycle"),
              animation_seconds: float = 1.0, truncate: bool = False) -> Path:
    binary = _Bin()
    joints = len(bone_names)
    vertices = [(0.0, 0.0, 0.0), (0.2, 0.0, 0.0), (0.0, 0.3, 0.0)]
    position = binary.add(vertices, "f", "VEC3", 3)
    attributes = {"POSITION": position}
    if with_skin and with_skinning_attributes:
        joint_ref = 99 if out_of_range else 0
        attributes["JOINTS_0"] = binary.add(
            [(joint_ref, 0, 0, 0)] * 3, "B", "VEC4", 3)
        weight_row = (0.0, 0.0, 0.0, 0.0) if zero_weights else (1.0, 0.0, 0.0, 0.0)
        attributes["WEIGHTS_0"] = binary.add([weight_row] * 3, "f", "VEC4", 3)

    nodes = [{"name": name} for name in bone_names]
    nodes.append({"name": "AdenMesh", "mesh": 0})
    mesh_node = len(nodes) - 1
    gltf: dict = {
        "asset": {"version": "2.0", "generator": "ahos-test-fixture"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": [{"name": "Body", "primitives": [
            {"attributes": attributes, "mode": 4}]}],
        "accessors": binary.accessors,
        "bufferViews": binary.views,
        "buffers": [{"byteLength": len(binary.data)}],
    }
    if with_skin:
        identity = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0,
                    0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
        ibm = binary.add([identity] * joints, "f", "MAT4", joints)
        gltf["skins"] = [{"joints": list(range(joints)),
                          "inverseBindMatrices": ibm,
                          "skeleton": 0}]
        gltf["accessors"] = binary.accessors

    animation_rows = []
    for name in animations:
        times = binary.add([0.0, animation_seconds], "f", "SCALAR", 2)
        values = binary.add([(0.0, 0.0, 0.0), (0.0, 0.1, 0.0)], "f", "VEC3", 2)
        animation_rows.append({
            "name": name,
            "samplers": [{"input": times, "output": values, "interpolation": "LINEAR"}],
            "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
        })
    if animation_rows:
        gltf["animations"] = animation_rows
        gltf["accessors"] = binary.accessors

    gltf["buffers"][0]["byteLength"] = len(binary.data)
    payload = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    payload += b" " * ((4 - len(payload) % 4) % 4)
    blob = bytes(binary.data) + b"\x00" * ((4 - len(binary.data) % 4) % 4)
    total = 12 + 8 + len(payload) + 8 + len(blob)
    out = bytearray()
    out += struct.pack("<4sII", b"glTF", 2, total)
    out += struct.pack("<II", len(payload), 0x4E4F534A) + payload
    out += struct.pack("<II", len(blob), 0x004E4942) + blob
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if truncate:
        target.write_bytes(bytes(out)[: len(out) // 2])
    else:
        target.write_bytes(bytes(out))
    return target
