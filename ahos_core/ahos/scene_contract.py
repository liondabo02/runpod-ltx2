"""Sürümlü sahne/çekim sözleşmesi + yapım izolasyonlu görev yönlendirme.

* Sahne/çekim yalnız **kendi yapımının** karakter/asset'lerine referans verebilir.
* Uygulanmamış motor için görev `BLOCKED_DEPENDENCY` (sahte başarı yok).
* Test puppet çıktısı ticari teslim sayılmaz (`commercial_ok=False`).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from .production_registry import Production, ProductionError, delivery_profile

SCENE_SCHEMA = "scene/1"
STAGES = ("scene", "animation", "audio", "render")

# Gerçekten çalışan backend'ler (CPU). Liste koda gömülü örnek karakter içermez;
# yeteneği olmayan teknik (3D, gerçekçi render) BLOCKED_DEPENDENCY döner.
KNOWN_BACKENDS = {"rig2d-test"}



@dataclass
class Shot:
    id: str
    duration_s: float
    fps: int = 24
    action: str | None = None
    camera: dict = field(default_factory=dict)
    audio_ref: str | None = None
    render_backend: str | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "duration_s": self.duration_s, "fps": self.fps,
                "action": self.action, "camera": self.camera, "audio_ref": self.audio_ref,
                "render_backend": self.render_backend}


@dataclass
class Scene:
    id: str
    production_id: str
    shots: list[Shot] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    assets: dict[str, str] = field(default_factory=dict)   # asset_id -> sha256
    qa_status: str = "PENDING"
    delivery_status: str = "PENDING"
    source: str = "commercial"                              # commercial | test-puppet

    def to_dict(self) -> dict:
        return {"version": SCENE_SCHEMA, "id": self.id, "production_id": self.production_id,
                "shots": [s.to_dict() for s in self.shots], "characters": self.characters,
                "assets": self.assets, "qa_status": self.qa_status,
                "delivery_status": self.delivery_status, "source": self.source}


def validate_scene(production: Production, scene: Scene, *,
                   asset_bytes: dict[str, bytes] | None = None) -> dict:
    """Sahneyi doğrular; ihlallerde açık kodlu `ProductionError`."""
    if scene.production_id != production.id:
        raise ProductionError(f"SCENE_PRODUCTION_MISMATCH: {scene.production_id} != {production.id}")
    if not scene.shots:
        raise ProductionError("SCENE_NO_SHOTS")
    for shot in scene.shots:
        if shot.duration_s <= 0 or shot.fps <= 0:
            raise ProductionError(f"SHOT_BAD_TIMING: {shot.id}")
    for character_id in scene.characters:
        if character_id not in production.characters:
            raise ProductionError(f"SCENE_CHARACTER_NOT_IN_PRODUCTION: {production.id}/{character_id}")
    for asset_id, digest in scene.assets.items():
        if len(digest) != 64:
            raise ProductionError(f"ASSET_BAD_HASH: {asset_id}")
        if asset_bytes and asset_id in asset_bytes:
            actual = hashlib.sha256(asset_bytes[asset_id]).hexdigest()
            if actual != digest:
                raise ProductionError(f"ASSET_HASH_MISMATCH: {asset_id}")
    return {"scene": scene.id, "production": production.id, "kind": production.kind,
            "shots": len(scene.shots),
            "duration_total": round(sum(s.duration_s for s in scene.shots), 3),
            "characters": list(scene.characters), "assets": sorted(scene.assets),
            "source": scene.source}


def route_task(production: Production, scene: Scene, shot: Shot, stage: str,
               *, ledger_root: str | Path | None = None) -> dict:
    """Yapım izolasyonlu görev kaydı üretir ve kalıcı ledger'a yazar."""
    if stage not in STAGES:
        raise ProductionError(f"STAGE_UNKNOWN: {stage}")
    if scene.production_id != production.id:
        raise ProductionError(f"ROUTE_SCENE_PRODUCTION_MISMATCH: {scene.production_id}")
    task = {
        "task_id": f"{production.id}:{scene.id}:{shot.id}:{stage}",
        "production": production.id, "kind": production.kind,
        "scene": scene.id, "shot": shot.id, "stage": stage,
        "duration_s": shot.duration_s, "fps": shot.fps,
        "characters": list(scene.characters), "assets": sorted(scene.assets),
        "action": shot.action, "camera": shot.camera, "audio_ref": shot.audio_ref,
        "render_backend": shot.render_backend, "source": scene.source, "status": "PENDING",
    }
    blocker = None
    if stage == "render" and not shot.render_backend:
        blocker = "RENDER_PROVIDER_MISSING"
    elif stage == "render" and shot.render_backend not in KNOWN_BACKENDS:
        blocker = f"BACKEND_UNSUPPORTED:{shot.render_backend}"
    elif stage == "animation" and shot.action is None:
        blocker = "ACTION_MISSING"
    elif stage == "audio" and not shot.audio_ref:
        blocker = "AUDIO_REF_MISSING"
    if blocker:
        task["status"] = "BLOCKED_DEPENDENCY"
        task["blocked_reason"] = blocker
    if ledger_root:
        target = Path(ledger_root) / production.id / "tasks.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(task, ensure_ascii=False) + "\n")
    return task


def qa_decision(production: Production, report: dict) -> dict:
    """Yapım türüne göre QA kararı; kimlik doğrulanmadan ticari onay yok."""
    profile = delivery_profile(production)
    required = list(profile["qa"])
    checks = {name: bool(report.get(name, False)) for name in required}
    facts = {"production": production.id, "kind": production.kind, "required": required,
             "checks": checks, "source": report.get("source", "commercial")}
    facts["passed"] = all(checks.values())
    identity_ok = bool(production.characters) and all(
        ch.status == "IDENTITY_VERIFIED" for ch in production.characters.values())
    facts["identity_verified"] = identity_ok
    facts["commercial_ok"] = bool(facts["passed"] and identity_ok
                                  and facts["source"] != "test-puppet")
    if facts["source"] == "test-puppet":
        facts["verdict"] = "TEST_ONLY"
    else:
        facts["verdict"] = "APPROVED" if facts["commercial_ok"] else "NEEDS_REVIEW"
    return facts
