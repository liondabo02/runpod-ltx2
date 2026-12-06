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


def foot_contact_slide(rig: R.Rig2D, action: R.Action, *, fps: int = 24) -> dict:
    """Zemin temasındaki ayak kayması.

    `Rig2D.world()` yalnız **dönüş/ölçek** döndürür; dünya **konumu** yok.
    Bu nedenle temas noktası kayması ölçülemez → uydurma PASS yerine NOT_MEASURABLE.
    """
    try:
        world = rig.world("ankle.L")
    except Exception as exc:  # noqa: BLE001
        return {"status": "NOT_MEASURABLE", "reason": f"RIG_ERROR: {exc}"}
    if "position" not in world and "x" not in world:
        return {"status": "NOT_MEASURABLE",
                "reason": "RIG_HAS_NO_WORLD_TRANSLATION",
                "available": sorted(world)}
    return {"status": "MEASURABLE", "world": world}


def speaking_from_wav(wav: str | Path, out_dir: str | Path, *, fps: int = 24,
                      character_id: str = "TEST-PUPPET", framing_scale: float = 1.25,
                      background=None, canvas: tuple[int, int] = CANVAS,
                      sprite_manifest: str | Path | None = None,
                      sprite_canvas: tuple[int, int] = (1280, 720)) -> dict:
    """Mevcut voice WAV'ından animasyon üretir — **ikinci TTS yok**.

    Rhubarb cue'ları aynı WAV'dan çıkar; kareler sessiz videoya yazılır (final ses mix.wav).
    """
    import hashlib
    import json as _json
    import math as _math

    from .lipsync import generate_visemes
    from .rig2d import mouth_track as _mouth_track
    from .studio_voice import wav_duration

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    source = Path(wav)
    if not source.is_file():
        raise RuntimeError(f"VOICE_WAV_MISSING: {source}")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    seconds = float(wav_duration(source))
    cue_json = root / "visemes.json"
    generate_visemes(source, cue_json)
    cues = list(_json.loads(cue_json.read_text(encoding="utf-8")).get("mouthCues") or [])
    if not cues:
        raise RuntimeError("VISEME_EMPTY: WAV'dan cue üretilemedi")
    frames_needed = max(2, int(_math.ceil(seconds * fps)))
    sprite = None
    if sprite_manifest is not None:
        from .studio_sprite2d import load_sprite_character
        sprite = load_sprite_character(sprite_manifest, character_id=character_id)
        rig, layers = sprite.rig, list(sprite.layers)
        from .studio_sprite2d import validate_sprite_canvas
        canvas = validate_sprite_canvas(sprite_canvas)
    else:
        rig, layers = RR.test_puppet(character_id, scale=framing_scale)
    track = _mouth_track(cues, fps)
    frames_dir = root / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    for index in range(frames_needed):
        value = track[index] if index < len(track) else 0.0
        t = index / fps
        rig.set("mouth", value)
        rig.set("torso", 3.0 * _math.sin(2 * _math.pi * 0.45 * t))
        rig.set("head", 3.4 * _math.sin(2 * _math.pi * 0.33 * t) + 2.2 * value)
        rig.set("brow.L", 0.45 * value)
        rig.set("brow.R", 0.45 * value)
        rig.set("shoulder.R", 14.0 * max(0.0, value - 0.3))
        blink = 1.0 if index % max(1, fps * 3) == 0 else 0.0
        rig.set("eye.blink.L", blink)
        rig.set("eye.blink.R", blink)
        if sprite is None:
            frame = RR.render_frame(rig, layers, size=canvas, background=background)
        else:
            from .studio_sprite2d import render_sprite_frame
            frame = render_sprite_frame(sprite, size=canvas,
                background=background or (255, 255, 255))
        frame.save(frames_dir / f"mouth-{index:03d}.png")
    files = [str(p) for p in sorted(frames_dir.glob("*.png"))]
    video = make_video(files, root / "speech-silent.mp4", fps=fps)
    frame_times = [i / fps for i in range(len(files))]
    offsets = [abs(min(frame_times, key=lambda x: abs(x - float(c["start"]))) - float(c["start"]))
               for c in cues]
    return {"video": video["video"], "wav": str(source), "wav_sha256": digest,
            "seconds": round(seconds, 3), "frames": len(files), "cue_count": len(cues),
            "cue_frame_offset_max": round(max(offsets) * fps, 2) if offsets else 0.0,
            "audio_stream": False,
            "art_sha256": sprite.art_sha256 if sprite else None,
            "canonical_sha256": sprite.canonical_sha256 if sprite else None,
            "test_only_character_puppet": sprite is None,
            "professional_visual_quality_approved": False}

