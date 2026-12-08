"""Phase 4 hattı: TTS → zarf ipuçları → Blender sahne → mux → QA → EVIDENCE.

Gerçek dosyalar üretir; her ölçüm FFprobe/PIL ile yapılır. Görsel sağlayıcı
kullanılmaz (kota tüketilmez), ücretli servis yoktur.
"""
from __future__ import annotations

import array
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ART = Path(r"C:\actions-runner\_work\AHOS-CLINE-ART-P3\artifacts\character3d")
ADEN = ART / "aden-rig" / "built" / "aden-rigged.blend"
KAAN = ART / "kaan-rig" / "built" / "kaan-rigged.blend"

# Çıktı izolasyonu: CLI argümanı verilirse oraya yaz (artifacts/runs/<run_id>).
_cli_out = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else None
OUT = _cli_out if _cli_out is not None else REPO / "artifacts" / "scene-p4"
BLENDER_DEFAULT = Path(r"C:\actions-runner\_work\blender-4.5.16-windows-x64\blender.exe")
BLENDER = (os.environ.get("AHOS_BLENDER_EXE", "").strip()
           or (str(BLENDER_DEFAULT) if BLENDER_DEFAULT.is_file() else None)
           or shutil.which("blender"))
SCENE_SCRIPT = REPO / "tools" / "scene3d" / "build_two_shot.py"
PY = sys.executable

FPS = 24


def timeline_document() -> dict | None:
    path = os.environ.get("AHOS_TIMELINE_JSON", "").strip()
    if not path:
        return None
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        if payload.get("schema") != "ahos.timeline.v1" or payload.get("fps") != FPS:
            raise ValueError("TIMELINE_SCHEMA_INVALID")
        if not isinstance(payload.get("shots"), list) or not payload["shots"]:
            raise ValueError("TIMELINE_SHOTS_INVALID")
        return payload
    except (OSError, ValueError, TypeError) as exc:
        raise SystemExit("TIMELINE_LOAD_FAILED:" + str(exc)) from exc


TIMELINE = timeline_document()
DURATION = float(TIMELINE["total_seconds"]) if TIMELINE else 16.0


def character_blends() -> dict[str, Path]:
    """Select exactly two character assets; never silently replace invalid requested IDs."""
    spec = os.environ.get("AHOS_CHARACTER_BLENDS", "").strip()
    if not spec:
        return {"aden": ADEN, "kaan": KAAN}  # Legacy pilot fixture only.
    rows: dict[str, Path] = {}
    for part in spec.split(","):
        character_id, sep, path = part.partition("=")
        character_id = character_id.strip()
        candidate = Path(path.strip())
        if not sep or not character_id or not candidate.is_file() or character_id in rows:
            raise ValueError(f"CHARACTER_ASSET_INVALID:{character_id}")
        rows[character_id] = candidate
    if len(rows) != 2:
        raise ValueError(f"TWO_CHARACTER_PILOT_REQUIRED:{len(rows)}")
    return rows


def dialogue_lines(blends: dict[str, Path]) -> dict:
    """Pilot dialogue; optional JSON maps arbitrary character IDs to TTS specs."""
    ids = list(blends)
    spec_path = os.environ.get("AHOS_DIALOGUE_JSON", "").strip()
    if spec_path:
        source = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        if set(source) != set(ids):
            raise ValueError("DIALOGUE_CAST_MISMATCH")
        lines = source
    else:
        lines = {
            ids[1]: {"text": "Buraya gel! Işıklar hâlâ yanıyor.",
                     "voice": "tr-TR-AhmetNeural", "start": 1.0},
            ids[0]: {"text": "Geliyorum! Burası gerçekten çok ilginç.",
                     "voice": "tr-TR-EmelNeural", "start": 9.0},
        }
    for cid, row in lines.items():
        if not isinstance(row, dict) or not isinstance(row.get("text"), str) or not row["text"].strip():
            raise ValueError(f"DIALOGUE_TEXT_INVALID:{cid}")
        if not isinstance(row.get("voice"), str) or not row["voice"].strip():
            raise ValueError(f"DIALOGUE_VOICE_INVALID:{cid}")
        start = float(row.get("start", -1))
        if not math.isfinite(start) or start < 0 or start >= DURATION:
            raise ValueError(f"DIALOGUE_START_INVALID:{cid}")
    return lines


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kwargs)


