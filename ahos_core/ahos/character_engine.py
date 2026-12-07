"""Evrensel karakter motoru: profil registry, rig analizi, retargeting, acting.

Hiçbir davranış karakter adına bağlı değildir. Farklar `CharacterProfile` içindeki
kemik eşlemeleri, yetenekler ve kalibrasyon ile yönetilir. Desteklenmeyen istek
sessizce yutulmaz; açık gerekçeyle `supported=False` döner.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

PROFILE_SCHEMA = "ahos.character-profile.v1"
STANDARD_CONTROLS = ("root", "hips", "spine", "head", "jaw", "eye.L", "eye.R",
                     "eyelid.L", "eyelid.R", "shoulder.L", "shoulder.R",
                     "upper_arm.L", "upper_arm.R", "hand.L", "hand.R",
                     "thigh.L", "thigh.R", "foot.L", "foot.R")
KNOWN_SHAPE_KEYS = ("blink.L", "blink.R", "smile", "mouth_open", "brow_up")
SPECIES = ("humanoid", "quadruped", "robot", "creature", "prop")
RIG_TYPES = ("biped", "quadruped", "static", "none")
SEMANTIC_ACTIONS = ("idle", "walk", "look_at", "speak", "wave", "express",
                    "react", "interact")


class ProfileError(ValueError):
    """Profil sözleşmesi ihlali."""


@dataclass(frozen=True)
class CharacterProfile:
    character_id: str
    species: str
    rig_type: str
    bones: tuple[str, ...] = ()
    shape_keys: tuple[str, ...] = ()
    materials: tuple[str, ...] = ()
    bone_aliases: dict = field(default_factory=dict)
    proportions: dict = field(default_factory=dict)
    voice_profile: str = "default"
    personality: dict = field(default_factory=dict)
    expressions: tuple[str, ...] = ()
    movement: tuple[str, ...] = ()
    mouth_material: str | None = None
    calibration: dict = field(default_factory=dict)
    schema: str = PROFILE_SCHEMA

    def validate(self) -> list[str]:
        problems: list[str] = []
        if self.schema != PROFILE_SCHEMA:
            problems.append(f"SCHEMA_MISMATCH:{self.schema}")
        if not isinstance(self.character_id, str) or not re.fullmatch(
                r"[a-z0-9][a-z0-9._-]{0,39}", self.character_id):
            problems.append(f"CHARACTER_ID_INVALID:{self.character_id}")
        if self.species not in SPECIES:
            problems.append(f"SPECIES_UNKNOWN:{self.species}")
        if self.rig_type not in RIG_TYPES:
            problems.append(f"RIG_TYPE_UNKNOWN:{self.rig_type}")
        if self.rig_type != "none" and not self.bones:
            problems.append("BONES_EMPTY")
        for alias, standard in self.bone_aliases.items():
            if standard not in STANDARD_CONTROLS:
                problems.append(f"ALIAS_TARGET_UNKNOWN:{alias}->{standard}")
        for key in self.shape_keys:
            if key not in KNOWN_SHAPE_KEYS:
                problems.append(f"SHAPE_KEY_UNKNOWN:{key}")
        unknown = [action for action in self.movement if action not in SEMANTIC_ACTIONS]
        if unknown:
            problems.append("MOVEMENT_UNKNOWN:" + ",".join(unknown))
        duplicate = len(set(self.bones)) != len(self.bones)
        if duplicate:
            problems.append("DUPLICATE_BONE")
        return problems

    def normalized_bones(self) -> dict:
        """Standart kontrol adı -> rigdeki gerçek kemik adı."""
        mapping: dict = {}
        for bone in self.bones:
            standard = self.bone_aliases.get(bone, bone if bone in STANDARD_CONTROLS else None)
            if standard and standard not in mapping:
                mapping[standard] = bone
        return mapping

    def to_dict(self) -> dict:
        return {"schema": self.schema, "character_id": self.character_id,
                "species": self.species, "rig_type": self.rig_type,
                "bones": list(self.bones), "shape_keys": list(self.shape_keys),
                "materials": list(self.materials),
                "bone_aliases": dict(self.bone_aliases),
                "proportions": dict(self.proportions),
                "voice_profile": self.voice_profile,
                "personality": dict(self.personality),
                "expressions": list(self.expressions),
                "movement": list(self.movement),
                "mouth_material": self.mouth_material,
                "calibration": dict(self.calibration)}


def analyze_rig(profile: CharacterProfile) -> dict:
    """Rig'i standart kontrol sözlüğüne çevirir ve yetenekleri çıkarır."""
    problems = profile.validate()
    if problems:
        return {"status": "INVALID", "problems": problems, "capabilities": {}}
    mapping = profile.normalized_bones()
    present = set(mapping)
    unmapped = [bone for bone in profile.bones
                if bone not in profile.bone_aliases and bone not in STANDARD_CONTROLS]
    keys = set(profile.shape_keys)
    capabilities = {
        "speech": bool({"mouth_open"} & keys) or "jaw" in present,
        "jaw": "jaw" in present,
        "blink": bool({"blink.L", "blink.R"} & keys) or "eyelid.L" in present,
        "gaze": {"eye.L", "eye.R"} <= present,
        "arms": {"upper_arm.L", "upper_arm.R"} <= present,
        "legs": {"thigh.L", "thigh.R"} <= present,
        "head": "head" in present,
        "expressions": bool(keys),
    }
    missing = [control for control in STANDARD_CONTROLS if control not in present]
    status = "OK" if not unmapped and capabilities["speech"] else "PARTIAL"
    return {"status": status, "mapping": mapping, "missing_controls": missing,
            "unmapped_bones": unmapped, "shape_keys": sorted(keys),
            "capabilities": capabilities, "problems": []}


