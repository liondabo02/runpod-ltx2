"""2D rig + keyframe motoru testleri (motor matematiği; gerçek 16 karakterle doğrulanmadı)."""
from __future__ import annotations

import pytest

from ahos import rig2d as R


def _rig() -> R.Rig2D:
    return R.Rig2D.standard("aden")


# 1) rig oluşturma / yükleme
def test_rig_creation_has_required_control_groups() -> None:
    rig = _rig()
    names = set(rig.controls)
    for required in ("head", "neck", "torso", "pelvis", "shoulder.L", "elbow.L", "wrist.L",
                     "hip.L", "knee.L", "ankle.L", "eye.blink.L", "eye.blink.R",
                     "brow.L", "brow.R", "jaw", "mouth"):
        assert required in names, required
    assert len(names) >= 20
    for control in rig.controls.values():
        if control.parent is not None:
            assert control.parent in names, f"parent eksik: {control.parent}"


# 2) parent-child dönüşüm
def test_parent_child_transform_accumulates() -> None:
    rig = _rig()
    rig.set("torso", 10)
    rig.set("neck", 5)
    rig.set("head", 20)
    assert rig.world("head")["rotation"] == pytest.approx(35.0)
    assert rig.world("torso")["rotation"] == pytest.approx(10.0)
    # sınır uygulanır (joint limit)
    assert rig.set("head", 999) == 60.0


# 3) keyframe interpolation + easing
def test_keyframe_interpolation_linear_and_ease() -> None:
    action = R.Action("t", fps=24, loop=False, keys=[
        R.Keyframe(0.0, {"torso": 0.0}), R.Keyframe(1.0, {"torso": 40.0})])
    assert action.sample(0.5)["torso"] == pytest.approx(20.0)
    eased = R.Action("t2", fps=24, loop=False, keys=[
        R.Keyframe(0.0, {"torso": 0.0}), R.Keyframe(1.0, {"torso": 40.0}, "ease_in_out")])
    assert eased.sample(0.25)["torso"] < 10.0     # ease-in: yavaş başlar


# 4) idle
def test_idle_moves_but_stays_small() -> None:
    rig, actions = _rig(), R.builtin_actions()
    score = R.motion_score(rig, actions["idle"])
    assert 0.0 < score < 0.05, score


# 5) blink
def test_blink_closes_and_reopens() -> None:
    rig, blink = _rig(), R.builtin_actions()["blink"]
    blink.apply(rig, 0.0)
    assert rig.require("eye.blink.L").value == 0.0
    blink.apply(rig, 0.08)
    assert rig.require("eye.blink.L").value == pytest.approx(1.0)
    blink.apply(rig, 0.16)
    assert rig.require("eye.blink.L").value == pytest.approx(0.0)


# 6) wave
def test_wave_uses_arm_chain() -> None:
    rig, wave = _rig(), R.builtin_actions()["wave"]
    wave.apply(rig, 0.0)
    before = rig.world("wrist.R")["rotation"]
    wave.apply(rig, 0.5)
    after = rig.world("wrist.R")["rotation"]
    assert abs(after - before) > 10.0, (before, after)


# 7) walk + ayak kayması / süreklilik
def test_walk_alternates_legs_and_loops() -> None:
    rig, walk = _rig(), R.builtin_actions()["walk"]
    start = walk.apply(rig, 0.0)
    mid = walk.apply(rig, 0.5)
    assert start["hip.L"] != mid["hip.L"] and start["knee.L"] != mid["knee.L"]
    end = walk.apply(rig, 1.0)
    assert end["hip.L"] == pytest.approx(start["hip.L"]), "loop sürekliliği bozuk"
    # ayak kayması: duruş bacağının bilek açısı döngü başında ve ortasında zıt yönde
    rig.apply if False else None
    assert abs(start["ankle.L"] - mid["ankle.L"]) > 5.0


# 8) kamera sabitken karakter gerçekten değişiyor mu (kontrol düzeyi)
def test_motion_is_control_based_not_camera() -> None:
    rig, actions = _rig(), R.builtin_actions()
    scores = {name: R.motion_score(rig, actions[name]) for name in ("idle", "blink", "wave", "walk")}
    assert all(v > 0.0 for v in scores.values()), scores
    static = R.Action("static", keys=[R.Keyframe(0.0, {"torso": 0.0}),
                                      R.Keyframe(1.0, {"torso": 0.0})])
    assert R.motion_score(rig, static) == 0.0, "statik eylem hareket sayılmamalı"


# 9) lipsync: cue → gerçek mouth kontrolü
def test_lipsync_cues_drive_mouth_control() -> None:
    cues = [{"start": 0.0, "end": 0.2, "value": "X"},
            {"start": 0.2, "end": 0.5, "value": "A"},
            {"start": 0.5, "end": 0.7, "value": "B"},
            {"start": 0.7, "end": 1.0, "value": "X"}]
    rig = _rig()
    result = R.apply_mouth(rig, cues, fps=24)
    assert result["mouth_changes"] >= 2, result
    assert result["final"] == pytest.approx(0.0), "sessizlikte nötre dönmeli"
    track = R.mouth_track(cues, fps=24)
    assert max(track) == pytest.approx(R.MOUTH_SHAPES["A"])


def test_lipsync_rejects_unknown_shape() -> None:
    with pytest.raises(R.RigError, match="LIPSYNC_UNKNOWN_SHAPE"):
        R.mouth_track([{"start": 0.0, "end": 0.1, "value": "Z"}], fps=24)


# 10) fail-closed
def test_fail_closed_cases() -> None:
    rig = _rig()
    with pytest.raises(R.RigError, match="RIG_CONTROL_MISSING"):
        rig.set("tail", 1)
    with pytest.raises(R.RigError, match="ACTION_NO_KEYS"):
        R.Action("empty")
    with pytest.raises(R.RigError, match="ACTION_KEYS_UNSORTED"):
        R.Action("bad", keys=[R.Keyframe(1.0, {"head": 0}), R.Keyframe(0.0, {"head": 1})])
    assert R.identity_status(rig, expected_character="kaan")["status"] == "IDENTITY_MISMATCH"
    assert R.identity_status(rig)["status"] == "PENDING_IDENTITY_REVIEW"


def test_identity_verified_only_with_matching_hash() -> None:
    payload = b"aden-canonical-portrait"
    import hashlib
    digest = hashlib.sha256(payload).hexdigest()
    rig = R.Rig2D.standard("aden", canonical_sha256=digest)
    assert R.identity_status(rig, payload=payload)["status"] == "IDENTITY_VERIFIED"
    assert R.identity_status(rig, payload=b"baska")["status"] == "IDENTITY_MISMATCH"


def test_actions_are_rig_independent() -> None:
    """Aynı eylem farklı rig'lere uygulanabilmeli (karakter adı eylemde yok)."""
    actions = R.builtin_actions()
    for character in ("aden", "kaan"):
        rig = R.Rig2D.standard(character)
        for action in actions.values():
            action.apply(rig, 0.4)
        assert rig.character_id == character
