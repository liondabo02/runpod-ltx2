"""Real PCM song/SFX bed + spoken voice, bounded-memory and fail-closed."""
import array
import hashlib
import json
import wave

import pytest

from ahos.studio_audio import RATE, add_verified_soundbed
from ahos.studio_direction import build_direction_plan, music_worker_sheet
from ahos.studio_runtime import produce


def _write_wav(path, *, seconds=2, tone=5000, rate=RATE):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(array.array("h", [tone] * int(seconds * rate)).tobytes())


def _samples(path):
    with wave.open(str(path), "rb") as wav:
        samples = array.array("h")
        samples.frombytes(wav.readframes(wav.getnframes()))
        return samples


def test_soundbed_ducks_music_during_real_dialogue(tmp_path):
    dialogue = tmp_path / "dialogue.wav"
    bed = tmp_path / "bed.wav"
    out = tmp_path / "mixed.wav"
    _write_wav(dialogue, tone=5000)
    _write_wav(bed, tone=10000, seconds=3)  # Existing worker appends ~1s pad.
    add_verified_soundbed(dialogue, bed, out, 2,
                          [{"start_seconds": .5, "duration_seconds": 1}],
                          music_gain=.5, duck_gain=.2)
    samples = _samples(out)
    assert len(samples) == RATE * 2
    assert samples[0] == 10000       # speech=5000 + bed=10000 * .5
    assert samples[RATE] == 6000     # dialogue takes priority; bed ducked to .1
    assert samples[-1] == 10000
    assert out.stat().st_size > 1000


@pytest.mark.parametrize("failure", ["wrong_bed", "short_bed", "long_bed",
                                     "overlap", "invalid_gain"])
def test_failed_soundbed_never_publishes_final_wav(tmp_path, failure):
    dialogue = tmp_path / "dialogue.wav"
    bed = tmp_path / "bed.wav"
    _write_wav(dialogue)
    _write_wav(bed, seconds=1 if failure == "short_bed" else
               5 if failure == "long_bed" else 3,
               rate=44100 if failure == "wrong_bed" else RATE)
    voices = [{"start_seconds": .5, "duration_seconds": 1}]
    gain = .5
    if failure == "overlap":
        voices.append({"start_seconds": 1, "duration_seconds": .4})
    if failure == "invalid_gain":
        gain = 5
    with pytest.raises(ValueError):
        add_verified_soundbed(dialogue, bed, tmp_path / "mix.wav", 2,
                              voices, music_gain=gain)
    assert not (tmp_path / "mix.wav").exists()
    assert not (tmp_path / "mix.wav.tmp").exists()


def _runtime(tmp_path, *, enabled=True, seconds=2):
    ident = "cafe1234cafe"
    (tmp_path / "ideas").mkdir()
    task = {"task_id": "mix-test", "workflow": "studio-production-v1",
            "stage": "mix", "worker_id": "test-sound",
            "language": "tr", "depends_on": [], "status": "running",
            "expected_artifacts": ["mix.wav"]}
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps({
        "tasks": [task]}), encoding="utf-8")
    (tmp_path / "studio-production-config.json").write_text(json.dumps({
        "paid_usd": 0, "studio": {"music_worker_enabled": enabled}}), encoding="utf-8")
    root = tmp_path / "studio-production" / ident
    for part in ("voice", "shots", "story"):
        (root / part).mkdir(parents=True)
    voice = root / "voice" / "line-000.wav"
    _write_wav(voice, seconds=1)
    (root / "voice" / "voices.json").write_text(json.dumps({
        "target_duration_seconds": seconds, "voices": [
            {"file": voice.name, "start_seconds": .5, "duration_seconds": 1,
             "character_id": "actor"}]}), encoding="utf-8")
    story = {"target_duration_seconds": seconds, "cast_ids": ["actor"],
             "production": {"universe_id": "new-fiction"},
             "scenes": [{"scene_id": "s1", "duration_seconds": seconds,
                         "action_summary": "character walks through a forest",
                         "direction": {
                             "music": {"theme_id": "travel", "mood": "hopeful"},
                             "sfx": [{"offset_seconds": .2,
                                      "description": "kapı tıklaması"}]}}]}
    (root / "story" / "story.json").write_text(json.dumps(story),
                                                      encoding="utf-8")
    plan = build_direction_plan(story, universe_id="new-fiction", production_id=ident)
    beats = music_worker_sheet(story, plan, universe_id="new-fiction",
                               production_id=ident)
    (root / "shots" / "direction.json").write_text(json.dumps(plan),
                                                       encoding="utf-8")
    (root / "shots" / "audio-beats.json").write_text(json.dumps(beats),
                                                       encoding="utf-8")
    return ident, root


def test_native_mix_renders_existing_music_worker_then_combines_voice(tmp_path):
    ident, root = _runtime(tmp_path)
    result = produce(tmp_path, ident, "mix-test")
    assert result["stage"] == "mix"
    mix = root / "mix" / "mix.wav"
    report = json.loads((root / "mix" / "soundbed-report.json").read_text(
        encoding="utf-8"))
    assert report["producer"] == "existing tools/music_worker.py"
    assert report["music_generated"] is True
    assert report["verified_explicit_sfx_events"] >= 1
    assert report["sound_effects_rendered_by_existing_worker"] is True
    assert report["ambience_render_verified"] is False
    assert report["commercial_release_approved"] is False
    assert report["rights_verified"] is False
    assert report["final_sha256"] == hashlib.sha256(mix.read_bytes()).hexdigest()
    assert len(_samples(mix)) == RATE * 2
    source_dialogue = _samples(root / "mix" / "dialogue.wav")
    combined = _samples(mix)
    assert combined != source_dialogue


