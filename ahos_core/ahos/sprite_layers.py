"""Gerçek PNG parçalarından rig uyumlu katmanlı sprite seti + sayısal QA."""
from __future__ import annotations

import hashlib
import io
import json
from collections import deque
from pathlib import Path

from PIL import Image

from .art_contract import (
    MANIFEST_VERSION,
    REQUIRED_LAYER_CONTROLS,
    AssetLicenseRecord,
    LayeredCharacterAsset,
)
from .rig2d import Rig2D
from .rig_render import load_layers

# control -> (z, canvas x oranı, canvas y oranı) — merkez hizalı
LAYOUT = {
    "torso": (1, 0.50, 0.55),
    "head": (3, 0.50, 0.28),
    "mouth": (4, 0.50, 0.335),
    "shoulder.L": (2, 0.31, 0.46),
    "shoulder.R": (2, 0.69, 0.46),
    "hip.L": (1, 0.42, 0.74),
    "hip.R": (1, 0.58, 0.74),
    "eye.blink.L": (4, 0.46, 0.255),
    "eye.blink.R": (4, 0.54, 0.255),
}
MIN_SIDE, MAX_SIDE = 24, 2000


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def key_background(image: Image.Image, tolerance: int = 26) -> Image.Image:
    """Kenarlardan bağlı arka planı saydamlaştırır (içeriye taşmaz)."""
    rgba = image.convert("RGBA")
    width, height = rgba.size
    pixels = rgba.load()
    border = [pixels[x, y][:3] for x in range(width) for y in (0, height - 1)] + \
             [pixels[x, y][:3] for y in range(height) for x in (0, width - 1)]
    background = tuple(sorted(channel)[len(border) // 2] for channel in zip(*border))

    def close(color) -> bool:
        return all(abs(color[i] - background[i]) <= tolerance for i in range(3))

    seen = bytearray(width * height)
    queue = deque()
    for x in range(width):
        for y in (0, height - 1):
            if close(pixels[x, y][:3]):
                queue.append((x, y))
    for y in range(height):
        for x in (0, width - 1):
            if close(pixels[x, y][:3]):
                queue.append((x, y))
    while queue:
        x, y = queue.popleft()
        index = y * width + x
        if seen[index]:
            continue
        seen[index] = 1
        if not close(pixels[x, y][:3]):
            continue
        pixels[x, y] = (0, 0, 0, 0)
        if x > 0:
            queue.append((x - 1, y))
        if x + 1 < width:
            queue.append((x + 1, y))
        if y > 0:
            queue.append((x, y - 1))
        if y + 1 < height:
            queue.append((x, y + 1))
    return rgba


def trim(image: Image.Image, padding: int = 4) -> Image.Image:
    box = image.getchannel("A").getbbox()
    if box is None:
        return image
    left, top, right, bottom = box
    return image.crop((max(0, left - padding), max(0, top - padding),
                       min(image.width, right + padding),
                       min(image.height, bottom + padding)))


def _load_part(part, key: bool) -> Image.Image:
    if isinstance(part, (bytes, bytearray)):
        image = Image.open(io.BytesIO(bytes(part)))
    else:
        image = Image.open(part)
    image.load()
    rgba = image.convert("RGBA")
    return trim(key_background(rgba) if key else rgba)


def build_sprite_asset(parts: dict, *, character_id: str, canonical_sha256: str,
                       out_dir: str | Path, canvas: tuple[int, int] = (1024, 1536),
                       rig_id: str = "puppet2d.basic", key: bool = True,
                       license: AssetLicenseRecord | None = None) -> dict:
    """Parçalardan gerçek RGBA katmanlar + `layers.json` üretir ve doğrular."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    width, height = canvas
    layers: list[dict] = []
    written: dict[str, str] = {}
    for order, (control, part) in enumerate(parts.items()):
        layer_image = _load_part(part, key)
        if layer_image.width > MAX_SIDE or layer_image.height > MAX_SIDE:
            ratio = min(MAX_SIDE / layer_image.width, MAX_SIDE / layer_image.height)
            layer_image = layer_image.resize((max(1, int(layer_image.width * ratio)),
                                              max(1, int(layer_image.height * ratio))))
        layer_image = layer_image.resize((max(MIN_SIDE, layer_image.width),
                                          max(MIN_SIDE, layer_image.height)))
        z, fx, fy = LAYOUT.get(control, (order + 1, 0.5, 0.5))
        file_name = f"{character_id}-{control.replace('.', '_')}.png"
        layer_image.save(target / file_name, format="PNG")
        written[control] = sha256_bytes((target / file_name).read_bytes())
        layers.append({"id": control, "control": control, "shape": "rect",
                       "file": file_name, "sha256": written[control],
                       "size": [layer_image.width, layer_image.height],
                       "offset": [round((fx - 0.5) * width), round((fy - 0.5) * height)],
                       "anchor": [0, 0], "z": z, "visible": True})
    missing = [control for control in REQUIRED_LAYER_CONTROLS
               if control not in {row["control"] for row in layers}]
    if missing:
        raise ValueError("SPRITE_REQUIRED_LAYERS_MISSING: " + ",".join(missing))
    manifest = {"version": MANIFEST_VERSION, "character_id": character_id,
                "rig_id": rig_id, "canonical_sha256": canonical_sha256,
                "layers": sorted(layers, key=lambda row: row["z"])}
    manifest_path = target / "layers.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    load_layers(manifest_path, Rig2D.standard(character_id),
                base_dir=target)  # fail-closed sözleşme kontrolü
    asset = LayeredCharacterAsset(
        character_id=character_id, canonical_sha256=canonical_sha256, rig_id=rig_id,
        sprite_dir=str(target), layers=tuple(manifest["layers"]),
        manifest_sha256=sha256_bytes(manifest_path.read_bytes()), license=license)
    return {"asset": asset, "manifest_path": str(manifest_path),
            "layer_hashes": written, "qa": qa_sprite_asset(asset)}


def qa_sprite_asset(asset: LayeredCharacterAsset) -> dict:
    """SHA'dan bağımsız nicel görsel kontrol (alfa, kenar halesi, boşluk, tekrar)."""
    folder = Path(asset.sprite_dir)
    problems: list[str] = []
    warnings: list[str] = []
    seen: dict[str, str] = {}
    metrics: list[dict] = []
    for row in asset.layers:
        path = folder / row["file"]
        if not path.is_file():
            problems.append(f"LAYER_MISSING:{row['id']}")
            continue
        with Image.open(path) as raw:
            image = raw.convert("RGBA")
        alpha = image.getchannel("A")
        low, high = alpha.getextrema()
        values = list(alpha.getdata())
        total = image.width * image.height
        visible = sum(1 for value in values if value > 0)
        opaque = sum(1 for value in values if value == 255)
        digest = sha256_bytes(path.read_bytes())
        if digest in seen:
            problems.append(f"DUPLICATE_LAYER:{row['id']}~{seen[digest]}")
        seen[digest] = row["id"]
        if low == high:
            problems.append(f"TRANSPARENCY_MISSING:{row['id']}")
        if visible == 0:
            problems.append(f"LAYER_EMPTY:{row['id']}")
        if image.width < MIN_SIDE or image.height < MIN_SIDE:
            problems.append(f"LAYER_TOO_SMALL:{row['id']}")
        coverage = round(visible / total, 4)
        semi_ratio = round((visible - opaque) / max(1, visible), 4)
        if semi_ratio > 0.35:
            warnings.append(f"EDGE_HALO:{row['id']}={semi_ratio}")
        if coverage > 0.95:
            warnings.append(f"BACKGROUND_NOT_KEYED:{row['id']}={coverage}")
        metrics.append({"layer": row["id"], "size": [image.width, image.height],
                        "coverage": coverage, "semi_alpha_ratio": semi_ratio,
                        "sha256": digest})
    problems.extend(asset.validate()["problems"])
    status = "FAILED" if problems else ("NEEDS_REVIEW" if warnings else "READY")
    return {"status": status, "problems": problems, "warnings": warnings,
            "metrics": metrics, "layers": len(asset.layers)}


def compose_frame(asset: LayeredCharacterAsset, state: dict,
                  canvas: tuple[int, int] = (1280, 720),
                  scale: float = 0.55) -> Image.Image:
    """Katmanları gerçekten üst üste bindirir (rig kontrol değerleriyle)."""
    frame = Image.new("RGBA", canvas, (255, 255, 255, 255))
    folder = Path(asset.sprite_dir)
    centre = (canvas[0] // 2, canvas[1] // 2)
    for row in sorted(asset.layers, key=lambda item: item.get("z", 0)):
        path = folder / row["file"]
        if not path.is_file():
            continue
        with Image.open(path) as raw:
            layer = raw.convert("RGBA")
        if scale != 1.0:
            layer = layer.resize((max(1, int(layer.width * scale)),
                                  max(1, int(layer.height * scale))))
        if row["control"] == "mouth":
            openness = float(state.get("mouth", 0.0))
            layer = layer.resize((max(MIN_SIDE, int(layer.width * (1 + 0.15 * openness))),
                                  max(MIN_SIDE, int(layer.height * (1 + 0.9 * openness)))))
        offset = state.get(row["control"], (0, 0))
        if not isinstance(offset, (tuple, list)) or len(offset) != 2:
            offset = (0, 0)
        x = centre[0] + row["offset"][0] * scale + row["anchor"][0] + offset[0]
        y = centre[1] + row["offset"][1] * scale + row["anchor"][1] + offset[1]
        frame.alpha_composite(layer, (int(x - layer.width / 2),
                                      int(y - layer.height / 2)))
    return frame
