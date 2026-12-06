"""Evrensel karakter sözleşmeleri — yapım/evren bağımsız.

Kimlik (kalıcı) ile sahne durumu (geçici) **ayrı** tutulur: `CharacterState`
kimlik alanlarını ezemez. Mevcut kanonik kayıt (`studio/characters/<id>/character.json`)
yeniden yazılmaz; yalnız referansı ve SHA-256'sı taşınır.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

BIBLE_SCHEMA = "ahos.universe-bible.v1"
RECORD_SCHEMA = "ahos.character-record.v1"

CHARACTER_TYPES = ("humanoid_2d", "humanoid_3d", "quadruped", "creature", "robot",
                   "prop", "narrator")

IDENTITY_FIELDS = ("universe_id", "character_id", "display_name", "species_type",
                   "canonical_record_sha256", "canonical_ref_sha256", "face_anchors",
                   "created_at")
STATE_FIELDS = ("episode", "scene", "outfit_override", "emotion", "pose", "props",
                "injuries", "notes")
VISUAL_STYLE_KEYS = ("line", "shading", "palette_mode")
VOICE_LICENSES_OK = frozenset({"OWNER_IP", "LICENSED", "PUBLIC_DOMAIN", "CC0"})
MIN_BONES = 20          # skills/studio-character-rig/SKILL.md kabulü
MIN_ACTIONS = 3
FACE_CONTROLS = ("blink.L", "blink.R", "smile", "mouth_open", "brow_up")


class CharacterContractError(ValueError):
    """Sözleşme ihlali (fail-closed)."""


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class UniverseBible:
    """Yapımın dünyası ve görsel tarzı."""
    universe_id: str
    title: str
    visual_style: dict
    palette: tuple[str, ...]
    character_types: tuple[str, ...]
    languages: tuple[str, ...] = ("tr",)
    fps: int = 24
    license: str = "owner_ip"
    schema: str = BIBLE_SCHEMA

    def validate(self) -> dict:
        problems: list[str] = []
        if self.schema != BIBLE_SCHEMA:
            problems.append(f"BIBLE_SCHEMA_MISMATCH:{self.schema}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,40}", self.universe_id or ""):
            problems.append(f"UNIVERSE_ID_INVALID:{self.universe_id}")
        if not str(self.title or "").strip():
            problems.append("TITLE_MISSING")
        for key in VISUAL_STYLE_KEYS:
            if not str((self.visual_style or {}).get(key) or "").strip():
                problems.append(f"VISUAL_STYLE_MISSING:{key}")
        if not self.palette:
            problems.append("PALETTE_EMPTY")
        unknown = [kind for kind in self.character_types if kind not in CHARACTER_TYPES]
        if unknown:
            problems.append("CHARACTER_TYPE_UNKNOWN:" + ",".join(unknown))
        if not self.character_types:
            problems.append("CHARACTER_TYPES_EMPTY")
        if self.fps not in (12, 24, 25, 30):
            problems.append(f"FPS_UNSUPPORTED:{self.fps}")
        if not self.languages:
            problems.append("LANGUAGES_EMPTY")
        return {"ok": not problems, "problems": problems}

    def allows(self, kind: str) -> bool:
        return kind in self.character_types

    def style_hash(self) -> str:
        return sha256_bytes(canonical_json(self.visual_style).encode("utf-8"))

    def to_dict(self) -> dict:
        return {"schema": self.schema, "universe_id": self.universe_id,
                "title": self.title, "visual_style": self.visual_style,
                "palette": list(self.palette), "character_types": list(self.character_types),
                "languages": list(self.languages), "fps": self.fps,
                "license": self.license}

@dataclass(frozen=True)
class CharacterIdentity:
    """Kalıcı kimlik: yapım içinde ad alanı + kanonik referans kimliği."""
    universe_id: str
    character_id: str
    display_name: str
    species_type: str
    canonical_record_sha256: str | None = None
    canonical_ref_sha256: str | None = None
    face_anchors: dict = field(default_factory=dict)
    created_at: str = ""

    @property
    def key(self) -> str:
        return f"{self.universe_id}/{self.character_id}"

    def fingerprint(self) -> str:
        data = {"universe_id": self.universe_id, "character_id": self.character_id,
                "display_name": self.display_name, "species_type": self.species_type,
                "canonical_record_sha256": self.canonical_record_sha256,
                "canonical_ref_sha256": self.canonical_ref_sha256,
                "face_anchors": self.face_anchors, "created_at": self.created_at}
        return sha256_bytes(canonical_json(data).encode("utf-8"))

    def to_dict(self) -> dict:
        return {"universe_id": self.universe_id, "character_id": self.character_id,
                "display_name": self.display_name, "species_type": self.species_type,
                "canonical_record_sha256": self.canonical_record_sha256,
                "canonical_ref_sha256": self.canonical_ref_sha256,
                "face_anchors": dict(self.face_anchors), "created_at": self.created_at,
                "fingerprint": self.fingerprint()}


@dataclass(frozen=True)
class CharacterAppearance:
    """Görsel model + varyasyonlar (versiyonlanır)."""
    model_version: str
    visual_style: dict
    files: dict
    outfit: str = "canonical"
    preview_refs: tuple[str, ...] = ()
    identity_render_sha256: str | None = None

    def asset_sha256(self) -> str:
        return sha256_bytes(canonical_json(
            {"files": self.files, "style": self.visual_style}).encode("utf-8"))

    def to_dict(self) -> dict:
        return {"model_version": self.model_version, "visual_style": dict(self.visual_style),
                "files": dict(self.files), "outfit": self.outfit,
                "preview_refs": list(self.preview_refs),
                "identity_render_sha256": self.identity_render_sha256,
                "asset_sha256": self.asset_sha256()}


@dataclass(frozen=True)
class CharacterRig:
    rig_id: str
    spec_version: str
    bones: tuple[str, ...]
    shape_keys: tuple[str, ...]
    actions: tuple[str, ...]
    engine: str = "blender"

    @property
    def bone_count(self) -> int:
        return len(self.bones)

    def to_dict(self) -> dict:
        return {"rig_id": self.rig_id, "spec_version": self.spec_version,
                "bones": list(self.bones), "bone_count": self.bone_count,
                "shape_keys": list(self.shape_keys), "actions": list(self.actions),
                "engine": self.engine}


@dataclass(frozen=True)
class CharacterPerformance:
    emotions: tuple[str, ...]
    gestures: tuple[str, ...]
    visemes: tuple[str, ...] = ()
    blink_control: str = "blink.L"

    def to_dict(self) -> dict:
        return {"emotions": list(self.emotions), "gestures": list(self.gestures),
                "visemes": list(self.visemes), "blink_control": self.blink_control}


@dataclass(frozen=True)
class CharacterVoice:
    voice_profile_id: str
    language: str
    license_status: str
    sample_sha256: str | None = None
    approved_for_commercial: bool = False

    def to_dict(self) -> dict:
        return {"voice_profile_id": self.voice_profile_id, "language": self.language,
                "license_status": self.license_status,
                "sample_sha256": self.sample_sha256,
                "approved_for_commercial": self.approved_for_commercial}


@dataclass(frozen=True)
class CharacterState:
    """Sahne/bölüm durumu — kimlik alanlarını **ezemez**."""
    episode: str
    scene: str = ""
    outfit_override: str | None = None
    emotion: str = "neutral"
    pose: str = ""
    props: tuple[str, ...] = ()
    injuries: tuple[str, ...] = ()
    notes: str = ""

    def validate(self) -> dict:
        problems: list[str] = []
        raw = self.to_dict()
        forbidden = [key for key in raw if key in IDENTITY_FIELDS]
        if forbidden:
            problems.append("STATE_OVERRIDES_IDENTITY:" + ",".join(forbidden))
        if not str(self.episode or "").strip():
            problems.append("STATE_EPISODE_MISSING")
        if not str(self.emotion or "").strip():
            problems.append("STATE_EMOTION_INVALID")
        return {"ok": not problems, "problems": problems}

    def to_dict(self) -> dict:
        return {"episode": self.episode, "scene": self.scene,
                "outfit_override": self.outfit_override, "emotion": self.emotion,
                "pose": self.pose, "props": list(self.props),
                "injuries": list(self.injuries), "notes": self.notes}


@dataclass(frozen=True)
class CharacterContinuity:
    """Bölümler arası iz: kimlik parmak izi + sürüm zinciri."""
    identity_fingerprint: str
    versions: tuple[dict, ...] = ()
    last_episode: str | None = None
    episodes: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        return {"identity_fingerprint": self.identity_fingerprint,
                "versions": [dict(row) for row in self.versions],
                "last_episode": self.last_episode, "episodes": list(self.episodes)}


@dataclass(frozen=True)
class CharacterRecord:
    identity: CharacterIdentity
    appearance: CharacterAppearance
    rig: CharacterRig
    performance: CharacterPerformance
    voice: CharacterVoice
    continuity: CharacterContinuity
    state: CharacterState | None = None
    schema: str = RECORD_SCHEMA

    def to_dict(self) -> dict:
        data = {"schema": self.schema, "identity": self.identity.to_dict(),
                "appearance": self.appearance.to_dict(), "rig": self.rig.to_dict(),
                "performance": self.performance.to_dict(), "voice": self.voice.to_dict(),
                "continuity": self.continuity.to_dict(),
                "state": self.state.to_dict() if self.state else None}
        return data


def validate_state_payload(payload: dict) -> dict:
    """API/gövde ile gelen state'in kimlik alanı taşımadığını doğrular."""
    problems: list[str] = []
    if not isinstance(payload, dict):
        return {"ok": False, "problems": ["STATE_NOT_OBJECT"]}
    forbidden = sorted(key for key in payload if key in IDENTITY_FIELDS)
    if forbidden:
        problems.append("STATE_OVERRIDES_IDENTITY:" + ",".join(forbidden))
    if not str(payload.get("episode") or "").strip():
        problems.append("STATE_EPISODE_MISSING")
    unknown = sorted(key for key in payload if key not in STATE_FIELDS)
    if unknown:
        problems.append("STATE_UNKNOWN_FIELD:" + ",".join(unknown))
    return {"ok": not problems, "problems": problems}


