"""Çok planlı sahne + görsel güvenlik ölçümleri (mevcut rig_render/ffmpeg üzerine ince katman).

Yeni motor değil; kareler `rig_render`, birleştirme `ffmpeg` ile yapılır.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from . import rig2d as R
from . import rig_render as RR
from .studio_executor import make_video

CANVAS = (320, 400)  # kompozisyon: karakter tum uzuvlariyla kadraja sigar
BACKGROUND = (255, 255, 255)


def _bbox(frame_path: Path) -> tuple[int, int, int, int] | None:
    from PIL import Image

    with Image.open(frame_path) as image:
        rgb = image.convert("RGB")
        width, height = rgb.size
        pixels = rgb.load()
        min_x, min_y, max_x, max_y = width, height, -1, -1
        for y in range(height):
            for x in range(width):
                if pixels[x, y] != BACKGROUND:
                    min_x, max_x = min(min_x, x), max(max_x, x)
                    min_y, max_y = min(min_y, y), max(max_y, y)
        return None if max_x < 0 else (min_x, min_y, max_x, max_y)


def _pixel_diff(a: Path, b: Path) -> float:
    from PIL import Image, ImageChops

    with Image.open(a) as first, Image.open(b) as second:
        diff = ImageChops.difference(first.convert("L"), second.convert("L"))
        data = diff.tobytes()
        return sum(1 for value in data if value > 24) / max(1, len(data))


def visual_safety(shot_dir: str | Path, *, canvas: tuple[int, int] = CANVAS,
                  jump_spike_limit: float = 3.5, deform_limit: float = 0.35) -> dict:
    """Karelerden **ölçülebilir** güvenlik: taşma, sıçrama, deformasyon."""
    frames = sorted(Path(shot_dir).glob("*.png"))
    if len(frames) < 2:
        return {"frames": len(frames), "checks": {}, "ok": False,
                "problems": ["NOT_ENOUGH_FRAMES"], "metrics": {}}
    boxes = [_bbox(frame) for frame in frames]
    if any(box is None for box in boxes):
        return {"frames": len(frames), "checks": {}, "ok": False,
                "problems": ["EMPTY_FRAME"], "metrics": {}}
    width, height = canvas
    overflow = sum(1 for b in boxes
                   if b[0] <= 0 or b[1] <= 0 or b[2] >= width - 1 or b[3] >= height - 1)
    areas = [(b[2] - b[0]) * (b[3] - b[1]) for b in boxes]
    area_drift = (max(areas) / min(areas) - 1) if min(areas) else 9.0
    diffs = [_pixel_diff(frames[i - 1], frames[i]) for i in range(1, len(frames))]
    mean_diff = sum(diffs) / len(diffs) if diffs else 0.0
    spike = (max(diffs) / mean_diff) if mean_diff else 0.0
    checks = {"no_overflow": overflow == 0,
              "no_jump_spike": spike <= jump_spike_limit,
              "no_deformation": area_drift <= deform_limit}
    problems = [name for name, ok in checks.items() if not ok]
    return {"frames": len(frames), "checks": checks, "ok": all(checks.values()),
            "problems": problems,
            "metrics": {"overflow_frames": overflow, "jump_spike": round(spike, 2),
                        "area_drift": round(area_drift, 3),
                        "mean_frame_diff": round(mean_diff, 4)}}


def build_multishot_scene(shots: list[dict], out_dir: str | Path, *,
                          fps: int = 24, canvas: tuple[int, int] = CANVAS) -> dict:
    """Her çekim ayrı eylemle üretilir; ffmpeg concat ile **gerçek kesmeler** oluşur."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    clips: list[dict] = []
    for index, shot in enumerate(shots):
        rig, layers = RR.test_puppet(shot.get("character", "TEST-PUPPET"))
        action = R.builtin_actions()[shot["action"]]
        frames_dir = root / f"shot{index}"
        RR.render_action(rig, action, layers, frames_dir, frames=shot["frames"], size=canvas)
        files = [str(p) for p in sorted(frames_dir.glob("*.png"))]
        clip = make_video(files, root / f"shot{index}.mp4", fps=fps)
        clips.append({"id": shot.get("id", f"shot{index}"), "action": shot["action"],
                      "video": clip["video"], "frames": len(files),
                      "sha256": hashlib.sha256(Path(clip["video"]).read_bytes()).hexdigest(),
                      "seconds": round(len(files) / fps, 3),
                      "safety": visual_safety(frames_dir, canvas=canvas)})
    listfile = root / "shots.txt"
    listfile.write_text("".join(f"file '{Path(c['video']).name}'\n" for c in clips),
                        encoding="utf-8")
    scene = root / "scene-silent.mp4"
    proc = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
                           "-c", "copy", str(scene)], capture_output=True, text=True, cwd=root)
    if not scene.is_file() or scene.stat().st_size == 0:
        raise RuntimeError(f"CONCAT_FAILED: {proc.stderr[-200:]}")
    report = {"scene": str(scene), "shots": clips, "shot_count": len(clips),
              "distinct_shots": len({c["sha256"] for c in clips}),
              "seconds": round(sum(c["seconds"] for c in clips), 3),
              "sha256": hashlib.sha256(scene.read_bytes()).hexdigest(),
              "safety_ok": all(c["safety"]["ok"] for c in clips)}
    (root / "scene-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
    return report


def mux_audio(scene: str | Path, wav: str | Path, out: str | Path) -> dict:
    """Sahneye gerçek ses akışı ekler (aac strict / mp3 yedeği)."""
    target = Path(out)
    last = ""
    for extra in (["-c:v", "copy", "-c:a", "aac", "-strict", "-2", "-shortest"],
                  ["-c:v", "copy", "-c:a", "libmp3lame", "-shortest"]):
        proc = subprocess.run(["ffmpeg", "-y", "-i", str(scene), "-i", str(wav), *extra,
                               str(target)], capture_output=True, text=True)
        if target.is_file() and target.stat().st_size > 0:
            return {"video": str(target), "bytes": target.stat().st_size}
        last = proc.stderr[-200:]
    raise RuntimeError(f"MUX_FAILED: {last}")

