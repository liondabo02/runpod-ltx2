"""P5 kalite denetimi: gerçek ağız/ayak ölçümü (kamera-uzayı + dünya koordinatı).

Girdi: Blender'ın ürettiği `mouth-track-*.json`, `feet-*.json`, render kareleri,
`cues.json` ve miks. Eksik/bozuk veri **UNVERIFIED** döner; tahminle PASS verilmez.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FPS_DEFAULT = 24
SPEECH_EPS = 0.05
STATIC_EPS = 1e-6
MAX_LAG_FRAMES = 12
OFFSET_LIMIT_MS = 84.0     # 3.5 kare @24fps
SILENCE_RATIO_LIMIT = 0.35
FOOT_SLIDE_LIMIT = 0.05    # m / temas-saniyesi
RED = {"r_min": 80, "rg": 20, "rb": 15}


class QAError(RuntimeError):
    """Ölçüm için gereken veri yok veya bozuk."""


def load_json(path: str | Path) -> object:
    target = Path(path)
    if not target.is_file():
        raise QAError(f"MISSING:{target.name}")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise QAError(f"INVALID_JSON:{target.name}:{exc}") from exc


def pearson(xs: list[float], ys: list[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 3:
        return 0.0
    xs, ys = xs[:n], ys[:n]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return 0.0 if den == 0 else round(num / den, 3)


def best_lag(xs: list[float], ys: list[float], max_lag: int = MAX_LAG_FRAMES) -> dict:
    """Ağız serisi ile ses zarfı arasındaki en iyi gecikme (kare)."""
    best = {"lag_frames": 0, "r": -1.0}
    for lag in range(-max_lag, max_lag + 1):
        if lag >= 0:
            left, right = xs[lag:], ys[: len(ys) - lag] if lag else ys
        else:
            left, right = xs[: lag], ys[-lag:]
        r = pearson(left, right)
        if r > best["r"]:
            best = {"lag_frames": lag, "r": r}
    return best


def envelope_from_cues(cues: list[dict], frames: list[int], fps: int = FPS_DEFAULT) -> list[float]:
    by_frame: dict[int, float] = {}
    for row in cues:
        frame = int(round(float(row["t"]) * fps)) + 1
        by_frame[frame] = max(by_frame.get(frame, 0.0), float(row.get("v") or 0.0))
    values = []
    for frame in frames:
        window = [by_frame.get(frame + delta, 0.0) for delta in (-1, 0, 1)]
        values.append(max(window))
    return values


def lip_sync_report(aperture: list[float | None], envelope: list[float],
                    *, fps: int = FPS_DEFAULT) -> dict:
    """Ağız açıklığı ↔ ses zarfı: statik ağız PASS alamaz."""
    detected = [value for value in aperture if value is not None]
    missing = len(aperture) - len(detected)
    problems: list[str] = []
    if not detected:
        return {"status": "UNVERIFIED", "reason": "MOUTH_NOT_DETECTED",
                "missing_frames": missing,
                "missing_mouth_detection_frames": missing,
                "problems": ["MOUTH_NOT_DETECTED"],
                "lip_sync_correlation": None, "audio_visual_offset_ms": None,
                "mouth_activity_during_silence": None, "frames": len(aperture)}
    filled = [0.0 if value is None else value for value in aperture]
    speech_idx = [i for i, value in enumerate(envelope) if value > SPEECH_EPS]
    moving = [filled[i] for i in speech_idx]
    if len(moving) < 3:
        problems.append("TOO_FEW_SPEECH_FRAMES")
    spread = statistics.pstdev(moving) if len(moving) > 1 else 0.0
    static = spread <= STATIC_EPS
    if static:
        problems.append("STATIC_MOUTH_DURING_SPEECH")
    r = pearson(moving, [envelope[i] for i in speech_idx]) if len(moving) >= 3 else 0.0
    lag = best_lag([filled[i] for i in range(len(filled))], envelope) if len(filled) > 12 else {
        "lag_frames": 0, "r": 0.0}
    offset_ms = round(lag["lag_frames"] * 1000.0 / fps, 1)

    deltas = [abs(filled[i] - filled[i - 1]) for i in range(1, len(filled))]
    speech_delta = [deltas[i - 1] for i in range(1, len(filled)) if envelope[i] > SPEECH_EPS]
    silence_delta = [deltas[i - 1] for i in range(1, len(filled)) if envelope[i] <= SPEECH_EPS]
    speech_mean = statistics.fmean(speech_delta) if speech_delta else 0.0
    silence_mean = statistics.fmean(silence_delta) if silence_delta else 0.0
    silence_ratio = round(silence_mean / speech_mean, 3) if speech_mean else 0.0
    if silence_ratio > SILENCE_RATIO_LIMIT:
        problems.append("MOUTH_ACTIVE_DURING_SILENCE")

    if missing > len(aperture) * 0.5:
        problems.append("MISSING_MOUTH_FRAMES")
    if abs(offset_ms) > OFFSET_LIMIT_MS:
        problems.append("AV_OFFSET_EXCEEDED")
    if r < 0.35:
        problems.append("LOW_CORRELATION")

    status = "UNVERIFIED" if "MISSING_MOUTH_FRAMES" in problems else (
        "PASS" if not problems else "FAIL")
    return {"status": status, "problems": problems,
            "lip_sync_correlation": r, "best_lag_r": lag["r"],
            "audio_visual_offset_ms": offset_ms, "lag_frames": lag["lag_frames"],
            "mouth_aperture_mean": round(statistics.fmean(filled), 5),
            "mouth_aperture_p95": round(sorted(filled)[int(len(filled) * 0.95)], 5)
            if filled else 0.0,
            "mouth_aperture_std_speech": round(spread, 5),
            "static_mouth": static,
            "mouth_activity_during_silence": silence_ratio,
            "missing_mouth_detection_frames": missing,
            "speech_frames": len(speech_idx), "frames": len(aperture)}


def foot_report(feet_rows: list[dict], character: str, *, fps: int = FPS_DEFAULT,
                tolerance: float = 0.02) -> dict:
    """Dünya koordinatında ayak teması ve kayma ölçümü (kamera bağımsız)."""
    series = {"foot.L": {"x": [], "y": [], "z": []}, "foot.R": {"x": [], "y": [], "z": []}}
    frames = 0
    for row in feet_rows:
        values = row.get(character) or {}
        if not values:
            continue
        frames += 1
        for foot in series:
            coords = values.get(foot)
            if coords:
                series[foot]["x"].append(float(coords[0]))
                series[foot]["y"].append(float(coords[1]))
                series[foot]["z"].append(float(coords[2]))
    if not frames:
        return {"status": "UNVERIFIED", "reason": "NO_FOOT_DATA",
                "problems": ["NO_FOOT_DATA"], "contact_frames": 0}
    contact_frames = 0
    sliding_total = 0.0
    contact_seconds = 0.0
    penetration = 0.0
    per_foot: dict = {}
    problems: list[str] = []
    contact_centres: list[float] = []
    for foot, axis in series.items():
        if not axis["z"]:
            continue
        ground = statistics.median(sorted(axis["z"])[: max(1, len(axis["z"]) // 3)])
        contact = [z <= ground + tolerance for z in axis["z"]]
        foot_contacts = sum(1 for flag in contact if flag)
        sliding = 0.0
        for index in range(1, len(axis["x"])):
            if contact[index] and contact[index - 1]:
                sliding += math.dist((axis["x"][index], axis["y"][index]),
                                     (axis["x"][index - 1], axis["y"][index - 1]))
        dropped = max([0.0] + [ground - z for z in axis["z"] if z < ground - tolerance])
        seconds = foot_contacts / fps
        per_second = round(sliding / seconds, 4) if seconds else 0.0
        contact_frames += foot_contacts
        sliding_total += sliding
        contact_seconds += seconds
        penetration = max(penetration, round(dropped, 4))
        contact_centres.extend(axis["x"][index] for index, flag in enumerate(contact) if flag)
        per_foot[foot] = {"contact_frames": foot_contacts,
                          "sliding_world_units": round(sliding, 4),
                          "sliding_per_second": per_second,
                          "ground_z": round(ground, 4)}
        if per_second > FOOT_SLIDE_LIMIT:
            problems.append(f"FOOT_SLIDING:{foot}:{per_second}")
    overall = round(sliding_total / contact_seconds, 4) if contact_seconds else 0.0
    if overall > FOOT_SLIDE_LIMIT:
        problems.append(f"FOOT_SLIDING_OVERALL:{overall}")
    if penetration > tolerance:
        problems.append(f"GROUND_PENETRATION:{penetration}")
    status = "FAIL" if problems else ("PASS" if contact_frames else "UNVERIFIED")
    return {"status": status, "problems": problems, "contact_frames": contact_frames,
            "contact_duration_s": round(contact_seconds, 3),
            "foot_sliding_world_units": round(sliding_total, 4),
            "foot_sliding_per_second": overall,
            "root_motion_consistency": round(statistics.pstdev(contact_centres), 4)
            if len(contact_centres) > 2 else None,
            "ground_penetration": penetration, "per_foot": per_foot, "frames": frames,
            "ground_contact_confidence": round(contact_frames / max(1, frames * 2), 3)}


def aperture_from_frames(frame_paths: dict, mouth_rows: list[dict], character: str,
                         *, pad: int = 4) -> list:
    """Render karesinde ağız bbox'ı içindeki 'ağız rengi' oranı (gerçek deformasyon)."""
    from PIL import Image

    values: list = []
    for row in mouth_rows:
        box = row.get(character)
        path = frame_paths.get(int(row["f"]))
        if not box or path is None:
            values.append(None)
            continue
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            width, height = rgb.size
            x0 = max(0, int(box[0] * width) - pad)
            x1 = min(width, int(box[2] * width) + pad)
            y0 = max(0, int((1 - box[3]) * height) - pad)
            y1 = min(height, int((1 - box[1]) * height) + pad)
            if x1 - x0 < 3 or y1 - y0 < 3:
                values.append(None)
                continue
            pixels = list(rgb.crop((x0, y0, x1, y1)).getdata())
        hits = sum(1 for r, g, b in pixels
                   if r >= RED["r_min"] and r - g >= RED["rg"] and r - b >= RED["rb"])
        values.append(round(hits / max(1, len(pixels)), 5))
    return values


