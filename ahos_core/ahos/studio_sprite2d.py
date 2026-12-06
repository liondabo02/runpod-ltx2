"""Asset-backed 2D cutout compositing with persistent identity.

Uses existing rig2d controls, layered PNG artwork and PIL; no new model,
no invented assets, and no commercial/creative approval. Unlike the
technical rig_render.test_puppet, production art MUST be supplied.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

from .rig2d import Rig2D, RigError
from .rig_render import Layer, load_layers

_HASH = re.compile(r"[0-9a-f]{64}\Z")
_SAFE_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.png\Z")


@dataclass(frozen=True)
class SpriteCharacter:
    rig: Rig2D
    layers: tuple[Layer, ...]
    textures: dict[str, Image.Image]
    art_sha256: str
    canonical_sha256: str
    manifest_path: Path


def load_sprite_character(manifest: str | Path, *, character_id: str) -> SpriteCharacter:
    """Load independently authored transparent PNG cutouts, never shapes.

    The manifest and each sprite remain confined to a single art directory.
    Every sprite and the canonical reference are hash-bound. A checksum only
    proves consistency, not visual similarity or rights.
    """
    path = Path(manifest).resolve(strict=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    canonical = data.get("canonical_sha256")
    if not isinstance(canonical, str) or not _HASH.fullmatch(canonical):
        raise RigError("SPRITE_CANONICAL_SHA_MISSING")
    if data.get("character_id") != character_id or not isinstance(character_id, str):
        raise RigError("SPRITE_CHARACTER_ID_MISMATCH")
    # Validate raw paths BEFORE calling the legacy loader, which historically
    # allowed relative filenames outside its base directory.
    raw_layers = data.get("layers")
    if not isinstance(raw_layers, list):
        raise RigError("SPRITE_LAYER_LIST_INVALID")
    for row in raw_layers:
        if not isinstance(row, dict) or not isinstance(row.get("file"), str):
            raise RigError("SPRITE_REQUIRES_REAL_PNG_LAYERS")
        if not _SAFE_FILE.fullmatch(row["file"]):
            raise RigError("SPRITE_ASSET_PATH_UNSAFE")
    rig = Rig2D.standard(character_id, canonical_sha256=canonical)
    layers = load_layers(path, rig, base_dir=path.parent)
    if len(layers) < 3 or len(layers) > 40:
        raise RigError("SPRITE_LAYER_COUNT_INVALID")
    ids = set()
    textures: dict[str, Image.Image] = {}
    total_pixels = 0
    for layer in layers:
        if layer.id in ids:
            raise RigError("SPRITE_DUPLICATE_LAYER_ID")
        ids.add(layer.id)
        if not isinstance(layer.file, str) or not _SAFE_FILE.fullmatch(layer.file):
            raise RigError("SPRITE_REQUIRES_REAL_PNG_LAYERS")
        if not isinstance(layer.sha256, str) or not _HASH.fullmatch(layer.sha256):
            raise RigError("SPRITE_SHA_REQUIRED")
        asset = (path.parent / layer.file).resolve(strict=True)
        if asset.parent != path.parent:
            raise RigError("SPRITE_ASSET_OUTSIDE_CHARACTER")
        with asset.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != layer.sha256:
            raise RigError("SPRITE_ASSET_HASH_MISMATCH")
        with Image.open(asset) as raw:
            if raw.format != "PNG" or raw.mode not in ("RGBA", "LA", "P"):
                raise RigError("SPRITE_RGBA_PNG_REQUIRED")
            png = raw.convert("RGBA")
            png.load()
        width, height = png.size
        total_pixels += width * height
        if width < 24 or height < 24 or width > 4096 or height > 4096:
            raise RigError("SPRITE_ASSET_DIMENSIONS_INVALID")
        if width * height > 4_000_000 or total_pixels > 12_000_000:
            raise RigError("SPRITE_ASSET_TOO_LARGE")
        low, high = png.getchannel("A").getextrema()
        if low == high:
            raise RigError("SPRITE_TRANSPARENCY_MISSING")
        if not layer.visible or any(not isinstance(v, (int, float))
                                     or not math.isfinite(v) for v in
                                     (*layer.size, *layer.offset, *layer.anchor)):
            raise RigError("SPRITE_LAYER_INVALID")
        if not all(2 <= n <= 2000 for n in layer.size):
            raise RigError("SPRITE_LAYER_SIZE_INVALID")
        textures[layer.id] = png
    required_controls = {"torso", "head", "mouth"}
    if not required_controls <= {layer.control for layer in layers}:
        raise RigError("SPRITE_REQUIRED_BODY_PARTS_MISSING")
    with path.open("rb") as stream:
        art_hash = hashlib.file_digest(stream, "sha256").hexdigest()
    return SpriteCharacter(rig=rig, layers=tuple(layers), textures=textures,
                           art_sha256=art_hash, canonical_sha256=canonical,
                           manifest_path=path)


def validate_sprite_canvas(size) -> tuple[int, int]:
    """Accept practical film/short aspect ratios with even codec dimensions."""
    if (not isinstance(size, (list, tuple)) or len(size) != 2
            or any(type(x) is not int or x < 320 or x > 3840 or x % 2 for x in size)
            or not .4 <= size[0] / size[1] <= 3.0):
        raise RigError("SPRITE_CANVAS_INVALID")
    return (size[0], size[1])


def render_sprite_frame(character: SpriteCharacter, *, size=(1280, 720),
                        background=(255, 255, 255)) -> Image.Image:
    """Draw the *same* hashed sprite assets under rig motion and viseme controls."""
    size = validate_sprite_canvas(size)
    stage = Image.new("RGBA", size, (*background, 255))
    center = (size[0] // 2, size[1] // 2)
    for layer in character.layers:
        texture = character.textures[layer.id]
        sprite = texture.resize(
            (int(layer.size[0]), int(layer.size[1])), Image.Resampling.LANCZOS)
        control = character.rig.require(layer.control)
        if control.channel == "blend" and ("eye.blink" in layer.control):
            scale_h = max(1, round(sprite.height * (1.0 - control.value)))
            sprite = sprite.resize((sprite.width, scale_h), Image.Resampling.LANCZOS)
        elif control.channel == "blend" and layer.control in ("mouth", "jaw"):
            height = round(sprite.height * (0.25 + 0.75 * control.value))
            sprite = sprite.resize((sprite.width, max(1, height)), Image.Resampling.LANCZOS)
        world = character.rig.world(layer.control)
        rotation = world["rotation"] if control.channel == "rotation" else 0.0
        if abs(rotation) > .001:
            sprite = sprite.rotate(-rotation, resample=Image.Resampling.BICUBIC,
                                   expand=True)
        x = round(center[0] + layer.offset[0] - sprite.width / 2)
        y = round(center[1] + layer.offset[1] - sprite.height / 2)
        stage.alpha_composite(sprite, (x, y))
    return stage.convert("RGB")


def inspect_sprite_motion(frames: list[Image.Image], *, min_distinct: int = 3) -> dict:
    """Reject frozen sprite sequences, not a subjective professional-art score."""
    if len(frames) < min_distinct:
        return {"technical_motion": False, "reason": "SPRITE_FRAMES_INSUFFICIENT"}
    hashes = [hashlib.sha256(image.tobytes()).hexdigest() for image in frames]
    unique = len(set(hashes))
    ratios = []
    for left, right in zip(frames, frames[1:]):
        if left.size != right.size:
            return {"technical_motion": False, "reason": "SPRITE_FRAME_SIZE_MISMATCH"}
        change = ImageChops.difference(left.convert("L"), right.convert("L"))
        ratios.append(ImageStat.Stat(change).mean[0] / 255.0)
    return {
        "technical_motion": unique >= min_distinct and max(ratios) > .001,
        "distinct_frames": unique, "max_mean_pixel_difference": round(max(ratios), 5),
        "professional_visual_quality_approved": False,
        "identity_similarity_independently_reviewed": False,
    }
