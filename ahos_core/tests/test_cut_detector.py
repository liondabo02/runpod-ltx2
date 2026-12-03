"""Kesme dedektörü: farklı planlarda kesme var, tek planda yok (gerçek ölçüm)."""
from __future__ import annotations

import shutil

import pytest

from ahos import scene_builder as SB
from ahos.studio_qa import verify_production

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg yok")


def _probe(video: str, seconds: float) -> dict:
    return verify_production(video, expected_seconds=seconds, expects_voice=False, min_cuts=1)


def test_positive_cut_between_distinct_sets(tmp_path):
    shots = [{"id": "a", "action": "idle", "frames": 10, "background": (246, 232, 200)},
             {"id": "b", "action": "walk", "frames": 10, "background": (36, 92, 78)}]
    report = SB.build_multishot_scene(shots, tmp_path / "pos", fps=24)
    result = _probe(report["scene"], report["seconds"])
    assert result["measurements"]["cut_count"] >= 1, result["measurements"]
    assert result["checks"]["cuts_ok"] is True


def test_negative_single_shot_has_no_cut(tmp_path):
    shots = [{"id": "only", "action": "walk", "frames": 20, "background": (246, 232, 200)}]
    report = SB.build_multishot_scene(shots, tmp_path / "neg", fps=24)
    result = _probe(report["scene"], report["seconds"])
    assert result["measurements"]["cut_count"] == 0, result["measurements"]
    assert result["checks"]["cuts_ok"] is False
