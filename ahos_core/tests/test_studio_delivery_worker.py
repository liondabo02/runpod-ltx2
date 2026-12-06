"""Offline delivery job: real MP4 -> staging archive -> independent domain QA."""
from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from ahos import studio_executor as SE
from ahos import studio_workforce as W
from ahos import holding_studio_bridge as H
from ahos import central_bridge as B


@pytest.fixture
def technical_video(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe required")
    frames = SE.execute_task(
        "rig2d-test", character_id="test-only", action_id="walk",
        out_dir=tmp_path / "sourceframes", frames=12)
    path = tmp_path / "source.mp4"
    SE.make_video(frames["files"], path, fps=12)
    return path


def test_distribution_worker_real_claim_qa_and_unapproved_package(tmp_path, technical_video):
    db = tmp_path / "missions.db"
    out = tmp_path / "delivery"
    record = W.run_worker_task(
        db, worker_id="distribution", production_id="p-stage",
        scene_id="scene", shot_id="shot", stage="delivery",
        objective="stage technical media only", out_dir=out,
        character_id="test", params={"source_video": str(technical_video),
          "source_sha256": hashlib.sha256(technical_video.read_bytes()).hexdigest()},
    )
    assert record["status"] == "COMPLETED", record
    assert record["evidence_ok"] is True
    assert record["qa_claim"]["lead_valid"] is True
    assert B.read_state(B.open_queue(db), record["mission_id"])["status"] == "COMPLETED"
    manifest = json.loads((out / "delivery-manifest.json").read_text(encoding="utf-8"))
    assert manifest["staging_only"] is True
    assert manifest["publication_performed"] is False
    assert manifest["commercial_release_approved"] is False
    assert manifest["rights_status"] == "UNVERIFIED"
    with zipfile.ZipFile(out / "delivery-staging.zip") as archive:
        assert sorted(archive.namelist()) == ["delivery-manifest.json", "episode.mp4"]
        assert hashlib.sha256(archive.read("episode.mp4")).hexdigest() == manifest["source_sha256"]
    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    names = {check["name"] for check in evidence["checks"] if check["ok"]}
    assert {"media_sha256_matches", "video_decodable", "staging_only"} <= names


def test_distribution_tampered_source_hash_rejected(tmp_path, technical_video):
    db = tmp_path / "missions.db"
    record = W.run_worker_task(
        db, worker_id="distribution", production_id="p-bad",
        scene_id="scene", shot_id="shot", stage="delivery",
        objective="reject source hash mismatch", out_dir=tmp_path / "out",
        character_id="test",
        params={"source_video": str(technical_video), "source_sha256": "0" * 64},
    )
    assert record["status"] != "COMPLETED"
    assert record["evidence_ok"] is False


def test_holding_animation_render_delivery_multistep(tmp_path):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe required")
    root = tmp_path / "out"
    result = H.run_holding_studio_mission(
        db_path=tmp_path / "jobs.db", output_root=root,
        mission_id="holding-package", production_id="p-package",
        steps=(
            H.StudioStep("animate", "animation", "scene", "s1", "animation",
                         "make 12 frames", frames=12, fps=12),
            H.StudioStep("render", "render", "scene", "s2", "render",
                         "encode frames", frames=12, fps=12,
                         depends_on=("animate",)),
            H.StudioStep("package", "distribution", "scene", "s3", "delivery",
                         "stage verified video", depends_on=("render",)),
        ),
    )
    assert result["status"] == "completed", result
    assert [s["worker_id"] for s in result["steps"]] == [
        "studio-animation-01", "studio-render-01", "studio-distribution-01"]
    assert all(s["qa_worker_id"] == "qa-01" for s in result["steps"])
    assert (root / "package" / "delivery-staging.zip").stat().st_size > 1024
    assert result["memory_errors"] == []


def test_delivery_domain_qa_detects_manipulated_archive(tmp_path, technical_video):
    from ahos import qa_worker
    production = W._run_distribution(
        character_id="test", action_id="walk", out_dir=tmp_path / "delivery",
        frames=12, fps=12, params={"source_video": str(technical_video)},
    )
    archive = Path(production["files"][1])
    assert all(x["ok"] for x in qa_worker._delivery_checks(production["files"]))
    with zipfile.ZipFile(archive, "w") as payload:
        payload.writestr("../malicious.txt", b"no")
    checks = qa_worker._delivery_checks(production["files"])
    assert any(not item["ok"] for item in checks)
