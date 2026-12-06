"""P5 QA testleri: sentetik pozitif/negatif + gerÃ§ek koÅŸu entegrasyonu."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools" / "scene3d"))

import qa_p5 as Q  # noqa: E402


def _envelope(n=48, start=8, end=40):
    return [1.0 if start <= i < end else 0.0 for i in range(n)]


def _feet(n, xs, zs, character="aden"):
    rows = []
    for index in range(n):
        rows.append({"f": index + 1, character: {
            "foot.L": [xs[index], 0.0, zs[index]],
            "foot.R": [xs[index], 0.1, zs[index]]}})
    return rows


def test_synced_mouth_passes():
    envelope = [round(0.5 + 0.5 * math.sin(i / 3.0), 3) if 8 <= i < 40 else 0.0
                for i in range(48)]
    aperture = [round(0.05 * value, 5) if value > 0 else 0.0 for value in envelope]
    report = Q.lip_sync_report(aperture, envelope)
    assert report["status"] == "PASS", report
    assert report["lip_sync_correlation"] > 0.8
    assert abs(report["audio_visual_offset_ms"]) <= Q.OFFSET_LIMIT_MS


def test_static_mouth_during_speech_fails():
    envelope = _envelope()
    report = Q.lip_sync_report([0.02] * len(envelope), envelope)
    assert report["status"] == "FAIL"
    assert "STATIC_MOUTH_DURING_SPEECH" in report["problems"]


def test_delayed_mouth_is_detected():
    envelope = _envelope()
    aperture = [0.05 * (envelope[i - 4] if i >= 4 else 0.0) for i in range(len(envelope))]
    report = Q.lip_sync_report(aperture, envelope)
    assert report["lag_frames"] == 4
    assert report["status"] == "FAIL"
    assert "AV_OFFSET_EXCEEDED" in report["problems"]


def test_mouth_moving_without_speech_is_not_pass():
    envelope = [0.0] * 48
    aperture = [0.01 * (i % 5) for i in range(48)]
    report = Q.lip_sync_report(aperture, envelope)
    assert report["status"] != "PASS"
    assert "TOO_FEW_SPEECH_FRAMES" in report["problems"]


def test_missing_mouth_data_is_unverified():
    report = Q.lip_sync_report([None] * 20, [0.0] * 20)
    assert report["status"] == "UNVERIFIED"
    assert report["missing_mouth_detection_frames"] == 20


def test_planted_feet_pass():
    rows = _feet(30, [0.0] * 30, [0.0] * 30)
    report = Q.foot_report(rows, "aden")
    assert report["status"] == "PASS", report
    assert report["foot_sliding_world_units"] == 0.0
    assert report["contact_frames"] > 0


def test_sliding_foot_fails():
    xs = [0.02 * i for i in range(30)]
    rows = _feet(30, xs, [0.0] * 30)
    report = Q.foot_report(rows, "aden")
    assert report["status"] == "FAIL"
    assert any(problem.startswith("FOOT_SLIDING") for problem in report["problems"])
    assert report["foot_sliding_per_second"] > Q.FOOT_SLIDE_LIMIT


def test_airborne_motion_is_not_sliding():
    xs, zs = [], []
    for index in range(30):
        swing = index % 10 >= 5
        xs.append(0.05 * index if swing else 0.2)
        zs.append(0.12 if swing else 0.0)
    report = Q.foot_report(_feet(30, xs, zs), "aden")
    assert report["status"] == "PASS", report
    assert report["foot_sliding_world_units"] < 0.05


def test_world_space_measurement_ignores_camera():
    """AynÄ± dÃ¼nya koordinatlarÄ± farklÄ± kamera iÃ§in de aynÄ± sonucu verir."""
    rows = _feet(20, [0.1] * 20, [0.0] * 20)
    first = Q.foot_report(rows, "aden")
    second = Q.foot_report([dict(row) for row in rows], "aden")
    assert first["foot_sliding_world_units"] == second["foot_sliding_world_units"] == 0.0


def test_broken_json_raises_controlled_error(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(Q.QAError, match="INVALID_JSON"):
        Q.load_json(bad)
    with pytest.raises(Q.QAError, match="MISSING"):
        Q.load_json(tmp_path / "yok.json")


def test_missing_character_identity_is_unverified():
    report = Q.foot_report([{"f": 1, "baska": {}}], "aden")
    assert report["status"] == "UNVERIFIED"
    assert "NO_FOOT_DATA" in report["problems"]


def test_envelope_uses_fps_correctly():
    cues = [{"t": 1.0, "v": 0.9}]
    at24 = Q.envelope_from_cues(cues, list(range(1, 40)), 24)
    at30 = Q.envelope_from_cues(cues, list(range(1, 50)), 30)
    assert at24[24] > 0.0 and at24[20] == 0.0
    assert at30[30] > 0.0 and at30[24] == 0.0


def test_real_run_integration_when_artifacts_exist():
    root = REPO / "artifacts" / "scene-p4"
    if not (root / "render" / "mouth-track-medium.json").is_file():
        pytest.skip("P5 artefaktlarÄ± yok")
    report = Q.run(root)
    assert set(report["characters"]) == {"aden", "kaan"}
    for row in report["characters"].values():
        assert row["lipsync"]["status"] in {"PASS", "FAIL", "UNVERIFIED"}
        assert row["feet"]["status"] in {"PASS", "FAIL", "UNVERIFIED"}
    assert report["status"] in {"PASS", "FAIL", "UNVERIFIED"}
