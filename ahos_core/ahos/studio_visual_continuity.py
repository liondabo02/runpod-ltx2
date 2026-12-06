"""Conservative image-content QA for arbitrary 2D productions.

Art SHA proves provenance, not likeness. These cheap PIL checks catch
swapped art, severe deformation and background drift, but can never
approve subjective art quality, likeness or commercial rights.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageOps, ImageStat

from .rig2d import RigError
from .studio_sprite2d import load_sprite_character

_HEAD_CONTROLS = ("head", "eye.blink.L", "eye.blink.R")
_SAMPLE = (96, 96)


def _trim_alpha(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    box = rgba.getchannel("A").getbbox()
    if box is None:
        raise RigError("VISUAL_EMPTY_LAYER")
    return rgba.crop(box)


def _features(image: Image.Image) -> tuple[list[int], list[int]]:
    """Normalize position/resolution; keep silhouette and luminance separately."""
    cropped = _trim_alpha(image)
    fitted = ImageOps.contain(cropped, _SAMPLE, Image.Resampling.LANCZOS)
    output = Image.new("RGBA", _SAMPLE, (0, 0, 0, 0))
    output.alpha_composite(fitted, ((_SAMPLE[0] - fitted.width) // 2,
                                    (_SAMPLE[1] - fitted.height) // 2))
    alpha = list(output.getchannel("A").getdata())
    gray = list(ImageOps.grayscale(output.convert("RGB")).getdata())
    return alpha, gray


def compare_art_content(reference_image: Image.Image,
                        candidate_image: Image.Image) -> dict:
    """Detect obvious silhouette/texture changes without claiming same identity."""
    alpha_a, gray_a = _features(reference_image)
    alpha_b, gray_b = _features(candidate_image)
    visible_a = [x >= 128 for x in alpha_a]
    visible_b = [x >= 128 for x in alpha_b]
    intersection = sum(a and b for a, b in zip(visible_a, visible_b))
    union = sum(a or b for a, b in zip(visible_a, visible_b))
    iou = intersection / union if union else 0.0
    common = [i for i in range(len(visible_a)) if visible_a[i] and visible_b[i]]
    if len(common) < 20:
        likeness = 0.0
    else:
        mean_abs_error = sum(abs(gray_a[i] - gray_b[i]) for i in common) / (255 * len(common))
        likeness = 1 - mean_abs_error
    return {"silhouette_iou": round(iou, 4),
            "appearance_similarity": round(likeness, 4),
            "pixels_compared": len(common)}


def verify_character_visual_continuity(reference_manifest: str | Path,
                                       candidate_manifest: str | Path,
                                       *, character_id: str) -> dict:
    """FAIL for clear art swap/deformation; REVIEW for unproven redraw.

    Exact identical head + eye assets are VERIFIED_SAME_ART, but NOT
    professional approval. Repainted heads need independent art review
    even if rough metrics agree, to avoid certifying swapped identities.
    """
    original = load_sprite_character(reference_manifest, character_id=character_id)
    candidate = load_sprite_character(candidate_manifest, character_id=character_id)
    if original.canonical_sha256 != candidate.canonical_sha256:
        raise RigError("VISUAL_CANONICAL_IDENTITY_CHANGED")
    original_layers = {layer.control: layer for layer in original.layers}
    new_layers = {layer.control: layer for layer in candidate.layers}
    shared = [c for c in _HEAD_CONTROLS if c in original_layers and c in new_layers]
    if "head" not in shared:
        raise RigError("VISUAL_HEAD_LAYER_MISSING")
    comparisons = []
    failures = []
    needs_review = []
    for control in shared:
        old_layer, new_layer = original_layers[control], new_layers[control]
        exact = old_layer.sha256 == new_layer.sha256
        measurements = compare_art_content(
            original.textures[old_layer.id], candidate.textures[new_layer.id])
        size_change = max(new_layer.size[0] / old_layer.size[0],
                          old_layer.size[0] / new_layer.size[0],
                          new_layer.size[1] / old_layer.size[1],
                          old_layer.size[1] / new_layer.size[1])
        placement_change = max(
            abs(new_layer.offset[0] - old_layer.offset[0]),
            abs(new_layer.offset[1] - old_layer.offset[1]),
            abs(new_layer.anchor[0] - old_layer.anchor[0]),
            abs(new_layer.anchor[1] - old_layer.anchor[1]))
        measurements.update({
            "layout_scale_change": round(size_change, 4),
            "layout_max_offset_change": round(placement_change, 4)})
        comparisons.append({"control": control, "exact_source_sha256": exact,
                            **measurements})
        if size_change > 1.25 or placement_change > 35:
            failures.append("VISUAL_LAYER_LAYOUT_DRIFT:" + control)
        if measurements["silhouette_iou"] < .60 or measurements["appearance_similarity"] < .55:
            failures.append("VISUAL_LAYER_MAJOR_DRIFT:" + control)
        elif not exact:
            needs_review.append("VISUAL_REDRAW_REQUIRES_REVIEW:" + control)
    verdict = "FAILED" if failures else ("NEEDS_REVIEW" if needs_review
                                            else "VERIFIED_SAME_ART")
    return {"schema": "ahos-visual-continuity/1", "character_id": character_id,
            "canonical_sha256": original.canonical_sha256,
            "status": verdict, "failures": failures, "review_items": needs_review,
            "comparisons": comparisons, "professional_quality_approved": False,
            "identity_similarity_human_approved": False,
            "commercial_release_approved": False}


def analyze_frame_deformation(frames: list[Image.Image], *,
                              min_subject_area: float = .002,
                              max_bbox_scale_jump: float = 1.65) -> dict:
    """Look for sudden silhouette scale or disappearance in transparent frames.

    Input MUST be RGBA subject passes, not opaque composited frames. Normal
    intentional zoom/camera edits can flag review; use storyboard to adjudicate.
    """
    if not isinstance(frames, list) or not 2 <= len(frames) <= 500:
        raise ValueError("DEFORMATION_FRAME_COUNT_INVALID")
    boxes = []
    ratios = []
    for frame in frames:
        if frame.mode != "RGBA":
            raise ValueError("DEFORMATION_REQUIRES_RGBA_SUBJECT")
        alpha = frame.getchannel("A")
        box = alpha.getbbox()
        if box is None:
            boxes.append(None)
            ratios.append(0.0)
            continue
        pixels = sum(1 for value in alpha.getdata() if value > 127)
        boxes.append(box)
        ratios.append(pixels / (frame.width * frame.height))
    issues = []
    if any(r < min_subject_area for r in ratios):
        issues.append("DEFORMATION_SUBJECT_DISAPPEARED")
    for before, after in zip(boxes, boxes[1:]):
        if before is None or after is None:
            continue
        width_a, height_a = before[2] - before[0], before[3] - before[1]
        width_b, height_b = after[2] - after[0], after[3] - after[1]
        if min(width_a, height_a, width_b, height_b) <= 0:
            issues.append("DEFORMATION_ZERO_BOUNDS")
            continue
        jump = max(width_b / width_a, width_a / width_b,
                   height_b / height_a, height_a / height_b)
        if jump > max_bbox_scale_jump:
            issues.append("DEFORMATION_SUDDEN_SCALE_JUMP")
            break
    return {"schema": "ahos-frame-deformation/1",
            "status": "NEEDS_REVIEW" if issues else "TECHNICAL_PASS",
            "issues": sorted(set(issues)), "subject_coverage": [round(x, 4) for x in ratios],
            "creative_approved": False, "commercial_release_approved": False}


def compare_background_continuity(before: Image.Image, after: Image.Image,
                                  *, max_mean_difference: float = .12) -> dict:
    """Detect obvious drift on background-only frames, not arbitrary film cuts."""
    if before.size != after.size or before.mode != "RGB" or after.mode != "RGB":
        raise ValueError("BACKGROUND_INPUT_FORMAT_MISMATCH")
    if min(before.size) < 64 or not 0 <= max_mean_difference <= 1:
        raise ValueError("BACKGROUND_QA_ARGUMENT_INVALID")
    diff = ImageChops.difference(before, after)
    score = sum(ImageStat.Stat(diff).mean) / (255 * 3)
    return {"schema": "ahos-background-continuity/1",
            "mean_rgb_difference": round(score, 4),
            "status": "NEEDS_REVIEW" if score > max_mean_difference else "TECHNICAL_PASS",
            "requires_same_scene_location": True,
            "creative_approved": False}
