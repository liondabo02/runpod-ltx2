"""Çizgi film teslim kabulü: "oynuyor mu" değil, "profesyonel teslim mi" sorusu.

Bu ortamdaki ffmpeg eski (2.x): `freezedetect`/`-hide_banner` yok. Bu yüzden
hareket ve sahne geçişi **kare örnekleyerek** ölçülür (ffmpeg ile 4 fps PNG,
Pillow ile fark). Böylece denetim ffmpeg sürümüne bağımlı olmaz.

Ölçülenler:
1. Oynatılabilirlik: ffprobe süre + video akışı + çözünürlük.
2. Süre: beyan edilen süre ile gerçek süre ±%5.
3. Hareket: ≥0,5 sn boyunca fark yoksa "donmuş" sayılır (slayt teslimi) → ret.
4. Sahne geçişi: fark sıçraması sayısı ≥ sahne-1.
5. Altyazı: .srt satır sayısı.
6. Ses: beyan varsa zorunlu; yoksa "ses yok" notu ve skor düşer.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

SAMPLE_FPS = 4
MOTION_MIN_RATIO = 0.002   # değişen piksel oranı; altı "hareketsiz"
CUT_RATIO = 0.25           # sahne geçişi sayılan değişim oranı
FREEZE_MIN_SAMPLES = 3      # 0.75 sn (4 fps)
AUDIO_SILENCE_RMS = 120.0   # 16-bit WAV; altı "sessiz" sayılır
AUDIO_TOLERANCE_SECONDS = 0.75


def _audio_metrics(video: Path) -> dict:
    """Sesi WAV'a çözüp süre ve RMS ölç (ffmpeg + wave)."""

    if not shutil.which("ffmpeg"):
        return {}
    try:
        from ahos.studio_voice import rms as wav_rms, wav_duration
    except Exception:  # noqa: BLE001
        return {}
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "audio.wav"
        result = _run([
            shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-i", str(video),
            "-vn", "-ac", "1", "-ar", "22050", str(target),
        ])
        if result.returncode != 0 or not target.is_file():
            return {}
        return {"seconds": round(wav_duration(target), 2), "rms": round(wav_rms(target), 1)}


def _run(command: list[str], timeout: float = 600.0) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout)


def _probe(video: Path) -> dict:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe bulunamadı")
    result = _run([
        ffprobe, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(video),
    ])
    if result.returncode != 0:
        raise RuntimeError("ffprobe hatası: " + (result.stderr or "")[-200:])
    return json.loads(result.stdout or "{}")


def motion_profile(video: Path, *, fps: int = SAMPLE_FPS) -> list[float]:
    """Ardışık örneklenmiş kareler arasında DEĞİŞEN piksel oranı (0-1).

    Ortalama parlaklık farkı yerine değişen piksel oranı kullanılır: küçük ama
    gerçek bir karakter hareketi, tüm kareye yayılan hafif bir gürültüden daha
    anlamlıdır. Slayt teslimi ~0 verir.
    """

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg bulunamadı")

    try:
        from PIL import Image, ImageChops
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("Pillow gerekli: " + type(exc).__name__)

    with tempfile.TemporaryDirectory() as tmp:
        result = _run([
            ffmpeg, "-y", "-loglevel", "error", "-i", str(video),
            "-vf", f"fps={fps},scale=320:-1", str(Path(tmp) / "f_%04d.png"),
        ])
        if result.returncode != 0:
            raise RuntimeError("kare örnekleme hatası: " + (result.stderr or "")[-200:])
        frames = sorted(Path(tmp).glob("f_*.png"))
        if len(frames) < 2:
            return []
        ratios: list[float] = []
        previous = Image.open(frames[0]).convert("RGB")
        for path in frames[1:]:
            current = Image.open(path).convert("RGB")
            diff = ImageChops.difference(previous, current).convert("L")
            histogram = diff.histogram()
            moved = sum(histogram[9:])          # 8'den büyük fark = hareket
            total = diff.width * diff.height
            ratios.append(moved / total if total else 0.0)
            previous = current
        return ratios


