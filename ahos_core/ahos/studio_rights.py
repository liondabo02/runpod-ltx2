"""Read-only asset rights evidence audit. Never grants commercial permission.

A hash proves which files were inspected, not who owns intellectual-property
rights. Passing technical QA on this report is NOT publication clearance.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


MAX_FILE = 256 * 1024 * 1024


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audit_assets(assets: list[dict], out_dir: str | Path) -> dict:
    if not isinstance(assets, list) or not assets:
        raise ValueError("RIGHTS_ASSETS_REQUIRED")
    if len(assets) > 250:
        raise ValueError("RIGHTS_TOO_MANY_ASSETS")
    inspected = []
    used_paths = set()
    for item in assets:
        if not isinstance(item, dict):
            raise ValueError("RIGHTS_ASSET_SCHEMA_INVALID")
        value = item.get("path")
        if not isinstance(value, str) or not value:
            raise ValueError("RIGHTS_PATH_REQUIRED")
        path = Path(value).resolve(strict=True)
        if not path.is_file() or path.stat().st_size > MAX_FILE:
            raise ValueError("RIGHTS_ASSET_UNREADABLE_OR_TOO_LARGE")
        if str(path) in used_paths:
            raise ValueError("RIGHTS_DUPLICATE_ASSET")
        used_paths.add(str(path))
        proof_value = item.get("license_evidence_path")
        proof = None
        if proof_value:
            proof_path = Path(proof_value).resolve(strict=True)
            if not proof_path.is_file() or proof_path.stat().st_size > MAX_FILE:
                raise ValueError("RIGHTS_PROOF_INVALID")
            proof = {"path": str(proof_path), "sha256": digest(proof_path)}
        inspected.append({
            "path": str(path),
            "sha256": digest(path),
            "bytes": path.stat().st_size,
            "license_evidence": proof,
            # A local proof file is evidence for review, not a legal verdict.
            "status": "EVIDENCE_PRESENT_REQUIRES_HUMAN_REVIEW" if proof else "UNVERIFIED",
            "commercial_release_approved": False,
        })
    payload = {
        "schema": "rights-report/1",
        "assets": inspected,
        "release_permitted": False,
        "legal_review_required": True,
        "owner_approval": False,
        "note": "Hash/provenance audit only, no automatic licence verification",
    }
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    target = out / "rights-report.json"
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "engine": "studio_rights.audit_assets (local SHA-256 provenance only)",
        "kind": "rights",
        "video": None,
        "files": [str(target)],
        "facts": {"audited": len(inspected), "commercial_release_approved": False,
                  "legal_review_required": True},
    }