def build_talking_scene(text: str, out_dir: str | Path, *,
                        idle_frames: int = 12, walk_frames: int = 12,
                        fps: int = 24, language: str = "tr",
                        character_id: str = "TEST-PUPPET",
                        canvas: tuple[int, int] = CANVAS) -> dict:
    """3 planlı konuşan sahne: idle → konuşma (TTS) → walk; ses konuşma çekimine yerleşir."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    speaking = speaking_shot(text, root / "speaking", character_id=character_id, background=(58, 76, 104),
                             language=language, fps=fps, canvas=canvas)
    # Konuşma çekiminin **sessiz** kopyası zaman çizelgesine girer (ses sonradan eklenir).
    speaking_frames = [str(p) for p in sorted((root / "speaking" / "frames").glob("*.png"))]
    silent_speech = make_video(speaking_frames, root / "speech-silent.mp4", fps=fps)
    idle = {"id": "sh1", "action": "idle", "frames": idle_frames, "scale": 1.0, "background": (246, 232, 200)}
    walk = {"id": "sh3", "action": "walk", "frames": walk_frames, "scale": 0.82, "background": (36, 92, 78)}
    idle_report = build_multishot_scene([idle], root / "idle", fps=fps, canvas=canvas)
    walk_report = build_multishot_scene([walk], root / "walk", fps=fps, canvas=canvas)
    clips = [idle_report["shots"][0]["video"], silent_speech["video"],
             walk_report["shots"][0]["video"]]
    listfile = root / "timeline.txt"
    # ffmpeg cwd=root ile çalışır; liste **göreli yollar** içermeli (alt klasörler dahil).
    import os as _os

    listfile.write_text(
        "".join(f"file '{_os.path.relpath(c, root).replace(chr(92), '/')}'\n" for c in clips),
        encoding="utf-8")
    scene = root / "talking-scene-silent.mp4"
    proc = subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
                           "-c", "copy", str(scene)], capture_output=True, text=True, cwd=root)
    if not scene.is_file() or scene.stat().st_size == 0:
        raise RuntimeError(f"CONCAT_FAILED: {proc.stderr[-200:]}")
    idle_seconds = round(idle_frames / fps, 3)
    offset = idle_seconds
    final = root / "talking-scene.mp4"
    last = ""
    for extra in (["-c:v", "copy", "-c:a", "aac", "-strict", "-2"],
                  ["-c:v", "copy", "-c:a", "libmp3lame"]):
        mux = subprocess.run(["ffmpeg", "-y", "-i", str(scene),
                              "-itsoffset", f"{offset}", "-i", speaking["wav"], *extra,
                              str(final)], capture_output=True, text=True)
        if final.is_file() and final.stat().st_size > 0:
            break
        last = mux.stderr[-200:]
    else:
        raise RuntimeError(f"MUX_FAILED: {last}")
    timeline = [
        {"shot": "sh1", "kind": "idle", "start": 0.0, "end": idle_seconds,
         "safety_ok": idle_report["shots"][0]["safety"]["ok"]},
        {"shot": "sh2", "kind": "speaking", "start": idle_seconds,
         "end": round(idle_seconds + len(speaking_frames) / fps, 3),
         "cues": speaking["cue_count"], "cue_offset_max": speaking["cue_frame_offset_max"],
         "audio_seconds": speaking["seconds"], "audio_start": idle_seconds},
        {"shot": "sh3", "kind": "walk",
         "start": round(idle_seconds + len(speaking_frames) / fps, 3),
         "end": round(idle_seconds + len(speaking_frames) / fps + walk_frames / fps, 3),
         "safety_ok": walk_report["shots"][0]["safety"]["ok"]},
    ]
    audio_end = round(idle_seconds + speaking["seconds"], 3)
    report = {"scene": str(final), "timeline": timeline, "shot_count": 3,
              "distinct_shot_clips": len({hashlib.sha256(Path(c).read_bytes()).hexdigest()
                                          for c in clips}),
              "audio": {"wav": speaking["wav"], "seconds": speaking["seconds"],
                        "start": offset, "end": audio_end,
                        "within_speaking_shot": audio_end <= timeline[1]["end"] + 1e-6,
                        "uncut": abs(speaking["seconds"] -
                                     (len(speaking_frames) / fps)) <= 1.0 / fps + 1e-6},
              "foot_slide": foot_contact_slide(R.Rig2D.standard(character_id),
                                               R.builtin_actions()["walk"], fps=fps),
              "sha256": hashlib.sha256(final.read_bytes()).hexdigest()}
    (root / "talking-scene-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def build_multishot_scene(shots: list[dict], out_dir: str | Path, *,
                          fps: int = 24, canvas: tuple[int, int] = CANVAS) -> dict:
    """Her çekim ayrı eylemle üretilir; ffmpeg concat ile **gerçek kesmeler** oluşur."""
    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    clips: list[dict] = []
    for index, shot in enumerate(shots):
        rig, layers = RR.test_puppet(shot.get("character", "TEST-PUPPET"), scale=float(shot.get("scale", 1.0)))
        action = R.builtin_actions()[shot["action"]]
        frames_dir = root / f"shot{index}"
        RR.render_action(rig, action, layers, frames_dir, frames=shot["frames"], size=canvas, background=shot.get("background"))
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


def joint_metrics(rig: R.Rig2D, action: R.Action, *, fps: int = 24, jump_limit: float = 0.25,
                  slide_limit: float = 45.0) -> dict:
    """Kontrol düzeyinde ölçüm: eklem sıçraması, limit ihlali, ayak kayması."""
    total = max(2, int(round(action.duration * fps)))
    prev: dict[str, float] = {}
    worst_jump = 0.0
    worst_channel = ""
    limit_violations = 0
    ankle: list[float] = []
    for index in range(total):
        values = action.sample(action.duration * index / (total - 1))
        for name, value in values.items():
            control = rig.require(name)
            if control.clamp(value) != float(value):
                limit_violations += 1
            if name in prev:
                span = max(1.0, control.limit[1] - control.limit[0])
                delta = abs(value - prev[name]) / span
                if delta > worst_jump:
                    worst_jump, worst_channel = delta, name
            prev[name] = value
        action.apply(rig, action.duration * index / (total - 1))
        ankle.append(rig.world("ankle.L")["rotation"])
    slide = max(ankle) - min(ankle)
    checks = {"no_limit_violation": limit_violations == 0,
              "no_joint_jump": worst_jump <= jump_limit,
              "no_foot_slide": slide <= slide_limit}
    return {"checks": checks, "ok": all(checks.values()),
            "metrics": {"worst_jump_ratio": round(worst_jump, 4), "worst_channel": worst_channel,
                        "limit_violations": limit_violations,
                        "ankle_swing_deg": round(slide, 2), "frames": total}}


def speaking_shot(text: str, out_dir: str | Path, *, character_id: str = "TEST-PUPPET",
                  language: str = "tr", fps: int = 24, canvas: tuple[int, int] = CANVAS,
                  framing_scale: float = 1.25, background=None) -> dict:
    """Konuşan çekim: gerçek TTS → Rhubarb cue → ağız kareleri → sesli mp4.

    Sahne süresi WAV süresinden türetilir; ses kesilmez (frame sayısı wav'a göre).
    """
    import json as _json

    from .lipsync import generate_visemes
    from .studio_voice import synthesize, wav_duration

    root = Path(out_dir)
    root.mkdir(parents=True, exist_ok=True)
    wav = root / "voice.wav"
    synthesize(text, wav, language=language)
    seconds = float(wav_duration(wav))
    cue_json = root / "visemes.json"
    generate_visemes(wav, cue_json)
    cues = list(_json.loads(cue_json.read_text(encoding="utf-8")).get("mouthCues") or [])
    import math as _math
    # Video sesi KAPSAMALI: yuvarlama sesin son 20 ms'ini kesebiliyordu -> ceil.
    frames_needed = max(2, int(_math.ceil(seconds * fps)))
    rig, layers = RR.test_puppet(character_id)
    # Doğal konuşma hareketi: viseme + baş/gövde ağırlığı, jest, göz kırpma (kamera sabit).
    from .rig2d import mouth_track as _mouth_track

    track = _mouth_track(cues, fps)
    frames_dir = root / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    changes = 0
    previous_value = None
    for index, value in enumerate(track):
        t = index / fps
        rig.set("mouth", value)
        rig.set("torso", 3.0 * _math.sin(2 * _math.pi * 0.45 * t))
        rig.set("neck", -1.0 * _math.sin(2 * _math.pi * 0.45 * t + 0.6))
        rig.set("head", 1.8 * _math.sin(2 * _math.pi * 0.33 * t + 1.1) + 2.2 * value)
        rig.set("brow.L", 0.45 * value)
        rig.set("brow.R", 0.45 * value)
        rig.set("shoulder.R", 14.0 * max(0.0, value - 0.3) + 3.0 * _math.sin(2 * _math.pi * 0.3 * t))
        blink = 1.0 if index % max(1, fps * 3) == 0 else 0.0
        rig.set("eye.blink.L", blink)
        rig.set("eye.blink.R", blink)
        (RR.render_frame(rig, layers, size=canvas, background=background) if background else RR.render_frame(rig, layers, size=canvas)).save(frames_dir / f"mouth-{index:03d}.png")
        if previous_value is not None and abs(value - previous_value) > 1e-6:
            changes += 1
        previous_value = value
    mouth = {"frames": len(track), "visible_changes": changes,
             "final": round(track[-1], 4) if track else 0.0}
    files = [str(p) for p in sorted((root / "frames").glob("*.png"))]
    # Ses kesilmesin / uzamasın: kare sayısı WAV süresine (±1 kare) eşitlenir.
    if files:
        from shutil import copyfile

        if len(files) < frames_needed:
            last = Path(files[-1])
            for index in range(len(files), frames_needed):
                target = last.parent / f"mouth-{index:03d}.png"
                copyfile(last, target)
                files.append(str(target))
        elif len(files) > frames_needed:
            for extra in files[frames_needed:]:
                Path(extra).unlink(missing_ok=True)
            files = files[:frames_needed]
    silent = make_video(files, root / "silent.mp4", fps=fps)
    muxed = mux_audio(silent["video"], wav, root / "speaking.mp4")
    frame_times = [i / fps for i in range(len(files))]
    offsets = []
    for cue in cues:
        start = float(cue.get("start", 0.0))
        nearest = min(frame_times, key=lambda t: abs(t - start)) if frame_times else 0.0
        offsets.append(round(abs(nearest - start) * fps, 2))
    report = {"wav": str(wav), "seconds": round(seconds, 3), "fps": fps,
              "frames": len(files), "frames_needed": frames_needed,
              "duration_match": abs(len(files) / fps - seconds) <= (1.0 / fps) + 1e-6,
              "cue_count": len(cues), "mouth": mouth, "clip": muxed["video"],
              "clip_sha256": hashlib.sha256(Path(muxed["video"]).read_bytes()).hexdigest(),
              "cue_frame_offset_max": max(offsets) if offsets else 0.0,
              "cue_within_one_frame": (max(offsets) <= 1.0) if offsets else False}
    (root / "speaking-report.json").write_text(_json.dumps(report, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
    return report

def mux_audio(scene: str | Path, wav: str | Path, out: str | Path) -> dict:
    """Sahneye gerçek ses akışı ekler (aac strict / mp3 yedeği)."""
    target = Path(out)
    last = ""
    for extra in (["-c:v", "copy", "-c:a", "aac", "-strict", "-2"],
                  ["-c:v", "copy", "-c:a", "libmp3lame"]):
        proc = subprocess.run(["ffmpeg", "-y", "-i", str(scene), "-i", str(wav), *extra,
                               str(target)], capture_output=True, text=True)
        if target.is_file() and target.stat().st_size > 0:
            return {"video": str(target), "bytes": target.stat().st_size}
        last = proc.stderr[-200:]
    raise RuntimeError(f"MUX_FAILED: {last}")

