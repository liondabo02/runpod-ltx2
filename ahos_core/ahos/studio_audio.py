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