def build_character_record(bible: UniverseBible, *, character_id: str,
                           display_name: str, character_type: str,
                           rig: CharacterRig, files: dict,
                           canonical_record_sha256: str | None = None,
                           canonical_ref_sha256: str | None = None,
                           face_anchors: dict | None = None,
                           emotions: tuple[str, ...] = ("joy", "sad", "curious", "calm"),
                           gestures: tuple[str, ...] = ("wave", "walk"),
                           visemes: tuple[str, ...] = ("AA", "OO", "PP"),
                           voice_profile_id: str | None = None,
                           voice_license: str = "OWNER_IP",
                           language: str = "tr", outfit: str = "canonical",
                           model_version: str = "v1",
                           created_at: str | None = None) -> CharacterRecord:
    """Motor çıktısından sözleşmeye uygun kayıt üretir (üretici giriş noktası)."""
    from datetime import datetime, timezone

    identity = CharacterIdentity(
        universe_id=bible.universe_id, character_id=character_id,
        display_name=display_name, species_type=character_type,
        canonical_record_sha256=canonical_record_sha256,
        canonical_ref_sha256=canonical_ref_sha256,
        face_anchors=dict(face_anchors or {}),
        created_at=created_at or datetime.now(timezone.utc).isoformat())
    appearance = CharacterAppearance(model_version=model_version,
                                     visual_style=dict(bible.visual_style),
                                     files=dict(files), outfit=outfit)
    return CharacterRecord(
        identity=identity, appearance=appearance, rig=rig,
        performance=CharacterPerformance(emotions=emotions, gestures=gestures,
                                         visemes=visemes),
        voice=CharacterVoice(voice_profile_id=voice_profile_id or f"vp-{character_id}",
                             language=language, license_status=voice_license),
        continuity=CharacterContinuity(identity_fingerprint=identity.fingerprint()))


