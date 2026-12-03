"""Uçtan uca: iki bağımsız yapım, gerçek kuyruk, gerçek Rig2D render, TEST_ONLY kararı."""
from __future__ import annotations

import json

import pytest

from ahos.production_registry import ProductionError, ProductionRegistry
from ahos.scene_contract import Scene, Shot
from ahos.studio_executor import execute_task, run_production_tasks
from ahos.studio_queue import StudioQueue


@pytest.fixture()
def setup(tmp_path):
    reg = ProductionRegistry(tmp_path / "productions")
    reg.create("film-x", kind="film", title="X Filmi")
    reg.create("dizi-y", kind="series", title="Y Dizisi")
    reg.register_character("film-x", character_id="aden")
    reg.register_character("dizi-y", character_id="kaan")
    film = Scene("s1", "film-x", shots=[Shot("sh1", 2.0, action="walk",
                                             render_backend="rig2d-test")],
                 characters=["aden"], source="test-puppet")
    series = Scene("s1", "dizi-y", shots=[Shot("sh1", 2.0, action="wave",
                                               render_backend="rig2d-test")],
                   characters=["kaan"], source="test-puppet")
    return reg, film, series, tmp_path


def _report():
    return {"duration": True, "motion": True, "audio": True, "credits": True}


def test_end_to_end_two_productions_real_render(setup):
    reg, film_scene, series_scene, tmp_path = setup
    qroot, aroot = tmp_path / "queue", tmp_path / "artifacts"
    film = run_production_tasks(reg.load("film-x"), film_scene, queue_root=qroot,
                                artifacts_root=aroot, report=_report())
    series = run_production_tasks(reg.load("dizi-y"), series_scene, queue_root=qroot,
                                  artifacts_root=aroot, report=_report())
    assert film["executed"] and series["executed"]
    artifacts = film["executed"][0]["task"]["artifacts"]
    assert len(artifacts) == 8 and all(p.endswith(".png") for p in artifacts)
    assert film["executed"][0]["verdict"] == "TEST_ONLY"
    assert film["executed"][0]["commercial_ok"] is False
    film_state = json.loads((qroot / "film-x" / "state.json").read_text(encoding="utf-8"))
    series_state = json.loads((qroot / "dizi-y" / "state.json").read_text(encoding="utf-8"))
    assert set(film_state["tasks"]) == {"film-x:s1:sh1:animation"}
    assert set(series_state["tasks"]) == {"dizi-y:s1:sh1:animation"}
    assert all("film-x" in p for p in artifacts)


def test_missing_backend_is_blocked_not_completed(setup):
    reg, film_scene, _, tmp_path = setup
    film_scene.shots[0].render_backend = "gpu-comfyui-yok"
    result = run_production_tasks(reg.load("film-x"), film_scene, queue_root=tmp_path / "q",
                                  artifacts_root=tmp_path / "a", report=_report())
    assert result["executed"] == []
    assert result["blocked"][0]["reason"] == "RENDER_BACKEND_NOT_AVAILABLE"
    state = json.loads((tmp_path / "q" / "film-x" / "state.json").read_text(encoding="utf-8"))
    assert state["tasks"]["film-x:s1:sh1:animation"]["status"] == "BLOCKED_DEPENDENCY"


def test_idempotent_enqueue_and_no_double_execution(setup):
    _, _, _, tmp_path = setup
    queue = StudioQueue(tmp_path / "q")
    task = {"task_id": "film-x:s1:sh1:animation", "production": "film-x", "scene": "s1",
            "shot": "sh1", "stage": "animation", "status": "PENDING", "action": "walk",
            "render_backend": "rig2d-test", "source": "test-puppet"}
    assert queue.enqueue(task)["enqueued"] is True
    assert queue.enqueue(task)["enqueued"] is False
    assert queue.claim("film-x", "w1")["attempts"] == 1
    assert queue.claim("film-x", "w2") is None, "aynı görev ikinci kez verilmemeli"


def test_lease_expiry_allows_recovery(setup):
    _, _, _, tmp_path = setup
    queue = StudioQueue(tmp_path / "q", lease_seconds=10)
    queue.enqueue({"task_id": "t1", "production": "film-x", "stage": "animation",
                   "status": "PENDING"})
    assert queue.claim("film-x", "w1", now=100.0)["attempts"] == 1
    assert queue.claim("film-x", "w2", now=105.0) is None, "lease dolmadı"
    recovered = queue.claim("film-x", "w2", now=111.0)
    assert recovered["attempts"] == 2 and recovered["worker"] == "w2"


def test_retry_limit_and_completed_requires_artifacts(setup):
    _, _, _, tmp_path = setup
    queue = StudioQueue(tmp_path / "q", max_attempts=2)
    queue.enqueue({"task_id": "t1", "production": "film-x", "stage": "animation",
                   "status": "PENDING"})
    queue.claim("film-x", "w1")
    retried = queue.finish("film-x", "t1", status="FAILED", artifacts=[], reason="boom")
    assert retried["status"] == "PENDING", "retry hakkı kullanılmalı"
    queue.claim("film-x", "w1")
    failed = queue.finish("film-x", "t1", status="FAILED", artifacts=[], reason="boom")
    assert failed["status"] == "FAILED", "retry sınırı uygulanmalı"
    queue.enqueue({"task_id": "t2", "production": "film-x", "stage": "audio",
                   "status": "PENDING"})
    queue.claim("film-x", "w1")
    with pytest.raises(ProductionError, match="COMPLETED_WITHOUT_ARTIFACTS"):
        queue.finish("film-x", "t2", status="COMPLETED", artifacts=[])


def test_failure_in_one_production_does_not_touch_other(setup):
    reg, film_scene, series_scene, tmp_path = setup
    qroot, aroot = tmp_path / "q", tmp_path / "a"
    film_scene.shots[0].render_backend = "yok-backend"
    run_production_tasks(reg.load("film-x"), film_scene, queue_root=qroot,
                         artifacts_root=aroot, report=_report())
    series = run_production_tasks(reg.load("dizi-y"), series_scene, queue_root=qroot,
                                  artifacts_root=aroot, report=_report())
    assert series["executed"], "diğer yapım etkilenmemeli"
    state = json.loads((qroot / "dizi-y" / "state.json").read_text(encoding="utf-8"))
    assert state["tasks"]["dizi-y:s1:sh1:animation"]["status"] == "COMPLETED"


def test_unknown_backend_execute_raises(setup):
    _, _, _, tmp_path = setup
    with pytest.raises(ProductionError, match="BACKEND_NOT_AVAILABLE"):
        execute_task("3d-blender", character_id="aden", action_id="walk",
                     out_dir=tmp_path / "x")

