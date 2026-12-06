"""Bounded-memory PCM timeline assembly for short and long productions."""
from __future__ import annotations

import math
from pathlib import Path
import wave

from .studio_production_spec import validate_duration

RATE = 22050


def write_dialogue_mix(voice_dir, target, seconds, voices, check=lambda: None):
    validate_duration(seconds)
    root, target = Path(voice_dir).resolve(), Path(target)
    rows = []
    for voice in voices:
        start = voice.get("start_seconds")
        if (isinstance(start, bool) or not isinstance(start, (int, float))
                or not math.isfinite(start) or start < 0):
            raise ValueError("MIX_START_INVALID")
        name = voice.get("file")
        if not isinstance(name, str) or not name:
            raise ValueError("MIX_VOICE_FILE_REQUIRED")
        path = (root / name).resolve()
        if not path.is_relative_to(root):
            raise ValueError("MIX_VOICE_PATH_OUTSIDE_ROOT")
        rows.append((round(start * RATE), path))
    rows.sort(key=lambda row: row[0])
    total = seconds * RATE
    silence = bytes(65536)
    temporary = target.with_name(target.name + ".tmp")
    try:
        with wave.open(str(temporary), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(RATE)
            cursor = 0

            def zeros(frames):
                remaining = frames * 2
                while remaining:
                    check()
                    amount = min(len(silence), remaining)
                    out.writeframesraw(silence[:amount])
                    remaining -= amount

            for offset, path in rows:
                check()
                with wave.open(str(path), "rb") as source:
                    if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, RATE):
                        raise ValueError("MIX_PCM_FORMAT_MISMATCH")
                    frames = source.getnframes()
                    if frames <= 0 or offset < cursor or offset + frames > total:
                        raise ValueError("MIX_OVERLAP_OR_TIMELINE_OVERFLOW")
                    zeros(offset - cursor)
                    remaining = frames
                    while remaining:
                        check()
                        count = min(32768, remaining)
                        raw = source.readframes(count)
                        if len(raw) != count * 2:
                            raise ValueError("MIX_WAV_TRUNCATED")
                        out.writeframesraw(raw)
                        remaining -= count
                    cursor = offset + frames
            zeros(total - cursor)
        temporary.replace(target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return target



def add_verified_soundbed(dialogue_wav, soundbed_wav, output_wav, seconds, voices,
                          *, music_gain=0.35, duck_gain=0.2, check=lambda: None):
    """Stream existing procedural music+SFX bed into dialogue PCM16 with ducking.

    Does not generate or authorize media. Source PCM format is checked, the
    final duration exactly matches the episode, and output is atomic.
    Underlying bed must cover the whole requested time (up to 1s old-worker
    trailing pad is ignored). All audio remains 22050 Hz mono PCM16.
    """
    import array
    import sys

    validate_duration(seconds)
    if any(not isinstance(value, (int, float)) or isinstance(value, bool)
           or not math.isfinite(value) or not 0 <= value <= 1
           for value in (music_gain, duck_gain)):
        raise ValueError("SOUNDBED_GAIN_INVALID")
    total = int(seconds * RATE)
    spans = []
    for voice in voices:
        start = voice.get("start_seconds")
        duration = voice.get("duration_seconds")
        if (any(isinstance(x, bool) or not isinstance(x, (int, float))
                or not math.isfinite(x) or x < 0 for x in (start, duration))
                or start + duration > seconds + 0.001):
            raise ValueError("SOUNDBED_VOICE_INTERVAL_INVALID")
        spans.append((int(round(start * RATE)), int(round((start + duration) * RATE))))
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError("SOUNDBED_VOICE_OVERLAP")

    result = Path(output_wav)
    temp = result.with_name(result.name + ".tmp")
    if result.exists() or temp.exists():
        raise FileExistsError("SOUNDBED_OUTPUT_EXISTS")
    try:
        with wave.open(str(dialogue_wav), "rb") as speech, wave.open(
                str(soundbed_wav), "rb") as bed:
            for source in (speech, bed):
                if (source.getnchannels(), source.getsampwidth(),
                    source.getframerate(), source.getcomptype()) != (
                    1, 2, RATE, "NONE"):
                    raise ValueError("SOUNDBED_PCM_FORMAT_MISMATCH")
            if speech.getnframes() != total or bed.getnframes() < total:
                raise ValueError("SOUNDBED_DURATION_MISMATCH")
            if bed.getnframes() > total + RATE + 2:
                raise ValueError("SOUNDBED_TRAILING_DURATION_EXCESS")
            with wave.open(str(temp), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(RATE)
                cursor = 0
                span_index = 0
                while cursor < total:
                    check()
                    amount = min(8192, total - cursor)
                    a = array.array("h")
                    b = array.array("h")
                    a.frombytes(speech.readframes(amount))
                    b.frombytes(bed.readframes(amount))
                    if len(a) != amount or len(b) != amount:
                        raise ValueError("SOUNDBED_PCM_TRUNCATED")
                    if sys.byteorder != "little":
                        a.byteswap()
                        b.byteswap()
                    out_samples = array.array("h", [0]) * amount
                    for i in range(amount):
                        sample_position = cursor + i
                        while span_index < len(spans) and sample_position >= spans[span_index][1]:
                            span_index += 1
                        speaking = span_index < len(spans) and spans[span_index][0] <= sample_position
                        gain = music_gain * (duck_gain if speaking else 1.0)
                        combined = a[i] + int(round(b[i] * gain))
                        out_samples[i] = max(-32768, min(32767, combined))
                    if sys.byteorder != "little":
                        out_samples.byteswap()
                    out.writeframesraw(out_samples.tobytes())
                    cursor += amount
        temp.replace(result)
        return result
    except BaseException:
        temp.unlink(missing_ok=True)
        raise



def validate_soundbed_receipt(mix_dir, report: dict) -> list[str]:
    """Independent QA: verify real bed, dialogue and final WAV hashes.

    Never turns rights, ambience or professional creative approval green.
    """
    import hashlib
    import re

    if not isinstance(report, dict) or report.get("schema") != "ahos-soundbed-proof/1":
        return ["SOUNDBED_REPORT_INVALID"]
    if (report.get("rights_verified") is not False
            or report.get("commercial_release_approved") is not False
            or report.get("independent_audio_quality_approved") is not False):
        return ["SOUNDBED_UNAUTHORIZED_APPROVAL"]
    if report.get("producer") != "existing tools/music_worker.py":
        return ["SOUNDBED_PRODUCER_UNKNOWN"]
    root = Path(mix_dir)
    sources = {
        "source_bed_sha256": root / "score-job/audio/bed.wav",
        "dialogue_sha256": root / "dialogue.wav",
        "final_sha256": root / "mix.wav",
    }
    for key, path in sources.items():
        expected = report.get(key)
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            return ["SOUNDBED_HASH_INVALID:" + key]
        if not path.is_file():
            return ["SOUNDBED_SOURCE_MISSING:" + key]
        with path.open("rb") as handle:
            if hashlib.file_digest(handle, "sha256").hexdigest() != expected:
                return ["SOUNDBED_SOURCE_HASH_MISMATCH:" + key]
    expected_seconds = report.get("target_duration_seconds")
    if type(expected_seconds) is not int or expected_seconds < 1:
        return ["SOUNDBED_DURATION_INVALID"]
    with wave.open(str(root / "mix.wav"), "rb") as final:
        if (final.getnchannels(), final.getsampwidth(), final.getframerate(),
                final.getnframes()) != (1, 2, RATE, expected_seconds * RATE):
            return ["SOUNDBED_FINAL_PCM_INVALID"]
    return []
