"""Evrensel karakter motoru: hardcode yok, yetenek matrisi, retargeting, registry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))

from ahos import character_engine as CE  # noqa: E402

FACE = ["blink.L", "blink.R", "smile", "mouth_open", "brow_up"]


def human(character_id="unit-human", **over):
    data = dict(character_id=character_id, species="humanoid", rig_type="biped",
                bones=CE.STANDARD_CONTROLS, shape_keys=tuple(FACE),
                materials=("Skin", "Shirt"), proportions={"scale": 1.0},
                movement=CE.SEMANTIC_ACTIONS, calibration={"jaw_sign": 1.0})
    data.update(over)
    return CE.CharacterProfile(**data)


def quadruped(character_id="unit-quad"):
    return CE.CharacterProfile(
        character_id=character_id, species="quadruped", rig_type="quadruped",
        bones=("root", "spine", "head", "tail", "legFL", "legFR"),
        bone_aliases={"legFL": "thigh.L", "legFR": "thigh.R"}, movement=("idle", "walk"))


def aliased(character_id="unit-alias"):
    bones = ("Bip01 Pelvis", "Bip01 Head", "Bip01 Jaw", "Bip01 L UpperArm",
             "Bip01 R UpperArm")
    return CE.CharacterProfile(
        character_id=character_id, species="creature", rig_type="biped", bones=bones,
        bone_aliases={"Bip01 Pelvis": "hips", "Bip01 Head": "head", "Bip01 Jaw": "jaw",
                      "Bip01 L UpperArm": "upper_arm.L",
                      "Bip01 R UpperArm": "upper_arm.R"},
        shape_keys=("mouth_open",))


def test_engine_has_no_character_specific_branches():
    source = Path(CE.__file__).read_text(encoding="utf-8").lower()
    for name in ("aden", "kaan"):
        assert name not in source


def test_capability_matrix_per_class():
    mute = human("unit-mute", bones=tuple(b for b in CE.STANDARD_CONTROLS if b != "jaw"),
                 shape_keys=tuple(k for k in FACE if k != "mouth_open"))
    expected = {
        "unit-human": dict(speech=True, arms=True, legs=True, gaze=True),
        "unit-mute": dict(speech=False, arms=True, legs=True, gaze=True),
        "unit-quad": dict(speech=False, arms=False, legs=True, gaze=False),
        "unit-alias": dict(speech=True, arms=True, legs=False, gaze=False),
    }
    for profile in (human(), mute, quadruped(), aliased()):
        analysis = CE.analyze_rig(profile)
        assert analysis["status"] in {"OK", "PARTIAL"}
        for capability, value in expected[profile.character_id].items():
            assert analysis["capabilities"][capability] is value, profile.character_id


def test_unmapped_bones_and_partial_status_are_reported():
    profile = CE.CharacterProfile(character_id="unit-extra", species="robot",
                                  rig_type="biped", bones=("root", "head", "laser"))
    analysis = CE.analyze_rig(profile)
    assert analysis["unmapped_bones"] == ["laser"]
    assert analysis["status"] == "PARTIAL"


def test_actions_are_resolved_or_explicitly_refused():
    quad = CE.analyze_rig(quadruped())["capabilities"]
    assert CE.resolve_action("wave", quad)["reason"] == "UNSUPPORTED:arms"
    assert CE.resolve_action("speak", quad)["supported"] is False
    assert CE.resolve_action("walk", quad)["supported"] is True
    no_eyes = {**CE.analyze_rig(human())["capabilities"], "gaze": False}
    assert CE.resolve_action("look_at", no_eyes)["reason"] == "DEGRADED_TO:head"
    assert CE.resolve_action("look_at", {"gaze": False, "head": False})["supported"] is False


def test_retargeting_uses_alias_and_scale():
    human_target = CE.retarget_channels(
        "wave", CE.analyze_rig(human(proportions={"scale": 1.3})), scale=1.3)
    assert human_target["channels"]["upper_arm.R"] == "upper_arm.R"
    assert human_target["scale"] == 1.3
    alias_target = CE.retarget_channels("wave", CE.analyze_rig(aliased()))
    assert alias_target["channels"]["upper_arm.R"] == "Bip01 R UpperArm"


def test_aperture_is_geometry_based_not_material_based():
    calm = CE.mesh_space_aperture(0.4, 5.0, {"jaw_gain": 1 / 20})
    loud = CE.mesh_space_aperture(0.9, 15.0, {"jaw_gain": 1 / 20})
    assert loud > calm
    painted = human("unit-paint", materials=("PinkMouth", "Gold"),
                    mouth_material="PinkMouth")
    assert CE.analyze_rig(painted)["capabilities"]["speech"] is True
    assert CE.mesh_space_aperture(0.4, 5.0) == CE.mesh_space_aperture(0.4, 5.0)


def test_lipsync_channels_follow_profile_calibration():
    cues = [{"t": 0.5, "v": 0.8}, {"t": 1.0, "v": 0.4}]
    normal = CE.lipsync_channels(cues, human("unit-face"), fps=24)
    flipped = CE.lipsync_channels(cues, human("unit-flip", calibration={"jaw_sign": -1}))
    assert normal["jaw"][12] == 0.8 and flipped["jaw"][12] == -0.8
    assert normal["mouth_open"][24] == 0.4 and normal["jaw"][0] == 0.0
    assert CE.lipsync_channels(cues, human("unit-fps"), fps=30)["jaw"][30] > 0.0


def test_registry_accepts_new_character_without_code_change(tmp_path):
    registry = CE.CharacterRegistry(tmp_path)
    registry.add(human("brand-new-hero"))
    assert (tmp_path / "brand-new-hero" / "profile.json").is_file()
    with pytest.raises(CE.ProfileError, match="PROFILE_EXISTS"):
        registry.add(human("brand-new-hero"))
    with pytest.raises(CE.ProfileError, match="PROFILE_INVALID"):
        registry.add(human("Bad Id!"))
    registry.add(quadruped())
    assert registry.by_capability("legs") == ["brand-new-hero", "unit-quad"]
    assert registry.get("unit-quad").species == "quadruped"


def test_acting_plan_reports_partial_and_ready():
    partial = CE.plan_acting(quadruped(), [{"action": "walk"}, {"action": "wave"}])
    assert partial["status"] == "PARTIAL"
    assert partial["unsupported"] == [{"action": "wave", "reason": "UNSUPPORTED:arms"}]
    ready = CE.plan_acting(human(), [{"action": "walk"}, {"action": "speak"}])
    assert ready["status"] == "READY" and ready["unsupported"] == []


@pytest.mark.parametrize("character_id", [None, 42, True, b"hero", ["hero"], {"id": "hero"}])
def test_registry_rejects_non_string_ids_without_side_effects(tmp_path, character_id):
    profile = human(character_id)
    assert profile.validate() == [f"CHARACTER_ID_INVALID:{character_id}"]
    assert CE.analyze_rig(profile)["status"] == "INVALID"
    registry = CE.CharacterRegistry(tmp_path)
    with pytest.raises(CE.ProfileError, match="CHARACTER_ID_INVALID"):
        registry.add(profile)
    assert registry.ids() == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("character_id", ["z", "7", "custom.hero_42-v2", "x" * 40])
def test_registry_preserves_arbitrary_valid_ids(tmp_path, character_id):
    profile = human(character_id)
    registry = CE.CharacterRegistry(tmp_path)
    result = registry.add(profile)
    saved = json.loads((tmp_path / character_id / "profile.json").read_text(encoding="utf-8"))
    assert profile.validate() == []
    assert result["character_id"] == character_id
    assert registry.ids() == [character_id]
    assert registry.get(character_id) is profile
    assert saved == profile.to_dict()

