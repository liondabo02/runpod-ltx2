"""Rig2D → görünür PNG kare üretimi (CPU, PIL).

Bu modül **katman sözleşmesi + render matematiğini** doğrular. Depoda gerçek 16
karakterin sprite'ları bulunmadığı için test puppet'ı kullanılır; çıktı "gerçek
karakter render'ı" olarak raporlanmamalıdır.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from .rig2d import Rig2D, RigError

LAYERS_VERSION = "layers/1"


@dataclass
class Layer:
    id: str
    control: str
    shape: str = "rect"          # rect | ellipse | mouth
    color: tuple[int, int, int] = (200, 200, 200)
    size: tuple[int, int] = (40, 40)
    offset: tuple[int, int] = (0, 0)
    anchor: tuple[int, int] = (0, 0)
    z: int = 0
    file: str | None = None
    sha256: str | None = None
    visible: bool = True

    def to_dict(self) -> dict:
        return {"id": self.id, "control": self.control, "shape": self.shape,
                "color": list(self.color), "size": list(self.size),
                "offset": list(self.offset), "anchor": list(self.anchor),
                "z": self.z, "file": self.file, "sha256": self.sha256,
                "visible": self.visible}


def save_layers(layers: list[Layer], path: str | Path, *, character_id: str,
                rig_id: str = "puppet2d.basic") -> Path:
    payload = {"version": LAYERS_VERSION, "character_id": character_id, "rig_id": rig_id,
               "layers": [layer.to_dict() for layer in sorted(layers, key=lambda l: l.z)]}
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def load_layers(path: str | Path, rig: Rig2D, *, base_dir: str | Path | None = None) -> list[Layer]:
    """layers.json yükler; karakter/rig/kontrol/dosya-hash uyuşmazlığında fail-closed."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != LAYERS_VERSION:
        raise RigError(f"LAYERS_VERSION_MISMATCH: {data.get('version')}")
    if data.get("character_id") != rig.character_id:
        raise RigError(f"LAYERS_CHARACTER_MISMATCH: {data.get('character_id')}")
    if data.get("rig_id") != rig.rig_id:
        raise RigError(f"LAYERS_RIG_MISMATCH: {data.get('rig_id')}")
    root = Path(base_dir) if base_dir else Path(path).parent
    layers: list[Layer] = []
    for row in data.get("layers", []):
        control = str(row.get("control", ""))
        if control not in rig.controls:
            raise RigError(f"LAYERS_UNKNOWN_CONTROL: {control}")
        layer = Layer(id=str(row["id"]), control=control, shape=row.get("shape", "rect"),
                      color=tuple(row.get("color", [200, 200, 200])),
                      size=tuple(row.get("size", [40, 40])),
                      offset=tuple(row.get("offset", [0, 0])),
                      anchor=tuple(row.get("anchor", [0, 0])),
                      z=int(row.get("z", 0)), file=row.get("file"),
                      sha256=row.get("sha256"), visible=bool(row.get("visible", True)))
        if layer.file:
            asset = root / layer.file
            if not asset.is_file():
                raise RigError(f"LAYERS_ASSET_MISSING: {layer.file}")
            digest = hashlib.sha256(asset.read_bytes()).hexdigest()
            if layer.sha256 and digest != layer.sha256:
                raise RigError(f"LAYERS_ASSET_HASH_MISMATCH: {layer.id}")
        layers.append(layer)
    return sorted(layers, key=lambda l: l.z)


def test_puppet(character_id: str = "TEST-PUPPET", scale: float = 1.0) -> tuple[Rig2D, list[Layer]]:
    """Sentetik puppet; `scale` ile **kadraj ölçeği** (genel/orta/yakın plan) ayarlanır."""
    rig = Rig2D.standard(character_id)

    def _s(value: float) -> float:
        return value * float(scale)
    layers = [
        Layer("torso", "torso", "rect", (90, 120, 200), (_s(120), _s(150)), (0, _s(24)), z=1),
        Layer("head", "head", "ellipse", (240, 200, 170), (_s(104), _s(104)), (0, _s(-80)), z=2),
        Layer("arm.L", "shoulder.L", "rect", (90, 120, 200), (_s(26), _s(112)), (_s(-78), _s(8)), z=2),
        Layer("arm.R", "shoulder.R", "rect", (90, 120, 200), (_s(26), _s(112)), (_s(78), _s(8)), z=2),
        Layer("leg.L", "hip.L", "rect", (60, 80, 150), (_s(30), _s(120)), (_s(-32), _s(84)), z=1),
        Layer("leg.R", "hip.R", "rect", (60, 80, 150), (_s(30), _s(120)), (_s(32), _s(84)), z=1),
        Layer("eye.L", "eye.blink.L", "ellipse", (30, 30, 30), (_s(20), _s(28)), (_s(-26), _s(-92)), z=3),
        Layer("eye.R", "eye.blink.R", "ellipse", (30, 30, 30), (_s(20), _s(28)), (_s(26), _s(-92)), z=3),
        Layer("mouth", "mouth", "mouth", (140, 40, 40), (_s(52), _s(14)), (0, _s(-46)), z=4),
    ]
    return rig, layers


def _rotate(point: tuple[float, float], degrees: float) -> tuple[float, float]:
    import math

    rad = math.radians(degrees)
    cos, sin = math.cos(rad), math.sin(rad)
    return point[0] * cos - point[1] * sin, point[0] * sin + point[1] * cos


