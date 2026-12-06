"""Frame-accurate existing 2D rig timeline. Offline technical proof only."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from ahos.studio_timeline import TimelineError, compose_timed_frames
from ahos.studio_executor import TalkingSceneBackend, make_video


def _case(tmp_path):
    roots = []
    for shot_index in range(2):
        folder = tmp_path / f"source-{shot_index}"
        frames = folder / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for i in range(3):
            Image.new("RGB", (320, 400), (
                50 + shot_index * 100, i * 40, 80)).save(frames / f"mouth-{i:03}.png")
        roots.append(folder)
    shots = [
        {"character_id": "char-A", "start_seconds": 0.5,
         "voice_duration_seconds": 0.5, "episode_duration_seconds": 3},
        {"character_id": "char-B", "start_seconds": 1.5,
         "voice_duration_seconds": 0.5, "episode_duration_seconds": 3},
    ]
    return shots, roots


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_real_3_second_animation_preserves_silent_gaps(tmp_path):
    shots, roots = _case(tmp_path)
    output = compose_timed_frames(shots=shots, shot_roots=roots,
                                  out_dir=tmp_path / "out", fps=6)
    assert output["report"]["frames"] == 18
    assert output["report"]["speaking_frames"] == 6
    assert output["report"]["idle_motion_frames"] == 12
    assert output["report"]["commercial_release_approved"] is False
    assert all(Path(p).is_file() for p in output["files"])
    assert hashlib.sha256(Path(output["files"][3]).read_bytes()).hexdigest() == hashlib.sha256(
        (roots[0] / "frames" / "mouth-000.png").read_bytes()).hexdigest()
    assert hashlib.sha256(Path(output["files"][9]).read_bytes()).hexdigest() == hashlib.sha256(
        (roots[1] / "frames" / "mouth-000.png").read_bytes()).hexdigest()
    result = make_video(output["files"], tmp_path / "out" / "animation-silent.mp4", fps=6)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", result["video"]],
        capture_output=True, text=True, timeout=30, check=True,
    )
    duration = float(json.loads(probe.stdout)["format"]["duration"])
    assert abs(duration - 3.0) <= 0.17


def test_overlapping_speech_rejected(tmp_path):
    shots, roots = _case(tmp_path)
    shots[1]["start_seconds"] = 0.66
    with pytest.raises(TimelineError, match="TIMELINE_SPEECH_OVERLAP"):
        compose_timed_frames(shots=shots, shot_roots=roots,
                             out_dir=tmp_path / "out", fps=6)


def test_wrong_total_or_missing_frames_rejected(tmp_path):
    shots, roots = _case(tmp_path)
    shots[1]["episode_duration_seconds"] = 4
    with pytest.raises(TimelineError, match="TIMELINE_TARGET_MISMATCH"):
        compose_timed_frames(shots=shots, shot_roots=roots,
                             out_dir=tmp_path / "out", fps=6)
    shots, roots = _case(tmp_path)
    (roots[1] / "frames" / "mouth-000.png").unlink()
    (roots[1] / "frames" / "mouth-001.png").unlink()
    with pytest.raises(TimelineError, match="TIMELINE_VOICE_FRAME_LENGTH_MISMATCH"):
        compose_timed_frames(shots=shots, shot_roots=roots,
                             out_dir=tmp_path / "out", fps=6)


def test_backend_rejects_timed_wav_hash_swap(tmp_path, monkeypatch):
    from ahos import scene_builder

    original = tmp_path / "voice.wav"
    original.write_bytes(b"fixture-only")
    def fake_speaking(wav, out_dir, **kwargs):
        return {"video": str(original), "wav": str(wav), "wav_sha256": "a" * 64,
                "cue_count": 1, "cue_frame_offset_max": 0}
    # Independent hash mismatch must reject before any technical timeline is accepted.
    monkeypatch.setattr(scene_builder, "speaking_from_wav", fake_speaking)
    source = json.dumps([{
        "character_id": "char-A", "voice_wav": str(original),
        "voice_wav_sha256": "b" * 64, "start_seconds": 0,
        "voice_duration_seconds": 0.5, "episode_duration_seconds": 1,
    }])
    from ahos.production_registry import ProductionError
    with pytest.raises(ProductionError, match="SHOT_WAV_CHANGED_AFTER_BIND"):
        TalkingSceneBackend({"fps": 6}).produce(
            "video", source, tmp_path / "backend", lambda: None)


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_talking_backend_uses_global_offsets_and_full_episode_duration(tmp_path, monkeypatch):
    from ahos import scene_builder

    shots, roots = _case(tmp_path)
    for index, shot in enumerate(shots):
        wav = tmp_path / f"voice-{index}.wav"
        wav.write_bytes(b"fixture-only" + bytes([index]))
        shot.update(voice_wav=str(wav),
                    voice_wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest())

    def fake_speaking(wav, out_dir, **kwargs):
        index = int(Path(out_dir).name.replace("shot", ""))
        target = Path(out_dir) / "frames"
        target.mkdir(parents=True, exist_ok=True)
        for file in sorted((roots[index] / "frames").glob("mouth-*.png")):
            shutil.copyfile(file, target / file.name)
        clip = make_video([str(p) for p in sorted(target.glob("mouth-*.png"))],
                          Path(out_dir) / "speech-silent.mp4", fps=6)
        return {
            "video": clip["video"], "wav": str(wav),
            "wav_sha256": hashlib.sha256(Path(wav).read_bytes()).hexdigest(),
            "cue_count": 1, "cue_frame_offset_max": 0.0,
        }

    monkeypatch.setattr(scene_builder, "speaking_from_wav", fake_speaking)
    output = TalkingSceneBackend({"fps": 6}).produce(
        "video", json.dumps(shots), tmp_path / "whole", lambda: None)
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type", "-of", "json", str(output)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    facts = json.loads(probe.stdout)
    assert abs(float(facts["format"]["duration"]) - 3.0) <= 0.17
    assert {s["codec_type"] for s in facts["streams"]} == {"video"}
    report = json.loads(
        (tmp_path / "whole" / "timed" / "timeline-report.json").read_text(
            encoding="utf-8"))
    assert report["frames"] == 18
    assert report["speaking_frames"] == 6
    assert report["commercial_release_approved"] is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_timed_video_and_three_second_audio_complete_native_assembly(tmp_path, monkeypatch):
    """One actual technical image+audio MP4, with no commercial release claim."""
    import wave
    from ahos import scene_builder, studio_runtime

    source_shots, roots = _case(tmp_path)
    for index, shot in enumerate(source_shots):
        wav = tmp_path / f"source-voice-{index}.wav"
        wav.write_bytes(b"fixture-only" + bytes([index]))
        shot.update(voice_wav=str(wav),
                    voice_wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest())

    def render_fixture(wav, out_dir, **kwargs):
        index = int(Path(out_dir).name.replace("shot", ""))
        frames = Path(out_dir) / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for file in sorted((roots[index] / "frames").glob("mouth-*.png")):
            shutil.copyfile(file, frames / file.name)
        clip = make_video([str(p) for p in sorted(frames.glob("mouth-*.png"))],
                          Path(out_dir) / "speech-silent.mp4", fps=6)
        return {"video": clip["video"], "wav": str(wav),
                "wav_sha256": hashlib.sha256(Path(wav).read_bytes()).hexdigest(),
                "cue_count": 1, "cue_frame_offset_max": 0.0}

    monkeypatch.setattr(scene_builder, "speaking_from_wav", render_fixture)
    silent = TalkingSceneBackend({"fps": 6}).produce(
        "video", json.dumps(source_shots), tmp_path / "timed-visual", lambda: None)
    ident = "eeddeeddeedd"
    root = tmp_path / "studio-production" / ident
    (root / "animation").mkdir(parents=True)
    (root / "mix").mkdir(parents=True)
    shutil.copyfile(silent, root / "animation" / "animation.mp4")
    with wave.open(str(root / "mix" / "mix.wav"), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(22050)
        target.writeframes(b"\x00\x00" * (3 * 22050))
    (tmp_path / "ideas").mkdir()
    idea = {"tasks": [{"task_id": "assembly-test", "workflow": "studio-production-v1",
                       "stage": "assembly", "worker_id": "technical-only",
                       "language": "tr", "depends_on": [], "status": "running"}]}
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps(idea), encoding="utf-8")
    result = studio_runtime.produce(tmp_path, ident, "assembly-test")
    assert result["stage"] == "assembly"
    episode = root / "assembly" / "episode.mp4"
    assert episode.stat().st_size > 1000
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type", "-of", "json", str(episode)],
        capture_output=True, text=True, timeout=30, check=True)
    info = json.loads(probe.stdout)
    assert {s["codec_type"] for s in info["streams"]} >= {"video", "audio"}
    assert abs(float(info["format"]["duration"]) - 3.0) <= 0.25
    manifest = json.loads(
        (root / "assembly" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"]["episode.mp4"] == hashlib.sha256(episode.read_bytes()).hexdigest()
    assert manifest["owner_approved"] is False


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_chunk_renderer_real_cross_boundary_frames_and_concat(tmp_path):
    from ahos.studio_timeline import render_timed_chunks

    shots, roots = _case(tmp_path)
    shots[0]["start_seconds"] = 0.66  # First voice crosses the one-second boundary.
    produced = render_timed_chunks(
        shots=shots, shot_roots=roots,
        out_dir=tmp_path / "chunked", fps=6, chunk_seconds=1)
    assert len(produced["plan"]["segments"]) == 3
    assert produced["speaking_frames"] == 6
    assert produced["idle_motion_frames"] == 12
    assert produced["commercial_release_approved"] is False
    assert produced["assembly_report"]["segment_count"] == 3
    assert produced["assembly_report"]["long_render_verified"] is False
    output = Path(produced["video"])
    assert output.is_file() and output.stat().st_size > 1000
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "json", str(output)],
        capture_output=True, text=True, timeout=30, check=True)
    assert abs(float(json.loads(probe.stdout)["format"]["duration"]) - 3) < 0.2
    for segment in produced["plan"]["segments"]:
        source = tmp_path / "chunked" / "segments" / segment["file"]
        assert hashlib.sha256(source.read_bytes()).hexdigest() == segment["sha256"]
    assert hashlib.sha256(
        (tmp_path / "chunked" / "frames-0001" / "frame-000.png").read_bytes()
    ).hexdigest() == hashlib.sha256(
        (roots[0] / "frames" / "mouth-002.png").read_bytes()
    ).hexdigest()


def test_chunk_renderer_rejects_bad_limits_and_overlap(tmp_path):
    from ahos.studio_timeline import TimelineError, render_timed_chunks
    shots, roots = _case(tmp_path)
    with pytest.raises(TimelineError, match="CHUNK_SECONDS_INVALID"):
        render_timed_chunks(shots=shots, shot_roots=roots,
                            out_dir=tmp_path / "out", fps=6, chunk_seconds=301)
    with pytest.raises(TimelineError, match="CHUNK_FPS_INVALID"):
        render_timed_chunks(shots=shots, shot_roots=roots,
                            out_dir=tmp_path / "out", fps=0, chunk_seconds=1)
    shots[1]["start_seconds"] = 0.6
    with pytest.raises(TimelineError, match="CHUNK_SPEECH_OVERLAP_OR_UNSORTED"):
        render_timed_chunks(shots=shots, shot_roots=roots,
                            out_dir=tmp_path / "out", fps=6, chunk_seconds=1)
    assert not (tmp_path / "out" / "joined" / "episode.mp4").exists()


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_talking_backend_uses_chunk_renderer_without_replacing_existing_engines(
        tmp_path, monkeypatch):
    from ahos import scene_builder

    shots, roots = _case(tmp_path)
    for index, shot in enumerate(shots):
        wav = tmp_path / f"source-voice-{index}.wav"
        wav.write_bytes(b"fixture-only" + bytes([index]))
        shot.update(voice_wav=str(wav),
                    voice_wav_sha256=hashlib.sha256(wav.read_bytes()).hexdigest())

    def mocked_speaking(wav, out_dir, **kwargs):
        index = int(Path(out_dir).name.replace("shot", ""))
        frames = Path(out_dir) / "frames"
        frames.mkdir(parents=True, exist_ok=True)
        for file in sorted((roots[index] / "frames").glob("mouth-*.png")):
            shutil.copyfile(file, frames / file.name)
        clip = make_video([str(p) for p in sorted(frames.glob("mouth-*.png"))],
                          Path(out_dir) / "speech-silent.mp4", fps=6)
        return {"video": clip["video"], "wav": str(wav),
                "wav_sha256": hashlib.sha256(Path(wav).read_bytes()).hexdigest(),
                "cue_count": 1, "cue_frame_offset_max": 0.0}

    monkeypatch.setattr(scene_builder, "speaking_from_wav", mocked_speaking)
    movie = TalkingSceneBackend({"fps": 6, "timeline_chunk_seconds": 1}).produce(
        "video", json.dumps(shots), tmp_path / "backend", lambda: None)
    assert Path(movie).stat().st_size > 1000
    report = json.loads((tmp_path / "backend" / "timed" / "joined" /
                         "segment-assembly-report.json").read_text(encoding="utf-8"))
    assert report["segment_count"] == 3
    assert report["commercial_release_approved"] is False


def test_long_speech_frames_sort_numerically_after_999(tmp_path):
    from ahos.studio_timeline import _ordered_speech_frames, _assert_frame_sequence
    root = tmp_path / "long"
    frames = root / "frames"
    frames.mkdir(parents=True)
    for index in range(1003):
        (frames / f"mouth-{index:03d}.png").touch()
    ordered = _ordered_speech_frames(root)
    _assert_frame_sequence(ordered)
    assert ordered[999].name == "mouth-999.png"
    assert ordered[1000].name == "mouth-1000.png"
    assert ordered[-1].name == "mouth-1002.png"


def test_interior_missing_speech_frame_does_not_pass(tmp_path):
    from ahos.studio_timeline import TimelineError, _ordered_speech_frames, _assert_frame_sequence
    root = tmp_path / "corrupt"
    frames = root / "frames"
    frames.mkdir(parents=True)
    for index in (0, 1, 3):
        (frames / f"mouth-{index:03d}.png").touch()
    with pytest.raises(TimelineError, match="TIMELINE_SPEECH_FRAME_SEQUENCE_INVALID"):
        _assert_frame_sequence(_ordered_speech_frames(root))


def test_one_hour_request_selects_bounded_chunks_not_global_frame_array(
        tmp_path, monkeypatch):
    """Routing proof only; this deliberately does not render a one-hour film."""
    from ahos import scene_builder, studio_timeline

    wav = tmp_path / "voice.wav"
    wav.write_bytes(b"fixture-only")
    video = tmp_path / "preexisting-technical.mp4"
    video.write_bytes(b"TEST_ONLY_STUB_NOT_PLAYABLE")
    selected = []

    def fake_speaking(wav_path, output, **kwargs):
        return {"video": str(video), "wav": str(wav_path),
                "wav_sha256": hashlib.sha256(Path(wav_path).read_bytes()).hexdigest(),
                "cue_count": 1, "cue_frame_offset_max": 0.0}

    def spy_chunk_renderer(**kwargs):
        selected.append((kwargs["shots"][0]["episode_duration_seconds"],
                         kwargs["chunk_seconds"], kwargs["fps"]))
        return {"video": str(video)}

    monkeypatch.setattr(scene_builder, "speaking_from_wav", fake_speaking)
    monkeypatch.setattr(studio_timeline, "render_timed_chunks", spy_chunk_renderer)
    shot = {"character_id": "technical-character", "voice_wav": str(wav),
            "voice_wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
            "start_seconds": 3599, "voice_duration_seconds": 1,
            "episode_duration_seconds": 3600}
    result = TalkingSceneBackend({"fps": 24}).produce(
        "video", json.dumps([shot]), tmp_path / "out", lambda: None)
    assert result == video
    assert selected == [(3600, 300, 24)]
