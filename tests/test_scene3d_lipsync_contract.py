"""Fail-closed tests of real 3D scene lip envelope and rendered mouth QA."""
import array
import json
import wave
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from tools.scene3d.lipsync_contract import (
    absolute_frame_values,
    curve_alignment,
    diagnose_legacy_sample_window,
    sparse_scene_cues_to_values,
    wav_envelope_per_frame,
)
from tools.scene3d.lipsync_probe_qa import (
    analyze_controlled_mouth_images,
    independent_lipsync_report,
)


def _voice(tmp_path, levels, *, rate=24000, fps=24):
    path = tmp_path / "voice.wav"
    data = array.array("h")
    for amp in levels:
        data.extend([amp] * (rate // fps))
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(data.tobytes())
    return path


def test_speech_envelope_correct_absolute_frame_and_silences(tmp_path):
    wav = _voice(tmp_path, [0, 0, 15000, 8000, 0, 11000, 0, 0])
    voice = wav_envelope_per_frame(wav, fps=24)
    assert len(voice) == 8
    assert voice[0] == 0 and voice[2] == 1
    assert voice[3] < voice[2]
    movie = absolute_frame_values(voice, start_seconds=1, total_frames=48, fps=24)
    assert movie[:24] == [0] * 24
    assert movie[26] > 0 and movie[24] == 0
    assert movie[32:] == [0] * 16


def test_sparse_keyframes_close_mouth_during_silence():
    values = sparse_scene_cues_to_values(
        [{"t": 1.0, "v": .9}, {"t": 1.042, "v": .6},
         {"t": 1.208, "v": .7}], fps=24, total_frames=48)
    assert values[24] == .9
    assert values[25] == .6
    assert values[26:29] == [0.0, 0.0, 0.0]
    assert values[29] == .7
    assert values[0:24] == [0.0] * 24


def test_legacy_empty_window_bug_is_measured():
    result = diagnose_legacy_sample_window(
        global_speech_start_s=9, shot_start_s=8,
        shot_duration_s=8, fps=24, sample_stride=24)
    assert result["sample_count"] == 8
    assert result["legacy_window_start_index"] == 9
    assert result["correct_local_start_index"] == 1
    assert result["legacy_window_was_empty"] is True


def test_curve_alignment_strong_but_not_phoneme_or_visual_pass():
    expected = [0] * 10 + [.2, .8, 1, .2, 0, .6, .9, .4] + [0] * 8
    correct = curve_alignment(expected, expected)
    assert correct["status"] == "TIMING_PASS_VISUAL_UNVERIFIED"
    assert correct["curve_audio_correlation"] == 1
    assert correct["visual_lipsync_verified"] is False
    assert correct["professional_release_approved"] is False
    frozen = curve_alignment(expected, [0.0] * len(expected))
    assert frozen["status"] == "FAILED"
    assert frozen["reason"] == "LIPSYNC_MOUTH_STATIC"
    shifted = curve_alignment(expected, expected[12:] + expected[:12])
    assert shifted["status"] == "FAILED"


@pytest.mark.parametrize("bad", [
    [{"t": -1, "v": .5}],
    [{"t": .5, "v": float("nan")}],
    [{"t": .5, "v": 1.3}],
    [{"t": 2.0, "v": .3}],
])
def test_bad_sparse_cues_rejected(bad):
    with pytest.raises(ValueError):
        sparse_scene_cues_to_values(bad, total_frames=48, fps=24)


def _render_pairs(folder, *, small=False, outside=False):
    a = Image.new("RGB", (128, 128), (255, 255, 255))
    b = a.copy()
    draw = ImageDraw.Draw(b)
    if outside:
        draw.rectangle((0, 0, 30, 30), fill=(20, 10, 0))
    elif small:
        draw.rectangle((63, 63, 64, 64), fill=(0, 0, 0))
    else:
        draw.rectangle((55, 55, 72, 72), fill=(0, 0, 0))
    a.save(folder / "closed.png")
    b.save(folder / "open.png")
    return {"character_id": "character", "mouth_roi": [50, 50, 80, 80],
            "mouth_shape_keys": 1,
            "images": {"closed": "closed.png", "open": "open.png"}}


def test_controlled_rendered_mouth_change_is_visible(tmp_path):
    probe = _render_pairs(tmp_path)
    result = analyze_controlled_mouth_images(tmp_path, probe)
    assert result["status"] == "VISIBLE_MOUTH_DEFORMATION"
    assert result["mouth_changed_pixels"] >= 300
    assert result["lip_sync_visually_verified"] is False


@pytest.mark.parametrize("small,outside", [(True, False), (False, True)])
def test_tiny_or_uncontrolled_render_change_not_certified(tmp_path, small, outside):
    probe = _render_pairs(tmp_path, small=small, outside=outside)
    result = analyze_controlled_mouth_images(tmp_path, probe)
    assert result["status"] == "NEEDS_REVIEW"
    assert result["professional_release_approved"] is False


def test_file_traversal_and_missing_roi_rejected(tmp_path):
    probe = _render_pairs(tmp_path)
    probe["images"]["open"] = "../secret.png"
    assert analyze_controlled_mouth_images(tmp_path, probe)["status"] == "UNVERIFIED"
    probe["images"]["open"] = "open.png"
    probe["mouth_roi"] = None
    assert analyze_controlled_mouth_images(tmp_path, probe)["status"] == "UNVERIFIED"


def test_independent_curve_and_probe_report_not_commercially_approved(tmp_path):
    wav = _voice(tmp_path, [0, 0, 15000, 8000, 14000, 11000, 5000, 0])
    envelope = wav_envelope_per_frame(wav, fps=24)
    absolute = absolute_frame_values(envelope, start_seconds=1,
                                     total_frames=48, fps=24)
    curve_file = tmp_path / "curves.json"
    curve_file.write_text(json.dumps({
        "fps": 24, "total_frames": 48,
        "curves": {"character": absolute},
        "shape_key_counts": {"character": 1}}))
    probe_file = tmp_path / "probes.json"
    probe_file.write_text(json.dumps({"characters": [_render_pairs(tmp_path)]}))
    report = independent_lipsync_report(
        curve_file=curve_file, probe_file=probe_file,
        voice_files={"character": wav}, voice_offsets={"character": 1})
    assert report["all_envelope_timing_passed"] is True
    assert report["all_mouth_probe_visible"] is True
    assert report["phoneme_viseme_sync_approved"] is False
    assert report["commercial_release_approved"] is False



def test_phase4_report_never_reuses_wrong_empty_window(tmp_path, monkeypatch):
    from tools.scene3d import pipeline_p4 as pipeline
    monkeypatch.setattr(pipeline, "OUT", tmp_path)
    for folder in ("shot1", "shot2"):
        destination = tmp_path / "render" / folder
        destination.mkdir(parents=True)
        for index in range(2):
            Image.new("RGB", (80, 80), (100 + index * 10, 50, 20)).save(
                destination / f"frame-{index:04d}.png")
    audio = _voice(tmp_path, [0, 0, 15000, 8000, 14000, 11000, 5000, 0])
    report = pipeline.quality([], {}, audio)
    assert report["lip_sync_correlation"] is None
    assert report["mouth_motion_mean"] is None
    assert report["independent_lipsync"]["all_envelope_timing_passed"] is False
    assert report["foot_slide_verified"] is False
