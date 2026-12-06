"""Offline delivery staging of a real playable video, never publication/release.

Uses existing media tools and independent QA worker; no platform credentials.
A package may be technically verified while commercial rights remain UNVERIFIED.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

MAX_VIDEO_BYTES = 256 * 1024 * 1024


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def stage_delivery(source_video: str | Path, out_dir: str | Path,
                   *, expected_sha256: str | None = None) -> dict:
    src = Path(source_video).resolve()
    if not src.is_file() or src.suffix.lower() != ".mp4":
        raise ValueError("DELIVERY_VIDEO_MISSING_OR_WRONG_FORMAT")
    size = src.stat().st_size
    if not 1024 <= size <= MAX_VIDEO_BYTES:
        raise ValueError("DELIVERY_VIDEO_SIZE_INVALID")
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("DELIVERY_FFPROBE_UNAVAILABLE")
    probe = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "stream=codec_type:format=duration", "-of", "json", str(src)],
        capture_output=True, text=True, timeout=30,
    )
    if probe.returncode:
        raise ValueError("DELIVERY_VIDEO_UNREADABLE")
    metadata = json.loads(probe.stdout)
    if not any(s.get("codec_type") == "video" for s in metadata.get("streams", [])):
        raise ValueError("DELIVERY_VIDEO_STREAM_MISSING")
    if float(metadata.get("format", {}).get("duration") or 0) <= 0:
        raise ValueError("DELIVERY_VIDEO_DURATION_INVALID")
    raw = src.read_bytes()
    source_digest = _sha(raw)
    if expected_sha256 is not None and expected_sha256 != source_digest:
        raise ValueError("DELIVERY_SOURCE_HASH_MISMATCH")
    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": "delivery-manifest/1",
        "source_sha256": source_digest,
        "source_bytes": size,
        "video_member": "episode.mp4",
        "video_seconds": float(metadata["format"]["duration"]),
        "staging_only": True,
        "publication_performed": False,
        "commercial_release_approved": False,
        "rights_status": "UNVERIFIED",
        "note": "Technical staging package, NOT cleared for public upload.",
    }
    manifest_path = output / "delivery-manifest.json"
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    package = output / "delivery-staging.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("episode.mp4", raw)
        archive.writestr("delivery-manifest.json", manifest_bytes)
    return {
        "engine": "studio_delivery.stage_delivery (zipfile + ffprobe)",
        "kind": "delivery",
        "video": None,
        "files": [str(manifest_path), str(package)],
        "facts": {"source_sha256": source_digest, "source_bytes": size,
                  "publication_performed": False, "commercial_release_approved": False},
    }
