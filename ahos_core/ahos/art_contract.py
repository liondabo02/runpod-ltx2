"""Evrensel görsel sanat sözleşmeleri (yapım-bağımsız) + kalıcı sanat kütüphanesi.

Hiçbir modül belirli bir karaktere/çizgi filme bağlı değildir. Kimlik (karakter,
stil imzası) ile geçici görünüm (kıyafet, ifade) ayrı tutulur; stil imzası bir
yapımdan diğerine taşınamaz.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

ART_SCHEMA = "ahos.art-bible.v1"
MANIFEST_VERSION = "layers/1"
LICENSES_OK = frozenset({"OWNER_IP", "LICENSED", "PUBLIC_DOMAIN", "CC0", "GENERATED_LOCAL"})
REQUIRED_LAYER_CONTROLS = ("head", "torso", "mouth")
IDENTITY_LOCKED_CONTROLS = frozenset({"head", "eye.blink.L", "eye.blink.R"})
RIG_SHAPE_KEYS = ("blink.L", "blink.R", "smile", "mouth_open", "brow_up")
ASPECTS = ("16:9", "9:16")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class ArtContractError(ValueError):
    """Sanat sözleşmesi ihlali (fail-closed)."""


@dataclass(frozen=True)
class StyleReference:
    image: str
    sha256: str
    provider: str = "owner"
    license_status: str = "OWNER_IP"
    notes: str = ""

    def to_dict(self) -> dict:
        return {"image": self.image, "sha256": self.sha256, "provider": self.provider,
                "license_status": self.license_status, "notes": self.notes}


@dataclass(frozen=True)
class ProductionVisualBible:
    """Yapımın görsel dünyası: stil imzası buradan türetilir."""
    production_id: str
    title: str
    style_tokens: tuple[str, ...]
    palette: tuple[str, ...]
    line_style: str
    shading: str
    aspect_ratios: tuple[str, ...] = ASPECTS
    reference: StyleReference | None = None
    license_policy: str = "OWNER_IP"
    schema: str = ART_SCHEMA

    def style_signature(self) -> str:
        payload = {"style_tokens": sorted(self.style_tokens), "palette": list(self.palette),
                   "line_style": self.line_style, "shading": self.shading}
        return sha256_bytes(canonical_json(payload).encode("utf-8"))

    def validate(self) -> dict:
        problems: list[str] = []
        if self.schema != ART_SCHEMA:
            problems.append(f"ART_SCHEMA_MISMATCH:{self.schema}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,40}", self.production_id or ""):
            problems.append(f"PRODUCTION_ID_INVALID:{self.production_id}")
        if len(self.style_tokens) < 3:
            problems.append(f"STYLE_TOKENS_TOO_FEW:{len(self.style_tokens)}")
        if len(self.palette) < 3:
            problems.append(f"PALETTE_TOO_SMALL:{len(self.palette)}")
        for name in ("line_style", "shading"):
            if not str(getattr(self, name) or "").strip():
                problems.append(f"{name.upper()}_MISSING")
        unknown = [aspect for aspect in self.aspect_ratios if aspect not in ASPECTS]
        if unknown:
            problems.append("ASPECT_UNSUPPORTED:" + ",".join(unknown))
        if self.license_policy not in LICENSES_OK:
            problems.append(f"LICENSE_POLICY_INVALID:{self.license_policy}")
        if self.reference is not None:
            if len(self.reference.sha256) != 64:
                problems.append("STYLE_REFERENCE_SHA_INVALID")
            if self.reference.license_status not in LICENSES_OK:
                problems.append("STYLE_REFERENCE_LICENSE_INVALID")
        return {"ok": not problems, "problems": problems,
                "style_signature": self.style_signature()}

    def to_dict(self) -> dict:
        return {"schema": self.schema, "production_id": self.production_id,
                "title": self.title, "style_tokens": list(self.style_tokens),
                "palette": list(self.palette), "line_style": self.line_style,
                "shading": self.shading, "aspect_ratios": list(self.aspect_ratios),
                "reference": self.reference.to_dict() if self.reference else None,
                "license_policy": self.license_policy,
                "style_signature": self.style_signature()}


@dataclass(frozen=True)
class CharacterArtBible:
    production_id: str
    character_id: str
    character_type: str
    silhouette: str
    proportions: dict
    face_anchors: dict
    hair: str
    default_outfit: str
    palette: tuple[str, ...]
    style_signature: str
    requires_layers: tuple[str, ...] = REQUIRED_LAYER_CONTROLS

    def validate(self, bible: ProductionVisualBible) -> dict:
        problems: list[str] = []
        if self.production_id != bible.production_id:
            problems.append(f"CHARACTER_PRODUCTION_MISMATCH:{self.production_id}")
        if self.style_signature != bible.style_signature():
            problems.append("CHARACTER_STYLE_SIGNATURE_MISMATCH")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", self.character_id or ""):
            problems.append(f"CHARACTER_ID_INVALID:{self.character_id}")
        for key in ("head_ratio", "limb_style"):
            if key not in self.proportions:
                problems.append(f"PROPORTIONS_MISSING:{key}")
        for key in ("eye_y", "mouth_y"):
            if key not in self.face_anchors:
                problems.append(f"FACE_ANCHOR_MISSING:{key}")
        missing = [control for control in REQUIRED_LAYER_CONTROLS
                   if control not in self.requires_layers]
        if missing:
            problems.append("REQUIRED_LAYERS_MISSING:" + ",".join(missing))
        if not str(self.hair or "").strip():
            problems.append("HAIR_DESCRIPTION_MISSING")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.character-art-bible.v1",
                "production_id": self.production_id,
                "character_id": self.character_id,
                "character_type": self.character_type, "silhouette": self.silhouette,
                "proportions": dict(self.proportions),
                "face_anchors": dict(self.face_anchors), "hair": self.hair,
                "default_outfit": self.default_outfit, "palette": list(self.palette),
                "style_signature": self.style_signature,
                "requires_layers": list(self.requires_layers)}


@dataclass(frozen=True)
class EnvironmentArtBible:
    production_id: str
    location_id: str
    description: str
    time_of_day: str
    palette: tuple[str, ...]
    style_signature: str
    props: tuple[str, ...] = ()

    def validate(self, bible: ProductionVisualBible) -> dict:
        problems: list[str] = []
        if self.production_id != bible.production_id:
            problems.append("ENVIRONMENT_PRODUCTION_MISMATCH")
        if self.style_signature != bible.style_signature():
            problems.append("ENVIRONMENT_STYLE_SIGNATURE_MISMATCH")
        if not str(self.description or "").strip():
            problems.append("ENVIRONMENT_DESCRIPTION_MISSING")
        if self.time_of_day not in {"day", "night", "dawn", "dusk", "rain", "indoor"}:
            problems.append(f"ENVIRONMENT_TIME_INVALID:{self.time_of_day}")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.environment-art-bible.v1",
                "production_id": self.production_id, "location_id": self.location_id,
                "description": self.description, "time_of_day": self.time_of_day,
                "palette": list(self.palette), "style_signature": self.style_signature,
                "props": list(self.props)}


@dataclass(frozen=True)
class ExpressionSheet:
    character_id: str
    expressions: dict
    shape_keys: tuple[str, ...] = ("blink.L", "blink.R", "smile", "mouth_open", "brow_up")

    def validate(self) -> dict:
        problems: list[str] = []
        if len(self.expressions) < 3:
            problems.append(f"EXPRESSIONS_TOO_FEW:{len(self.expressions)}")
        for name, row in self.expressions.items():
            if not isinstance(row, dict) or not row.get("mouth"):
                problems.append(f"EXPRESSION_MOUTH_MISSING:{name}")
            elif row.get("emotion") is not None and not str(row["emotion"]).strip():
                problems.append(f"EXPRESSION_EMOTION_INVALID:{name}")
        unknown = [key for key in self.shape_keys if key not in RIG_SHAPE_KEYS]
        if unknown:
            problems.append("SHAPE_KEYS_UNKNOWN:" + ",".join(unknown))
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.expression-sheet.v1", "character_id": self.character_id,
                "expressions": {name: dict(row) for name, row in self.expressions.items()},
                "shape_keys": list(self.shape_keys)}


@dataclass(frozen=True)
class CostumeVariation:
    character_id: str
    outfit_id: str
    description: str
    overrides: dict

    def validate(self) -> dict:
        problems: list[str] = []
        if not str(self.outfit_id or "").strip():
            problems.append("OUTFIT_ID_MISSING")
        if not self.overrides:
            problems.append("COSTUME_OVERRIDES_EMPTY")
        locked = sorted(set(self.overrides) & IDENTITY_LOCKED_CONTROLS)
        if locked:
            problems.append("COSTUME_OVERRIDES_IDENTITY:" + ",".join(locked))
        for control, row in self.overrides.items():
            if not isinstance(row, dict) or not row.get("file"):
                problems.append(f"COSTUME_FILE_MISSING:{control}")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.costume-variation.v1", "character_id": self.character_id,
                "outfit_id": self.outfit_id, "description": self.description,
                "overrides": {control: dict(row) for control, row in self.overrides.items()}}


@dataclass(frozen=True)
class PropAsset:
    production_id: str
    prop_id: str
    file: str
    sha256: str
    anchor: tuple[int, int] = (0, 0)
    license_status: str = "OWNER_IP"

    def validate(self) -> dict:
        problems: list[str] = []
        if len(self.sha256 or "") != 64:
            problems.append("PROP_SHA_INVALID")
        if self.license_status not in LICENSES_OK:
            problems.append(f"PROP_LICENSE_INVALID:{self.license_status}")
        if not str(self.file or "").strip():
            problems.append("PROP_FILE_MISSING")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.prop-asset.v1", "production_id": self.production_id,
                "prop_id": self.prop_id, "file": self.file, "sha256": self.sha256,
                "anchor": list(self.anchor), "license_status": self.license_status}


@dataclass(frozen=True)
class AssetLicenseRecord:
    asset: str
    provider: str
    license_status: str
    commercial_ok: bool
    evidence: str
    generated_at: str = ""

    def validate(self) -> dict:
        problems: list[str] = []
        if self.license_status not in LICENSES_OK:
            problems.append(f"LICENSE_STATUS_INVALID:{self.license_status}")
        if self.commercial_ok and self.license_status not in LICENSES_OK:
            problems.append("COMMERCIAL_CLAIM_WITHOUT_LICENSE")
        if self.commercial_ok and not str(self.evidence or "").strip():
            problems.append("COMMERCIAL_EVIDENCE_MISSING")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"schema": "ahos.asset-license.v1", "asset": self.asset,
                "provider": self.provider, "license_status": self.license_status,
                "commercial_ok": self.commercial_ok, "evidence": self.evidence,
                "generated_at": self.generated_at or _now()}


@dataclass(frozen=True)
class LayeredCharacterAsset:
    """`rig_render` / `studio_sprite2d` sözleşmesine uygun katmanlı karakter."""
    character_id: str
    canonical_sha256: str
    rig_id: str
    sprite_dir: str
    layers: tuple[dict, ...]
    manifest_sha256: str = ""
    license: AssetLicenseRecord | None = None

    def manifest(self) -> dict:
        return {"version": MANIFEST_VERSION, "character_id": self.character_id,
                "rig_id": self.rig_id, "canonical_sha256": self.canonical_sha256,
                "layers": sorted((dict(row) for row in self.layers),
                                 key=lambda row: row.get("z", 0))}

    def validate(self) -> dict:
        problems: list[str] = []
        if len(self.canonical_sha256 or "") != 64:
            problems.append("CANONICAL_SHA_INVALID")
        if not 3 <= len(self.layers) <= 40:
            problems.append(f"LAYER_COUNT_INVALID:{len(self.layers)}")
        controls = {row.get("control") for row in self.layers}
        missing = [control for control in REQUIRED_LAYER_CONTROLS
                   if control not in controls]
        if missing:
            problems.append("REQUIRED_LAYERS_MISSING:" + ",".join(missing))
        ids = [row.get("id") for row in self.layers]
        if len(set(ids)) != len(ids):
            problems.append("DUPLICATE_LAYER_ID")
        for row in self.layers:
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.png",
                                str(row.get("file") or "")):
                problems.append(f"LAYER_FILE_UNSAFE:{row.get('id')}")
            if len(str(row.get("sha256") or "")) != 64:
                problems.append(f"LAYER_SHA_INVALID:{row.get('id')}")
        if self.license is not None:
            problems.extend(self.license.validate()["problems"])
        return {"ok": not problems, "problems": problems, "layers": len(self.layers),
                "controls": sorted(str(control) for control in controls)}

    def to_dict(self) -> dict:
        return {"schema": "ahos.layered-character-asset.v1",
                "character_id": self.character_id,
                "canonical_sha256": self.canonical_sha256, "rig_id": self.rig_id,
                "sprite_dir": self.sprite_dir, "manifest_sha256": self.manifest_sha256,
                "layers": [dict(row) for row in self.layers],
                "license": self.license.to_dict() if self.license else None}


@dataclass(frozen=True)
class VisualContinuityRecord:
    production_id: str
    character_id: str
    style_signature: str
    identity_sha256: str
    versions: tuple[dict, ...] = ()
    episodes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"schema": "ahos.visual-continuity.v1",
                "production_id": self.production_id,
                "character_id": self.character_id,
                "style_signature": self.style_signature,
                "identity_sha256": self.identity_sha256,
                "versions": [dict(row) for row in self.versions],
                "episodes": list(self.episodes)}


