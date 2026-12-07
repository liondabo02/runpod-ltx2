from __future__ import annotations

import pytest

from ahos import production_engine as PE
from ahos.timeline_contract import make_timeline, voice_map, compare_render_timing


def _fixture():
    plan = PE.default_plan("pilot", ["hero", "friend"])
    shots = [shot.to_dict() for shot in PE.build_shotlist(plan)]
    dialogue = PE.plan_to_dict(plan)["dialogue"]
    return shots, dialogue


def test_timeline_has_exact_contiguous_frames_and_voice_anchors():
    shots, lines = _fixture()
    out = make_timeline(shots, lines)
    assert out["fps"] == 24 and len(out["shots"]) == 5
    assert len(out["voice"]) == 2
    assert all(shot["start_frame"] == (out["shots"][i-1]["end_frame_exclusive"] if i else 0)
               for i, shot in enumerate(out["shots"]))
    assert all(row["start_frame"] == next(shot["start_frame"] for shot in out["shots"]
                                        if shot["kind"] == "dialogue" and shot["subject"] == row["speaker"])
               for row in out["voice"])
    assert out["status"] == "CONSISTENT"
    assert out["mismatched_script_line_indices"] == []
    assert out["shots"][0]["camera"]["framing"] == "two-shot"
    assert out["shots"][1]["camera"]["role"] == "speaker"


def test_changed_script_start_is_detected_without_silent_retiming():
    shots, lines = _fixture()
    lines[0]["at_s"] = 1.0
    report = make_timeline(shots, lines)
    assert report["status"] == "SCRIPT_DRIFT"
    assert report["mismatched_script_line_indices"] == [0]


def test_timeline_rejects_gaps_and_overlap():
    shots, lines = _fixture()
    shots[1]["start_s"] = 20.0
    with pytest.raises(ValueError, match="SHOT_GAP_OR_OVERLAP"):
        make_timeline(shots, lines)


def test_timeline_rejects_wrong_speaker_and_count():
    shots, lines = _fixture()
    lines[0]["speaker"] = "stranger"
    with pytest.raises(ValueError, match="SPEAKER_OR_TEXT_MISMATCH"):
        make_timeline(shots, lines)
    with pytest.raises(ValueError, match="DIALOGUE_SHOT_COUNT_MISMATCH"):
        make_timeline(shots, [])


def test_timeline_rejects_duration_mismatch():
    shots, lines = _fixture()
    with pytest.raises(ValueError, match="DURATION_MISMATCH"):
        make_timeline(shots, lines, expected_duration_s=16.0)


def test_voice_map_uses_shot_time_and_rejects_incomplete_voices():
    shots, lines = _fixture()
    out = make_timeline(shots, lines)
    voices = {"hero": "test-voice-hero", "friend": "test-voice-friend"}
    m = voice_map(out, voices)
    assert set(m) == set(voices)
    assert m["friend"]["start"] == out["voice"][0]["start_s"]
    with pytest.raises(ValueError, match="VOICE_MAPPING_MISMATCH"):
        voice_map(out, {"hero": "test"})


def test_fails_closed_nonfinite_duration():
    shots, lines = _fixture()
    shots[1]["duration_s"] = float("nan")
    with pytest.raises(ValueError, match="TIMELINE_TIME_INVALID"):
        make_timeline(shots, lines)


def _matching_manifest(timeline):
    return {"shots": [dict(start=shot["start_frame"] + 1,
                           end=shot["end_frame_exclusive"],
                           kind=shot["kind"], subject=shot["subject"])
                      for shot in timeline["shots"]]}


def test_render_timing_accepts_matching_independent_media_durations():
    shots, lines = _fixture()
    timeline = make_timeline(shots, lines)
    report = compare_render_timing(timeline, _matching_manifest(timeline),
                                   video_seconds=timeline["total_seconds"],
                                   audio_seconds=timeline["total_seconds"])
    assert report["status"] == "PASS"
    assert report["total_frames"] == timeline["total_frames"]


def test_render_timing_rejects_legacy_two_shot_and_wrong_duration():
    shots, lines = _fixture()
    timeline = make_timeline(shots, lines)
    assert compare_render_timing(timeline,
                                 {"shots": [{"start": 1, "end": 192},
                                            {"start": 193, "end": 384}]})["status"] == "FAIL"
    manifest = _matching_manifest(timeline)
    assert compare_render_timing(timeline, manifest, video_seconds=16.0,
                                 audio_seconds=16.0)["reason"] == "VIDEO_TIMELINE_DRIFT"
    assert compare_render_timing(timeline, manifest, video_seconds=timeline["total_seconds"],
                                 audio_seconds=16.0)["reason"] == "AUDIO_TIMELINE_DRIFT"
    assert compare_render_timing(timeline, manifest)["status"] == "UNVERIFIED"


def test_render_timing_rejects_wrong_frames_or_subject():
    shots, lines = _fixture()
    timeline = make_timeline(shots, lines)
    manifest = _matching_manifest(timeline)
    manifest["shots"][2]["start"] += 1
    assert compare_render_timing(timeline, manifest)["reason"].startswith("RENDER_SHOT_TIMING_MISMATCH")
    manifest = _matching_manifest(timeline)
    manifest["shots"][1].pop("subject")
    assert compare_render_timing(timeline, manifest)["status"] == "UNVERIFIED"
