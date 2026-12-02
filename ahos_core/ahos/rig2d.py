"""2D puppet rig + keyframe hareket motoru (matematik katmanÄ±, gÃ¶rsel parÃ§a gerektirmez).

Kurallar:
* Her kontrolÃ¼n gerÃ§ek bir ebeveyni ve sÄ±nÄ±rÄ± vardÄ±r; kontrol sayÄ±sÄ± tek baÅŸÄ±na kalite deÄŸil.
* Eylemler karaktere Ã¶zgÃ¼ deÄŸil, rig'e uygulanabilir veridir.
* Kamera hareketi karakter hareketi sayÄ±lmaz: `motion_score` yalnÄ±z kontrol kanallarÄ±nÄ± Ã¶lÃ§er.
* Kanonik referans yoksa kimlik doÄŸrulanmÄ±ÅŸ sayÄ±lmaz (PENDING_IDENTITY_REVIEW).
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

SPEC_VERSION = "rig2d/1"

# name -> (parent, min, max); aÃ§Ä±lar derece, blend kanallarÄ± 0-1
CONTROL_SPECS: dict[str, tuple[str | None, float, float]] = {
    "root": (None, -180, 180),
    "pelvis": ("root", -30, 30),
    "torso": ("pelvis", -45, 45),
    "neck": ("torso", -40, 40),
    "head": ("neck", -60, 60),
    "shoulder.L": ("torso", -90, 90),
    "elbow.L": ("shoulder.L", -120, 10),
    "wrist.L": ("elbow.L", -60, 60),
    "shoulder.R": ("torso", -90, 90),
    "elbow.R": ("shoulder.R", -120, 10),
    "wrist.R": ("elbow.R", -60, 60),
    "hip.L": ("pelvis", -60, 60),
    "knee.L": ("hip.L", -10, 100),
    "ankle.L": ("knee.L", -30, 30),
    "hip.R": ("pelvis", -60, 60),
    "knee.R": ("hip.R", -10, 100),
    "ankle.R": ("knee.R", -30, 30),
    "eye.blink.L": ("head", 0, 1),
    "eye.blink.R": ("head", 0, 1),
    "brow.L": ("head", -1, 1),
    "brow.R": ("head", -1, 1),
    "jaw": ("head", 0, 1),
    "mouth": ("head", 0, 1),
}

MOUTH_SHAPES = {"X": 0.0, "A": 0.85, "B": 0.2, "C": 0.5, "D": 0.7,
                "E": 0.4, "F": 0.3, "G": 0.35, "H": 0.6}

BLEND_ROOTS = {"eye", "brow", "jaw", "mouth"}


class RigError(RuntimeError):
    """Rig/kontrol/eylem sÃ¶zleÅŸmesi ihlali (fail-closed)."""


@dataclass
class Control:
    name: str
    parent: str | None
    value: float = 0.0
    limit: tuple[float, float] = (-180.0, 180.0)
    channel: str = "rotation"     # rotation | blend

    def clamp(self, value: float) -> float:
        low, high = self.limit
        return max(low, min(high, float(value)))


@dataclass
class Rig2D:
    character_id: str
    canonical_sha256: str | None = None
    rig_id: str = "puppet2d.basic"
    version: str = SPEC_VERSION
    controls: dict[str, Control] = field(default_factory=dict)

    @classmethod
    def standard(cls, character_id: str, canonical_sha256: str | None = None) -> "Rig2D":
        controls = {
            name: Control(name=name, parent=parent, limit=(low, high),
                          channel=("blend" if name.split(".")[0] in BLEND_ROOTS else "rotation"))
            for name, (parent, low, high) in CONTROL_SPECS.items()
        }
        return cls(character_id=character_id, canonical_sha256=canonical_sha256,
                   controls=controls)

    def require(self, name: str) -> Control:
        control = self.controls.get(name)
        if control is None:
            raise RigError(f"RIG_CONTROL_MISSING: {name}")
        return control

    def set(self, name: str, value: float) -> float:
        control = self.require(name)
        control.value = control.clamp(value)
        return control.value

    def reset(self) -> None:
        for control in self.controls.values():
            control.value = 0.0

    def chain(self, name: str) -> list[Control]:
        """KÃ¶kten yapraÄŸa zincir; dÃ¶ngÃ¼ varsa hata."""
        out: list[Control] = []
        seen: set[str] = set()
        current: str | None = name
        while current:
            if current in seen:
                raise RigError(f"RIG_CYCLE: {current}")
            seen.add(current)
            control = self.require(current)
            out.append(control)
            current = control.parent
        return list(reversed(out))

    def world(self, name: str) -> dict:
        """Parent-child birikimli dÃ¶nÃ¼ÅŸÃ¼m (aÃ§Ä± toplamÄ±, Ã¶lÃ§ek Ã§arpÄ±mÄ±)."""
        rotation = 0.0
        scale = 1.0
        for control in self.chain(name):
            if control.channel == "rotation":
                rotation += control.value
            else:
                scale *= 1.0 + control.value * 0.1
        return {"rotation": round(rotation, 4), "scale": round(scale, 4)}

    def snapshot(self) -> dict[str, float]:
        return {name: round(control.value, 4) for name, control in self.controls.items()}


def control_range(rig: Rig2D, name: str) -> float:
    low, high = rig.require(name).limit
    return high - low


# ----------------------------------------------------------------- keyframe motor
def _ease(kind: str, alpha: float) -> float:
    alpha = max(0.0, min(1.0, alpha))
    if kind == "ease_in_out":
        return alpha * alpha * (3 - 2 * alpha)
    return alpha


@dataclass
class Keyframe:
    t: float
    values: dict[str, float]
    ease: str = "linear"


@dataclass
class Action:
    id: str
    fps: int = 24
    loop: bool = True
    keys: list[Keyframe] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.keys:
            raise RigError("ACTION_NO_KEYS")
        if self.fps <= 0:
            raise RigError("ACTION_BAD_FPS")
        if [k.t for k in self.keys] != sorted(k.t for k in self.keys):
            raise RigError("ACTION_KEYS_UNSORTED")

    @property
    def duration(self) -> float:
        return self.keys[-1].t

    def sample(self, t: float) -> dict[str, float]:
        """Zaman (saniye) â†’ kanal deÄŸerleri; fps baÄŸÄ±msÄ±z ve loop gÃ¼venli."""
        span = self.duration
        if span <= 0:
            return dict(self.keys[0].values)
        local = t % span if self.loop else max(0.0, min(span, t))
        for index in range(len(self.keys) - 1):
            left, right = self.keys[index], self.keys[index + 1]
            if left.t <= local <= right.t:
                alpha = 0.0 if right.t == left.t else (local - left.t) / (right.t - left.t)
                alpha = _ease(right.ease, alpha)
                channels = set(left.values) | set(right.values)
                return {ch: round(left.values.get(ch, 0.0)
                                  + (right.values.get(ch, 0.0) - left.values.get(ch, 0.0)) * alpha, 4)
                        for ch in channels}
        return dict(self.keys[-1].values)

    def apply(self, rig: Rig2D, t: float) -> dict[str, float]:
        for name, value in self.sample(t).items():
            rig.set(name, value)
        return rig.snapshot()


def motion_score(rig: Rig2D, action: Action, *, frames: int | None = None) -> float:
    """Kare-kare kontrol deÄŸiÅŸimi ortalamasÄ± (0-1). Kamera/piksel gÃ¼rÃ¼ltÃ¼sÃ¼ etkisiz."""
    total = frames or max(2, int(round(action.duration * action.fps)))
    if total < 2 or action.duration <= 0:
        return 0.0
    previous = action.apply(rig, 0.0)
    deltas: list[float] = []
    step = action.duration / (total - 1)
    for index in range(1, total):
        current = action.apply(rig, step * index)
        deltas.extend(abs(current[name] - previous[name]) / max(1.0, control_range(rig, name))
                      for name in current)
        previous = current
    return round(min(1.0, sum(deltas) / len(deltas)), 4) if deltas else 0.0


# --------------------------------------------------------------------- lipsync
def mouth_track(cues: list[dict], fps: int = 24, duration: float | None = None) -> list[float]:
    """Rhubarb mouthCue listesi â†’ kare baÅŸÄ±na aÄŸÄ±z aÃ§Ä±klÄ±ÄŸÄ± (0-1)."""
    if fps <= 0:
        raise RigError("LIPSYNC_BAD_FPS")
    end = duration if duration is not None else (float(cues[-1]["end"]) if cues else 0.0)
    frames = max(1, int(round(end * fps)) + 1)
    values = [0.0] * frames
    for cue in cues:
        shape = str(cue.get("value", "X")).upper()
        if shape not in MOUTH_SHAPES:
            raise RigError(f"LIPSYNC_UNKNOWN_SHAPE: {shape}")
        start = int(round(float(cue["start"]) * fps))
        stop = int(round(float(cue["end"]) * fps))
        for frame in range(max(0, start), min(frames, max(start + 1, stop))):
            values[frame] = MOUTH_SHAPES[shape]
    return values


def apply_mouth(rig: Rig2D, cues: list[dict], fps: int = 24) -> dict:
    """Cue'larÄ± gerÃ§ek `mouth` kontrolÃ¼ne uygular; sessizlikte nÃ¶tre dÃ¶ner."""
    track = mouth_track(cues, fps)
    changes = 0
    previous: float | None = None
    for value in track:
        rig.set("mouth", value)
        current = rig.require("mouth").value
        if previous is not None and abs(current - previous) > 1e-6:
            changes += 1
        previous = current
    return {"frames": len(track), "mouth_changes": changes, "final": round(previous or 0.0, 4)}


