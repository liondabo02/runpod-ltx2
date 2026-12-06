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


def test_cli_returns_zero_for_plan(tmp_path):
    code = PE.main(["--episode", "pilot", "--characters", "aden,kaan",
                    "--root", str(tmp_path)])
    assert code == 0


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
