"""Sahne sözleşmesi + çoklu yapım orkestrasyon testleri."""
from __future__ import annotations

import hashlib
import json

import pytest

from ahos import rig2d as R
from ahos.production_registry import ProductionError, ProductionRegistry, check_action_compatibility
from ahos.scene_contract import Scene, Shot, qa_decision, route_task, validate_scene


@pytest.fixture()
def ctx(tmp_path):
    reg = ProductionRegistry(tmp_path / "productions")
    ledger = tmp_path / "ledger"
    reg.create("film-x", kind="film", title="X Filmi")
    reg.create("dizi-y", kind="series", title="Y Dizisi")
    reg.register_character("film-x", character_id="aden", rig_id="puppet2d.basic")
    reg.register_character("dizi-y", character_id="aden", rig_id="puppet2d.basic")
    return reg, ledger


def _scene(production_id: str, scene_id: str = "s1", *, render_backend="cpu-png") -> Scene:
    shot = Shot("sh1", duration_s=4.0, fps=24, action="idle",
                camera={"move": "static"}, audio_ref="line_01.wav",
                render_backend=render_backend)
    return Scene(scene_id, production_id, shots=[shot], characters=["aden"])


def test_two_productions_do_not_mix(ctx):
    reg, ledger = ctx
    f = _scene("film-x")
    s = _scene("dizi-y")
    route_task(reg.load("film-x"), f, f.shots[0], "scene", ledger_root=ledger)
    route_task(reg.load("dizi-y"), s, s.shots[0], "scene", ledger_root=ledger)
    film_rows = [json.loads(l) for l in (ledger / "film-x" / "tasks.jsonl").read_text(encoding="utf-8").splitlines()]
    series_rows = [json.loads(l) for l in (ledger / "dizi-y" / "tasks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["production"] for r in film_rows} == {"film-x"}
    assert {r["production"] for r in series_rows} == {"dizi-y"}


def test_same_character_name_safe_in_two_productions(ctx):
    reg, _ = ctx
    film = validate_scene(reg.load("film-x"), _scene("film-x"))
    series = validate_scene(reg.load("dizi-y"), _scene("dizi-y"))
    assert film["characters"] == series["characters"] == ["aden"]
    assert film["production"] != series["production"]


def test_scene_routed_to_own_production_only(ctx):
    reg, ledger = ctx
    other = _scene("dizi-y")
    with pytest.raises(ProductionError, match="SCENE_PRODUCTION_MISMATCH"):
        route_task(reg.load("film-x"), other, other.shots[0], "scene", ledger_root=ledger)
    with pytest.raises(ProductionError, match="SCENE_CHARACTER_NOT_IN_PRODUCTION"):
        validate_scene(reg.load("dizi-y"),
                       Scene("s9", "dizi-y", shots=[Shot("sh1", 2.0)], characters=["baska"]))


def test_rig_incompatibility_rejected(ctx):
    rig = R.Rig2D.standard("aden")
    for name in ("shoulder.R", "elbow.R", "wrist.R"):
        rig.controls.pop(name)
    with pytest.raises(ProductionError, match="RIG_ACTION_INCOMPATIBLE"):
        check_action_compatibility(rig, R.builtin_actions()["wave"])


def test_asset_hash_mismatch_rejected(ctx):
    reg, _ = ctx
    payload = b"gercek-sprite"
    good = hashlib.sha256(payload).hexdigest()
    scene = Scene("s1", "film-x", shots=[Shot("sh1", 2.0)], characters=["aden"],
                  assets={"aden.png": good})
    assert validate_scene(reg.load("film-x"), scene,
                          asset_bytes={"aden.png": payload})["assets"] == ["aden.png"]
    with pytest.raises(ProductionError, match="ASSET_HASH_MISMATCH"):
        validate_scene(reg.load("film-x"), scene, asset_bytes={"aden.png": b"baska"})
    with pytest.raises(ProductionError, match="ASSET_BAD_HASH"):
        validate_scene(reg.load("film-x"),
                       Scene("s2", "film-x", shots=[Shot("sh1", 2.0)],
                             assets={"x.png": "kisa"}))


def test_missing_render_provider_is_blocked(ctx):
    reg, ledger = ctx
    scene = _scene("film-x", render_backend=None)
    task = route_task(reg.load("film-x"), scene, scene.shots[0], "render", ledger_root=ledger)
    assert task["status"] == "BLOCKED_DEPENDENCY"
    assert task["blocked_reason"] == "RENDER_PROVIDER_MISSING"
    saved = json.loads((ledger / "film-x" / "tasks.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert saved["status"] == "BLOCKED_DEPENDENCY"


def test_test_puppet_is_not_commercial(ctx):
    reg, _ = ctx
    facts = qa_decision(reg.load("film-x"),
                        {"duration": True, "motion": True, "audio": True, "credits": True,
                         "source": "test-puppet"})
    assert facts["verdict"] == "TEST_ONLY"
    assert facts["commercial_ok"] is False


def test_qa_differs_by_production_kind(ctx):
    reg, _ = ctx
    report = {"duration": True, "motion": True, "audio": True}     # credits yok
    film_facts = qa_decision(reg.load("film-x"), report)
    series_facts = qa_decision(reg.load("dizi-y"), report)
    assert film_facts["required"] == ["duration", "motion", "audio", "credits"]
    assert film_facts["passed"] is False
    assert series_facts["passed"] is True
    assert series_facts["identity_verified"] is False, "kimlik doğrulanmadı"
    assert series_facts["verdict"] == "NEEDS_REVIEW"


def test_failed_task_does_not_break_other_production(ctx):
    reg, ledger = ctx
    other = _scene("dizi-y")
    with pytest.raises(ProductionError):
        route_task(reg.load("film-x"), other, other.shots[0], "render", ledger_root=ledger)
    good = route_task(reg.load("dizi-y"), _scene("dizi-y"), _scene("dizi-y").shots[0],
                      "scene", ledger_root=ledger)
    assert good["status"] == "PENDING"
    assert not (ledger / "film-x" / "tasks.jsonl").exists()


def test_ledger_is_append_only_evidence(ctx):
    reg, ledger = ctx
    film = reg.load("film-x")
    scene = _scene("film-x")
    first = route_task(film, scene, scene.shots[0], "scene", ledger_root=ledger)
    second = route_task(film, scene, scene.shots[0], "audio", ledger_root=ledger)
    rows = [json.loads(l) for l in (ledger / "film-x" / "tasks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2
    assert rows[0]["task_id"] == first["task_id"]
    assert rows[1]["task_id"] == second["task_id"] and rows[1]["stage"] == "audio"