# -------------------------------------------------------------------- identity
def identity_status(rig: Rig2D, *, expected_character: str | None = None,
                    payload: bytes | None = None) -> dict:
    """Kimlik denetimi: karakter id + kanonik sha256 + payload hash (fail-closed)."""
    facts = {"character_id": rig.character_id, "rig_id": rig.rig_id,
             "canonical_sha256": rig.canonical_sha256}
    if expected_character and expected_character != rig.character_id:
        facts.update(status="IDENTITY_MISMATCH", reason="CHARACTER_ID_MISMATCH")
        return facts
    if payload is not None:
        digest = hashlib.sha256(payload).hexdigest()
        facts["payload_sha256"] = digest
        if rig.canonical_sha256 and digest != rig.canonical_sha256:
            facts.update(status="IDENTITY_MISMATCH", reason="CANONICAL_HASH_MISMATCH")
            return facts
    if not rig.canonical_sha256:
        facts.update(status="PENDING_IDENTITY_REVIEW", reason="CANONICAL_REF_MISSING")
        return facts
    verified = payload is not None
    facts.update(status="IDENTITY_VERIFIED" if verified else "PENDING_IDENTITY_REVIEW",
                 reason="HASH_MATCH" if verified else "VISUAL_METRIC_MISSING")
    return facts


