"""Evrensel karakter fabrikası: sözleşme, kütüphane, süreklilik, tasarım akışı.

16 karakter yalnız regresyon verisidir; testler kendi evrenlerini kurar.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ahos import character_contract as CC  # noqa: E402
from ahos import character_library as CL  # noqa: E402
from ahos import studio_executor as SE  # noqa: E402
from tools.character3d import capabilities, design_flow, rig_contract  # noqa: E402

STYLE = {"line": "kalın mürekkep", "shading": "düz renk", "palette_mode": "sıcak"}
CANON = REPO / "studio" / "characters" / "aden" / "character.json"
REFERENCE = REPO / "studio" / "reference" / "owner_accepted_roster_v1" / "characters" / "01_aden.png"


def _bible(**over) -> CC.UniverseBible:
    data = dict(universe_id="bulut-diyari", title="Bulut Diyarı", visual_style=dict(STYLE),
                palette=("#f4a261", "#264653"), character_types=("humanoid_2d", "humanoid_3d"))
    data.update(over)
    return CC.UniverseBible(**data)


def _rig_3d() -> CC.CharacterRig:
    return CC.CharacterRig(rig_id="rig_factory.v1", spec_version=CC_BONE_SCHEMA,
                           bones=rig_contract.REQUIRED_BONES,
                           shape_keys=rig_contract.SHAPE_KEYS,
                           actions=tuple(rig_contract.ACTIONS), engine="blender")


CC_BONE_SCHEMA = rig_contract.SPEC_SCHEMA
FACE_2D = ("blink.L", "blink.R", "smile", "mouth_open", "brow_up")


def _rig_2d() -> CC.CharacterRig:
    from ahos import rig2d

    rig = rig2d.Rig2D.standard("template")
    return CC.CharacterRig(rig_id=rig.rig_id, spec_version="rig2d.v1",
                           bones=tuple(sorted(rig.controls)), shape_keys=FACE_2D,
                           actions=tuple(sorted(rig2d.builtin_actions())), engine="rig2d")


def _record(bible: CC.UniverseBible, character_id: str = "lina", *,
            species_type: str | None = None, files: dict | None = None,
            outfit: str = "canonical", rig=None, voice_license: str = "OWNER_IP",
            display_name: str | None = None, created_at: str = "2026-01-01T00:00:00+00:00",
            state: CC.CharacterState | None = None) -> CC.CharacterRecord:
    kind = species_type or ("humanoid_2d" if rig is not None and rig.engine == "rig2d"
                            else "humanoid_3d")
    identity = CC.CharacterIdentity(
        universe_id=bible.universe_id, character_id=character_id,
        display_name=display_name or character_id.title(), species_type=kind,
        canonical_record_sha256="a" * 64, canonical_ref_sha256="b" * 64,
        face_anchors={"eye_y": 0.62}, created_at=created_at)
    appearance = CC.CharacterAppearance(
        model_version="v1", visual_style=dict(bible.visual_style),
        files=files or {"model.glb": "c" * 64}, outfit=outfit)
    rig = rig or _rig_3d()
    performance = CC.CharacterPerformance(emotions=("joy", "sad", "curious"),
                                          gestures=("wave", "walk"),
                                          visemes=("AA", "OO"))
    voice = CC.CharacterVoice(voice_profile_id=f"vp-{character_id}", language="tr",
                              license_status=voice_license, approved_for_commercial=True)
    continuity = CC.CharacterContinuity(identity_fingerprint=identity.fingerprint())
    return CC.CharacterRecord(identity=identity, appearance=appearance, rig=rig,
                              performance=performance, voice=voice,
                              continuity=continuity, state=state)



def test_valid_record_is_ready():
    bible = _bible()
    check = CC.validate_record(_record(bible), bible)
    assert check["ok"] is True, check["problems"]
    assert check["status"] == "READY"
    assert check["character_type"] == "humanoid_3d"


def test_state_cannot_override_identity():
    assert not set(CC.STATE_FIELDS) & set(CC.IDENTITY_FIELDS)
    ok = CC.validate_state_payload({"episode": "ep1", "outfit_override": "winter"})
    assert ok["ok"] is True
    bad = CC.validate_state_payload({"episode": "ep1", "species_type": "robot",
                                     "display_name": "Başka"})
    assert bad["ok"] is False
    assert any(problem.startswith("STATE_OVERRIDES_IDENTITY")
               for problem in bad["problems"])


def test_record_rejects_wrong_universe_and_style():
    bible = _bible()
    other = _bible(universe_id="baska-evren")
    check = CC.validate_record(_record(other), bible)
    assert check["ok"] is False
    assert any("IDENTITY_UNIVERSE_MISMATCH" in problem for problem in check["problems"])

    identity = _record(bible).identity
    appearance = CC.CharacterAppearance(
        model_version="v1", visual_style=dict(STYLE, shading="neon 3D"),
        files={"model.glb": "c" * 64})
    record = CC.CharacterRecord(
        identity=identity, appearance=appearance, rig=_rig_3d(),
        performance=CC.CharacterPerformance(emotions=("joy",), gestures=("wave",)),
        voice=CC.CharacterVoice("vp", "tr", "OWNER_IP"),
        continuity=CC.CharacterContinuity(identity.fingerprint()))
    check = CC.validate_record(record, bible)
    assert any("APPEARANCE_STYLE_MISMATCH" in problem for problem in check["problems"])


def test_record_rejects_weak_rig_and_bad_voice():
    bible = _bible()
    weak_rig = CC.CharacterRig(rig_id="mini", spec_version="x", bones=("root", "head"),
                               shape_keys=("blink.L",), actions=("idle",))
    record = _record(bible, rig=weak_rig, species_type="humanoid_3d")
    problems = " ".join(CC.validate_record(record, bible)["problems"])
    assert "RIG_TOO_FEW_BONES" in problems
    assert "RIG_FACE_CONTROLS_MISSING" in problems
    assert "RIG_TOO_FEW_ACTIONS" in problems

    unlicensed = _record(bible, voice_license="UNVERIFIED")
    assert any("VOICE_LICENSE_NOT_CLEARED" in problem
               for problem in CC.validate_record(unlicensed, bible)["problems"])


def test_library_save_recall_and_version_chain(tmp_path):
    bible = _bible()
    library = CL.CharacterLibrary(tmp_path)
    first = library.save(_record(bible), bible=bible)
    assert first["status"] == "READY" and first["versions"] == 1

    recall = library.recall(bible.universe_id, "lina")
    assert recall["mode"] == "produce" and recall["status"] == "READY"
    fingerprint = recall["identity_fingerprint"]

    winter = _record(bible, files={"model-winter.glb": "d" * 64}, outfit="winter")
    second = library.save(winter, bible=bible)
    assert second["versions"] == 2
    assert second["identity_fingerprint"] == fingerprint

    changed = _record(bible, display_name="Başka Lina",
                      files={"model-winter.glb": "d" * 64}, outfit="winter")
    with pytest.raises(CC.CharacterContractError, match="IDENTITY_DRIFT"):
        library.save(changed, bible=bible)


def test_same_character_id_in_two_universes_is_isolated(tmp_path):
    library = CL.CharacterLibrary(tmp_path)
    first_bible = _bible(universe_id="evren-a", title="A")
    second_bible = _bible(universe_id="evren-b", title="B")
    library.save(_record(first_bible, files={"a.glb": "1" * 64}), bible=first_bible)
    library.save(_record(second_bible, files={"b.glb": "2" * 64}), bible=second_bible)

    a = library.recall("evren-a", "lina")
    b = library.recall("evren-b", "lina")
    assert a["identity_fingerprint"] != b["identity_fingerprint"]
    assert a["appearance_sha256"] != b["appearance_sha256"]
    with pytest.raises(CL.PR.ProductionError):
        library.registry.resolve("evren-a/mehmet")


def test_asset_swap_between_characters_is_detected(tmp_path):
    bible = _bible()
    library = CL.CharacterLibrary(tmp_path)
    lina_payload, mehmet_payload = b"lina-glb-bytes", b"mehmet-glb-bytes"
    lina_sha = CC.sha256_bytes(lina_payload)
    mehmet_sha = CC.sha256_bytes(mehmet_payload)
    library.save(_record(bible, "lina", files={"lina.glb": lina_sha}), bible=bible)
    library.save(_record(bible, "mehmet", files={"mehmet.glb": mehmet_sha}), bible=bible)

    ok = library.verify_appearance(bible.universe_id, "lina", lina_payload)
    assert ok["status"] == "IDENTITY_VERIFIED"
    swapped = library.verify_appearance(bible.universe_id, "lina", mehmet_payload)
    assert swapped["status"] == "SWAP_DETECTED"
    assert swapped["other_character"] == "mehmet"
    with pytest.raises(CC.CharacterContractError, match="ASSET_BELONGS_TO_OTHER_CHARACTER"):
        library.assert_not_swapped(bible.universe_id, "lina", mehmet_payload)


def test_continuity_episodes_1_2_10_keep_identity(tmp_path):
    bible = _bible()
    library = CL.CharacterLibrary(tmp_path)
    produce = _record(bible, rig=_rig_2d())
    library.save(produce, bible=bible)
    fingerprint = library.recall(bible.universe_id, "lina")["identity_fingerprint"]

    for episode, outfit, emotion in (("ep1", "canonical", "curious"),
                                     ("ep2", "winter", "joy"),
                                     ("ep10", "summer", "sad")):
        row = library.add_state(
            bible.universe_id, "lina",
            CC.CharacterState(episode=episode, scene="s1", outfit_override=outfit,
                              emotion=emotion))
        assert row["identity_fingerprint"] == fingerprint

    report = library.continuity(bible.universe_id, "lina")
    assert report["verdict"] == "CONSISTENT"
    assert report["episodes"] == ["ep1", "ep2", "ep10"]
    assert report["outfits"] == ["canonical", "summer", "winter"]
    assert report["identity_fingerprint"] == fingerprint
    assert report["versions"][0]["version"] == 1


def test_continuity_detects_tampered_state(tmp_path):
    bible = _bible()
    library = CL.CharacterLibrary(tmp_path)
    library.save(_record(bible, rig=_rig_2d()), bible=bible)
    library.add_state(bible.universe_id, "lina", CC.CharacterState(episode="ep1"))
    path = library.states_path(bible.universe_id, "lina")
    rows = path.read_text(encoding="utf-8").splitlines()
    rows.append(json.dumps({"episode": "ep2", "identity_fingerprint": "0" * 64}))
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    report = library.continuity(bible.universe_id, "lina")
    assert report["verdict"] == "DRIFT" and report["drift_rows"] == 1


def test_capability_matrix_has_no_fake_ready():
    data = capabilities.matrix()
    rows = data["rows"]
    assert set(rows) == set(CC.CHARACTER_TYPES)
    assert all(row["status"] != "READY" for row in rows.values())
    assert rows["humanoid_2d"]["status"] == "ACTIVE"
    assert rows["humanoid_3d"]["status"].startswith("ENGINE_READY")
    for kind in ("quadruped", "creature", "robot", "prop"):
        assert rows[kind]["status"] == "BLOCKED_NO_ENGINE"
        assert rows[kind]["reason"]
    unknown = capabilities.evaluate("uzayli")
    assert unknown["status"] == "BLOCKED_UNKNOWN_TYPE"
    assert unknown["producible"] is False


def test_design_flow_recalls_existing_and_blocks_unsupported(tmp_path):
    bible = _bible()
    library = CL.CharacterLibrary(tmp_path)
    library.save(_record(bible, "lina", rig=_rig_2d()), bible=bible)
    result = design_flow.analyze_script(
        "Sahne 1: @lina parkta. Sahne 2: @dodo gelir. Sahne 3: @robo konuşur.",
        hints={"lina": {"type": "humanoid_2d"},
               "dodo": {"type": "quadruped"},
               "robo": {"type": "humanoid_2d"}},
        library=library, production_id=bible.universe_id)
    by_id = {need["character_id"]: need for need in result["needs"]}
    assert by_id["lina"]["status"] == "EXISTING"
    stored = library.recall(bible.universe_id, "lina")["identity_fingerprint"]
    assert by_id["lina"]["identity_fingerprint"] == stored
    assert by_id["dodo"]["status"] == "BLOCKED_ENGINE"
    assert by_id["robo"]["status"] == "NEW"
    assert by_id["robo"]["template"]["rig_id"] == "puppet2d.basic"
    assert result["producible"] == ["lina", "robo"]
    assert result["blocked"] == ["dodo"]


def test_design_flow_without_type_hint_needs_review():
    result = design_flow.analyze_script("@gizem girer.", hints={})
    assert result["needs"][0]["status"] == "NEEDS_REVIEW"
    assert result["producible"] == []


def test_canon_character_recall_preserves_identity(tmp_path):
    bible = _bible(character_types=("humanoid_3d",))
    library = CL.CharacterLibrary(tmp_path)
    summary = library.register_recall(bible=bible, character_id="aden",
                                      display_name="Aden", species_type="humanoid_3d",
                                      canon_record_path=CANON,
                                      canonical_ref_path=REFERENCE)
    assert summary["status"] == "RECALL_ONLY"
    recall = library.recall(bible.universe_id, "aden")
    assert recall["mode"] == "recall"
    assert recall["canonical_record_sha256"] == CC.sha256_bytes(CANON.read_bytes())
    assert recall["registry_canonical_sha256"] == recall["canonical_record_sha256"]
    verdict = library.verify_appearance(bible.universe_id, "aden", CANON.read_bytes())
    assert verdict["status"] == "IDENTITY_VERIFIED"


def test_humanoid_2d_chain_model_rig_action_export_reopen(tmp_path):
    """Desteklenen türde gerçek zincir: rig → aksiyon → PNG → mp4 → yeniden açma."""
    from PIL import Image

    from ahos import rig2d, rig_render

    rig, layers = rig_render.test_puppet("chain-char")
    result = rig_render.render_action(rig, rig2d.builtin_actions()["walk"], layers,
                                      tmp_path / "frames", frames=8)
    assert result["visible_motion"] > 0
    pngs = sorted((tmp_path / "frames").glob("*.png"))
    assert len(pngs) == 8
    with Image.open(pngs[0]) as image:
        assert image.size == (240, 320)
    clip = SE.make_video([str(path) for path in pngs], tmp_path / "walk.mp4", fps=12)
    assert Path(clip["video"]).is_file() and Path(clip["video"]).stat().st_size > 0


def test_build_character_record_and_demo_flow(tmp_path):
    from tools.character3d import factory_cli

    bible = _bible()
    record = CC.build_character_record(
        bible, character_id="nina", display_name="Nina", character_type="humanoid_2d",
        rig=_rig_2d(), files={"nina.json": "e" * 64})
    assert CC.validate_record(record, bible)["ok"] is True

    demo = factory_cli.run_demo(tmp_path / "demo")
    assert demo["saved"]["status"] == "READY"
    assert demo["continuity"]["verdict"] == "CONSISTENT"
    assert demo["continuity"]["episodes"] == ["ep1", "ep2", "ep10"]
    assert demo["identity_verified"] == "IDENTITY_VERIFIED"
    statuses = {need["character_id"]: need["status"] for need in demo["design"]["needs"]}
    assert statuses == {"lina": "EXISTING", "dodo": "BLOCKED_ENGINE", "robo": "NEW"}

