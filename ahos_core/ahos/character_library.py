"""Kalıcı karakter kütüphanesi — mevcut `ProductionRegistry` üzerine kurulu.

Yeni bir kayıt defteri/kuyruk değildir: yapım ad alanı (`production/character`),
kanonik hash doğrulaması ve fail-closed davranış mevcut registry'den gelir.
Kütüphane ek olarak: sürüm zinciri, bölüm durumları (state) ve süreklilik izi.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from . import production_registry as PR
from .character_contract import (
    CharacterContractError,
    CharacterContinuity,
    CharacterIdentity,
    CharacterRecord,
    CharacterState,
    UniverseBible,
    sha256_bytes,
    validate_record,
)

RECALL_SCHEMA = "ahos.character-recall.v1"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class CharacterLibrary:
    """Yapım → karakter kayıtları; kimlik sabit, durum geçici."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.registry = PR.ProductionRegistry(self.root)

    # ------------------------------------------------------------------ yapım
    def ensure_production(self, bible: UniverseBible, *, kind: str = "series",
                          title: str | None = None) -> PR.Production:
        check = bible.validate()
        if not check["ok"]:
            raise CharacterContractError("BIBLE_INVALID: " + "; ".join(check["problems"]))
        try:
            return self.registry.load(bible.universe_id)
        except PR.ProductionError:
            return self.registry.create(bible.universe_id, kind=kind,
                                        title=title or bible.title,
                                        style={"universe": bible.to_dict()})

    # ------------------------------------------------------------------ yollar
    def _character_dir(self, production_id: str, character_id: str) -> Path:
        return self.root / "characters" / production_id / character_id

    def record_path(self, production_id: str, character_id: str) -> Path:
        return self._character_dir(production_id, character_id) / "record.json"

    def states_path(self, production_id: str, character_id: str) -> Path:
        return self._character_dir(production_id, character_id) / "states.jsonl"

    def _read_json(self, path: Path) -> dict | None:
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            return None

    def _read_states(self, production_id: str, character_id: str) -> list[dict]:
        path = self.states_path(production_id, character_id)
        if not path.is_file():
            return []
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
        return rows

    # ------------------------------------------------------------------ kaydet
    def save(self, record: CharacterRecord, *, bible: UniverseBible,
             kind: str = "series") -> dict:
        """Tam CharacterRecord (üretim modu). Sözleşme geçmezse **yazmaz**."""
        check = validate_record(record, bible)
        if not check["ok"]:
            raise CharacterContractError("RECORD_INVALID: " + "; ".join(check["problems"]))
        production = self.ensure_production(bible, kind=kind)
        character_id = record.identity.character_id
        canon = record.identity.canonical_record_sha256 or record.appearance.asset_sha256()
        existing = production.characters.get(character_id)
        if existing is None:
            self.registry.register_character(
                bible.universe_id, character_id=character_id, canonical_sha256=canon,
                rig_id=record.rig.rig_id, controls=record.rig.bones,
                voice_profile=record.voice.voice_profile_id,
                appearance={"asset_sha256": record.appearance.asset_sha256(),
                            "model_version": record.appearance.model_version})
        elif existing.canonical_sha256 and existing.canonical_sha256 != canon:
            raise CharacterContractError(
                f"IDENTITY_DRIFT: {bible.universe_id}/{character_id} canonical hash değişti")

        path = self.record_path(bible.universe_id, character_id)
        previous = self._read_json(path) or {}
        prior = (previous.get("identity") or {}).get("fingerprint")
        if prior and prior != record.identity.fingerprint():
            raise CharacterContractError(
                f"IDENTITY_DRIFT: {bible.universe_id}/{character_id} fingerprint değişti")
        versions = [dict(row) for row in
                    ((previous.get("continuity") or {}).get("versions") or [])]
        asset = record.appearance.asset_sha256()
        if not versions or versions[-1].get("appearance_sha256") != asset:
            versions.append({"version": len(versions) + 1, "appearance_sha256": asset,
                             "model_version": record.appearance.model_version,
                             "outfit": record.appearance.outfit, "saved_at": _now()})
        episodes = sorted({str(row.get("episode")) for row in
                           self._read_states(bible.universe_id, character_id)
                           if row.get("episode")})
        continuity = CharacterContinuity(
            identity_fingerprint=record.identity.fingerprint(),
            versions=tuple(versions),
            last_episode=episodes[-1] if episodes else None, episodes=tuple(episodes))
        payload = dict(record.to_dict(), mode="produce", status="READY",
                       continuity=continuity.to_dict(), saved_at=_now())
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "READY", "universe_id": bible.universe_id,
                "character_id": character_id, "record": str(path),
                "identity_fingerprint": record.identity.fingerprint(),
                "asset_sha256": asset, "versions": len(versions)}

    def register_recall(self, *, bible: UniverseBible, character_id: str,
                        display_name: str, species_type: str,
                        canon_record_path: str | Path,
                        canonical_ref_path: str | Path | None = None) -> dict:
        """Mevcut kanonik kaydı **kopyalamadan** geri çağrılabilir hale getirir."""
        canon_bytes = Path(canon_record_path).read_bytes()
        canon_sha = sha256_bytes(canon_bytes)
        ref_sha = (sha256_bytes(Path(canonical_ref_path).read_bytes())
                   if canonical_ref_path else None)
        identity = CharacterIdentity(
            universe_id=bible.universe_id, character_id=character_id,
            display_name=display_name, species_type=species_type,
            canonical_record_sha256=canon_sha, canonical_ref_sha256=ref_sha,
            created_at=_now())
        production = self.ensure_production(bible)
        if character_id not in production.characters:
            self.registry.register_character(
                bible.universe_id, character_id=character_id, canonical_sha256=canon_sha,
                appearance={"source": "canon-recall", "canon_sha256": canon_sha})
        files = {"character.json": canon_sha}
        if ref_sha:
            files["canonical-reference.png"] = ref_sha
        payload = {"schema": RECALL_SCHEMA, "mode": "recall",
                   "status": "RECALL_ONLY",
                   "identity": identity.to_dict(),
                   "appearance": {"files": files,
                                  "canonical_record_sha256": canon_sha,
                                  "canonical_ref_sha256": ref_sha},
                   "capabilities": {"rig": False, "performance": False, "voice": False},
                   "continuity": CharacterContinuity(
                       identity_fingerprint=identity.fingerprint()).to_dict(),
                   "saved_at": _now()}
        path = self.record_path(bible.universe_id, character_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "RECALL_ONLY", "character_id": character_id,
                "record": str(path), "identity_fingerprint": identity.fingerprint()}

    # ------------------------------------------------------------------ geri çağır
    def recall(self, production_id: str, character_id: str) -> dict:
        record = self._read_json(self.record_path(production_id, character_id))
        if record is None:
            raise CharacterContractError(
                f"CHARACTER_NOT_RECALLED: {production_id}/{character_id}")
        production = self.registry.load(production_id)
        character = production.characters.get(character_id)
        if character is None:
            raise CharacterContractError(
                f"CHARACTER_NOT_IN_REGISTRY: {production_id}/{character_id}")
        identity = record.get("identity") or {}
        if identity.get("universe_id") != production_id:
            raise CharacterContractError("RECORD_UNIVERSE_MISMATCH")
        appearance = record.get("appearance") or {}
        return {"production_id": production_id, "character_id": character_id,
                "mode": record.get("mode"), "status": record.get("status"),
                "identity_fingerprint": identity.get("fingerprint"),
                "canonical_record_sha256": identity.get("canonical_record_sha256"),
                "registry_canonical_sha256": character.canonical_sha256,
                "appearance_sha256": appearance.get("asset_sha256")
                or appearance.get("canonical_record_sha256"),
                "record": record}

    def list_characters(self, production_id: str) -> list[str]:
        folder = self.root / "characters" / production_id
        if not folder.is_dir():
            return []
        return sorted(path.name for path in folder.iterdir() if path.is_dir())

    def _all_records(self, production_id: str) -> dict[str, dict]:
        rows = {}
        for character_id in self.list_characters(production_id):
            record = self._read_json(self.record_path(production_id, character_id))
            if record:
                rows[character_id] = record
        return rows

    # ------------------------------------------------------------------ durum
    def add_state(self, production_id: str, character_id: str, state: CharacterState,
                  *, appearance=None) -> dict:
        """Bölüm/sahne durumu ekler; kimlik alanı taşıyamaz, izi bozamaz."""
        check = state.validate()
        if not check["ok"]:
            raise CharacterContractError("STATE_INVALID: " + "; ".join(check["problems"]))
        record = self.recall(production_id, character_id)["record"]
        fingerprint = (record.get("identity") or {}).get("fingerprint")
        row = {"episode": state.episode, "scene": state.scene,
               "outfit": state.outfit_override
               or (record.get("appearance") or {}).get("outfit"),
               "emotion": state.emotion, "pose": state.pose,
               "props": list(state.props), "injuries": list(state.injuries),
               "identity_fingerprint": fingerprint,
               "appearance_sha256": appearance.asset_sha256() if appearance else None,
               "recorded_at": _now()}
        path = self.states_path(production_id, character_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row

    def continuity(self, production_id: str, character_id: str) -> dict:
        record = self.recall(production_id, character_id)["record"]
        fingerprint = (record.get("identity") or {}).get("fingerprint")
        rows = self._read_states(production_id, character_id)
        drift = [row for row in rows
                 if row.get("identity_fingerprint") != fingerprint]
        episodes = sorted({str(row.get("episode")) for row in rows if row.get("episode")},
                          key=_episode_key)
        versions = (record.get("continuity") or {}).get("versions") or []
        return {"production_id": production_id, "character_id": character_id,
                "verdict": "DRIFT" if drift else "CONSISTENT",
                "identity_fingerprint": fingerprint, "episodes": episodes,
                "state_rows": len(rows), "drift_rows": len(drift),
                "versions": versions,
                "outfits": sorted({str(row.get("outfit")) for row in rows
                                   if row.get("outfit")})}

    # ------------------------------------------------------------------ takas
    def verify_appearance(self, production_id: str, character_id: str,
                          payload: bytes) -> dict:
        """Yüklenen görsel, **bu** karakterin mi? Başka karakterinse SWAP_DETECTED."""
        digest = sha256_bytes(payload)
        record = self.recall(production_id, character_id)["record"]
        mine = set(((record.get("appearance") or {}).get("files") or {}).values())
        render = (record.get("appearance") or {}).get("identity_render_sha256")
        if render:
            mine.add(render)
        base = {"production_id": production_id, "character_id": character_id,
                "digest": digest}
        if digest in mine:
            return dict(base, status="IDENTITY_VERIFIED", reason="HASH_MATCH")
        for other_id, other in self._all_records(production_id).items():
            if other_id == character_id:
                continue
            files = set(((other.get("appearance") or {}).get("files") or {}).values())
            if digest in files:
                return dict(base, status="SWAP_DETECTED", other_character=other_id,
                            reason="ASSET_BELONGS_TO_OTHER_CHARACTER")
        return dict(base, status="IDENTITY_MISMATCH", reason="UNKNOWN_ASSET")

    def assert_not_swapped(self, production_id: str, character_id: str,
                           payload: bytes) -> dict:
        result = self.verify_appearance(production_id, character_id, payload)
        if result["status"] == "SWAP_DETECTED":
            raise CharacterContractError(
                "ASSET_BELONGS_TO_OTHER_CHARACTER: "
                f"{production_id}/{result.get('other_character')}")
        return result


def _episode_key(episode: str) -> tuple:
    digits = "".join(ch for ch in str(episode) if ch.isdigit())
    return (int(digits) if digits else 0, str(episode))

