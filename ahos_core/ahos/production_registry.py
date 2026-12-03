"""Çoklu yapım kayıt defteri: Production → Project → Season/Episode → Scene → Shot → Character.

Tek bir diziye/kadroya bağımlılık yoktur. Karakterler yapım içinde **ad alanı**
(`production/character`) ile tutulur; aynı ad farklı yapımlarda çakışmaz.
Dizi ve film aynı şemaya zorlanmaz. Mevcut 16 karakterlik veri değiştirilmez.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = "production/1"
KINDS = {"series", "film"}


class ProductionError(RuntimeError):
    """Yapım/karakter sözleşmesi ihlali (fail-closed)."""


@dataclass
class Character:
    id: str
    canonical_sha256: str | None = None
    rig_id: str = "puppet2d.basic"
    controls: tuple[str, ...] = ()
    voice_profile: str | None = None
    appearance: dict = field(default_factory=dict)
    status: str = "PENDING_IDENTITY_REVIEW"

    def to_dict(self) -> dict:
        return {"id": self.id, "canonical_sha256": self.canonical_sha256,
                "rig_id": self.rig_id, "controls": list(self.controls),
                "voice_profile": self.voice_profile, "appearance": self.appearance,
                "status": self.status}


@dataclass
class Production:
    id: str
    kind: str
    title: str
    style: dict = field(default_factory=dict)
    characters: dict[str, Character] = field(default_factory=dict)
    structure: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"version": SCHEMA_VERSION, "id": self.id, "kind": self.kind,
                "title": self.title, "style": self.style, "structure": self.structure,
                "characters": {cid: ch.to_dict() for cid, ch in self.characters.items()}}


class ProductionRegistry:
    """Dosya tabanlı, yapım başına izole kayıt defteri."""

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def create(self, production_id: str, *, kind: str, title: str, style: dict | None = None,
               structure: dict | None = None) -> Production:
        if kind not in KINDS:
            raise ProductionError(f"PRODUCTION_BAD_KIND: {kind}")
        if not production_id.strip():
            raise ProductionError("PRODUCTION_ID_EMPTY")
        if (self.root / production_id / "production.json").exists():
            raise ProductionError(f"PRODUCTION_EXISTS: {production_id}")
        data = structure or ({"seasons": []} if kind == "series" else {"deliverables": []})
        production = Production(id=production_id, kind=kind, title=title,
                                style=dict(style or {}), structure=dict(data))
        self._write(production)
        return production

    def load(self, production_id: str) -> Production:
        path = self.root / production_id / "production.json"
        if not path.is_file():
            raise ProductionError(f"PRODUCTION_NOT_FOUND: {production_id}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        if raw.get("version") != SCHEMA_VERSION:
            raise ProductionError(f"PRODUCTION_VERSION_MISMATCH: {raw.get('version')}")
        if raw.get("kind") not in KINDS:
            raise ProductionError(f"PRODUCTION_BAD_KIND: {raw.get('kind')}")
        production = Production(id=raw["id"], kind=raw["kind"], title=raw.get("title", ""),
                                style=raw.get("style", {}), structure=raw.get("structure", {}))
        for cid, ch in (raw.get("characters") or {}).items():
            production.characters[cid] = Character(
                id=cid, canonical_sha256=ch.get("canonical_sha256"),
                rig_id=ch.get("rig_id", "puppet2d.basic"),
                controls=tuple(ch.get("controls", ())), voice_profile=ch.get("voice_profile"),
                appearance=dict(ch.get("appearance", {})),
                status=ch.get("status", "PENDING_IDENTITY_REVIEW"))
        return production

    def _write(self, production: Production) -> Path:
        target = self.root / production.id / "production.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(production.to_dict(), ensure_ascii=False, indent=2),
                          encoding="utf-8")
        return target

    # ---------------------------------------------------------------- karakterler
    def register_character(self, production_id: str, *, character_id: str,
                           canonical_sha256: str | None = None,
                           rig_id: str = "puppet2d.basic",
                           controls: tuple[str, ...] | list[str] = (),
                           voice_profile: str | None = None,
                           appearance: dict | None = None) -> Character:
        if not character_id.strip():
            raise ProductionError("CHARACTER_ID_EMPTY")
        production = self.load(production_id)
        if character_id in production.characters:
            raise ProductionError(f"CHARACTER_EXISTS: {production_id}/{character_id}")
        if canonical_sha256 is not None and len(canonical_sha256) != 64:
            raise ProductionError("CHARACTER_BAD_SHA256")
        character = Character(id=character_id, canonical_sha256=canonical_sha256,
                              rig_id=rig_id, controls=tuple(controls),
                              voice_profile=voice_profile,
                              appearance=dict(appearance or {}))
        production.characters[character_id] = character
        self._write(production)
        return character

    def resolve(self, reference: str) -> tuple[Production, Character]:
        """`yapim/karakter` çözer; ad alanı yoksa veya bulunamazsa fail-closed."""
        if "/" not in reference:
            raise ProductionError(f"CHARACTER_REF_NOT_NAMESPACED: {reference}")
        production_id, character_id = reference.split("/", 1)
        production = self.load(production_id)
        character = production.characters.get(character_id)
        if character is None:
            raise ProductionError(f"CHARACTER_NOT_FOUND: {reference}")
        return production, character

    def verify_identity(self, reference: str, *, payload: bytes) -> dict:
        """Kimliği **yalnız kendi yapımının** kanonik hash'i ile doğrular."""
        production, character = self.resolve(reference)
        if not character.canonical_sha256:
            return {"status": "PENDING_IDENTITY_REVIEW", "reason": "CANONICAL_REF_MISSING",
                    "production": production.id, "character": character.id}
        digest = hashlib.sha256(payload).hexdigest()
        if digest != character.canonical_sha256:
            return {"status": "IDENTITY_MISMATCH", "reason": "CROSS_PRODUCTION_OR_WRONG_ASSET",
                    "production": production.id, "character": character.id}
        return {"status": "IDENTITY_VERIFIED", "reason": "HASH_MATCH",
                "production": production.id, "character": character.id}


# --------------------------------------------------- rig / eylem uyumluluğu
def check_action_compatibility(rig, action) -> dict:
    """Eylemin tüm kanalları rig'de var mı? Yoksa açık uyumsuzluk raporu (fail-closed)."""
    channels: set[str] = set()
    for key in action.keys:
        channels.update(key.values)
    missing = sorted(ch for ch in channels if ch not in rig.controls)
    facts = {"action": action.id, "rig_id": rig.rig_id, "character": rig.character_id,
             "channels": sorted(channels), "missing": missing}
    facts["compatible"] = not missing
    if missing:
        raise ProductionError(
            f"RIG_ACTION_INCOMPATIBLE: {facts['action']} -> {rig.rig_id} eksik={missing}")
    return facts


def delivery_profile(production: Production) -> dict:
    """Yapım türüne göre teslim profili (dizi bölümü ≠ film)."""
    if production.kind == "series":
        return {"kind": "series", "unit": "episode", "seasons": production.structure.get("seasons", []),
                "qa": ["duration", "motion", "audio"]}
    return {"kind": "film", "unit": "feature", "deliverables": production.structure.get("deliverables", []),
            "qa": ["duration", "motion", "audio", "credits"]}