ACTION_REQUIREMENTS = {
    "idle": ((), ()),
    "walk": (("legs",), ()),
    "look_at": (("gaze",), ("head",)),
    "speak": (("speech",), ()),
    "wave": (("arms",), ()),
    "express": (("expressions",), ()),
    "react": (("head",), ("arms",)),
    "interact": (("gaze",), ("head",)),
}


def resolve_action(action: str, capabilities: dict) -> dict:
    """Anlamsal eylemi yeteneklere göre çözer (sessiz yutma yok)."""
    if action not in ACTION_REQUIREMENTS:
        return {"action": action, "supported": False, "degraded": False,
                "reason": f"ACTION_UNKNOWN:{action}"}
    required, fallbacks = ACTION_REQUIREMENTS[action]
    missing = [name for name in required if not capabilities.get(name)]
    if not missing:
        return {"action": action, "supported": True, "degraded": False, "reason": None}
    usable = [name for name in fallbacks if capabilities.get(name)]
    if usable:
        return {"action": action, "supported": True, "degraded": True,
                "reason": f"DEGRADED_TO:{usable[0]}", "missing": missing}
    return {"action": action, "supported": False, "degraded": False,
            "reason": "UNSUPPORTED:" + ",".join(missing), "missing": missing}


def retarget_channels(action: str, analysis: dict, *, scale: float = 1.0) -> dict:
    """Standart kanalları rigdeki gerçek kemik/shape-key adlarına çevirir."""
    mapping = analysis.get("mapping") or {}
    table = {
        "walk": {"thigh.L": mapping.get("thigh.L"), "thigh.R": mapping.get("thigh.R"),
                 "foot.L": mapping.get("foot.L"), "foot.R": mapping.get("foot.R")},
        "wave": {"upper_arm.R": mapping.get("upper_arm.R"),
                 "hand.R": mapping.get("hand.R")},
        "look_at": {"eye.L": mapping.get("eye.L"), "eye.R": mapping.get("eye.R"),
                    "head": mapping.get("head")},
        "speak": {"jaw": mapping.get("jaw"), "mouth_open": "mouth_open"},
        "express": {"mouth_open": "mouth_open", "smile": "smile", "brow_up": "brow_up"},
        "react": {"head": mapping.get("head")},
        "idle": {"spine": mapping.get("spine"), "head": mapping.get("head")},
        "interact": {"eye.L": mapping.get("eye.L"), "eye.R": mapping.get("eye.R")},
    }
    row = table.get(action, {})
    channels = {name: target for name, target in row.items() if target}
    return {"action": action, "channels": channels,
            "scale": round(float(scale), 3),
            "missing_channels": [name for name, target in row.items() if not target]}


