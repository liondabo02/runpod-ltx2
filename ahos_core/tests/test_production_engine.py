"""Production Engine testleri: sözleşme, yönetmen, checkpoint, CLI."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))

from ahos import production_engine as PE  # noqa: E402


def test_default_plan_is_valid_and_counts_duration():
    plan = PE.default_plan("pilot", ["aden", "kaan"])
    check = plan.validate()
    assert check["ok"] is True, check["problems"]
    assert check["total_s"] > 3.0
    assert {line.speaker for line in plan.dialogue} <= {"aden", "kaan"}


def test_emotion_and_gesture_ranges_are_enforced():
    bad = PE.EmotionState("joy", 2.0, 0.5)
    assert "VALENCE_RANGE:2.0" in bad.validate()
    gesture = PE.GestureCue(0.5, "backflip")
    assert any(problem.startswith("GESTURE_UNKNOWN") for problem in gesture.validate())
    expression = PE.ExpressionCue(0.5, {"mouth_width": 0.5})
    assert any(problem.startswith("EXPRESSION_KEY_UNKNOWN")
               for problem in expression.validate())


def test_unknown_speaker_and_duplicate_character_rejected():
    calm = PE.EmotionState("calm", 0.1, 0.3)
    line = PE.DialogueLine("yok", "Merhaba dunya nasilsin", 0.0, calm)
    plan = PE.ActingPlan(characters=(PE.CharacterState("aden", calm),), dialogue=(line,))
    check = plan.validate()
    assert any("SPEAKER_NOT_IN_CAST" in problem for problem in check["problems"])
    duplicate = PE.ActingPlan(
        characters=(PE.CharacterState("aden", calm), PE.CharacterState("aden", calm)),
        dialogue=())
    assert "DUPLICATE_CHARACTER" in duplicate.validate()["problems"]


def test_shotlist_covers_speaker_and_reaction_without_gaps():
    plan = PE.default_plan("pilot", ["aden", "kaan"])
    shots = PE.build_shotlist(plan)
    assert PE.shotlist_problems(shots, cast=["aden", "kaan"]) == []
    kinds = [shot.kind for shot in shots]
    assert kinds[0] == "establishing"
    assert kinds.count("dialogue") == 2
    assert kinds.count("reaction") == 2
    subjects = {shot.subject for shot in shots}
    assert subjects <= {"aden", "kaan"}


def test_shotlist_gap_detection():
    plan = PE.default_plan("pilot", ["aden", "kaan"])
    shots = PE.build_shotlist(plan)
    broken = [shots[0], PE.Shot(9, "dialogue", "aden", shots[0].start_s + 5, 2.0, {})]
    assert any(problem.startswith("SHOT_GAP") for problem in
               PE.shotlist_problems(broken, cast=["aden", "kaan"]))


def test_checkpoint_resume_and_invalid_stage(tmp_path):
    store = PE.RunStore("run-test", root=tmp_path)
    assert store.resume_stage() == "script"
    store.mark("script", "COMPLETED", lines=2)
    assert store.resume_stage() == "shotlist"
    store.mark("shotlist", "FAILED", problems=["X"])
    assert store.resume_stage() == "shotlist"
    with pytest.raises(ValueError, match="STAGE_UNKNOWN"):
        store.mark("yok", "COMPLETED")
    with pytest.raises(ValueError, match="STATUS_INVALID"):
        store.mark("script", "TAMAM")


def test_pipeline_plan_writes_script_and_shotlist(tmp_path):
    result = PE.run_pipeline("pilot", ["aden", "kaan"], root=tmp_path)
    assert result["status"] == "PLAN_READY", result
    run_dir = Path(result["script"]).parent
    script = json.loads((run_dir / "script.json").read_text(encoding="utf-8"))
    shotlist = json.loads((run_dir / "shotlist.json").read_text(encoding="utf-8"))
    assert len(script["dialogue"]) == 2 and script["characters"]
    assert shotlist["problems"] == [] and len(shotlist["shots"]) >= 4
    timeline = json.loads((run_dir / "timeline.json").read_text(encoding="utf-8"))
    assert timeline["status"] == "CONSISTENT"
    assert timeline["fps"] == 24 and len(timeline["shots"]) == len(shotlist["shots"])
    assert timeline["mismatched_script_line_indices"] == []
    state = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert state["stages"]["acting"]["status"] == "COMPLETED"
    assert state["stages"]["render"]["status"] == "PENDING"
    assert state["artifacts"]["script"]["sha256"]


def test_run_ids_are_isolated(tmp_path):
    """İki farklı run birbirinin dosyalarını değiştirmemeli (izole çıktı)."""
    first = PE.run_pipeline("pilot", ["aden", "kaan"], root=tmp_path, run_id="run-a")
    second = PE.run_pipeline("pilot", ["aden", "kaan"], root=tmp_path, run_id="run-b")
    assert first["run_id"] == "run-a" and second["run_id"] == "run-b"
    a_dir = tmp_path / "run-a"
    b_dir = tmp_path / "run-b"
    assert (a_dir / "script.json").is_file() and (b_dir / "script.json").is_file()
    a_state = json.loads((a_dir / "run.json").read_text(encoding="utf-8"))
    b_state = json.loads((b_dir / "run.json").read_text(encoding="utf-8"))
    assert a_state["run_id"] == "run-a" and b_state["run_id"] == "run-b"
    assert a_dir.resolve() != b_dir.resolve()
    for run_dir in (a_dir, b_dir):
        assert {path.name for path in run_dir.iterdir() if path.is_dir()} >= set(PE.RUN_DIRECTORIES)


def test_artifact_digest_detects_tampering_and_media_probe_is_fail_closed(tmp_path, monkeypatch):
    store = PE.RunStore("digest-check", root=tmp_path)
    artifact = store.root / "video" / "fixture.mp4"
    artifact.write_bytes(b"original")
    store.artifact("video", artifact)
    assert store.artifact_valid("video") is True
    artifact.write_bytes(b"tampered")
    assert store.artifact_valid("video") is False

    import subprocess
    monkeypatch.setattr(PE.subprocess, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args[0], 0, stdout='{"format": {}, "streams": []}', stderr=""))
    assert PE.probe_media(artifact) == {"ok": False, "reason": "FFPROBE_CONTRACT_INVALID", "raw": {"format": {}, "streams": []}}


def test_cli_returns_zero_for_plan(tmp_path):
    code = PE.main(["--episode", "pilot", "--characters", "aden,kaan",
                    "--root", str(tmp_path)])
    assert code == 0


def test_shotlist_render_conformance_is_fail_closed():
    shots = PE.build_shotlist(PE.default_plan("pilot", ["hero", "friend"]))
    two_shot_manifest = {"shots": [{"name": "wide", "start": 1, "end": 192},
                                   {"name": "medium", "start": 193, "end": 384}]}
    report = PE.compare_render_to_shotlist(shots, two_shot_manifest)
    assert report["status"] == "FAIL"
    assert report["reason"] == "SHOTLIST_RENDER_COUNT_MISMATCH"
    assert report["planned_shots"] == 5
    assert report["rendered_shots"] == 2
    assert PE.compare_render_to_shotlist(shots, {})["status"] == "UNVERIFIED"
    matching = {"shots": [{"start": i * 24 + 1, "end": (i + 1) * 24,
                           "kind": shot.kind, "subject": shot.subject}
                          for i, shot in enumerate(shots)]}
    assert PE.compare_render_to_shotlist(shots, matching)["status"] == "PASS"
    for item in matching["shots"]:
        item.pop("subject")
    assert PE.compare_render_to_shotlist(shots, matching)["status"] == "UNVERIFIED"


def test_rig_preflight_validates_real_rig_capabilities(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setattr(PE, "REPO", tmp_path)
    analyzer = tmp_path / "tools" / "scene3d" / "rig_analyzer_blender.py"
    analyzer.parent.mkdir(parents=True)
    analyzer.write_text("# test fixture", encoding="utf-8")
    blender = tmp_path / "blender.exe"
    blender.write_bytes(b"fixture")
    monkeypatch.setattr(PE, "BLENDER_EXECUTABLE", blender)
    a, b = tmp_path / "a.blend", tmp_path / "b.blend"
    a.write_bytes(b"fixture")
    b.write_bytes(b"fixture")
    env = {"AHOS_CHARACTER_BLENDS": f"hero={a},friend={b}"}

    def blender_probe(command, **kwargs):
        out = Path(command[-2])
        character_id = command[-1]
        speech = character_id == "hero"
        out.write_text(json.dumps({
            "character_id": character_id, "status": "PARTIAL",
            "analysis": {"capabilities": {"speech": speech}},
            "unmapped_bones": ["extra"],
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, stdout="OK", stderr="")

    monkeypatch.setattr(PE.subprocess, "run", blender_probe)
    store = PE.RunStore("rig-preflight", root=tmp_path)
    result = PE._rig_preflight(store, ["hero", "friend"], env)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "SPEECH_CAPABILITY_MISSING"
    assert result["character_id"] == "friend"
    assert (store.root / "profiles" / "hero.json").is_file()
    assert store.load()["artifacts"]["rig-profile-hero"]["sha256"]
    assert PE._rig_preflight(store, ["../evil", "friend"], env)["reason"] == "CHARACTER_ID_INVALID"


def test_pipeline_records_audio_and_rejects_mismatched_shots(monkeypatch, tmp_path):
    import subprocess
    monkeypatch.setenv("AHOS_CHARACTER_BLENDS", "hero=hero.blend,friend=friend.blend")
    monkeypatch.setattr(PE, "_rig_preflight", lambda *args: {
        "status": "READY", "rigs": {"hero": {"speech": True}, "friend": {"speech": True}}})

    def fake_run(command, **kwargs):
        if str(command[1]).endswith("pipeline_p4.py"):
            scene = Path(command[2])
            (scene / "render").mkdir(parents=True)
            (scene / "scene-p4.mp4").write_bytes(b"fixture video")
            (scene / "mix.wav").write_bytes(b"fixture audio")
            (scene / "cues.json").write_text("{}", encoding="utf-8")
            (scene / "render" / "scene-manifest.json").write_text(
                json.dumps({"shots": [{"name": "wide", "start": 1, "end": 192},
                                      {"name": "medium", "start": 193, "end": 384}]}),
                encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, stdout="rendered", stderr="")
        if command[0] == "ffprobe":
            probe = {"format": {"duration": "16.0", "size": "13"}, "streams": [
                {"codec_type": "video", "codec_name": "h264", "width": 640,
                 "height": 360, "r_frame_rate": "24/1"},
                {"codec_type": "audio", "codec_name": "aac", "sample_rate": "24000",
                 "channels": 1}]}
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(probe), stderr="")
        qa = {"status": "PASS", "characters": {
            "hero": {"lipsync": {"status": "PASS"}},
            "friend": {"lipsync": {"status": "PASS"}}}}
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps(qa), stderr="")

    monkeypatch.setattr(PE.subprocess, "run", fake_run)
    result = PE.run_pipeline("pilot", ["hero", "friend"], render=True, root=tmp_path)
    assert result["status"] == "PARTIAL"
    state = json.loads((tmp_path / result["run_id"] / "run.json").read_text(encoding="utf-8"))
    assert state["stages"]["audio"]["status"] == "COMPLETED"
    dialogue = json.loads((tmp_path / result["run_id"] / "dialogue.json").read_text(encoding="utf-8"))
    timeline = json.loads((tmp_path / result["run_id"] / "timeline.json").read_text(encoding="utf-8"))
    assert {row["speaker"]: row["start_s"] for row in timeline["voice"]} == {
        speaker: item["start"] for speaker, item in dialogue.items()}
    assert state["stages"]["lipsync"]["status"] == "COMPLETED"
    assert state["stages"]["qa"]["status"] == "FAILED"
    assert state["stages"]["qa"]["shot_conformance"]["planned_shots"] == 5
    assert state["stages"]["qa"]["shot_conformance"]["rendered_shots"] == 2
    assert state["stages"]["qa"]["timing_conformance"]["status"] == "FAIL"
    assert state["stages"]["qa"]["timing_conformance"]["reason"] == "RENDER_SHOT_COUNT_MISMATCH"


def test_partial_qa_is_not_cli_success(monkeypatch):
    monkeypatch.setattr(PE, "run_pipeline", lambda *args, **kwargs: {
        "run_id": "partial-fixture", "status": "PARTIAL", "qa": "FAIL"})
    assert PE.main(["--episode", "pilot"]) == 2


def test_nondefault_cast_requires_explicit_assets(tmp_path, monkeypatch):
    monkeypatch.delenv("AHOS_CHARACTER_BLENDS", raising=False)
    result = PE.run_pipeline("pilot", ["fresh-hero", "fresh-friend"], root=tmp_path,
                             render=True)
    assert result["status"] == "BLOCKED"
    state = json.loads((tmp_path / result["run_id"] / "run.json").read_text(encoding="utf-8"))
    assert state["stages"]["render"]["reason"] == "CHARACTER_ASSET_MAPPING_REQUIRED"


def test_run_id_rejects_path_traversal_and_unsafe_names(tmp_path):
    for unsafe in ("../escape", "..\\escape", "nested/run", "", ".", "..", "name with spaces"):
        if unsafe == "":
            continue  # Empty run_id means generate a fresh safe identifier.
        with pytest.raises(ValueError, match="RUN_ID_INVALID"):
            PE.RunStore(unsafe, root=tmp_path)
    assert not (tmp_path.parent / "escape").exists()
    valid = PE.RunStore("pilot-20261206_205132", root=tmp_path)
    assert valid.root.parent == tmp_path.resolve()


@pytest.mark.parametrize(("audio_duration", "expected"), [
    (1.0, "PASS"), (0.25, "AUDIO_TIMELINE_DRIFT"),
])
def test_export_timing_uses_real_muxed_audio_not_container(tmp_path, audio_duration, expected):
    import shutil
    import subprocess
    from ahos.timeline_contract import compare_render_timing

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe are required for an actual MP4")
    video = tmp_path / "export.mp4"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:r=24:d=1",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=24000:duration={audio_duration}",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video),
    ], check=True, capture_output=True)
    media = PE.probe_media(video)
    assert media["ok"] and media["duration_s"] == pytest.approx(1.0)
    assert media["audio"]["duration_s"] == pytest.approx(audio_duration, abs=1 / 24)
    assert media["audio"]["start_s"] == pytest.approx(0.0, abs=1 / 24)
    shot = {"kind": "establishing", "subject": "fixture"}
    timeline = {"fps": 24, "total_frames": 24, "shots": [
        dict(shot, start_frame=0, end_frame_exclusive=24),
    ]}
    manifest = {"shots": [dict(shot, start=1, end=24)]}
    result = compare_render_timing(
        timeline, manifest, video_seconds=media["video"]["duration_s"],
        audio_seconds=media["audio"]["duration_s"],
    )
    assert result.get("reason", result["status"]) == expected


def test_release_fails_when_aac_is_truncated_despite_good_mix(monkeypatch, tmp_path):
    import shutil
    import subprocess
    import wave

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe are required for an actual MP4")
    monkeypatch.setenv("AHOS_CHARACTER_BLENDS", "hero=hero.blend,friend=friend.blend")
    monkeypatch.setattr(PE, "_rig_preflight", lambda *args: {"status": "READY", "rigs": {}})
    real_run = subprocess.run

    def fake_render_and_lipsync(command, **kwargs):
        if str(command[1]).endswith("pipeline_p4.py"):
            scene = Path(command[2])
            timeline = json.loads((scene.parent / "timeline.json").read_text(encoding="utf-8"))
            seconds = timeline["total_seconds"]
            render = scene / "render"
            render.mkdir()
            manifest = {"shots": [
                {"subject": shot["subject"], "kind": shot["kind"],
                 "start": shot["start_frame"] + 1, "end": shot["end_frame_exclusive"]}
                for shot in timeline["shots"]
            ]}
            (render / "scene-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (scene / "cues.json").write_text("{}", encoding="utf-8")
            with wave.open(str(scene / "mix.wav"), "wb") as mix:
                mix.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                mix.writeframes(b"\x00\x00" * round(seconds * 24000))
            (scene / "EVIDENCE.json").write_text(json.dumps({
                "duration_s": seconds, "quality": {"audio": {"duration_s": seconds}},
            }), encoding="utf-8")
            return real_run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=s=64x64:r=24:d={seconds}",
                "-f", "lavfi", "-i", "sine=sample_rate=24000:duration=1",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                str(scene / "scene-p4.mp4"),
            ], capture_output=True, text=True, check=True)
        if command[0] == "ffprobe":
            return real_run(command, **kwargs)
        return subprocess.CompletedProcess(command, 0, stdout=json.dumps({
            "status": "PASS", "characters": {
                cid: {"lipsync": {"status": "PASS"}} for cid in ("hero", "friend")
            },
        }), stderr="")

    monkeypatch.setattr(PE.subprocess, "run", fake_render_and_lipsync)
    out = PE.run_pipeline("timing-negative", ["hero", "friend"], render=True, root=tmp_path)
    assert out["status"] == "PARTIAL"
    assert out["stages"]["qa"]["shot_conformance"]["status"] == "PASS"
    assert out["stages"]["qa"]["timing_conformance"]["reason"] == "AUDIO_TIMELINE_DRIFT"


def test_rig_preflight_blocks_invalid_explicit_blender_without_fallback(monkeypatch, tmp_path):
    known = tmp_path / "known-blender"
    known.touch()
    monkeypatch.setattr(PE, "BLENDER_EXECUTABLE", known)
    store = PE.RunStore("bad-blender", root=tmp_path)
    assert PE._rig_preflight(store, ["aden", "kaan"], {
        "AHOS_BLENDER_EXE": str(tmp_path / "missing"),
    }) == {"status": "BLOCKED", "reason": "BLENDER_EXECUTABLE_INVALID"}