def rig_lipsync_report(payload: object, cues: list[dict], character: str, *, fps: int) -> dict:
    """Primary rig/control aperture evidence; rendered pixels remain secondary."""
    if not isinstance(payload, dict) or payload.get("schema") != "ahos.rig-lipsync.v1":
        return {"status": "UNVERIFIED", "reason": "RIG_LIPSYNC_EVIDENCE_MISSING"}
    rows = (payload.get("characters") or {}).get(character)
    if not isinstance(rows, list) or not rows:
        return {"status": "UNVERIFIED", "reason": "RIG_LIPSYNC_CHARACTER_MISSING"}
    try:
        frames = [int(row["f"]) for row in rows]
        aperture = [float(row["aperture"]) for row in rows]
    except (KeyError, TypeError, ValueError):
        return {"status": "UNVERIFIED", "reason": "RIG_LIPSYNC_EVIDENCE_INVALID"}
    report = lip_sync_report(aperture, envelope_from_cues(cues, frames, fps), fps=fps)
    report["metric"] = "rig_control_mesh_aperture"
    return report


def run(run_dir: str | Path = REPO / "artifacts" / "scene-p4", *, fps: int = FPS_DEFAULT) -> dict:
    root = Path(run_dir)
    render = root / "render"
    cues = load_json(root / "cues.json")
    if not isinstance(cues, dict) or len(cues) != 2:
        raise QAError("TWO_CHARACTER_CUES_REQUIRED")
    manifest = load_json(render / "scene-manifest.json")
    cast = manifest.get("characters", {})
    ids = list(cast) if isinstance(cast, dict) else list(reversed(list(cues)))
    if len(ids) != 2 or set(ids) != set(cues):
        raise QAError("SCENE_CHARACTER_CUE_MISMATCH")
    shots = manifest.get("shots")
    if not isinstance(shots, list) or not shots:
        raise QAError("SCENE_SHOTS_MISSING")
    plans = {character: {"shots": []} for character in ids}
    try:
        rig_payload = load_json(render / "rig-lipsync.json")
    except QAError:
        rig_payload = None
    for position, shot in enumerate(shots, 1):
        if not isinstance(shot, dict):
            raise QAError(f"SCENE_SHOT_INVALID:{position}")
        subject = shot.get("subject")
        if subject not in plans or shot.get("kind") != "dialogue":
            continue
        folder = str(shot.get("folder") or f"shot{position}")
        track = str(shot.get("track") or "")
        feet = str(shot.get("feet") or "")
        if not track or not feet:
            raise QAError(f"SCENE_DIALOGUE_TRACK_MISSING:{position}")
        plans[subject]["shots"].append({"position": position, "folder": folder,
                                         "track": track, "feet": feet})
    result: dict = {"run_dir": str(root), "fps": fps, "characters": {}}
    for character, plan in plans.items():
        if not plan["shots"]:
            lips = {"status": "UNVERIFIED", "reason": "NO_DIALOGUE_SHOT_FOR_CHARACTER",
                    "problems": ["NO_DIALOGUE_SHOT_FOR_CHARACTER"]}
        else:
            rows, frame_paths = [], {}
            for row in plan["shots"]:
                rows.extend(load_json(render / row["track"]))
                frame_paths.update({int(path.stem): path for path in
                                    sorted((render / row["folder"]).glob("*.png"))})
            frames = [int(row["f"]) for row in rows]
            aperture = aperture_from_frames(frame_paths, rows, character)
            envelope = envelope_from_cues(cues.get(character, []), frames, fps)
            lips = lip_sync_report(aperture, envelope, fps=fps)
        feet_rows: list = []
        for row in plan["shots"]:
            try:
                feet_rows.extend(load_json(render / row["feet"]))
            except QAError:
                continue
        result["characters"][character] = {
            "shots": [row["position"] for row in plan["shots"]], "lipsync": lips,
            "rig_lipsync": rig_lipsync_report(rig_payload, cues.get(character, []), character, fps=fps),
            "feet": foot_report(feet_rows, character, fps=fps)}
    states = [row["lipsync"]["status"] for row in result["characters"].values()]
    result["status"] = ("PASS" if states and all(state == "PASS" for state in states)
                        else "UNVERIFIED" if "UNVERIFIED" in states else "FAIL")
    return result


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:  # noqa: BLE001
        return "UNKNOWN"


def write_evidence(run_dir: str | Path = REPO / "artifacts" / "scene-p4") -> Path:
    report = run(run_dir)
    root = Path(run_dir)
    video = root / "scene-p4.mp4"
    payload = {"schema": "ahos.evidence.p5/1",
               "run_id": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-"
               + uuid.uuid4().hex[:6],
               "generated_at": datetime.now(timezone.utc).isoformat(),
               "git_sha": git_sha(), "python": sys.version.split()[0],
               "mp4": str(video),
               "mp4_sha256": hashlib.sha256(video.read_bytes()).hexdigest()
               if video.is_file() else None,
               "mp4_bytes": video.stat().st_size if video.is_file() else 0,
               "qa": report, "status": report["status"]}
    target = root / "EVIDENCE-P5.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


if __name__ == "__main__":
    print(json.dumps(run()["characters"], ensure_ascii=False, indent=2))