def test_native_mix_default_still_dialogue_only(tmp_path):
    ident, root = _runtime(tmp_path, enabled=False)
    result = produce(tmp_path, ident, "mix-test")
    assert result["stage"] == "mix"
    assert (root / "mix" / "mix.wav").exists()
    assert not (root / "mix" / "soundbed-report.json").exists()
    assert not (root / "mix" / "score-job").exists()


def test_long_soundbed_generation_requires_proven_scaling(tmp_path):
    ident, root = _runtime(tmp_path, seconds=3600)
    with pytest.raises(Exception, match="SOUNDBED_LONG_FORM_WORKER_NOT_VERIFIED"):
        produce(tmp_path, ident, "mix-test")
    assert not (root / "mix" / "mix.wav").exists()



def test_audio_music_effects_reach_real_final_mp4(tmp_path):
    import shutil
    import subprocess
    from PIL import Image, ImageDraw
    from ahos.studio_executor import make_video

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("local ffmpeg/ffprobe unavailable")

    ident, root = _runtime(tmp_path)
    frames = tmp_path / "frames"
    frames.mkdir()
    pictures = []
    for i in range(12):
        path = frames / f"frame-{i:03}.png"
        picture = Image.new("RGB", (640, 360), (40, 60, 110))
        ImageDraw.Draw(picture).rectangle(
            [20 + i * 5, 120, 100 + i * 5, 200], fill=(240, 190, 60))
        picture.save(path)
        pictures.append(str(path))
    (root / "animation").mkdir()
    make_video(pictures, root / "animation" / "animation.mp4", fps=6)

    mix_result = produce(tmp_path, ident, "mix-test")
    assert mix_result["stage"] == "mix"
    existing = json.loads((tmp_path / "ideas" / f"{ident}.json").read_text(
        encoding="utf-8"))
    existing["tasks"].append({
        "task_id": "assembly-test", "workflow": "studio-production-v1",
        "stage": "assembly", "worker_id": "test-editor",
        "language": "tr", "status": "running", "depends_on": [],
    })
    (tmp_path / "ideas" / f"{ident}.json").write_text(json.dumps(existing),
                                                         encoding="utf-8")
    assembled = produce(tmp_path, ident, "assembly-test")
    assert assembled["stage"] == "assembly"
    movie = root / "assembly" / "episode.mp4"
    assert movie.stat().st_size > 1000
    check = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type", "-of", "json", str(movie)],
        check=True, capture_output=True, text=True, timeout=30)
    info = json.loads(check.stdout)
    assert {stream["codec_type"] for stream in info["streams"]} == {"video", "audio"}
    assert abs(float(info["format"]["duration"]) - 2) <= .25
    final_manifest = json.loads((root / "assembly" / "manifest.json").read_text(
        encoding="utf-8"))
    assert final_manifest["owner_approved"] is False
    assert final_manifest["files"]["episode.mp4"] == hashlib.sha256(
        movie.read_bytes()).hexdigest()



def test_independent_soundbed_qa_recomputes_real_sources(tmp_path):
    from ahos.studio_audio import validate_soundbed_receipt
    from ahos.studio_department import acceptance

    ident, root = _runtime(tmp_path)
    produce(tmp_path, ident, "mix-test")
    report_file = root / "mix" / "soundbed-report.json"
    report = json.loads(report_file.read_text(encoding="utf-8"))
    task = json.loads((tmp_path / "ideas" / f"{ident}.json").read_text(
        encoding="utf-8"))["tasks"][0]
    assert validate_soundbed_receipt(root / "mix", report) == []
    assert acceptance(tmp_path, ident, task) == []

    # Tampered rights metadata cannot be approved by a producing worker,
    # even with the outside file manifest hash updated to match.
    report["rights_verified"] = True
    report_file.write_text(json.dumps(report), encoding="utf-8")
    manifest = root / "mix" / "manifest.json"
    saved = json.loads(manifest.read_text(encoding="utf-8"))
    saved["files"]["soundbed-report.json"] = hashlib.sha256(
        report_file.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(saved), encoding="utf-8")
    assert "SOUNDBED_UNAUTHORIZED_APPROVAL" in acceptance(tmp_path, ident, task)

    report["rights_verified"] = False
    report_file.write_text(json.dumps(report), encoding="utf-8")
    saved["files"]["soundbed-report.json"] = hashlib.sha256(
        report_file.read_bytes()).hexdigest()
    manifest.write_text(json.dumps(saved), encoding="utf-8")
    assert acceptance(tmp_path, ident, task) == []
    # Substituting another real bed cannot be hidden behind a report edit.
    bed = root / "mix" / "score-job/audio/bed.wav"
    with bed.open("ab") as out:
        out.write(b"tamper")
    assert "SOUNDBED_SOURCE_HASH_MISMATCH:source_bed_sha256" in acceptance(
        tmp_path, ident, task)
