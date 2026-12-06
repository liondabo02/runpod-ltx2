"""Real PCM files, synthetic samples only; no actual voice identity claims."""
import tracemalloc
import wave

import pytest

from ahos.studio_audio import RATE, write_dialogue_mix


def source(tmp_path):
    path = tmp_path / "synthetic.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"\x01\x00" * RATE)
    return path


def test_one_hour_mix_real_wav_duration_and_bounded_memory(tmp_path):
    path = source(tmp_path)
    tracemalloc.start()
    try:
        target = write_dialogue_mix(tmp_path, tmp_path / "hour.wav", 3600,
                                   [{"file": path.name, "start_seconds": 3599}])
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 4 * 1024 * 1024
    with wave.open(str(target), "rb") as wav:
        assert wav.getnframes() == 3600 * RATE
        assert wav.readframes(1) == b"\x00\x00"
        wav.setpos(3599 * RATE)
        assert wav.readframes(1) == b"\x01\x00"


@pytest.mark.parametrize("start", [True, -1, float("nan"), float("inf")])
def test_bad_start_rejected(tmp_path, start):
    path = source(tmp_path)
    with pytest.raises(ValueError, match="MIX_START_INVALID"):
        write_dialogue_mix(tmp_path, tmp_path / "out.wav", 60,
                           [{"file": path.name, "start_seconds": start}])


@pytest.mark.parametrize("starts", [[0, 0.5], [60]])
def test_overlap_or_overflow_does_not_publish_partial_file(tmp_path, starts):
    path = source(tmp_path)
    with pytest.raises(ValueError, match="MIX_OVERLAP"):
        write_dialogue_mix(tmp_path, tmp_path / "out.wav", 60,
            [{"file": path.name, "start_seconds": s} for s in starts])
    assert not (tmp_path / "out.wav").exists()
    assert not (tmp_path / "out.wav.tmp").exists()


def test_cancel_removes_partial_output(tmp_path):
    def cancel():
        raise RuntimeError("cancelled")
    with pytest.raises(RuntimeError, match="cancelled"):
        write_dialogue_mix(tmp_path, tmp_path / "out.wav", 60, [], cancel)
    assert not (tmp_path / "out.wav").exists()
    assert not (tmp_path / "out.wav.tmp").exists()
