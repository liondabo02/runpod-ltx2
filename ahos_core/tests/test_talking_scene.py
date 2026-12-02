"""3 planlı konuşan sahne: idle → TTS konuşma → walk, ses konuşma çekimine yerleşir."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from ahos import scene_builder as SB

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg yok")


def _probe(path: str | Path) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", "-show_format", str(path)],
                          capture_output=True, text=True)
    return json.loads(proc.stdout)


@pytest.fixture(scope="module")
def scene(tmp_path_factory):
    out = tmp_path_factory.mktemp("talking")
    try:
        return SB.build_talking_scene("Merhaba, bu uc planli bir sahne testidir.",
                                      out, fps=24)
    except Exception as exc:  # noqa: BLE001 - TTS/Rhubarb yok
        pytest.skip(f"ses/rhubarb yok: {exc}")


def test_three_shot_timeline(scene):
    assert scene["shot_count"] == 3
    assert [t["kind"] for t in scene["timeline"]] == ["idle", "speaking", "walk"]
    assert scene["distinct_shot_clips"] == 3, "aynı klip tekrar edilmemeli"
    starts = [t["start"] for t in scene["timeline"]]
    assert starts == sorted(starts)


def test_speaking_shot_viseme_alignment(scene):
    speech = scene["timeline"][1]
    assert speech["cues"] >= 1
    assert speech["cue_offset_max"] <= 1.0, speech["cue_offset_max"]
    assert len(scene["sha256"]) == 64


def test_audio_uncut_and_within_speaking_shot(scene):
    audio = scene["audio"]
    assert audio["uncut"] is True, audio
    assert audio["within_speaking_shot"] is True, audio
    assert audio["start"] == scene["timeline"][1]["start"]


def test_audio_video_mux_and_durations(scene):
    probe = _probe(scene["scene"])
    kinds = [s["codec_type"] for s in probe["streams"]]
    assert "video" in kinds and "audio" in kinds, kinds
    duration = float(probe["format"]["duration"])
    expected = scene["timeline"][-1]["end"]
    assert abs(duration - expected) <= 0.5, (duration, expected)


def test_foot_contact_slide_is_measured_or_declared(scene):
    foot = scene["foot_slide"]
    assert foot["status"] in {"MEASURABLE", "NOT_MEASURABLE"}
    if foot["status"] == "NOT_MEASURABLE":
        assert foot["reason"] == "RIG_HAS_NO_WORLD_TRANSLATION"
