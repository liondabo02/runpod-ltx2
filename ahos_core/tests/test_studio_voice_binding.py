"""Voice WAV identity and multi-speaker scene binding (no generated approvals)."""
import hashlib

import pytest

from ahos.studio_voice_binding import VoiceBindingError, bind_voice_to_shots


def _fixture(tmp_path):
    scene = {
        "scene_id": "s1", "duration_seconds": 3,
        "dialogue": [
            {"speaker_character_id": "char-A", "text": "Merhaba."},
            {"speaker_character_id": "char-B", "text": "Hoş geldin."},
        ],
    }
    voice_dir = tmp_path / "voice"
    voice_dir.mkdir(exist_ok=True)
    voices = []
    for index, line in enumerate(scene["dialogue"]):
        wav = voice_dir / f"line-{index:04d}.wav"
        wav.write_bytes(b"fixture-only-wav" + bytes([index]))
        voices.append({
            "production_id": "prod", "scene_id": "s1",
            "character_id": line["speaker_character_id"],
            "file": wav.name,
            "text_sha256": hashlib.sha256(line["text"].encode("utf-8")).hexdigest(),
            "wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
            "start_seconds": float(index), "duration_seconds": 0.6,
        })
    # These bytes are deliberately a contract fixture, NOT commercial-ready audio.
    return {
        "story": {"scenes": [scene]},
        "shots": [{"scene_id": "s1", "visual_asset": "scene-000.png",
                   "text": "Merhaba. Hoş geldin.", "character_id": "char-A"}],
        "voices": voices, "voice_dir": voice_dir, "production_id": "prod",
    }


def test_each_speaker_is_bound_to_own_voice_wav(tmp_path):
    fixture = _fixture(tmp_path)
    result = bind_voice_to_shots(**fixture)
    assert len(result) == 2
    assert [s["character_id"] for s in result] == ["char-A", "char-B"]
    assert [s["text"] for s in result] == ["Merhaba.", "Hoş geldin."]
    assert result[0]["shot_id"] != result[1]["shot_id"]
    assert [s["start_seconds"] for s in result] == [0.0, 1.0]
    assert all(s["voice_wav_sha256"] for s in result)


def test_tampered_wav_fails_closed(tmp_path):
    fixture = _fixture(tmp_path)
    (fixture["voice_dir"] / "line-0001.wav").write_bytes(b"tampered")
    with pytest.raises(VoiceBindingError, match="VOICE_WAV_HASH_MISMATCH"):
        bind_voice_to_shots(**fixture)


def test_voice_character_mismatch_fails_closed(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["voices"][1]["character_id"] = "char-A"
    with pytest.raises(VoiceBindingError, match="VOICE_DIALOGUE_UNMATCHED"):
        bind_voice_to_shots(**fixture)


def test_missing_or_extra_voice_fails_closed(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["voices"] = fixture["voices"][:1]
    with pytest.raises(VoiceBindingError, match="VOICE_DIALOGUE_UNMATCHED"):
        bind_voice_to_shots(**fixture)
    fixture = _fixture(tmp_path)
    fixture["voices"].append(dict(fixture["voices"][0]))
    with pytest.raises(VoiceBindingError, match="VOICE_RECORDS_UNUSED_OR_DUPLICATED"):
        bind_voice_to_shots(**fixture)


def test_cross_production_audio_is_rejected(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["voices"][0]["production_id"] = "another"
    with pytest.raises(VoiceBindingError, match="VOICE_PRODUCTION_MISMATCH"):
        bind_voice_to_shots(**fixture)


def test_runtime_animation_injects_per_line_voice_into_universal_backend(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from ahos import studio_runtime

    ident = "abcd1234abcd"
    data = _fixture(tmp_path)
    root = tmp_path / "studio-production" / ident
    (tmp_path / "ideas").mkdir()
    idea = {"tasks": [{
        "task_id": "animation-task", "workflow": "studio-production-v1",
        "stage": "animation", "worker_id": "test", "language": "tr",
        "depends_on": [], "status": "running",
    }]}
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps(idea), encoding="utf-8")
    for folder in ("story", "shots", "voice", "art"):
        (root / folder).mkdir(parents=True)
    for voice in data["voices"]:
        voice["production_id"] = ident
        source = data["voice_dir"] / voice["file"]
        (root / "voice" / voice["file"]).write_bytes(source.read_bytes())
    (root / "story" / "story.json").write_text(json.dumps(data["story"]), encoding="utf-8")
    (root / "shots" / "shots.json").write_text(json.dumps({"shots": data["shots"]}), encoding="utf-8")
    (root / "voice" / "voices.json").write_text(json.dumps({"voices": data["voices"]}), encoding="utf-8")

    monkeypatch.setattr(studio_runtime, "load_config",
                        lambda runtime: {"studio": {"engine": "universal"}})

    class CapturingBackend:
        def produce(self, kind, prompt, out_dir, check, *, references=None):
            shots = json.loads(prompt)
            assert kind == "video"
            assert len(shots) == 2
            assert [s["character_id"] for s in shots] == ["char-A", "char-B"]
            assert all(Path(s["voice_wav"]).is_file() for s in shots)
            assert all(s["voice_wav_sha256"] for s in shots)
            out = Path(out_dir) / "technical-placeholder.mp4"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"TEST_ONLY_NOT_REAL_VIDEO")
            return out

    result = studio_runtime.produce(
        tmp_path, ident, "animation-task", visual_backend=CapturingBackend())
    assert result["stage"] == "animation"
    assert (root / "animation" / "animation.mp4").is_file()


@pytest.mark.parametrize("start,duration,expected", [
    (float("nan"), 0.6, "VOICE_TIMELINE_INVALID"),
    (float("inf"), 0.6, "VOICE_TIMELINE_INVALID"),
    (1.0, float("inf"), "VOICE_TIMELINE_INVALID"),
    (2.6, 0.6, "VOICE_OUTSIDE_SCENE_TIMELINE"),
    (0.25, 0.6, "VOICE_TIMELINE_OVERLAP"),
])
def test_voice_time_integrity_rejects_bad_offsets(tmp_path, start, duration, expected):
    fixture = _fixture(tmp_path)
    fixture["voices"][1]["start_seconds"] = start
    fixture["voices"][1]["duration_seconds"] = duration
    with pytest.raises(VoiceBindingError, match=expected):
        bind_voice_to_shots(**fixture)


def test_story_duration_mismatch_rejected_before_render(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["story"]["target_duration_seconds"] = 480
    with pytest.raises(VoiceBindingError, match="STORY_TARGET_DURATION_MISMATCH"):
        bind_voice_to_shots(**fixture)


def test_voice_cross_scene_timeline_rejected(tmp_path):
    fixture = _fixture(tmp_path)
    fixture["story"]["scenes"][0]["duration_seconds"] = 1.2
    with pytest.raises(VoiceBindingError, match="VOICE_OUTSIDE_SCENE_TIMELINE"):
        bind_voice_to_shots(**fixture)