def _runs(values: list[float], limit: float, minimum: int) -> int:
    runs = 0
    streak = 0
    for value in values:
        if value < limit:
            streak += 1
        else:
            if streak >= minimum:
                runs += 1
            streak = 0
    if streak >= minimum:
        runs += 1
    return runs


def _count_srt(path: Path) -> int:
    if not path.is_file():
        return 0
    body = path.read_text(encoding="utf-8", errors="replace")
    return len(re.findall(r"^\d+$", body, flags=re.MULTILINE))


def verify_episode(
    video: str | Path,
    *,
    expected_scenes: int,
    expected_duration: float | None = None,
    subtitles: str | Path | None = None,
    expects_audio: bool = False,
    expected_cuts: int | None = None,
    duration_tolerance: float = 0.05,
) -> dict:
    video_path = Path(video).resolve()
    problems: list[str] = []
    notes: list[str] = []

    if not video_path.is_file() or video_path.stat().st_size < 1024:
        return {"passed": False, "problems": ["video yok veya boş"], "measurements": {}}

    info = _probe(video_path)
    streams = info.get("streams") or []
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    duration = float((info.get("format") or {}).get("duration") or 0.0)

    if not video_streams:
        problems.append("video akışı yok")
        resolution = None
    else:
        resolution = [int(video_streams[0].get("width") or 0), int(video_streams[0].get("height") or 0)]
        if resolution[0] < 640 or resolution[1] < 360:
            problems.append(f"çözünürlük düşük: {resolution[0]}x{resolution[1]}")
    if duration <= 0.5:
        problems.append(f"süre çok kısa: {duration:.2f}s")

    if expected_duration:
        delta = abs(duration - expected_duration) / max(expected_duration, 1e-6)
        if delta > duration_tolerance:
            problems.append(f"süre sapması: {duration:.2f}s (beklenen {expected_duration:.2f}s)")

    try:
        diffs = motion_profile(video_path)
    except RuntimeError as exc:
        diffs = []
        problems.append(f"hareket ölçülemedi: {exc}")

    freeze_runs = _runs(diffs, MOTION_MIN_RATIO, FREEZE_MIN_SAMPLES) if diffs else 0
    cuts = sum(1 for value in diffs if value >= CUT_RATIO)

    if diffs and freeze_runs:
        problems.append(f"hareketsiz bölüm(ler): {freeze_runs} (slayt teslimi)")
    # Kesme sayısı, senaryonun görsel planına göre beyan edilir: aynı mekânda
    # geçen ardışık sahnelerde kesme olmaması doğaldır.
    required_cuts = expected_cuts if expected_cuts is not None else max(0, int(expected_scenes) - 1)
    if diffs and required_cuts and cuts < required_cuts:
        problems.append(f"sahne geçişi az: {cuts} (beklenen ≥{required_cuts})")

    audio_metrics: dict = {}
    if expects_audio and not audio_streams:
        problems.append("ses akışı yok")
    elif not expects_audio and not audio_streams:
        notes.append("ses yok: teslim profesyonel seslendirme içermiyor")
    elif audio_streams:
        audio_metrics = _audio_metrics(video_path)
        if audio_metrics.get("rms", 0.0) < AUDIO_SILENCE_RMS:
            problems.append(f"ses neredeyse sessiz (rms {audio_metrics.get('rms', 0)})")
        if abs(float(audio_metrics.get("seconds", 0.0)) - duration) > AUDIO_TOLERANCE_SECONDS:
            problems.append(
                f"ses/video süresi uyuşmuyor: ses {audio_metrics.get('seconds')}s, "
                f"video {round(duration, 2)}s"
            )

    srt_count = _count_srt(Path(subtitles)) if subtitles else 0
    if subtitles and srt_count == 0:
        problems.append("altyazı yok veya boş")

    score = max(0.0, min(100.0, 100.0 - 25 * len(problems) - (10 if notes else 0)))
    passed = not problems and score >= 70

    return {
        "passed": passed,
        "score": score,
        "problems": problems,
        "notes": notes,
        "measurements": {
            "duration_seconds": round(duration, 2),
            "video_streams": len(video_streams),
            "audio_streams": len(audio_streams),
            "resolution": resolution,
            "motion_samples": len(diffs),
            "freeze_runs": freeze_runs,
            "scene_cuts": cuts,
            "subtitle_cues": srt_count,
            "audio": audio_metrics,
        },
        "scope": "codec/akış/süre/hareket/sahne/altyazı/ses süresi; içerik ve sanatsal kalite doğrulanmaz",
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="çizgi film teslim denetimi")
    parser.add_argument("video")
    parser.add_argument("--scenes", type=int, required=True)
    parser.add_argument("--duration", type=float, default=None)
    parser.add_argument("--subtitles", default=None)
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    report = verify_episode(
        args.video,
        expected_scenes=args.scenes,
        expected_duration=args.duration,
        subtitles=args.subtitles,
        expects_audio=args.audio,
    )
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())


