"""GLB (glTF 2.0 binary) denetimi — saf Python, Blender gerektirmez.

Gerçek dosyayı açar, JSON/BIN parçalarını doğrular, skin/joint/weight/animation
verisini **ikili tampondan** okur. Sahte `.glb` bu denetimden geçemez.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from . import rig_contract as C

COMPONENT = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2),
             5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4,
              "MAT2": 4, "MAT3": 9, "MAT4": 16}
NORMALIZE = {5120: 127.0, 5121: 255.0, 5122: 32767.0, 5123: 65535.0}
JSON_CHUNK, BIN_CHUNK = 0x4E4F534A, 0x004E4942


class GlbError(ValueError):
    """Bozuk veya desteklenmeyen GLB."""


def load_glb(path: str | Path) -> dict:
    raw = Path(path).read_bytes()
    if len(raw) < 12:
        raise GlbError("GLB_TOO_SHORT")
    magic, version, length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF":
        raise GlbError("GLB_MAGIC_INVALID")
    if version != 2:
        raise GlbError(f"GLB_VERSION_UNSUPPORTED:{version}")
    if length != len(raw):
        raise GlbError(f"GLB_LENGTH_MISMATCH:{length}!={len(raw)}")
    chunks: list[tuple[int, int, int]] = []
    offset = 12
    while offset + 8 <= length:
        clen, ctype = struct.unpack_from("<II", raw, offset)
        start = offset + 8
        if start + clen > length:
            raise GlbError("GLB_CHUNK_TRUNCATED")
        chunks.append((ctype, clen, start))
        offset = start + clen
    if not chunks:
        raise GlbError("GLB_NO_CHUNKS")
    json_chunk = next((row for row in chunks if row[0] == JSON_CHUNK), None)
    bin_chunk = next((row for row in chunks if row[0] == BIN_CHUNK), None)
    if json_chunk is None:
        raise GlbError("GLB_JSON_CHUNK_MISSING")
    try:
        gltf = json.loads(raw[json_chunk[2]:json_chunk[2] + json_chunk[1]].decode("utf-8"))
    except ValueError as exc:
        raise GlbError(f"GLB_JSON_INVALID:{exc}") from exc
    binary = raw[bin_chunk[2]:bin_chunk[2] + bin_chunk[1]] if bin_chunk else b""
    return {"gltf": gltf, "bin": binary, "sha256": hashlib.sha256(raw).hexdigest(),
            "bytes": len(raw), "version": version}


def read_accessor(glb: dict, index: int) -> list:
    """Accessor'ı BIN tamponundan okur (normalize edilmiş tam sayılar ölçeklenir)."""
    accessors = glb["gltf"].get("accessors") or []
    if not isinstance(index, int) or index < 0 or index >= len(accessors):
        raise GlbError(f"ACCESSOR_INDEX:{index}")
    accessor = accessors[index]
    if "bufferView" not in accessor:
        return []
    views = glb["gltf"].get("bufferViews") or []
    view = views[accessor["bufferView"]]
    fmt, size = COMPONENT.get(accessor["componentType"], (None, None))
    if fmt is None:
        raise GlbError(f"COMPONENT_UNSUPPORTED:{accessor['componentType']}")
    comps = TYPE_COUNT.get(accessor["type"])
    if comps is None:
        raise GlbError(f"TYPE_UNSUPPORTED:{accessor['type']}")
    stride = view.get("byteStride") or size * comps
    base = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
    count = int(accessor["count"])
    data = glb["bin"]
    if base + stride * count > len(data) + size:
        raise GlbError("ACCESSOR_OUT_OF_BOUNDS")
    out = []
    scale = NORMALIZE.get(accessor["componentType"]) if accessor.get("normalized") else None
    for row in range(count):
        values = struct.unpack_from("<" + fmt * comps, data, base + row * stride)
        if scale:
            values = tuple(value / scale for value in values)
        out.append(values if comps > 1 else values[0])
    return out