def mesh_space_aperture(mouth_open: float, jaw_degrees: float,
                        calibration: dict | None = None) -> float:
    """Görüntüden bağımsız ağız açıklığı: shape-key + jaw açısı (kalibre)."""
    cal = dict(calibration or {})
    mouth_gain = float(cal.get("mouth_gain", 1.0))
    jaw_gain = float(cal.get("jaw_gain", 1.0 / 25.0))
    max_value = float(cal.get("max_aperture", 1.0))
    value = abs(float(mouth_open)) * mouth_gain + abs(float(jaw_degrees)) * jaw_gain
    return round(min(max_value, max(0.0, value)), 4)


def lipsync_channels(cues: list[dict], profile: CharacterProfile, *, fps: int = 24,
                     frames: int | None = None) -> dict:
    """Cue zamanlarını rig kanallarına çevirir (jaw işareti profilden gelir)."""
    cal = profile.calibration or {}
    sign = 1.0 if float(cal.get("jaw_sign", 1.0)) >= 0 else -1.0
    mouth_gain = float(cal.get("mouth_gain", 1.0))
    total = frames or (max((int(round(float(c["t"]) * fps)) for c in cues),
                           default=0) + 1)
    mouth = [0.0] * total
    jaw = [0.0] * total
    for cue in cues:
        frame = min(total - 1, max(0, int(round(float(cue["t"]) * fps))))
        value = max(0.0, min(1.0, float(cue.get("v") or 0.0)))
        mouth[frame] = round(min(1.0, value * mouth_gain), 4)
        jaw[frame] = round(sign * value, 4)
    return {"mouth_open": mouth, "jaw": jaw, "fps": fps, "frames": total,
            "jaw_sign": sign}


class CharacterRegistry:
    """Sürümlenebilir, dosya tabanlı karakter profili kayıt defteri."""

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else None
        self._profiles: dict[str, CharacterProfile] = {}

    def add(self, profile: CharacterProfile, *, replace: bool = False) -> dict:
        problems = profile.validate()
        if problems:
            raise ProfileError("PROFILE_INVALID: " + "; ".join(problems))
        if profile.character_id in self._profiles and not replace:
            raise ProfileError(f"PROFILE_EXISTS:{profile.character_id}")
        self._profiles[profile.character_id] = profile
        if self.root is not None:
            folder = self.root / profile.character_id
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "profile.json").write_text(
                json.dumps(profile.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8")
        return {"character_id": profile.character_id,
                "analysis": analyze_rig(profile)}

    def get(self, character_id: str) -> CharacterProfile:
        if character_id not in self._profiles:
            raise ProfileError(f"PROFILE_NOT_FOUND:{character_id}")
        return self._profiles[character_id]

    def ids(self) -> list[str]:
        return sorted(self._profiles)

    def by_capability(self, capability: str) -> list[str]:
        rows = []
        for character_id in self.ids():
            analysis = analyze_rig(self._profiles[character_id])
            if analysis["capabilities"].get(capability):
                rows.append(character_id)
        return rows


def plan_acting(profile: CharacterProfile, directives: list[dict]) -> dict:
    """Anlamsal yönetmenlik komutlarını karaktere özgü plana çevirir."""
    analysis = analyze_rig(profile)
    results = []
    unsupported = []
    for directive in directives:
        action = str(directive.get("action") or "")
        resolution = resolve_action(action, analysis["capabilities"])
        target = retarget_channels(action, analysis,
                                   scale=float(profile.proportions.get("scale", 1.0)))
        results.append(dict(directive, resolution=resolution, target=target))
        if not resolution["supported"]:
            unsupported.append({"action": action, "reason": resolution["reason"]})
    return {"character_id": profile.character_id, "analysis": analysis,
            "plan": results, "unsupported": unsupported,
            "status": "READY" if not unsupported else "PARTIAL"}


