"""Sesli klip testi: gerçek WAV → cue → ağız kareleri → sesli mp4 → ffprobe → QA."""
from __future__ import annotations

import shutil

import pytest

from ahos import studio_av


pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg/ffprobe yok")


def test_voiced_clip_pipeline(tmp_path):
    facts = studio_av.build_voiced_clip("Merhaba, bu bir ses testidir.", tmp_path / "clip")
    if facts["status"] == "BLOCKED_DEPENDENCY":
        pytest.skip(f"ses motoru yok: {facts['reason']}")
    assert facts["status"] == "OK"
    probe = facts["ffprobe"]
    assert probe["has_video"] is True
    assert probe["has_audio"] is True, "ses akışı yok — sessiz video sesli sayılmaz"
    assert facts["duration_delta"] <= 0.5, facts["duration_delta"]
    assert facts["cues"]["count"] >= 1
    assert facts["mouth"]["visible_changes"] >= 2, "ağız görünür şekilde değişmiyor"
    assert facts["qa"]["called"] is True
    verdict = studio_av.qa_verdict(facts)
    assert verdict["checks"]["has_audio"] and verdict["checks"]["duration_match"]
    assert verdict["verdict"] == "VOICED_PASS", verdict["checks"]


def test_missing_audio_engine_is_blocked(tmp_path, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("motor yok")

    monkeypatch.setattr("ahos.studio_voice.synthesize", boom)
    facts = studio_av.build_voiced_clip("test", tmp_path / "x")
    assert facts["status"] == "BLOCKED_DEPENDENCY"
    assert "AUDIO_ENGINE" in facts["reason"]


def test_qa_verdict_rejects_silent_video():
    facts = {"ffprobe": {"has_video": True, "has_audio": False, "duration": 1.0},
             "duration_delta": 0.0, "mouth": {"visible_changes": 5}, "qa": {"called": True}}
    verdict = studio_av.qa_verdict(facts)
    assert verdict["ok"] is False and verdict["verdict"] == "FAIL"
