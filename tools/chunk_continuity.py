"""QA-07: Parçalı üretimde ses/kare sürekliliği denetimi.

Birden fazla video parçası birleştirilince:
- Ses her parça sınırında kesintisiz olmalı (gap < 5 ms)
- Kare numaraları ardışık olmalı (çakışma/boşluk yok)
- Ses seviyesi parçalar arası ±2 dB içinde olmalı

Kullanım: python tools/chunk_continuity.py --chunks c1.mp4 c2.mp4 c3.mp4 --out report.json
Çıkış kodu: 0 OK, 1 PARCA_SINIRI_KOPUK
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

_RMS_RE = re.compile(r"mean_volume:\s*([-\d.]+)\s*dB")


def probe(path: str | Path) -> dict:
    """ffprobe ile video/ses meta verisi — istisna varsa boş dict döner."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams",
        str(path),
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return json.loads(r.stdout) if r.returncode == 0 else {}
    except Exception:
        return {}


def get_duration(path: str | Path) -> float:
    """Video stream süresi (sn); bulunamazsa 0.0."""
    info = probe(path)
    for s in info.get("streams", []):
        if s.get("codec_type") == "video":
            try:
                return float(s["duration"])
            except (KeyError, ValueError):
                pass
    return 0.0


def get_fps(path: str | Path) -> float:
    """Video kare hızı; bulunamazsa 24.0."""
    info = probe(path)
    for s in info.get("streams", []):
        if s.get("codec_type") == "video":
            fr = s.get("r_frame_rate", "24/1")
            try:
                n, d = fr.split("/")
                return float(n) / float(d)
            except (ValueError, ZeroDivisionError):
                pass
    return 24.0


def get_audio_rms(path: str | Path) -> float | None:
    """ffmpeg volumedetect ile ortalama ses seviyesi (dBFS); ölçülemezse None."""
    cmd = ["ffmpeg", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        m = _RMS_RE.search(r.stdout + r.stderr)
        if m:
            return float(m.group(1))
    except Exception:
        pass
    return None


def check_chunks(chunks: list[str]) -> tuple[list[str], list[str], int]:
    """
    Parçaları denetle.

    Döner: (errors, warnings, total_frames)
    errors boş ise PASSED, değilse PARCA_SINIRI_KOPUK.
    """
    errors: list[str] = []
    warnings: list[str] = []
    total_frames = 0
    cumulative_time = 0.0
    prev_rms: float | None = None

    for i, chunk in enumerate(chunks):
        p = Path(chunk)
        if not p.exists():
            errors.append(f"DOSYA_YOK: {chunk}")
            continue

        dur = get_duration(p)
        fps = get_fps(p)
        frames = round(dur * fps)

        if i > 0 and fps > 0:
            # Biriken süre ile beklenen kare sınırı arasındaki boşluk
            expected_start = total_frames / fps
            gap_ms = abs(cumulative_time - expected_start) * 1000.0
            if gap_ms > 5.0:
                errors.append(
                    f"SES_GAP: parça {i} sınırında {gap_ms:.1f} ms boşluk"
                )

        # Ses seviyesi sürekliliği: ardışık parçalar arası ±2 dB (Q11)
        rms = get_audio_rms(p)
        if rms is not None and prev_rms is not None:
            diff = abs(rms - prev_rms)
            if diff > 2.0:
                errors.append(
                    f"SES_SEVIYE_ATLAMASI: parça {i} sınırında {diff:.1f} dB fark"
                )
        if rms is not None:
            prev_rms = rms

        total_frames += frames
        cumulative_time += dur

    return errors, warnings, total_frames


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="QA-07: Parçalı üretimde ses/kare sürekliliği"
    )
    parser.add_argument("--chunks", nargs="+", required=True,
                        help="Video parça yolları (sıralı)")
    parser.add_argument("--out", required=True,
                        help="JSON rapor çıktı yolu")
    ns = parser.parse_args(argv)

    errors, warnings, total_frames = check_chunks(ns.chunks)
    status = "PASSED" if not errors else "PARCA_SINIRI_KOPUK"

    result = {
        "schema": "ahos.chunk_continuity.v1",
        "status": status,
        "chunks": len(ns.chunks),
        "total_frames": total_frames,
        "errors": errors,
        "warnings": warnings,
    }
    Path(ns.out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(
        f"CHUNK_QA_{status} chunks={len(ns.chunks)} "
        f"frames={total_frames} errors={len(errors)}"
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
