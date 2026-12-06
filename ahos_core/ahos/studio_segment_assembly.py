"""Fail-closed, bounded MP4 segment assembly using existing FFmpeg.

This is a *consumer* of genuine rendered segments, not a segment renderer.
No synthetic success, identity approval, media rights assertion or upload.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from .studio_backends import BackendUnavailable
from .studio_production_spec import validate_duration
from .studio_process import run_bounded

_SEGMENT_NAME = re.compile(r"chunk-[0-9]{3,5}\.mp4\Z")
MAX_PARTS = 1440


def _digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            hasher.update(block)
    return hasher.hexdigest()


def _probe(path: Path, ffprobe: str) -> dict:
    process = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries",
         "stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt:format=duration",
         "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
    if process.returncode:
        raise BackendUnavailable("SEGMENT_MEDIA_UNREADABLE")
    try:
        payload = json.loads(process.stdout)
        streams = payload["streams"]
        video = [s for s in streams if s.get("codec_type") == "video"]
        if len(video) != 1 or len(streams) != 1:
            raise ValueError("streams")
        seconds = float(payload["format"]["duration"])
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("duration")
    except (ValueError, KeyError, TypeError) as exc:
        raise BackendUnavailable("SEGMENT_MEDIA_METADATA_INVALID") from exc
    return {"duration": seconds, "video": video[0]}


def assemble_segments(*, source_dir: str | Path, manifest: dict,
                      out_dir: str | Path, soundtrack: str | Path | None = None,
                      check=None) -> dict:
    """Validate all timeline chunks before publishing a final MP4.

    Input manifest: target_duration_seconds, ordered segments with file,
    start_seconds, duration_seconds, sha256. Segment MP4 must contain one
    compatible video stream; optional WAV is a separately vetted whole-movie mix.
    """
    if not isinstance(manifest, dict):
        raise ValueError("SEGMENT_MANIFEST_INVALID")
    target = validate_duration(manifest.get("target_duration_seconds"))
    chunks = manifest.get("segments")
    if not isinstance(chunks, list) or not 1 <= len(chunks) <= MAX_PARTS:
        raise ValueError("SEGMENT_COUNT_INVALID")
    ffprobe, ffmpeg = shutil.which("ffprobe"), shutil.which("ffmpeg")
    if not ffprobe or not ffmpeg:
        raise BackendUnavailable("SEGMENT_FFMPEG_NOT_FOUND")
    root = Path(source_dir).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("SEGMENT_SOURCE_DIR_INVALID")
    expected_start = 0.0
    video_signature = None
    source_files = []
    summaries = []
    for index, chunk in enumerate(chunks):
        if check:
            check()
        if not isinstance(chunk, dict):
            raise ValueError("SEGMENT_ENTRY_INVALID")
        name, digest = chunk.get("file"), chunk.get("sha256")
        if not isinstance(name, str) or not _SEGMENT_NAME.fullmatch(name):
            raise ValueError("SEGMENT_FILENAME_UNSAFE")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise ValueError("SEGMENT_SHA256_INVALID")
        start, duration = chunk.get("start_seconds"), chunk.get("duration_seconds")
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not math.isfinite(v) for v in (start, duration)):
            raise ValueError("SEGMENT_TIMING_INVALID")
        if duration <= 0 or abs(start - expected_start) > 0.02:
            raise ValueError("SEGMENT_TIMELINE_GAP_OR_OVERLAP")
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("SEGMENT_PATH_OUTSIDE_SOURCE")
        if _digest(path) != digest:
            raise ValueError("SEGMENT_SOURCE_HASH_MISMATCH")
        media = _probe(path, ffprobe)
        if abs(media["duration"] - duration) > 0.15:
            raise ValueError("SEGMENT_DURATION_MISMATCH")
        signature = tuple(media["video"].get(k) for k in (
            "codec_name", "width", "height", "r_frame_rate", "pix_fmt"))
        if video_signature is not None and signature != video_signature:
            raise ValueError("SEGMENT_VIDEO_FORMAT_MISMATCH")
        video_signature = signature
        expected_start += duration
        source_files.append(path)
        summaries.append({"file": name, "sha256": digest, "measured_seconds": media["duration"]})
    if abs(expected_start - target) > 0.02:
        raise ValueError("SEGMENT_TARGET_DURATION_MISMATCH")

    destination = Path(out_dir)
    destination.mkdir(parents=True, exist_ok=True)
    final = destination / "episode.mp4"
    intermediate = destination / "joined-video.tmp.mp4"
    playlist = destination / "segments.ffconcat"
    if final.exists():
        raise FileExistsError("SEGMENT_OUTPUT_EXISTS")
    if playlist.exists() or intermediate.exists():
        raise FileExistsError("SEGMENT_TEMP_OUTPUT_EXISTS")
    # FFconcat paths are restricted to our validated local MP4s.
    if any("'" in path.as_posix() or "\n" in path.as_posix() for path in source_files):
        raise ValueError("SEGMENT_PATH_UNREPRESENTABLE")
    playlist.write_text("ffconcat version 1.0\n" + "".join(
        "file '" + path.as_posix() + "'\n" for path in source_files),
        encoding="utf-8")
    def run(args):
        result = run_bounded(
            [ffmpeg, "-nostdin", "-v", "error", "-threads", "1", *args],
            cwd=destination, timeout=120, memory_bytes=256 * 1024**2,
            cancelled=(lambda: bool(check())) if check else None)
        if result.status != "passed" or not result.cleanup_verified:
            raise BackendUnavailable("SEGMENT_FFMPEG_FAILED:" + result.status +
                                     ":" + result.output[-200:])
    try:
        # Legacy FFmpeg's concat demuxer supports stream-copy without tpad.
        run(["-y", "-safe", "0", "-f", "concat", "-i", str(playlist),
             "-an", "-c:v", "copy", str(intermediate)])
        if soundtrack is not None:
            import wave
            wav = Path(soundtrack).resolve(strict=True)
            with wave.open(str(wav), "rb") as data:
                audio_duration = data.getnframes() / data.getframerate()
            if abs(audio_duration - target) > 0.15:
                raise ValueError("SEGMENT_SOUNDTRACK_DURATION_MISMATCH")
            run(["-y", "-i", str(intermediate), "-i", str(wav),
                 "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                 "-c:a", "aac", "-strict", "-2", "-movflags", "+faststart",
                 str(final)])
        else:
            intermediate.replace(final)
        checked = _probe(final, ffprobe) if soundtrack is None else None
        if soundtrack is not None:
            process = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries",
                 "stream=codec_type:format=duration", "-of", "json", str(final)],
                capture_output=True, text=True, timeout=30, check=True)
            record = json.loads(process.stdout)
            if {s.get("codec_type") for s in record["streams"]} != {"video", "audio"}:
                raise BackendUnavailable("SEGMENT_FINAL_AUDIO_VIDEO_MISSING")
            measured = float(record["format"]["duration"])
        else:
            measured = checked["duration"]
        if abs(measured - target) > 0.2:
            raise BackendUnavailable("SEGMENT_FINAL_DURATION_MISMATCH")
        report = {
            "schema": "ahos-segment-assembly/1", "target_duration_seconds": target,
            "measured_duration_seconds": measured, "segment_count": len(chunks),
            "input_segments": summaries, "output_sha256": _digest(final),
            "has_audio": soundtrack is not None,
            "long_render_verified": False, "commercial_release_approved": False,
        }
        (destination / "segment-assembly-report.json").write_text(
            json.dumps(report, indent=2), encoding="utf-8")
        return {"video": str(final), "report": report}
    except BaseException:
        final.unlink(missing_ok=True)
        raise
    finally:
        playlist.unlink(missing_ok=True)
        intermediate.unlink(missing_ok=True)
