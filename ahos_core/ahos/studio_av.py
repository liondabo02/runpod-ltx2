"""Sesli klip zinciri: mevcut studio_voice + Rhubarb + rig_render + ffmpeg (yeniden kullanım).

Akış: metin → gerçek WAV (studio_voice) → Rhubarb cue (lipsync) → görünür ağız kareleri
(rig_render) → sessiz mp4 → ffmpeg ses mux → ffprobe süre kontrolü → studio_qa.
Ses motoru yoksa `BLOCKED_DEPENDENCY`; sessiz video asla "sesli" sayılmaz.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from . import rig_render as RR
from .production_registry import ProductionError
from .studio_executor import make_video, run_studio_qa


def _ffprobe(path: str | Path) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", "-show_format", str(path)],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise ProductionError(f"FFPROBE_FAILED: {proc.stderr[-160:]}")
    data = json.loads(proc.stdout)
    kinds = [s.get("codec_type") for s in data.get("streams", [])]
    return {"streams": kinds, "has_video": "video" in kinds, "has_audio": "audio" in kinds,
            "duration": float(data.get("format", {}).get("duration", 0.0) or 0.0)}


def _mux(silent: str | Path, wav: str | Path, out: str | Path) -> Path:
    """Ses mux: aac (strict) → libmp3lame → hata. Sessiz çıktı asla kabul edilmez."""
    target = Path(out)
    attempts = [
        ["-c:v", "copy", "-c:a", "aac", "-strict", "-2", "-shortest"],
        ["-c:v", "copy", "-c:a", "libmp3lame", "-shortest"],
    ]
    last = ""
    for extra in attempts:
        proc = subprocess.run(["ffmpeg", "-y", "-i", str(silent), "-i", str(wav), *extra,
                               str(target)], capture_output=True, text=True)
        if target.is_file() and target.stat().st_size > 0:
            return target
        last = proc.stderr[-200:]
    raise ProductionError(f"MUX_FAILED: {last}")


def build_voiced_clip(text: str, out_dir: str | Path, *, character_id: str = "TEST-PUPPET",
                      language: str = "tr", fps: int = 24) -> dict:
    """Gerçek sesli mp4 üretir; her adımın kanıtını döndürür."""
    from .lipsync import generate_visemes, load_visemes
    from .studio_voice import synthesize, wav_duration

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    wav = root / "voice.wav"
    try:
        synthesize(text, wav, language=language)
    except Exception as exc:  # noqa: BLE001 - ses motoru yok
        return {"status": "BLOCKED_DEPENDENCY", "reason": f"AUDIO_ENGINE: {exc}"}
    if not wav.is_file() or wav.stat().st_size == 0:
        return {"status": "BLOCKED_DEPENDENCY", "reason": "AUDIO_EMPTY"}

    cue_json = root / "visemes.json"
    generate_visemes(wav, cue_json)
    # Rhubarb çıktısı: {"metadata": …, "mouthCues": [...]}; load_visemes normalize eder.
    cues = list(json.loads(cue_json.read_text(encoding="utf-8")).get("mouthCues") or [])
    if not cues:
        return {"status": "BLOCKED_DEPENDENCY", "reason": "VISEME_EMPTY"}

    rig, layers = RR.test_puppet(character_id)
    frames_dir = root / "frames"
    mouth = RR.render_mouth(rig, cues, layers, frames_dir, fps=fps, size=(120, 160))
    frames = sorted(str(p) for p in frames_dir.glob("mouth-*.png"))
    silent = make_video(frames, root / "silent.mp4", fps=fps)
    clip = _mux(silent["video"], wav, root / "clip.mp4")

    video_info = _ffprobe(clip)
    wav_seconds = wav_duration(wav)
    qa = run_studio_qa(clip, expected_seconds=video_info["duration"], expects_voice=True)
    return {
        "status": "OK",
        "wav": {"path": str(wav), "seconds": round(wav_seconds, 3)},
        "cues": {"count": len(cues), "first": cues[0], "last": cues[-1]},
        "mouth": mouth,
        "frames": len(frames),
        "clip": {"path": str(clip), "bytes": clip.stat().st_size},
        "ffprobe": video_info,
        "duration_delta": round(abs(video_info["duration"] - wav_seconds), 3),
        "qa": qa,
    }


def qa_verdict(clip_facts: dict, *, max_delta: float = 0.5) -> dict:
    """Sesli teslim kararı: hem video hem ses akışı ve süre uyumu zorunlu."""
    facts = dict(clip_facts)
    probe = clip_facts.get("ffprobe", {})
    checks = {
        "has_video": bool(probe.get("has_video")),
        "has_audio": bool(probe.get("has_audio")),
        "duration_match": clip_facts.get("duration_delta", 99) <= max_delta,
        "mouth_moved": int(clip_facts.get("mouth", {}).get("visible_changes", 0)) >= 2,
        "qa_called": bool(clip_facts.get("qa", {}).get("called")),
    }
    facts["checks"] = checks
    facts["ok"] = all(checks.values())
    facts["verdict"] = "VOICED_PASS" if facts["ok"] else "FAIL"
    return facts
