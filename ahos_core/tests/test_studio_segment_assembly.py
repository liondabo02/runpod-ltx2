"""Real FFmpeg concat and mux, isolated files only; NOT a long film render."""
from __future__ import annotations

import hashlib
import json
import shutil
import wave
from pathlib import Path

import pytest

from ahos.studio_segment_assembly import assemble_segments


@pytest.fixture
def two_chunks(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("local ffmpeg/ffprobe unavailable")
    from PIL import Image
    from ahos.studio_executor import make_video

    source = tmp_path / "source"
    source.mkdir()
    segments = []
    for index in range(2):
        frames_dir = tmp_path / f"frames-{index}"
        frames_dir.mkdir()
        images = []
        for frame in range(6):
            target = frames_dir / f"img-{frame:03}.png"
            Image.new("RGB", (320, 400), (
                50 + index * 90, frame * 25, 100)).save(target)
            images.append(str(target))
        video = source / f"chunk-{index:03}.mp4"
        make_video(images, video, fps=6)
        segments.append({
            "file": video.name, "start_seconds": float(index),
            "duration_seconds": 1.0,
            "sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
        })
    wav = tmp_path / "audio.wav"
    with wave.open(str(wav), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(22050)
        file.writeframes(b"\x00\x00" * (2 * 22050))
    return source, {"target_duration_seconds": 2, "segments": segments}, wav


def test_two_real_segments_with_real_audio(tmp_path, two_chunks):
    source, manifest, wav = two_chunks
    result = assemble_segments(
        source_dir=source, manifest=manifest, soundtrack=wav,
        out_dir=tmp_path / "assembled")
    output = Path(result["video"])
    assert output.stat().st_size > 1000
    assert result["report"]["segment_count"] == 2
    assert abs(result["report"]["measured_duration_seconds"] - 2) <= 0.2
    assert result["report"]["has_audio"] is True
    assert result["report"]["commercial_release_approved"] is False
    assert result["report"]["long_render_verified"] is False
    assert result["report"]["output_sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()
    assert not (output.parent / "joined-video.tmp.mp4").exists()
    assert not (output.parent / "segments.ffconcat").exists()


def test_video_only_is_supported(tmp_path, two_chunks):
    source, manifest, _ = two_chunks
    result = assemble_segments(source_dir=source, manifest=manifest,
                               out_dir=tmp_path / "video-only")
    assert result["report"]["has_audio"] is False
    assert abs(result["report"]["measured_duration_seconds"] - 2) <= 0.2


@pytest.mark.parametrize("damage,error", [
    ("sha", "SEGMENT_SOURCE_HASH_MISMATCH"),
    ("overlap", "SEGMENT_TIMELINE_GAP_OR_OVERLAP"),
    ("gap", "SEGMENT_TIMELINE_GAP_OR_OVERLAP"),
    ("total", "SEGMENT_TARGET_DURATION_MISMATCH"),
    ("name", "SEGMENT_FILENAME_UNSAFE"),
])
def test_bad_production_never_publishes_episode(tmp_path, two_chunks, damage, error):
    source, manifest, wav = two_chunks
    if damage == "sha":
        manifest["segments"][1]["sha256"] = "0" * 64
    elif damage == "overlap":
        manifest["segments"][1]["start_seconds"] = 0.5
    elif damage == "gap":
        manifest["segments"][1]["start_seconds"] = 1.5
    elif damage == "total":
        manifest["target_duration_seconds"] = 3
    elif damage == "name":
        manifest["segments"][0]["file"] = "../evil.mp4"
    out = tmp_path / "blocked"
    with pytest.raises(ValueError, match=error):
        assemble_segments(source_dir=source, manifest=manifest,
                          soundtrack=wav, out_dir=out)
    assert not (out / "episode.mp4").exists()


def test_bad_soundtrack_length_no_episode(tmp_path, two_chunks):
    source, manifest, wav = two_chunks
    with wave.open(str(wav), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(22050)
        file.writeframes(b"\x00\x00" * 22050)
    out = tmp_path / "bad-audio"
    with pytest.raises(ValueError, match="SEGMENT_SOUNDTRACK_DURATION_MISMATCH"):
        assemble_segments(source_dir=source, manifest=manifest,
                          soundtrack=wav, out_dir=out)
    assert not (out / "episode.mp4").exists()


def test_native_studio_assembly_consumes_verified_chunks(tmp_path, two_chunks):
    from ahos import studio_runtime

    source, plan, wav = two_chunks
    ident = "abcd1234abcd"
    (tmp_path / "ideas").mkdir()
    idea = {"tasks": [{
        "task_id": "assembly-test", "workflow": "studio-production-v1",
        "stage": "assembly", "worker_id": "test-editor",
        "language": "tr", "depends_on": [], "status": "running",
    }]}
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps(idea),
                                                         encoding="utf-8")
    root = tmp_path / "studio-production" / ident
    segment_dir = root / "animation" / "segments"
    segment_dir.mkdir(parents=True)
    (root / "mix").mkdir(parents=True)
    for chunk in plan["segments"]:
        shutil.copyfile(source / chunk["file"], segment_dir / chunk["file"])
    (root / "animation" / "segment-plan.json").write_text(
        json.dumps(plan), encoding="utf-8")
    shutil.copyfile(wav, root / "mix" / "mix.wav")

    result = studio_runtime.produce(tmp_path, ident, "assembly-test")
    assert result["stage"] == "assembly"
    output = root / "assembly" / "episode.mp4"
    report = json.loads((root / "assembly" / "segment-assembly-report.json").read_text(
        encoding="utf-8"))
    assert output.stat().st_size > 1000
    assert report["segment_count"] == 2
    stage_manifest = json.loads((root / "assembly" / "manifest.json").read_text(
        encoding="utf-8"))
    assert stage_manifest["files"]["episode.mp4"] == hashlib.sha256(
        output.read_bytes()).hexdigest()
    assert stage_manifest["provenance"]["long_render_verified"] is False
    assert stage_manifest["owner_approved"] is False
