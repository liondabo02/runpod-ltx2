"""Çoklu yapım kayıt defteri testleri: izolasyon, ad alanı, rig uyumu, fail-closed."""
from __future__ import annotations

import hashlib

import pytest

from ahos import rig2d as R
from ahos.production_registry import (ProductionError, ProductionRegistry,
                                      check_action_compatibility, delivery_profile)


@pytest.fixture()
def registry(tmp_path):
    return ProductionRegistry(tmp_path / "productions")


def test_two_independent_productions(registry):
    a = registry.create("dizi-a", kind="series", title="A Dizisi",
                        structure={"seasons": [{"no": 1, "episodes": 8}]})
    b = registry.create("film-b", kind="film", title="B Filmi")
    assert a.kind == "series" and b.kind == "film"
    assert registry.load("dizi-a").structure["seasons"][0]["episodes"] == 8
    assert delivery_profile(registry.load("dizi-a"))["unit"] == "episode"
    assert delivery_profile(registry.load("film-b"))["unit"] == "feature"


def test_production_duplicate_and_bad_kind_fail(registry):
    registry.create("p1", kind="series", title="P1")
    with pytest.raises(ProductionError, match="PRODUCTION_EXISTS"):
        registry.create("p1", kind="series", title="tekrar")
    with pytest.raises(ProductionError, match="PRODUCTION_BAD_KIND"):
        registry.create("p2", kind="belgesel", title="x")


def test_same_character_name_in_two_productions_does_not_clash(registry):
    registry.create("p1", kind="series", title="P1")
    registry.create("p2", kind="series", title="P2")
    registry.register_character("p1", character_id="aden", rig_id="puppet2d.basic")
    registry.register_character("p2", character_id="aden", rig_id="puppet2d.basic")
    p1, c1 = registry.resolve("p1/aden")
    p2, c2 = registry.resolve("p2/aden")
    assert p1.id == "p1" and p2.id == "p2"
    assert c1.id == c2.id == "aden"
    assert registry.load("p1").characters["aden"] is not c2


def test_new_character_does_not_touch_existing_roster(registry):
    registry.create("p1", kind="series", title="P1")
    registry.register_character("p1", character_id="aden")
    before = dict(registry.load("p1").characters)
    registry.register_character("p1", character_id="yeni-karakter",
                                rig_id="puppet2d.basic",
                                controls=("head", "mouth"))
    after = registry.load("p1").characters
    assert set(before).issubset(set(after))
    assert before["aden"].rig_id == after["aden"].rig_id
    with pytest.raises(ProductionError, match="CHARACTER_EXISTS"):
        registry.register_character("p1", character_id="aden")


def test_unqualified_or_unknown_reference_fails_closed(registry):
    registry.create("p1", kind="series", title="P1")
    with pytest.raises(ProductionError, match="CHARACTER_REF_NOT_NAMESPACED"):
        registry.resolve("aden")
    with pytest.raises(ProductionError, match="CHARACTER_NOT_FOUND"):
        registry.resolve("p1/yok")
    with pytest.raises(ProductionError, match="PRODUCTION_NOT_FOUND"):
        registry.resolve("p9/aden")


def test_identity_is_scoped_to_own_production(registry):
    registry.create("p1", kind="series", title="P1")
    registry.create("p2", kind="series", title="P2")
    payload = b"aden-p1-referans"
    digest = hashlib.sha256(payload).hexdigest()
    registry.register_character("p1", character_id="aden", canonical_sha256=digest)
    registry.register_character("p2", character_id="aden")   # referanssız
    assert registry.verify_identity("p1/aden", payload=payload)["status"] == "IDENTITY_VERIFIED"
    # p1'in referansı p2'de kullanılamaz
    assert registry.verify_identity("p2/aden", payload=payload)["status"] == "PENDING_IDENTITY_REVIEW"
    # yanlış varlık
    assert registry.verify_identity("p1/aden", payload=b"baska")["status"] == "IDENTITY_MISMATCH"


def test_rig_action_compatibility(registry):
    rig = R.Rig2D.standard("TEST-PUPPET")
    actions = R.builtin_actions()
    for action in actions.values():
        facts = check_action_compatibility(rig, action)
        assert facts["compatible"] is True and facts["missing"] == []


def test_incompatible_rig_is_reported(registry):
    rig = R.Rig2D.standard("KISITLI")
    for name in ("shoulder.R", "elbow.R", "wrist.R"):
        rig.controls.pop(name)
    with pytest.raises(ProductionError, match="RIG_ACTION_INCOMPATIBLE"):
        check_action_compatibility(rig, R.builtin_actions()["wave"])


def test_bad_sha_and_empty_ids(registry):
    registry.create("p1", kind="series", title="P1")
    with pytest.raises(ProductionError, match="CHARACTER_BAD_SHA256"):
        registry.register_character("p1", character_id="c", canonical_sha256="kisa")
    with pytest.raises(ProductionError, match="CHARACTER_ID_EMPTY"):
        registry.register_character("p1", character_id="  ")
