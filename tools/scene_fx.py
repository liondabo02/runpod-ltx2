"""MEK-02 paralaks + MEK-04 renk dereceleme + KAM-08 derinlik + EFX-03 hız efektleri."""
from __future__ import annotations
import math

PARALLAX_LAYERS: dict[str, float] = {
    "sky": 0.05,
    "background": 0.20,
    "midground": 0.50,
    "foreground": 0.80,
    "character": 1.00,
    "ui": 0.00,
}

COLOR_MOODS: dict[str, dict] = {
    "neseli": {
        "label": "Neşeli",
        "saturation": 1.3,
        "brightness": 1.1,
        "hue_shift": 10,
        "vignette": 0.0,
        "lut_hint": "vibrant_warm",
    },
    "huzunlu": {
        "label": "Hüzünlü",
        "saturation": 0.6,
        "brightness": 0.85,
        "hue_shift": -5,
        "vignette": 0.4,
        "lut_hint": "cool_desaturated",
    },
    "gerilim": {
        "label": "Gerilim",
        "saturation": 0.8,
        "brightness": 0.75,
        "hue_shift": 0,
        "vignette": 0.6,
        "lut_hint": "dark_contrast",
    },
    "romantik": {
        "label": "Romantik",
        "saturation": 1.1,
        "brightness": 1.05,
        "hue_shift": 15,
        "vignette": 0.3,
        "lut_hint": "warm_soft",
    },
    "korku": {
        "label": "Korku",
        "saturation": 0.4,
        "brightness": 0.6,
        "hue_shift": -15,
        "vignette": 0.8,
        "lut_hint": "blue_dark",
    },
    "komedi": {
        "label": "Komedi",
        "saturation": 1.5,
        "brightness": 1.15,
        "hue_shift": 5,
        "vignette": 0.0,
        "lut_hint": "pop_saturated",
    },
    "nostalji": {
        "label": "Nostalji",
        "saturation": 0.75,
        "brightness": 0.95,
        "hue_shift": 20,
        "vignette": 0.35,
        "lut_hint": "sepia_warm",
    },
    "normal": {
        "label": "Normal",
        "saturation": 1.0,
        "brightness": 1.0,
        "hue_shift": 0,
        "vignette": 0.0,
        "lut_hint": "neutral",
    },
}

EFFECT_TEMPLATES: dict[str, dict] = {
    "speed_lines": {
        "label": "Hız çizgileri",
        "particle_count": 40,
        "length_px": 120,
        "opacity": 0.7,
        "radial": True,
    },
    "impact": {
        "label": "Çarpma efekti",
        "particle_count": 20,
        "length_px": 60,
        "opacity": 0.9,
        "radial": False,
    },
    "zoom_blur": {
        "label": "Zoom blur",
        "particle_count": 0,
        "length_px": 0,
        "opacity": 0.5,
        "radial": True,
    },
    "dust_cloud": {
        "label": "Toz bulutu",
        "particle_count": 60,
        "length_px": 30,
        "opacity": 0.6,
        "radial": False,
    },
}


def parallax_offset(layer: str, camera_dx: float, camera_dy: float = 0.0) -> dict:
    """MEK-02: Kamera hareketi için katman paralaks ofseti."""
    factor = PARALLAX_LAYERS.get(layer, 0.5)
    return {
        "schema": "ahos.parallax.v1",
        "layer": layer,
        "factor": factor,
        "offset_x": round(camera_dx * factor, 3),
        "offset_y": round(camera_dy * factor, 3),
    }


def color_grade(mood: str) -> dict:
    """MEK-04: Duygu durumuna göre renk dereceleme parametrelerini döner."""
    params = COLOR_MOODS.get(mood, COLOR_MOODS["normal"])
    return {
        "schema": "ahos.color_grade.v1",
        "mood": mood,
        **params,
    }


def depth_staging(characters: list[dict], scene_width: float = 1920.0) -> list[dict]:
    """KAM-08: Karakterleri sahne genişliğine göre derinlik düzlemlerine atar.

    Her karakter dict'i en az {"id": str, "depth": float} içermeli;
    depth 0.0 (yakın) → 1.0 (uzak) aralığında normalize değer.
    """
    if not characters:
        return []
    staged = []
    for char in characters:
        depth = float(char.get("depth", 0.5))
        scale = round(1.0 - depth * 0.5, 3)  # uzaklaştıkça küçülür
        x_offset = round((char.get("x", 0.5) - 0.5) * scene_width * scale, 2)
        staged.append({
            "schema": "ahos.depth_stage.v1",
            "id": char.get("id", "unknown"),
            "depth": depth,
            "scale": scale,
            "x_offset": x_offset,
            "layer": _depth_to_layer(depth),
        })
    return staged


def _depth_to_layer(depth: float) -> str:
    if depth < 0.2:
        return "foreground"
    if depth < 0.5:
        return "midground"
    if depth < 0.8:
        return "background"
    return "sky"


def speed_effect(
    effect_type: str,
    cx: float,
    cy: float,
    direction_deg: float = 0.0,
) -> dict:
    """EFX-03: Hız/çarpma efekti cue'su üretir."""
    template = EFFECT_TEMPLATES.get(effect_type)
    if template is None:
        raise ValueError(f"Bilinmeyen efekt tipi: {effect_type!r}")
    rad = math.radians(direction_deg)
    return {
        "schema": "ahos.speed_effect.v1",
        "effect_type": effect_type,
        "cx": cx,
        "cy": cy,
        "direction_deg": direction_deg,
        "direction_vec": (round(math.cos(rad), 4), round(math.sin(rad), 4)),
        **template,
    }