def tts_lines(lines: dict) -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = {}
    for speaker, spec in lines.items():
        mp3 = OUT / f"{speaker}.mp3"
        run([PY, "-m", "edge_tts", "--voice", spec["voice"], "--text", spec["text"],
             "--write-media", str(mp3)], timeout=120)
        if not mp3.is_file() or mp3.stat().st_size < 1000:
            raise SystemExit(f"TTS_FAILED:{speaker}")
        wav = OUT / f"{speaker}.wav"
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
             "-ac", "1", "-ar", "24000", str(wav)])
        rows[speaker] = {"wav": str(wav), "mp3": str(mp3), "start": spec["start"],
                         "voice": spec["voice"], "text": spec["text"]}
    return rows


def local_audio_lines(lines: dict, manifest: Path) -> dict:
    """Load exact cast-mapped audio without contacting the TTS provider."""
    try:
        paths = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit("LOCAL_AUDIO_MANIFEST_INVALID") from exc
    if not isinstance(paths, dict) or set(paths) != set(lines):
        raise SystemExit("LOCAL_AUDIO_CAST_MISMATCH")
    sources = {}
    for speaker, raw in paths.items():
        if not isinstance(raw, str) or not raw.strip():
            raise SystemExit(f"LOCAL_AUDIO_SOURCE_INVALID:{speaker}")
        source = (manifest.parent / raw).resolve()
        wav = (OUT / f"{speaker}.wav").resolve()
        if not source.is_file() or source == wav:
            raise SystemExit(f"LOCAL_AUDIO_SOURCE_INVALID:{speaker}")
        sources[speaker] = (source, wav)

    rows = {}
    for speaker, (source, wav) in sources.items():
        spec = lines[speaker]
        result = run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(source),
                      "-ac", "1", "-ar", "24000", str(wav)], timeout=60)
        if result.returncode or not wav.is_file() or wav.stat().st_size <= 44:
            raise SystemExit(f"LOCAL_AUDIO_DECODE_FAILED:{speaker}")
        rows[speaker] = {"wav": str(wav), "start": spec["start"],
                         "sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    return rows


def build_mix(rows: dict) -> Path:
    """Saf Python miks: 16 sn sessiz taban + replikler (ffmpeg filtresi gerekmez)."""
    mix = OUT / "mix.wav"
    rate = 24000
    total = int(DURATION * rate)
    buffer = array.array("h", [0] * total)
    placed = 0
    for speaker, row in rows.items():
        with wave.open(str(row["wav"]), "rb") as handle:
            sample_rate = handle.getframerate()
            data = handle.readframes(handle.getnframes())
        samples = array.array("h")
        samples.frombytes(data[: len(data) - len(data) % 2])
        if sample_rate != rate:
            ratio = sample_rate / rate
            samples = array.array("h", (samples[int(i * ratio)]
                                        for i in range(int(len(samples) / ratio))))
        offset = int(float(row["start"]) * rate)
        for index, value in enumerate(samples):
            target = offset + index
            if target >= total:
                break
            mixed = buffer[target] + value
            buffer[target] = max(-32768, min(32767, mixed))
        placed += 1
    if not placed:
        raise SystemExit("MIX_FAILED:no_lines")
    with wave.open(str(mix), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(buffer.tobytes())
    return mix


def envelope_cues(wav_path: Path, *, window: float = 0.04,
                  threshold: float = 0.18) -> tuple[list[dict], list[float]]:
    with wave.open(str(wav_path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        rate = handle.getframerate()
    samples = array.array("h")
    samples.frombytes(frames[: len(frames) - len(frames) % 2])
    step = max(1, int(rate * window))
    values: list[float] = []
    for start in range(0, len(samples), step):
        chunk = samples[start:start + step]
        if not chunk:
            break
        rms = math.sqrt(sum(float(v) * v for v in chunk) / len(chunk)) / 32768.0
        values.append(rms)
    peak = max(values) if values else 0.0
    if peak <= 0:
        return [], values
    normalized = [min(1.0, v / peak) for v in values]
    cues = []
    for index, value in enumerate(normalized):
        if value >= threshold:
            cues.append({"t": round(index * window, 3), "v": round(value, 3)})
    return cues, normalized


def cue_document(rows: dict) -> dict:
    document = {}
    for speaker, row in rows.items():
        cues, _ = envelope_cues(Path(row["wav"]))
        offset = float(row["start"])
        document[speaker] = [{"t": round(offset + cue["t"], 3), "v": cue["v"]}
                             for cue in cues]
    (OUT / "cues.json").write_text(json.dumps(document, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    return document


def render_scene(blends: dict | None = None) -> dict:
    if not BLENDER:
        raise SystemExit("BLENDER_EXECUTABLE_MISSING")
    blends = blends or character_blends()
    ids = list(blends)
    first, second = blends[ids[0]], blends[ids[1]]
    log = OUT / "render.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w", encoding="utf-8") as handle:
        proc = subprocess.run(
            [str(BLENDER), "-b", str(first), "--factory-startup", "--python-exit-code", "1", "--python",
             str(SCENE_SCRIPT), "--", str(second), str(OUT / "cues.json"),
             str(OUT / "render"), ids[0], ids[1],
             *([os.environ["AHOS_TIMELINE_JSON"]] if TIMELINE else [])],
            stdout=handle, stderr=subprocess.STDOUT, text=True, timeout=1800)
    text = log.read_text(encoding="utf-8", errors="replace")
    if proc.returncode != 0 or "SCENE_OK" not in text:
        raise SystemExit("SCENE_FAILED:" + text[-400:])
    return {"returncode": proc.returncode, "blends": {k: str(v) for k, v in blends.items()},
            "line": next((row for row in text.splitlines() if "SCENE_OK" in row), "")}


def frame_files() -> list[Path]:
    manifest = json.loads((OUT / "render" / "scene-manifest.json").read_text(encoding="utf-8"))
    frames: list[Path] = []
    for shot in manifest.get("shots", []):
        folder = OUT / "render" / str(shot.get("folder") or "")
        rows = sorted(folder.glob("*.png"))
        expected = int(shot["end"]) - int(shot["start"]) + 1
        if len(rows) != expected:
            raise SystemExit(f"SHOT_FRAME_COUNT_MISMATCH:{shot.get('name')}:{len(rows)}:{expected}")
        frames.extend(rows)
    return frames


def encode(frames: list[Path], mix: Path) -> Path:
    listing = OUT / "frames.txt"
    listing.write_text("".join(f"file '{frame.as_posix()}'\nduration {1 / FPS:.6f}\n"
                               for frame in frames) + f"file '{frames[-1].as_posix()}'\n",
                       encoding="utf-8")
    video = OUT / "scene-p4.mp4"
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
         "-i", str(listing), "-i", str(mix), "-c:v", "libx264", "-r", str(FPS),
         "-frames:v", str(len(frames)), "-pix_fmt", "yuv420p", "-c:a", "aac", "-strict", "-2",
         "-shortest", str(video)], timeout=600)
    if not video.is_file() or video.stat().st_size < 10000:
        raise SystemExit("ENCODE_FAILED")
    return video


def probe(video: Path) -> dict:
    result = run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                  "-of", "json", str(video)])
    return json.loads(result.stdout)


def _load_gray(path: Path):
    from PIL import Image

    with Image.open(path) as image:
        return image.convert("L")


def _diff(a, b, box=None) -> float:
    from PIL import ImageChops

    left, right = (a.crop(box), b.crop(box)) if box else (a, b)
    diff = ImageChops.difference(left, right)
    hist = diff.histogram()
    total = sum(value * count for value, count in enumerate(hist))
    pixels = sum(hist) or 1
    return round(total / pixels / 255.0, 5)


def _centroid_bottom(image) -> tuple[float, int]:
    width, height = image.size
    pixels = image.load()
    background = pixels[width - 1, height - 1]
    min_x, max_x, max_y = width, 0, 0
    for y in range(height):
        for x in range(width):
            value = pixels[x, y]
            if abs(value - background) > 18:
                min_x, max_x = min(min_x, x), max(max_x, x)
                max_y = max(max_y, y)
    if max_x <= min_x:
        return width / 2.0, 0
    band = range(max(0, max_y - 7), max_y + 1)
    xs = []
    for y in band:
        for x in range(width):
            if abs(pixels[x, y] - background) > 18:
                xs.append(x)
    return (sum(xs) / len(xs) if xs else (min_x + max_x) / 2.0), max_y


def _pearson(xs: list[float], ys: list[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 3:
        return 0.0
    xs, ys = xs[:n], ys[:n]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = math.sqrt(sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys))
    return round(num / den, 3) if den else 0.0


def quality(frames: list[Path], cues: dict, mix: Path) -> dict:
    manifest = json.loads((OUT / "render" / "scene-manifest.json").read_text(encoding="utf-8"))
    shot_rows = []
    for shot in manifest.get("shots", []):
        rows = sorted((OUT / "render" / str(shot.get("folder") or "")).glob("*.png"))
        if rows:
            shot_rows.append((shot, rows))
    if not shot_rows:
        raise SystemExit("QUALITY_SHOTS_MISSING")
    motion = {}
    cuts = []
    previous = None
    for shot, rows in shot_rows:
        sampled = [_load_gray(path) for path in rows[::max(1, FPS)]]
        changes = [_diff(sampled[i - 1], sampled[i]) for i in range(1, len(sampled))]
        motion[str(shot.get("name"))] = round(sum(changes) / max(1, len(changes)), 5)
        if previous is not None:
            cuts.append(_diff(previous, _load_gray(rows[0])))
        previous = _load_gray(rows[-1])
    centers = []
    for frame in frames[::12]:
        image = _load_gray(frame)
        center, _ = _centroid_bottom(image)
        centers.append(center)
    drift = 0.0
    if len(centers) > 2:
        mean = sum(centers) / len(centers)
        drift = round(max(abs(value - mean) for value in centers), 1)

    with wave.open(str(mix), "rb") as handle:
        raw = handle.readframes(handle.getnframes())
        rate = handle.getframerate()
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    peak = max((abs(v) for v in samples), default=0) / 32768.0
    rms = math.sqrt(sum(float(v) * v for v in samples[::7]) /
                    max(1, len(samples[::7]))) / 32768.0
    dbfs = round(20 * math.log10(max(rms, 1e-9)), 2)
    silent = sum(1 for v in samples[::rate // 10] if abs(v) < 200) if samples else 0
    first_frame, last_frame = shot_rows[0][1][0], shot_rows[-1][1][-1]
    identity = _diff(_load_gray(first_frame), _load_gray(last_frame))
    return {"motion_by_shot": motion,
            "cut_jump_mean": round(sum(cuts) / max(1, len(cuts)), 5),
            "visual_lipsync": "UNVERIFIED_MANIFEST_TECHNICAL_ONLY",
            "foot_slide_proxy_px": drift,
            "identity_drift_episode": identity,
            "audio": {"peak": round(peak, 3), "rms_dbfs": dbfs,
                      "clipped": peak >= 0.999, "duration_s": round(len(samples) / rate, 2),
                      "silent_samples_ratio": round(silent / max(1, len(samples[::rate // 10])), 3)},
            "frames": {str(shot.get("name")): len(rows) for shot, rows in shot_rows}}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    blends = character_blends()
    lines = dialogue_lines(blends)
    for character_id, path in blends.items():
        if not path.is_file():
            raise SystemExit(f"ASSET_MISSING:{character_id}:{path}")
    audio_manifest = os.environ.get("AHOS_PRERECORDED_AUDIO_JSON", "").strip()
    rows = local_audio_lines(lines, Path(audio_manifest)) if audio_manifest else tts_lines(lines)
    mix = build_mix(rows)
    cues = cue_document(rows)
    scene = render_scene(blends)
    frames = frame_files()
    if len(frames) < max(1, int(round(DURATION * FPS))):
        raise SystemExit(f"FRAMES_TOO_FEW:{len(frames)}")
    video = encode(frames, mix)
    info = probe(video)
    streams = {row["codec_type"]: row for row in info.get("streams", [])}
    quality_row = quality(frames, cues, mix)
    payload = {
        "video": str(video),
        "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        "video_bytes": video.stat().st_size,
        "duration_s": float(info["format"]["duration"]),
        "streams": {"video": {k: streams["video"].get(k) for k in ("width", "height", "codec_name")},
                    "audio": {k: streams["audio"].get(k) for k in ("codec_name", "sample_rate", "channels")}},
        "characters": {character_id: str(asset) for character_id, asset in blends.items()},
        "audio_source": "prerecorded" if audio_manifest else "tts",
        "audio_inputs": ({speaker: {k: row[k] for k in ("sha256", "start")}
                          for speaker, row in rows.items()} if audio_manifest else {}),
        "tts": ({} if audio_manifest else
                {speaker: {k: row[k] for k in ("voice", "text", "start")}
                 for speaker, row in rows.items()}),
        "cues": {speaker: len(values) for speaker, values in cues.items()},
        "scene": scene, "quality": quality_row,
        "mp4_local_path": str(video),
        "status": "PARTIAL_TECHNICAL",
        "notes": ["ağız hareketi ses zarfından (phoneme viseme değil)",
                  "kamera planları timeline manifestinden gelir; geçiş kesme ile",
                  "modeller prosedürel; profesyonel kalite onayı değildir"]}
    (OUT / "EVIDENCE.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print("P4_DONE", json.dumps({"duration": payload["duration_s"],
                                 "size": [payload["streams"]["video"]["width"],
                                          payload["streams"]["video"]["height"]],
                                 "qa": quality_row}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

