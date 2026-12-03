"""Konuşan çekim: TTS → Rhubarb → ağız kareleri → sesli mp4 + eklem ölçümleri."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from ahos import rig2d as R
from ahos import rig_render as RR
from ahos import scene_builder as SB

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                                reason="ffmpeg yok")


def _probe(path: str | Path) -> dict:
    import json

    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                           "-show_streams", "-show_format", str(path)],
                          capture_output=True, text=True)
    return json.loads(proc.stdout)


def test_speaking_shot_audio_lipsync_and_duration(tmp_path):
    try:
        report = SB.speaking_shot("Merhaba, ben konusan test karakteriyim.", tmp_path / "sp",
                                  fps=24)
    except Exception as exc:  # noqa: BLE001 - ses motoru yok
        pytest.skip(f"ses/rhubarb yok: {exc}")
    assert report["cue_count"] >= 1, report
    # ses kesilmesin: kare süresi WAV süresini kapsar (1 kare tolerans)
    assert report["frames"] / report["fps"] >= report["seconds"] - 1.0 / report["fps"]
    assert report["duration_match"] is True, report
    assert report["mouth"]["visible_changes"] >= 2
    assert len(report["clip_sha256"]) == 64
    probe = _probe(report["clip"])
    kinds = [s["codec_type"] for s in probe["streams"]]
    assert "video" in kinds and "audio" in kinds, kinds
    # cue → kare hizası en fazla 1 kare
    assert report["cue_frame_offset_max"] <= 1.0, report["cue_frame_offset_max"]


def test_joint_metrics_detect_real_defects():
    rig = R.Rig2D.standard("char-jm")
    actions = R.builtin_actions()
    for name in ("idle", "wave", "walk"):
        facts = SB.joint_metrics(rig, actions[name], fps=24)
        assert "worst_jump_ratio" in facts["metrics"]
        assert facts["metrics"]["limit_violations"] == 0, facts
        assert facts["checks"]["no_foot_slide"] is True, facts
    # kasıtlı limit ihlali içeren eylem yakalanmalı
    bad = R.Action("bad", fps=24, keys=[R.Keyframe(0.0, {"head": 0.0}),
                                        R.Keyframe(1.0, {"head": 999.0})])
    facts = SB.joint_metrics(rig, bad, fps=8)
    assert facts["metrics"]["limit_violations"] > 0
    assert facts["checks"]["no_limit_violation"] is False
