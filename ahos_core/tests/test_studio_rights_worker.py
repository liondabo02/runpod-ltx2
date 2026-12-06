"""Independent evidence-only rights worker. Technical PASS never equals legal clearance."""
import json

import pytest

from ahos import studio_rights, qa_worker, studio_workforce as W
from ahos import central_bridge as B
from ahos import holding_studio_bridge as H


def _assets(tmp_path):
    source = tmp_path / "asset.png"
    source.write_bytes(b"synthetic test asset, not a licensed commercial image")
    proof = tmp_path / "evidence.txt"
    proof.write_text("Test-only provenance note; NOT a licence.", encoding="utf-8")
    return source, proof


def test_rights_audit_unverified_without_proof(tmp_path):
    source, _ = _assets(tmp_path)
    product = studio_rights.audit_assets([{"path": str(source)}], tmp_path / "audit")
    report = json.loads((tmp_path / "audit" / "rights-report.json").read_text(encoding="utf-8"))
    assert report["release_permitted"] is False
    assert report["legal_review_required"] is True
    assert report["assets"][0]["status"] == "UNVERIFIED"
    assert all(c["ok"] for c in qa_worker._rights_checks(product["files"]))


def test_rights_qa_rejects_source_or_proof_tampering(tmp_path):
    source, proof = _assets(tmp_path)
    product = studio_rights.audit_assets(
        [{"path": str(source), "license_evidence_path": str(proof)}],
        tmp_path / "audit",
    )
    assert all(c["ok"] for c in qa_worker._rights_checks(product["files"]))
    source.write_bytes(b"tampered")
    assert not all(c["ok"] for c in qa_worker._rights_checks(product["files"]))
    source.write_bytes(b"synthetic test asset, not a licensed commercial image")
    proof.write_text("changed proof", encoding="utf-8")
    assert not all(c["ok"] for c in qa_worker._rights_checks(product["files"]))


def test_rights_qa_rejects_forged_approval(tmp_path):
    source, _ = _assets(tmp_path)
    result = studio_rights.audit_assets([{"path": str(source)}], tmp_path / "audit")
    path = tmp_path / "audit" / "rights-report.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["release_permitted"] = True
    payload["owner_approval"] = True
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert "no_automatic_clearance" in {c["name"] for c in qa_worker._rights_checks(result["files"])
                                       if not c["ok"]}


def test_security_worker_claims_completes_audit_not_rights(tmp_path):
    source, proof = _assets(tmp_path)
    db = tmp_path / "queue.sqlite"
    result = W.run_worker_task(
        db, worker_id="security", production_id="rights-prod",
        scene_id="scene", shot_id="shot", stage="rights", objective="audit sources",
        out_dir=tmp_path / "out", character_id="none",
        params={"assets": [{"path": str(source), "license_evidence_path": str(proof)}]},
    )
    assert result["status"] == "COMPLETED", result
    assert result["evidence_ok"] is True
    assert result["qa_claim"]["lead_valid"] is True
    assert B.read_state(B.open_queue(db), result["mission_id"])["status"] == "COMPLETED"
    report = json.loads((tmp_path / "out" / "rights-report.json").read_text(encoding="utf-8"))
    assert report["release_permitted"] is False
    assert report["owner_approval"] is False


def test_holding_security_audit_reuses_existing_manager(tmp_path):
    source, _ = _assets(tmp_path)
    result = H.run_holding_studio_mission(
        db_path=tmp_path / "q.sqlite", output_root=tmp_path / "out",
        mission_id="holding-rights", production_id="rights-prod",
        steps=(H.StudioStep(
            "audit", "security", "scene", "shot", "rights",
            "inspect asset provenance",
            params={"assets": [{"path": str(source)}]},
        ),),
    )
    assert result["status"] == "completed", result
    assert result["steps"][0]["worker_id"] == "studio-rights-01"
    assert result["steps"][0]["qa_worker_id"] == "qa-01"


def test_rights_missing_assets_fail_closed(tmp_path):
    db = tmp_path / "q.sqlite"
    result = W.run_worker_task(
        db, worker_id="security", production_id="rights-missing",
        scene_id="scene", shot_id="shot", stage="rights",
        objective="do not approve missing sources",
        out_dir=tmp_path / "out", character_id="none",
        params={"assets": []},
    )
    assert result["status"] != "COMPLETED"
    assert result["evidence_ok"] is False