# ------------------------------------------------------------ eylem kÃ¼tÃ¼phanesi
def builtin_actions(fps: int = 24) -> dict[str, "Action"]:
    """Karakterden baÄŸÄ±msÄ±z, her rig'e uygulanabilen temel eylemler.

    DeÄŸerler kontrol kanallarÄ±dÄ±r (derece / 0-1 blend). Kamera iÃ§ermez.
    """
    return {
        "idle": Action("idle", fps=fps, loop=True, keys=[
            Keyframe(0.0, {"torso": 0.0, "neck": 0.0, "head": 0.0, "jaw": 0.0}),
            Keyframe(1.5, {"torso": 7.0, "neck": -6.0, "head": 4.0, "jaw": 0.1}, "ease_in_out"),
            Keyframe(3.0, {"torso": 0.0, "neck": 0.0, "head": 0.0, "jaw": 0.0}),
        ]),
        "blink": Action("blink", fps=fps, loop=True, keys=[
            Keyframe(0.0, {"eye.blink.L": 0.0, "eye.blink.R": 0.0}),
            Keyframe(0.08, {"eye.blink.L": 1.0, "eye.blink.R": 1.0}),
            Keyframe(0.16, {"eye.blink.L": 0.0, "eye.blink.R": 0.0}),
            Keyframe(2.0, {"eye.blink.L": 0.0, "eye.blink.R": 0.0}),
        ]),
        "wave": Action("wave", fps=fps, loop=True, keys=[
            Keyframe(0.0, {"shoulder.R": 0.0, "elbow.R": 0.0, "wrist.R": 0.0}),
            Keyframe(0.25, {"shoulder.R": 35.0, "elbow.R": -55.0, "wrist.R": 10.0}),
            Keyframe(0.5, {"shoulder.R": 45.0, "elbow.R": -70.0, "wrist.R": -12.0}, "ease_in_out"),
            Keyframe(0.75, {"shoulder.R": 35.0, "elbow.R": -55.0, "wrist.R": 10.0}),
            Keyframe(1.0, {"shoulder.R": 0.0, "elbow.R": 0.0, "wrist.R": 0.0}),
        ]),
        "walk": Action("walk", fps=fps, loop=True, keys=[
            Keyframe(0.0, {"hip.L": 38.0, "knee.L": 8.0, "ankle.L": -16.0,
                           "hip.R": -34.0, "knee.R": 62.0, "ankle.R": 14.0,
                           "torso": 6.0, "neck": -4.0, "head": 3.0,
                           "shoulder.L": -28.0, "shoulder.R": 28.0, "jaw": 0.06}),
            Keyframe(0.5, {"hip.L": -34.0, "knee.L": 62.0, "ankle.L": 14.0,
                           "hip.R": 38.0, "knee.R": 8.0, "ankle.R": -16.0,
                           "torso": -6.0, "neck": 4.0, "head": -3.0,
                           "shoulder.L": 28.0, "shoulder.R": -28.0, "jaw": 0.06}),
            Keyframe(1.0, {"hip.L": 38.0, "knee.L": 8.0, "ankle.L": -16.0,
                           "hip.R": -34.0, "knee.R": 62.0, "ankle.R": 14.0,
                           "torso": 6.0, "neck": -4.0, "head": 3.0,
                           "shoulder.L": -28.0, "shoulder.R": 28.0, "jaw": 0.06}),
        ]),
    }



