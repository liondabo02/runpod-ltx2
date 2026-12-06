"""Character 3D Factory doğrulayıcıları: rig sözleşmesi, GLB denetimi, matris.

Gerçek dosyalar (aden/kaan) ve sentetik GLB fixture'ları birlikte kullanılır;
negatif örnekler sahte PASS'in mümkün olmadığını kanıtlar.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from tools.character3d import blender_runner, canon_matrix, glb_inspect, rig_contract  # noqa: E402
from tools.character3d import verify_character_3d  # noqa: E402

from glb_fixtures import REQUIRED_BONES, build_glb  # noqa: E402

LIBRARY = REPO / "studio" / "assets" / "character-library"
ADEN = LIBRARY / "aden" / "v1"
KAAN = LIBRARY / "kaan" / "v1"
CONTRACT = {"schema": rig_contract.SPEC_SCHEMA}
SMALL = {"min_meshes": 1, "min_vertices": 3}


def _inspect(path, **kwargs):
    params = dict(SMALL)
    params.update(kwargs)
    return glb_inspect.inspect_glb(path, **params)


def test_kaan_spec_matches_contract():
    result = rig_contract.validate_spec(rig_contract.load_spec(KAAN / "rig-spec.json"))
    assert result["ok"] is True, result["problems"]
    assert result["bones"] == len(REQUIRED_BONES) == 24
    assert set(result["shape_keys"]) >= set(rig_contract.SHAPE_KEYS)
    assert set(rig_contract.ACTIONS) <= set(result["actions"])


def test_aden_v2_source_spec_is_rejected():
    result = rig_contract.validate_spec(
        rig_contract.load_spec(ADEN / "rig-spec-source.json"))
    assert result["ok"] is False
    assert any(problem.startswith("SCHEMA_MISMATCH") for problem in result["problems"])
    assert any(problem.startswith("BONES_MISSING") for problem in result["problems"])


def test_glb_with_skin_and_actions_passes(tmp_path):
    path = build_glb(tmp_path / "ok.glb")
    result = _inspect(path, contract=CONTRACT)
    assert result["status"] == "PASS", result["problems"]
    facts = result["facts"]
    assert facts["skins"] == 1 and facts["skin_joint_count"] == 24
    assert facts["unweighted_vertices"] == 0
    assert facts["animations"] == 3
    assert result["checks"]["weights_nonzero"]["ok"] is True


def test_glb_without_skin_fails(tmp_path):
    result = _inspect(build_glb(tmp_path / "noskin.glb", with_skin=False), contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "skin_present" in result["problems"]
    assert "joints_attribute" in result["problems"]
    assert "animations_present" not in result["problems"]  # animasyonlar var, sorun rig


def test_glb_zero_weights_fail(tmp_path):
    result = _inspect(build_glb(tmp_path / "zero.glb", zero_weights=True), contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "weights_nonzero" in result["problems"]
    assert result["facts"]["unweighted_vertices"] == 3


def test_glb_out_of_range_joints_fail(tmp_path):
    result = _inspect(build_glb(tmp_path / "range.glb", out_of_range=True), contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "joint_indices_in_range" in result["problems"]


def test_glb_missing_bone_fails_contract(tmp_path):
    bones = tuple(bone for bone in REQUIRED_BONES if bone != "jaw")
    result = _inspect(build_glb(tmp_path / "bone.glb", bone_names=bones), contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "joints_contract_match" in result["problems"]
    missing = result["checks"]["joints_contract_match"]["value"]["missing"]
    assert missing == ["jaw"]


def test_glb_missing_actions_fails(tmp_path):
    result = _inspect(build_glb(tmp_path / "one.glb", animations=("idle_wave",)),
                      contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "animation_actions" in result["problems"]


def test_glb_truncated_is_unreadable(tmp_path):
    result = _inspect(build_glb(tmp_path / "cut.glb", truncate=True), contract=CONTRACT)
    assert result["status"] == "FAIL"
    assert "glb_readable" in result["problems"]


def test_glb_hash_mismatch_fails(tmp_path):
    path = build_glb(tmp_path / "hash.glb")
    result = _inspect(path, contract=CONTRACT, expected_sha256="0" * 64)
    assert result["status"] == "FAIL"
    assert "sha256_match" in result["problems"]


def test_blender_lookup_is_honest():
    """Blender yoksa istisna + aranan yollar; varsa gerçek yol döner."""
    exe = blender_runner.find_blender()
    if exe is None:
        with pytest.raises(blender_runner.BlenderUnavailable) as info:
            blender_runner.require_blender()
        assert info.value.searched
        assert any("PATH" in row for row in info.value.searched)
    else:
        assert Path(exe).is_file()


def test_reopen_blend_reports_blocked_without_blender():
    if blender_runner.find_blender() is not None:
        pytest.skip("Blender kurulu: BLOCKED yolu test edilmiyor")
    result = blender_runner.reopen_blend(ADEN / "aden-character-v1.blend",
                                        REPO / "tools" / "studio_backends" / "verify_rig.py",
                                        None)
    assert result["status"] == "BLOCKED"
    assert result["reason"] == "BLENDER_NOT_FOUND"
    assert result["searched"]


def test_aden_is_not_reported_as_ready():
    """Gerçek aden varlığı: mesh var ama skin/action yok → PASS verilmemeli."""
    report = verify_character_3d.verify_character(ADEN)
    assert report["status"] in {"FAIL", "PARTIAL"}
    assert report["armature_verified"] is False
    assert report["weighting_verified"] is False
    assert report["actions_verified"] is False
    assert "glb.skin_present" in report["problems"]
    assert report["checks"]["glb.sha256_match"]["ok"] is True  # kimlik hash'i tutuyor
    assert report["blender"]["status"] in {"BLOCKED", "RAN"}


def test_kaan_has_valid_spec_but_no_skin():
    report = verify_character_3d.verify_character(KAAN)
    assert report["spec"]["bones"] == 24  # sözleşme hazır
    assert report["armature_verified"] is False  # ama export'ta skin yok
    assert report["status"] in {"FAIL", "PARTIAL"}


def test_canon_matrix_covers_16_characters_without_fake_ready():
    rows = canon_matrix.build_matrix()
    assert len(rows) == 16
    assert [row["index"] for row in rows] == list(range(1, 17))
    assert all(row["status"] in {"READY", "PARTIAL", "BLOCKED"} for row in rows)
    assert not [row for row in rows if row["status"] == "READY"], "hiçbir karakter rigli değil"
    aden = next(row for row in rows if row["character_id"] == "aden")
    assert aden["status"] == "PARTIAL" and aden["glb_sha256_match"] is True
    hashes = [row["reference_sha256"] for row in rows]
    assert all(hashes) and len(set(hashes)) == 16, "kanonik referanslar tek tek hash'li"

