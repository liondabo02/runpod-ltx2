"""Çizgi Film Stüdyosu köprüsü: 3D/2D ofis ile film hattı (tools/studio_*) arasındaki bağ.

Ofis komut verir -> studio/queue; durum ve videolar buradan okunur. Kod üretmez, para harcamaz.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(os.environ.get("AHOS_REPO_ROOT") or Path(__file__).resolve().parents[2])
QUEUE = ROOT / "studio" / "queue"
OUT = ROOT / "out"
ORDER = [("director", "Yönetmen"), ("writers_room", "Senaryo Odası"), ("qa", "Senaryo Denetçisi"),
         ("voice+lipsync", "Ses + Dudak"), ("edit(animatic)", "Animatik"), ("character_model", "Karakter"),
         ("render", "Render 2D"), ("qa(video)", "Video Kalite")]
_STATES = ("pending", "running", "done", "failed")


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def jobs(limit: int = 8) -> list[dict]:
    rows = []
    if QUEUE.is_dir():
        for p in sorted(QUEUE.iterdir()):
            m = re.match(r"(.+)\.(pending|running|done|failed)\.json$", p.name)
            j = _read(p) if m else None
            if j is not None:
                rows.append({"id": m.group(1), "state": m.group(2), "command": str(j.get("command", ""))[:140],
                             "error": str(j.get("error", ""))[:160]})
    return rows[-limit:]


def daemon_alive() -> bool:
    hb = _read(QUEUE / "heartbeat.json") or {}
    return time.time() - float(hb.get("at", 0)) < 90


def status() -> dict:
    hb = _read(QUEUE / "heartbeat.json") or {}
    js = jobs()
    busy = any(j["state"] == "running" for j in js)
    pr = _read(QUEUE / "progress.json") or {"done": [], "failed": []}
    stages, active = [], False
    for step, name in ORDER:
        if not busy:
            st = "hazır"
        elif step in pr.get("failed", []):
            st = "hata"
        elif step in pr.get("done", []):
            st = "bitti"
        elif not active:
            st, active = "çalışıyor", True
        else:
            st = "sırada"
        stages.append({"name": name, "state": st})
    last = ""
    run = [j for j in js if j["state"] == "running"]
    if run:
        try:
            lines = (QUEUE / f"{run[-1]['id']}.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()
            last = lines[-1][:140] if lines else ""
        except OSError:
            pass
    return {"last_line": last, "daemon": daemon_alive(), "state": hb.get("state", "kapalı") if daemon_alive() else "kapalı",
            "jobs": js, "stages": stages}


def videos(limit: int = 10) -> list[dict]:
    found = []
    if OUT.is_dir():
        for p in OUT.rglob("*.mp4"):
            try:
                found.append((p.stat().st_mtime, p.stat().st_size, p.relative_to(OUT).as_posix()))
            except (OSError, ValueError):
                pass
    found.sort(reverse=True)
    return [{"path": r, "size": s, "modified": t} for t, s, r in found[:limit]]


def resolve_video(rel: str) -> Path | None:
    p = (OUT / rel).resolve()
    try:
        p.relative_to(OUT.resolve())
    except ValueError:
        return None
    return p if p.suffix.lower() == ".mp4" and p.is_file() and not p.is_symlink() else None


def start_daemon() -> str:
    if daemon_alive():
        return "zaten çalışıyor"
    try:
        (QUEUE / "STOP").unlink()
    except OSError:
        pass
    script = ROOT / "tools" / "studio_daemon.py"
    if not script.is_file():
        return "studio_daemon.py bulunamadı"
    flags = 0x00000200 if os.name == "nt" else 0
    QUEUE.mkdir(parents=True, exist_ok=True)
    err = open(QUEUE / "daemon.err", "ab")   # çökerse nedeni burada görünür
    py = os.environ.get("AHOS_STUDIO_PYTHON") or sys.executable
    subprocess.Popen([py, str(script)], cwd=str(ROOT), creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=err, stderr=err)
    return "başlatıldı"


def enqueue(command: str, series_id: str | None = None, render_seconds: int = 12, seconds: int = 480) -> dict:
    command = str(command).strip()[:1500]
    if not command:
        raise ValueError("komut boş")
    QUEUE.mkdir(parents=True, exist_ok=True)
    jid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    job = {"id": jid, "command": command, "series_id": series_id or None, "seconds": int(seconds),
           "render_seconds": int(render_seconds), "state": "pending"}
    (QUEUE / f"{jid}.pending.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"id": jid, "daemon": start_daemon()}


def cancel() -> str:
    QUEUE.mkdir(parents=True, exist_ok=True)
    (QUEUE / "CANCEL").write_text("1", encoding="utf-8")
    return "iptal isteği verildi"


# ---------------------------------------------------------------------------
# MEK-02: Kamera paralaks katmanları
# ---------------------------------------------------------------------------

_PARALLAX_DEFAULTS = {
    "sky":        {"z_index": 0, "scroll_factor": 0.05},
    "far_bg":     {"z_index": 1, "scroll_factor": 0.15},
    "mid_bg":     {"z_index": 2, "scroll_factor": 0.35},
    "near_bg":    {"z_index": 3, "scroll_factor": 0.60},
    "ground":     {"z_index": 4, "scroll_factor": 0.85},
    "characters": {"z_index": 5, "scroll_factor": 1.00},
    "foreground": {"z_index": 6, "scroll_factor": 1.25},
}


def parallax_layers(camera_dx: float = 0.0, camera_dy: float = 0.0,
                    layers: list[str] | None = None) -> list[dict]:
    """MEK-02 — Kamera hareketi için paralaks katman ofset planı üret."""
    keys = layers if layers else list(_PARALLAX_DEFAULTS)
    result = []
    for key in keys:
        cfg = _PARALLAX_DEFAULTS.get(key, {"z_index": 99, "scroll_factor": 1.0})
        f = cfg["scroll_factor"]
        result.append({
            "layer": key,
            "z_index": cfg["z_index"],
            "scroll_factor": f,
            "offset_x": round(camera_dx * f, 4),
            "offset_y": round(camera_dy * f, 4),
        })
    result.sort(key=lambda r: r["z_index"])
    return result


# ---------------------------------------------------------------------------
# MEK-04: Renk betiği (mood-based tone)
# ---------------------------------------------------------------------------

_COLOR_MOODS: dict[str, dict] = {
    "happy":   {"temp_k": 6500, "saturation": 1.15, "brightness": 1.05, "hue_shift_deg":  0},
    "sad":     {"temp_k": 4200, "saturation": 0.75, "brightness": 0.88, "hue_shift_deg": -5},
    "tense":   {"temp_k": 3800, "saturation": 1.20, "brightness": 0.80, "hue_shift_deg": +8},
    "calm":    {"temp_k": 5500, "saturation": 0.90, "brightness": 0.98, "hue_shift_deg":  0},
    "excited": {"temp_k": 7000, "saturation": 1.30, "brightness": 1.10, "hue_shift_deg": +3},
    "scary":   {"temp_k": 3200, "saturation": 0.60, "brightness": 0.65, "hue_shift_deg": -10},
    "neutral": {"temp_k": 5600, "saturation": 1.00, "brightness": 1.00, "hue_shift_deg":  0},
}


def color_script(mood: str, duration_frames: int = 24) -> dict:
    """MEK-04 — Sahne duygu durumuna göre renk tonu tanımı üret."""
    key = mood.lower()
    if key not in _COLOR_MOODS:
        raise ValueError(f"Bilinmeyen duygu: '{mood}'. Geçerli: {list(_COLOR_MOODS)}")
    cfg = _COLOR_MOODS[key]
    return {
        "schema": "ahos.color_script.v1",
        "mood": key,
        "duration_frames": max(1, int(duration_frames)),
        "color_temp_k": cfg["temp_k"],
        "saturation_mult": cfg["saturation"],
        "brightness_mult": cfg["brightness"],
        "hue_shift_deg": cfg["hue_shift_deg"],
    }


def color_moods() -> list[str]:
    """MEK-04 — Desteklenen duygu durumlarını listele."""
    return list(_COLOR_MOODS.keys())


# ---------------------------------------------------------------------------
# KAM-08: Derinlik ve storyboard sahnelemesi
# ---------------------------------------------------------------------------

_SHOT_TYPES = {
    "extreme_wide":  {"focal_mm": 18,  "dof_near": 0.0, "dof_far": 1.0},
    "wide":          {"focal_mm": 28,  "dof_near": 0.0, "dof_far": 1.0},
    "medium_wide":   {"focal_mm": 35,  "dof_near": 0.1, "dof_far": 0.9},
    "medium":        {"focal_mm": 50,  "dof_near": 0.2, "dof_far": 0.8},
    "medium_close":  {"focal_mm": 70,  "dof_near": 0.3, "dof_far": 0.7},
    "close_up":      {"focal_mm": 85,  "dof_near": 0.5, "dof_far": 0.6},
    "extreme_close": {"focal_mm": 135, "dof_near": 0.7, "dof_far": 0.5},
    "over_shoulder": {"focal_mm": 50,  "dof_near": 0.4, "dof_far": 0.75},
}


def storyboard_frame(shot_type: str, subject_z: float = 0.5,
                     tilt_deg: float = 0.0, pan_deg: float = 0.0) -> dict:
    """KAM-08 — Storyboard çerçeve tanımı: alan derinliği + kamera açısı."""
    key = shot_type.lower().replace(" ", "_")
    if key not in _SHOT_TYPES:
        raise ValueError(f"Bilinmeyen çekim tipi: '{shot_type}'. Geçerli: {list(_SHOT_TYPES)}")
    cfg = _SHOT_TYPES[key]
    focus_distance = round(float(subject_z), 3)
    return {
        "schema": "ahos.storyboard_frame.v1",
        "shot_type": key,
        "focal_length_mm": cfg["focal_mm"],
        "subject_z": focus_distance,
        "dof_near": round(focus_distance * cfg["dof_near"] if cfg["dof_near"] > 0 else 0.0, 3),
        "dof_far": round(focus_distance * cfg["dof_far"] if cfg["dof_far"] < 1.0 else 1.0, 3),
        "tilt_deg": round(float(tilt_deg), 2),
        "pan_deg": round(float(pan_deg), 2),
    }


def shot_types() -> list[str]:
    """KAM-08 — Desteklenen çekim tiplerini listele."""
    return list(_SHOT_TYPES.keys())


# ---------------------------------------------------------------------------
# EFX-03: Hız çizgileri ve darbe efektleri
# ---------------------------------------------------------------------------

_FX_PRESETS: dict[str, dict] = {
    "speed_lines":      {"duration_ms": 150, "intensity": 0.8, "direction": "radial"},
    "impact_burst":     {"duration_ms": 80,  "intensity": 1.0, "direction": "burst"},
    "motion_blur":      {"duration_ms": 200, "intensity": 0.6, "direction": "motion"},
    "shockwave":        {"duration_ms": 300, "intensity": 0.9, "direction": "radial"},
    "dust_kick":        {"duration_ms": 400, "intensity": 0.5, "direction": "down"},
    "star_impact":      {"duration_ms": 100, "intensity": 1.0, "direction": "burst"},
    "zoom_lines":       {"duration_ms": 120, "intensity": 0.7, "direction": "zoom"},
}


def fx_effect(effect_type: str, *, frame_start: int = 0,
              scale: float = 1.0, x: float = 0.5, y: float = 0.5) -> dict:
    """EFX-03 — Aksiyon efekti tanımı (hız çizgisi/darbe vb.) üret."""
    key = effect_type.lower().replace(" ", "_")
    if key not in _FX_PRESETS:
        raise ValueError(f"Bilinmeyen efekt: '{effect_type}'. Geçerli: {list(_FX_PRESETS)}")
    if scale <= 0:
        raise ValueError("scale > 0 olmalı")
    cfg = _FX_PRESETS[key]
    fps = 24
    duration_frames = max(1, round(cfg["duration_ms"] / 1000 * fps))
    return {
        "schema": "ahos.fx.v1",
        "effect": key,
        "frame_start": int(frame_start),
        "frame_end": int(frame_start) + duration_frames,
        "duration_ms": cfg["duration_ms"],
        "intensity": round(cfg["intensity"] * float(scale), 3),
        "direction": cfg["direction"],
        "origin_x": round(float(x), 3),
        "origin_y": round(float(y), 3),
    }


def fx_presets() -> list[str]:
    """EFX-03 — Desteklenen efekt türlerini listele."""
    return list(_FX_PRESETS.keys())