def render_frame(rig: Rig2D, layers: list[Layer], *, size=(240, 320),
                 background=(255, 255, 255)) -> Image.Image:
    """Kontrol değerlerine göre tek kare (kamera sabit)."""
    image = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(image)
    center = (size[0] // 2, size[1] // 2)
    for layer in layers:
        if not layer.visible:
            continue
        control = rig.require(layer.control)
        x = center[0] + layer.offset[0]
        y = center[1] + layer.offset[1]
        if layer.shape == "mouth":
            height = max(2, int(layer.size[1] + control.value * 26))
            width = int(layer.size[0] * (1 + control.value * 0.15))
            draw.ellipse([x - width // 2, y - height // 2, x + width // 2, y + height // 2],
                         fill=layer.color, outline=(26, 26, 31), width=3)
            continue
        world = rig.world(layer.control)
        rotation = world["rotation"] if control.channel == "rotation" else 0.0
        half_w, half_h = layer.size[0] / 2, layer.size[1] / 2
        # Blend kanalı (göz kapağı/kaş) 2D'de görsel deformasyondur: dikey ölçek.
        if control.channel == "blend" and "eye" in layer.control:
            half_h = max(1.0, half_h * (1.0 - control.value))
        points = []
        for cx, cy in ((-half_w, -half_h), (half_w, -half_h), (half_w, half_h), (-half_w, half_h)):
            rx, ry = _rotate((cx, cy), rotation)
            points.append((x + rx, y + ry))
        if layer.shape == "ellipse":
            xs = [p[0] for p in points]
            ys = [p[1] for p in points]
            draw.ellipse([min(xs), min(ys), max(xs), max(ys)], fill=layer.color,
                         outline=(26, 26, 31), width=3)
        else:
            draw.polygon(points, fill=layer.color, outline=(26, 26, 31), width=3)
    return image


def _diff_ratio(first: Image.Image, second: Image.Image) -> float:
    """İki kare arasındaki değişen piksel oranı (0-1)."""
    a, b = first.convert("L").tobytes(), second.convert("L").tobytes()
    changed = sum(1 for x, y in zip(a, b) if abs(x - y) > 8)
    return round(changed / max(1, len(a)), 4)


def render_action(rig: Rig2D, action, layers: list[Layer], out_dir: str | Path,
                  *, frames: int = 24, size=(240, 320), background=None) -> dict:
    """Eylemi `frames` PNG kareye döker; görünür hareket oranını ölçer."""
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    images = []
    for index in range(frames):
        t = action.duration * index / max(1, frames - 1)
        action.apply(rig, t)
        image = render_frame(rig, layers, size=size, background=background) if background else render_frame(rig, layers, size=size)
        image.save(target / f"{action.id}-{index:03d}.png")
        images.append(image)
    diffs = [_diff_ratio(images[i], images[i - 1]) for i in range(1, len(images))]
    visible = round(sum(diffs) / len(diffs), 4) if diffs else 0.0
    identical = sum(1 for d in diffs if d == 0.0)
    return {"action": action.id, "frames": frames, "dir": str(target),
            "visible_motion": visible, "max_frame_diff": max(diffs) if diffs else 0.0,
            "identical_pairs": identical,
            "first_png": str(target / f"{action.id}-000.png")}


def render_mouth(rig: Rig2D, cues: list[dict], layers: list[Layer], out_dir: str | Path,
                 *, fps: int = 24, size=(240, 320), background=None) -> dict:
    """Rhubarb cue'larını gerçek ağız katmanına bağlar; görünür değişimi ölçer."""
    from .rig2d import mouth_track

    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    track = mouth_track(cues, fps)
    images = []
    for index, value in enumerate(track):
        rig.set("mouth", value)
        image = render_frame(rig, layers, size=size, background=background) if background else render_frame(rig, layers, size=size)
        image.save(target / f"mouth-{index:03d}.png")
        images.append(image)
    diffs = [_diff_ratio(images[i], images[i - 1]) for i in range(1, len(images))]
    neutral = render_frame(Rig2D.standard(rig.character_id), layers, size=size)
    last_silent = track[-1] == 0.0 if track else False
    return {"frames": len(track), "visible_changes": sum(1 for d in diffs if d > 0.0),
            "max_diff": max(diffs) if diffs else 0.0,
            "final_neutral": last_silent,
            "neutral_matches": _diff_ratio(images[-1], neutral) if images else 1.0,
            "dir": str(target)}


def qa_motion(render: dict, *, min_peak: float = 0.0005, min_mean: float = 0.0) -> dict:
    """Görünür hareket ölçütü: kısa olaylarda **tepe** kare farkı, uzunlarda ortalama.

    Statik eylemde tepe fark 0 olur → FAIL. Kamera sabit olduğundan fark yalnız
    katman hareketinden gelir.
    """
    facts = dict(render)
    peak = float(render.get("max_frame_diff", 0.0))
    mean = float(render.get("visible_motion", 0.0))
    ok = peak >= min_peak and mean >= min_mean
    facts.update(verdict="PASS" if ok else "FAIL",
                 rule=f"max_frame_diff >= {min_peak} (tepe) ve visible_motion >= {min_mean}")
    return facts

