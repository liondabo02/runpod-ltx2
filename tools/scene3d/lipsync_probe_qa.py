"""Independent QA of Blender evaluated mouth curves and paired mouth renders.

Strong correlation proves envelope timing only, not phoneme/viseme speech.
Paired Blender stills can identify a visible mouth deformation but must
be taken with identical camera, pose, frame and lighting. Never mark
professional release approved using a shape-key animation alone.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops

from .lipsync_contract import (
    absolute_frame_values,
    curve_alignment,
    diagnose_legacy_sample_window,
    wav_envelope_per_frame,
)


def analyze_controlled_mouth_images(folder: str | Path, probe: dict) -> dict:
    """Detect visible motion inside projected mouth ROI without false positives."""
    folder = Path(folder)
    box = probe.get("mouth_roi")
    names = probe.get("images") or {}
    if (not isinstance(box, list) or len(box) != 4
            or not all(type(v) is int for v in box)
            or not isinstance(names, dict)):
        return {"status": "UNVERIFIED", "reason": "MOUTH_PROBE_ROI_MISSING"}
    opened = []
    for key in ("closed", "open"):
        name = names.get(key)
        if not isinstance(name, str) or Path(name).name != name or not name.endswith(".png"):
            return {"status": "UNVERIFIED", "reason": "MOUTH_PROBE_FILENAME_INVALID"}
        path = folder / name
        if not path.is_file():
            return {"status": "UNVERIFIED", "reason": "MOUTH_PROBE_IMAGE_MISSING"}
        with Image.open(path) as src:
            if src.format != "PNG":
                return {"status": "UNVERIFIED", "reason": "MOUTH_PROBE_NOT_PNG"}
            opened.append(src.convert("RGB"))
    a, b = opened
    if a.size != b.size:
        return {"status": "FAILED", "reason": "MOUTH_PROBE_FRAME_SIZE_CHANGED"}
    width, height = a.size
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        return {"status": "UNVERIFIED", "reason": "MOUTH_PROBE_ROI_INVALID"}
    diff = ImageChops.difference(a, b)
    values = diff.getdata()
    inside = outside = 0
    for y in range(height):
        offset = y * width
        for x in range(width):
            if max(values[offset + x]) <= 3:
                continue
            if x0 <= x < x1 and y0 <= y < y1:
                inside += 1
            else:
                outside += 1
    coverage = inside / ((x1 - x0) * (y1 - y0))
    reason = None
    if inside < 20 or coverage < .01:
        reason = "MOUTH_VISIBILITY_TOO_SMALL"
    elif outside > inside * .5:
        reason = "MOUTH_PROBE_UNCONTROLLED_EXTERNAL_CHANGE"
    return {
        "status": "NEEDS_REVIEW" if reason else "VISIBLE_MOUTH_DEFORMATION",
        "reason": reason, "mouth_changed_pixels": inside,
        "outside_mouth_changed_pixels": outside,
        "mouth_changed_area_ratio": round(coverage, 5),
        "lip_sync_visually_verified": False,
        "professional_release_approved": False,
    }


def independent_lipsync_report(*, curve_file: str | Path, probe_file: str | Path,
                               voice_files: dict[str, str | Path],
                               voice_offsets: dict[str, float]) -> dict:
    curves = json.loads(Path(curve_file).read_text(encoding="utf-8"))
    probes = json.loads(Path(probe_file).read_text(encoding="utf-8"))
    fps = curves.get("fps")
    frames = curves.get("total_frames")
    if type(fps) is not int or type(frames) is not int or frames < 1:
        raise ValueError("LIPSYNC_CURVE_CONTRACT_INVALID")
    if not isinstance(curves.get("curves"), dict):
        raise ValueError("LIPSYNC_CURVE_CONTRACT_INVALID")
    probe_by_id = {p["character_id"]: p for p in probes["characters"]}
    results = {}
    for character, voice_path in voice_files.items():
        values = curves["curves"].get(character)
        if not isinstance(values, list) or len(values) != frames:
            raise ValueError("LIPSYNC_CURVE_SAMPLES_INVALID:" + character)
        if not curves.get("shape_key_counts", {}).get(character):
            raise ValueError("LIPSYNC_MOUTH_SHAPE_KEY_MISSING:" + character)
        audio = absolute_frame_values(wav_envelope_per_frame(voice_path, fps=fps),
                                      start_seconds=voice_offsets[character],
                                      total_frames=frames, fps=fps)
        timing = curve_alignment(audio, values)
        visibility = analyze_controlled_mouth_images(
            Path(probe_file).parent, probe_by_id[character])
        results[character] = {"timing": timing, "visibility": visibility}
    # The appearance difference does not prove visemes or the exact audio
    # timing inside the actual encoded MP4, so release stays BLOCKED.
    return {
        "schema": "ahos-independent-scene-lipsync-qa/1",
        "actors": results,
        "all_envelope_timing_passed": all(
            item["timing"].get("status") == "TIMING_PASS_VISUAL_UNVERIFIED"
            for item in results.values()),
        "all_mouth_probe_visible": all(
            item["visibility"].get("status") == "VISIBLE_MOUTH_DEFORMATION"
            for item in results.values()),
        "phoneme_viseme_sync_approved": False,
        "commercial_release_approved": False,
        "professional_visual_quality_approved": False,
    }