def _frame_at(video: str | Path, moment: float, target: Path) -> bool:
    """Belirli saniyeden tek kare çıkarır (ffmpeg); başarısızsa False."""

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return False
    proc = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-ss", f"{max(0.0, moment):.3f}",
         "-i", str(video), "-frames:v", "1", str(target)],
        capture_output=True, timeout=120)
    return proc.returncode == 0 and target.is_file()


def _motion_and_cuts(video: str | Path, *, duration: float, sample_count: int,
                     work_dir: Path) -> tuple[float, int]:
    """Örneklenen kareler arası farktan hareket skoru ve kesme sayısı üretir."""

    from PIL import Image, ImageChops

    work_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for index in range(max(2, sample_count)):
        moment = duration * (index + 0.5) / max(2, sample_count)
        target = work_dir / f"f{index:02d}.png"
        if not _frame_at(video, moment, target):
            continue
        with Image.open(target) as image:
            frames.append(image.convert("L").resize((160, 90)))
    if len(frames) < 2:
        return 0.0, 0
    diffs = []
    for previous, current in zip(frames, frames[1:]):
        difference = ImageChops.difference(previous, current)
        histogram = difference.histogram()
        total = sum(value * count for value, count in enumerate(histogram))
        pixels = sum(histogram) or 1
        diffs.append(round(total / pixels / 255.0, 5))
    motion = round(sum(diffs) / len(diffs), 5)
    cuts = sum(1 for value in diffs if value >= 0.12)
    return motion, cuts


