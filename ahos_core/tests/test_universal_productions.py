"""Çekirdek genelliği: üç tamamen farklı yapım (insan/hayvan/robot) + isim yasağı."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ahos.production_registry import ProductionRegistry
from ahos.scene_contract import Scene, Shot, route_task, validate_scene

CORE_MODULES = ["production_registry.py", "scene_contract.py", "studio_queue.py",
                "studio_executor.py", "rig2d.py", "rig_render.py", "studio_av.py"]
EXAMPLE_NAMES = ["aden", "kaan", "ayla", "bulut-bahcesi"]


def test_core_has_no_example_character_names():
    """Çekirdek kodda örnek karakter/yapım adı geçmemeli (kural ihlali = FAIL)."""
    root = Path(__file__).resolve().parents[1] / "ahos"
    offenders = {}
    for name in CORE_MODULES:
        text = (root / name).read_text(encoding="utf-8").lower()
        hits = [n for n in EXAMPLE_NAMES if re.search(r"\\b" + n + r"\\b", text)]
        if hits:
            offenders[name] = hits
    assert offenders == {}, f"çekirdekte örnek isim: {offenders}"


@pytest.fixture()
def three_productions(tmp_path):
    reg = ProductionRegistry(tmp_path / "productions")
    reg.create("film-insan", kind="film", title="Insan Filmi",
               style={"technique": "2d", "backend": "rig2d-test", "language": "tr",
                      "duration_min": 84, "characters_count": 3})
    reg.create("anim-hayvan", kind="film", title="Hayvan Animasyonu",
               style={"technique": "2d", "backend": "rig2d-test", "language": "en",
                      "duration_min": 22, "characters_count": 5})
    reg.create("dizi-robot", kind="series", title="Robot Bilimkurgu",
               style={"technique": "3d", "backend": "blender-3d", "language": "de",
                      "duration_min": 24, "characters_count": 2,
                      "seasons": [{"no": 1, "episodes": 10}]})
    return reg


def test_three_productions_are_isolated_and_config_driven(three_productions):
    reg = three_productions
    assert reg.load("film-insan").style["language"] == "tr"
    assert reg.load("anim-hayvan").style["language"] == "en"
    assert reg.load("dizi-robot").style["language"] == "de"
    assert reg.load("dizi-robot").kind == "series"
    assert reg.load("dizi-robot").style["seasons"][0]["episodes"] == 10


def test_character_kinds_and_routing_without_hardcoded_names(three_productions):
    reg = three_productions
    reg.register_character("film-insan", character_id="c1", appearance={"kind": "human"})
    reg.register_character("anim-hayvan", character_id="c1", appearance={"kind": "animal"})
    reg.register_character("dizi-robot", character_id="c1", appearance={"kind": "robot"})
    # aynı id iki yapımda çakışmıyor
    assert reg.load("film-insan").characters["c1"].appearance["kind"] == "human"
    assert reg.load("dizi-robot").characters["c1"].appearance["kind"] == "robot"

    human_scene = Scene("s1", "film-insan", shots=[Shot("sh1", 60.0, fps=24, action="idle",
                                                       render_backend="rig2d-test")],
                        characters=["c1"])
    robot_scene = Scene("s1", "dizi-robot", shots=[Shot("sh1", 1320.0, fps=24, action="idle",
                                                       render_backend="blender-3d")],
                        characters=["c1"])
    assert validate_scene(reg.load("film-insan"), human_scene)["duration_total"] == 60.0
    task = route_task(reg.load("film-insan"), human_scene, human_scene.shots[0], "render")
    assert task["status"] == "PENDING"
    blocked = route_task(reg.load("dizi-robot"), robot_scene, robot_scene.shots[0], "render")
    assert blocked["status"] == "BLOCKED_DEPENDENCY"
    assert blocked["blocked_reason"] == "BACKEND_UNSUPPORTED:blender-3d"


def test_scene_from_one_production_cannot_be_routed_to_other(three_productions):
    reg = three_productions
    reg.register_character("film-insan", character_id="c1")
    scene = Scene("s1", "anim-hayvan", shots=[Shot("sh1", 10.0, action="idle",
                                                   render_backend="rig2d-test")],
                  characters=["c1"])
    from ahos.production_registry import ProductionError
    with pytest.raises(ProductionError, match="SCENE_PRODUCTION_MISMATCH"):
        route_task(reg.load("film-insan"), scene, scene.shots[0], "scene")