def validate_record(record: CharacterRecord, bible: UniverseBible) -> dict:
    """Kaydı evren sözleşmesine göre denetler; `status=READY` yalnız hepsi geçerse."""
    problems: list[str] = []
    bible_check = bible.validate()
    if not bible_check["ok"]:
        problems.extend(f"BIBLE:{item}" for item in bible_check["problems"])

    identity = record.identity
    if identity.universe_id != bible.universe_id:
        problems.append(f"IDENTITY_UNIVERSE_MISMATCH:{identity.universe_id}")
    if not identity.character_id.strip():
        problems.append("IDENTITY_ID_EMPTY")
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,39}", identity.character_id or ""):
        problems.append(f"IDENTITY_ID_INVALID:{identity.character_id}")
    if not bible.allows(identity.species_type):
        problems.append(f"CHARACTER_TYPE_NOT_IN_UNIVERSE:{identity.species_type}")
    if identity.canonical_ref_sha256 and len(identity.canonical_ref_sha256) != 64:
        problems.append("CANONICAL_REF_SHA_INVALID")
    if record.continuity.identity_fingerprint != identity.fingerprint():
        problems.append("CONTINUITY_FINGERPRINT_MISMATCH")

    style = record.appearance.visual_style or {}
    for key in VISUAL_STYLE_KEYS:
        if str(style.get(key) or "") != str(bible.visual_style.get(key) or ""):
            problems.append(f"APPEARANCE_STYLE_MISMATCH:{key}")
    if not record.appearance.files:
        problems.append("APPEARANCE_FILES_EMPTY")
    for name, digest in record.appearance.files.items():
        if not isinstance(digest, str) or len(digest) != 64:
            problems.append(f"APPEARANCE_FILE_SHA_INVALID:{name}")

    rig = record.rig
    if rig.bone_count < MIN_BONES:
        problems.append(f"RIG_TOO_FEW_BONES:{rig.bone_count}")
    missing_face = [key for key in FACE_CONTROLS if key not in rig.shape_keys]
    if missing_face:
        problems.append("RIG_FACE_CONTROLS_MISSING:" + ",".join(missing_face))
    if len(rig.actions) < MIN_ACTIONS:
        problems.append(f"RIG_TOO_FEW_ACTIONS:{len(rig.actions)}")

    if not record.performance.emotions:
        problems.append("PERFORMANCE_EMOTIONS_EMPTY")
    if record.performance.blink_control not in rig.shape_keys \
            and record.performance.blink_control not in rig.bones:
        problems.append("PERFORMANCE_BLINK_UNMAPPED")

    voice = record.voice
    if voice.license_status not in VOICE_LICENSES_OK:
        problems.append(f"VOICE_LICENSE_NOT_CLEARED:{voice.license_status}")
    if voice.approved_for_commercial and voice.license_status not in VOICE_LICENSES_OK:
        problems.append("VOICE_COMMERCIAL_CLAIM_WITHOUT_LICENSE")
    if not voice.language.strip():
        problems.append("VOICE_LANGUAGE_MISSING")

    if record.state is not None:
        state_check = record.state.validate()
        if not state_check["ok"]:
            problems.extend(state_check["problems"])

    return {"ok": not problems, "problems": problems,
            "status": "READY" if not problems else "REJECTED",
            "identity_fingerprint": identity.fingerprint(),
            "asset_sha256": record.appearance.asset_sha256(),
            "universe_id": bible.universe_id, "character_id": identity.character_id,
            "character_type": identity.species_type}