def _loudness_dbfs(video: str | Path) -> float | None:
    """Ses akışının RMS seviyesi (dBFS); ses yoksa `None`."""

    import array
    import math

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    proc = subprocess.run(
        [ffmpeg, "-v", "error", "-i", str(video), "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
        capture_output=True, timeout=300)
    if proc.returncode != 0 or not proc.stdout:
        return None
    samples = array.array("h")
    samples.frombytes(proc.stdout[: len(proc.stdout) - (len(proc.stdout) % 2)])
    if not samples:
        return None
    step = max(1, len(samples) // 20000)
    values = samples[::step]
    mean_square = sum(float(value) ** 2 for value in values) / max(1, len(values))
    if mean_square <= 0:
        return -120.0
    return round(20.0 * math.log10(math.sqrt(mean_square) / 32768.0), 2)


def verify_production(video: str | Path, *, expected_seconds: float,
                      expects_voice: bool = True, motion_threshold: float = 0.02,
                      min_cuts: int = 1, loudness_range: tuple[float, float] = (-45.0, -6.0),
                      sample_count: int = 8, tolerance: float = 0.5,
                      work_dir: str | Path | None = None) -> dict:
    """Üretim kapısı: hareket, kesme, ses, ses seviyesi ve süre — makine-okur rapor.

    Slayt teslimi imkânsızdır: hareket skoru eşiğin altındaysa `motion_ok` düşer.
    """

    import tempfile

    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("ffprobe bulunamadı")
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-show_entries", "stream=codec_type", "-of", "json", str(video)],
        capture_output=True, text=True, timeout=120)
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    duration = round(float((data.get("format") or {}).get("duration") or 0.0), 3)
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)

    folder = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="ahos-qa-"))
    motion, cuts = _motion_and_cuts(video, duration=max(duration, expected_seconds),
                                   sample_count=sample_count, work_dir=folder)
    loudness = _loudness_dbfs(video) if has_audio else None

    duration_delta = round(abs(duration - float(expected_seconds)), 3)
    low, high = loudness_range
    checks = {
        "duration_ok": duration_delta <= float(tolerance),
        "motion_ok": motion >= float(motion_threshold),
        "cuts_ok": cuts >= int(min_cuts),
        "audio_ok": has_audio if expects_voice else True,
        "loudness_ok": (None not in (loudness,) and low <= float(loudness) <= high)
        if expects_voice else True,
    }

    # Stil kapısı: örneklenen karelerden kontur ve kontrast (fail-closed).
    style = _style_checks(folder)
    checks.update({key: bool(value["ok"]) for key, value in style.items()})

    return {
        "video": str(video),
        "measurements": {"duration": duration, "expected_seconds": round(float(expected_seconds), 3),
                         "duration_delta": duration_delta, "motion_score": motion,
                         "cut_count": cuts, "audio_present": has_audio,
                         "loudness_dbfs": loudness,
                         "style": {key: value["value"] for key, value in style.items()}},
        "thresholds": {"motion_threshold": float(motion_threshold), "min_cuts": int(min_cuts),
                       "loudness_range": [low, high], "tolerance": float(tolerance),
                       "outline_min_ratio": 0.0015, "contrast_min": 25.0},
        "checks": checks,
        "passed": all(checks.values()),
    }


def _style_checks(frames_dir) -> dict:
    """Örnek karelerde kontur oranı ve kontrast (karakter/arka plan ayrımı)."""

    from pathlib import Path

    from PIL import Image

    files = sorted(Path(frames_dir).glob("f*.png"))
    if not files:
        return {"style_outline_ok": {"ok": False, "value": 0.0},
                "style_contrast_ok": {"ok": False, "value": 0.0}}

    outline = (26, 26, 31)
    tolerance = 8  # mp4/YUV yeniden kodlama renk kaydirir; olcum hatasi, esik degil
    ratios: list[float] = []
    contrasts: list[float] = []
    for path in files:
        with Image.open(path) as image:
            frame = image.convert("RGB")
            width, height = frame.size
            pixels = frame.load()
            total = 0
            hits = 0
            lumas: list[float] = []
            for y in range(0, height, 4):
                for x in range(0, width, 4):
                    pixel = pixels[x, y]
                    total += 1
                    lumas.append(0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2])
                    if all(abs(pixel[i] - outline[i]) <= tolerance for i in range(3)):
                        hits += 1
            if total:
                ratios.append(hits / total)
            if lumas:
                lumas.sort()
                cut = max(1, len(lumas) // 20)
                contrasts.append(sum(lumas[-cut:]) / cut - sum(lumas[:cut]) / cut)

    ratio = round(sum(ratios) / len(ratios), 5) if ratios else 0.0
    contrast = round(sum(contrasts) / len(contrasts), 2) if contrasts else 0.0
    return {"style_outline_ok": {"ok": ratio >= 0.0015, "value": ratio},
            "style_contrast_ok": {"ok": contrast >= 25.0, "value": contrast}}