def inspect_glb(path: str | Path, *, expected_sha256: str | None = None,
                contract: dict | None = None, min_meshes: int = 5,
                min_vertices: int = 500, weight_epsilon: float = 1e-4,
                normalize_tolerance: float = 0.01,
                require_actions: list[str] | tuple[str, ...] | None = None) -> dict:
    """GLB'yi gerçekten açıp rig/animation sözleşmesini denetler.

    `contract` verilirse 24 kemik sözleşmesi ve action adları da zorunlu olur.
    `status="PASS"` yalnız **tüm** kontroller geçerse döner.
    """
    checks: dict[str, dict] = {}
    problems: list[str] = []
    facts: dict = {"path": str(path)}

    def check(name: str, ok: bool, value=None) -> None:
        checks[name] = {"ok": bool(ok), "value": value}
        if not ok and name not in problems:
            problems.append(name)

    try:
        glb = load_glb(path)
    except GlbError as exc:
        check("glb_readable", False, str(exc))
        return {"status": "FAIL", "checks": checks, "problems": problems, "facts": facts}

    gltf = glb["gltf"]
    facts.update({"sha256": glb["sha256"], "bytes": glb["bytes"],
                  "glb_version": glb["version"],
                  "generator": (gltf.get("asset") or {}).get("generator")})
    check("glb_readable", True, glb["version"])
    check("glb_has_bin", bool(glb["bin"]), len(glb["bin"]))

    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    skins = gltf.get("skins") or []
    animations = gltf.get("animations") or []
    accessors = gltf.get("accessors") or []
    facts.update({"nodes": len(nodes), "meshes": len(meshes),
                  "materials": len(gltf.get("materials") or []),
                  "skins": len(skins), "animations": len(animations)})
    check("meshes_present", len(meshes) >= min_meshes, len(meshes))

    vertices = primitives = 0
    attributes: set[str] = set()
    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            primitives += 1
            attrs = prim.get("attributes") or {}
            attributes.update(attrs)
            pos = attrs.get("POSITION")
            if isinstance(pos, int) and 0 <= pos < len(accessors):
                vertices += int(accessors[pos].get("count") or 0)
    facts.update({"primitives": primitives, "vertices": vertices,
                  "attributes": sorted(attributes)})
    check("vertices_present", vertices >= min_vertices, vertices)
    check("skin_present", len(skins) > 0, len(skins))

    joint_names: list[str] = []
    joint_limit = 0
    if skins:
        skin = skins[0]
        joints = skin.get("joints") or []
        joint_limit = len(joints)
        joint_names = [str(nodes[index].get("name")) for index in joints
                       if 0 <= index < len(nodes)]
        facts["skin_joint_count"] = joint_limit
        facts["joint_names"] = joint_names
        check("skin_has_joints", joint_limit > 0, joint_limit)
        if skin.get("inverseBindMatrices") is not None:
            try:
                matrices = read_accessor(glb, int(skin["inverseBindMatrices"]))
                check("inverse_bind_matrices", len(matrices) == joint_limit, len(matrices))
            except GlbError as exc:
                check("inverse_bind_matrices", False, str(exc))
        else:
            check("inverse_bind_matrices", False, "missing")
        if contract is not None:
            missing = [bone for bone in C.REQUIRED_BONES if bone not in joint_names]
            extra = [name for name in joint_names if name not in C.REQUIRED_BONES]
            check("joints_contract_match", not missing and not extra,
                  {"missing": missing, "extra": extra})

    missing_joints_attr = missing_weights_attr = 0
    unweighted = not_normalized = out_of_range = 0
    for mesh in meshes:
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            joints_index, weights_index = attrs.get("JOINTS_0"), attrs.get("WEIGHTS_0")
            if joints_index is None:
                missing_joints_attr += 1
                continue
            if weights_index is None:
                missing_weights_attr += 1
                continue
            try:
                joints = read_accessor(glb, int(joints_index))
                weights = read_accessor(glb, int(weights_index))
            except GlbError:
                missing_joints_attr += 1
                continue
            for joint_row, weight_row in zip(joints, weights):
                values = weight_row if isinstance(weight_row, tuple) else (weight_row,)
                total = float(sum(values))
                if total <= weight_epsilon:
                    unweighted += 1
                elif abs(total - 1.0) > normalize_tolerance:
                    not_normalized += 1
                refs = joint_row if isinstance(joint_row, tuple) else (joint_row,)
                if any(int(ref) < 0 or int(ref) >= max(joint_limit, 1) for ref in refs):
                    out_of_range += 1
    check("joints_attribute", missing_joints_attr == 0, missing_joints_attr)
    check("weights_attribute", missing_weights_attr == 0, missing_weights_attr)
    if skins:
        check("weights_nonzero", unweighted == 0 and missing_weights_attr == 0, unweighted)
        check("weights_normalized", not_normalized == 0, not_normalized)
        check("joint_indices_in_range", out_of_range == 0, out_of_range)
    facts.update({"unweighted_vertices": unweighted,
                  "not_normalized_vertices": not_normalized,
                  "out_of_range_joint_refs": out_of_range})

    animation_names = [str(anim.get("name") or f"anim{index}")
                       for index, anim in enumerate(animations)]
    facts["animation_names"] = animation_names
    check("animations_present", len(animations) > 0, len(animations))
    if animations:
        required = list(require_actions) if require_actions is not None else (
            list(C.ACTIONS) if contract is not None else [])
        missing_actions = [name for name in required if name not in animation_names]
        check("animation_actions", not missing_actions, missing_actions)
        channels = zero_length = 0
        targets_ok = True
        for anim in animations:
            for channel in anim.get("channels") or []:
                channels += 1
                target = (channel.get("target") or {}).get("node")
                if not isinstance(target, int) or not 0 <= target < len(nodes):
                    targets_ok = False
            for sampler in anim.get("samplers") or []:
                try:
                    times = read_accessor(glb, int(sampler["input"]))
                except (GlbError, KeyError):
                    zero_length += 1
                    continue
                if not times or float(max(times)) <= 0.0:
                    zero_length += 1
        facts["animation_channels"] = channels
        check("animation_channels", channels > 0, channels)
        check("animation_targets_valid", targets_ok)
        check("animation_lengths", zero_length == 0, zero_length)

    if expected_sha256:
        check("sha256_match", glb["sha256"] == str(expected_sha256).lower(), glb["sha256"])

    facts["joint_names_len"] = len(joint_names)
    return {"status": "PASS" if not problems else "FAIL",
            "checks": checks, "problems": problems, "facts": facts}
