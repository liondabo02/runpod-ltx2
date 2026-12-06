"""TEST_ONLY actual episode.mp4 mux, not commercially approved studio E2E."""
import hashlib
import json
import math
import shutil
import struct
import subprocess
import wave

import pytest

from ahos import studio_executor, studio_runtime


@pytest.mark.skipif(shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
                    reason="ffmpeg or ffprobe missing")
def test_real_assembly_stage_produces_video_and_audio(tmp_path):
    ident = "abcd1234abcd"
    task_id = "assembly-test"
    (tmp_path / "ideas").mkdir()
    idea = {"tasks": [{
        "task_id": task_id, "workflow": "studio-production-v1",
        "stage": "assembly", "worker_id": "test-editor",
        "language": "tr", "depends_on": [], "status": "running",
    }]}
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps(idea), encoding="utf-8")
    root = tmp_path / "studio-production" / ident
    (root / "animation").mkdir(parents=True)
    (root / "mix").mkdir(parents=True)
    frames = studio_executor.execute_task(
        "rig2d-test", character_id="test-only-character",
        action_id="walk", out_dir=tmp_path / "frames", frames=12)
    studio_executor.make_video(
        frames["files"], root / "animation" / "animation.mp4", fps=12)
    mix = root / "mix" / "mix.wav"
    with wave.open(str(mix), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(22050)
        samples = (struct.pack("<h", int(1200 * math.sin(2 * math.pi * 440 * i / 22050)))
                   for i in range(22050))
        target.writeframes(b"".join(samples))
    result = studio_runtime.produce(tmp_path, ident, task_id)
    assert result["stage"] == "assembly"
    episode = root / "assembly" / "episode.mp4"
    assert episode.is_file() and episode.stat().st_size > 0
    info = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_type:format=duration", "-of", "json", str(episode)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    metadata = json.loads(info.stdout)
    assert {s["codec_type"] for s in metadata["streams"]} >= {"video", "audio"}
    assert 0.9 <= float(metadata["format"]["duration"]) <= 1.2
    manifest = json.loads((root / "assembly" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"]["episode.mp4"] == hashlib.sha256(episode.read_bytes()).hexdigest()
    assert manifest["owner_approved"] is False
    assert manifest["paid_usd"] == 0

    # An audio track twice as long as the animation must never produce an
    # apparently successful episode with frozen/absent visuals.
    from ahos.studio_backends import BackendUnavailable
    episode.unlink()  # isolated tmp_path artefact from this test only
    with wave.open(str(mix), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(22050)
        target.writeframes(b"\x00\x00" * 44100)
    with pytest.raises(BackendUnavailable, match="ANIMATION_AUDIO_TIMELINE_MISMATCH"):
        studio_runtime.produce(tmp_path, ident, task_id)
    assert not episode.exists()
