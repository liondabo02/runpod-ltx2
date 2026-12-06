"""Senaryo → otomatik kadro spec'leri (mesh_factory girdisi, örnek karakter yok).

Her karakter için deterministik spec üretir: aynı brief = aynı kimlik (SHA-256),
farklı brief = farklı silhouette/palet. Desteklenmeyen tür `BLOCKED` kalır.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

# mesh_factory PROFILES ile uyumlu sınıflar
CLASS_BY_AGE = {"0-3": "infant", "3-5": "toddler", "5-9": "child",
                "9-13": "child", "13+": "child"}
HEIGHT_BY_CLASS = {"infant": 0.78, "toddler": 0.95, "child": 1.24}
SUPPORTED_TYPES = {"humanoid_3d", "humanoid_2d"}
PALETTE_KEYS = ("skin", "skin_shadow", "shirt", "shorts", "shoe", "sole", "hair")
BASE_PALETTE = {
    "skin": [0.80, 0.60, 0.46, 1.0],
    "skin_shadow": [0.66, 0.46, 0.34, 1.0],
    "shirt": [0.10, 0.30, 0.60, 1.0],
    "shorts": [0.15, 0.15, 0.22, 1.0],
    "shoe": [0.85, 0.40, 0.20, 1.0],
    "sole": [0.93, 0.92, 0.88, 1.0],
    "hair": [0.18, 0.10, 0.07, 1.0],
}


def _sha(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _shift(color: list[float], tag: str, index: int) -> list[float]:
    """Deterministik renk kayması (rastgelelik yok, hash baytlarından)."""
    digest = _sha(tag, str(index))
    deltas = [int(digest[i * 2:i * 2 + 2], 16) / 255.0 - 0.5 for i in range(3)]
    out = []
    for channel, delta in zip(color[:3], deltas):
        out.append(round(min(0.97, max(0.03, channel + delta * 0.22)), 4))
    out.append(1.0)
    return out


def build_specs(brief: str, cast, *, production_id: str, style_palette: tuple[str, ...] = (),
                write_dir: str | Path | None = None, height_overrides=None) -> dict:
    """`cast`: [{"id","type","age_band"}] veya ["id", ...] listesi."""
    problems: list[str] = []
    if not production_id.strip():
        problems.append("PRODUCTION_ID_EMPTY")
    if not brief.strip():
        problems.append("BRIEF_EMPTY")
    rows: list[dict] = []
    seen: set[str] = set()
    for item in cast or []:
        entry = {"id": item} if isinstance(item, str) else dict(item)
        character_id = str(entry.get("id") or "").strip().lower()
        if not character_id or character_id in seen:
            problems.append(f"CAST_ID_INVALID:{character_id}")
            continue
        seen.add(character_id)
        kind = str(entry.get("type") or "humanoid_3d")
        age_band = str(entry.get("age_band") or "5-9")
        row = {"character_id": character_id, "character_type": kind,
               "age_band": age_band, "status": "READY_SPEC"}
        if kind not in SUPPORTED_TYPES:
            rows.append(dict(row, status="BLOCKED_UNSUPPORTED_TYPE",
                             reason=f"no mesh engine for {kind}"))
            continue
        klass = CLASS_BY_AGE.get(age_band, "child")
        height = float((height_overrides or {}).get(character_id)
                       or HEIGHT_BY_CLASS.get(klass, 1.24))
        tag = _sha(production_id, brief, character_id, kind, age_band)
        palette = {}
        for index, key in enumerate(PALETTE_KEYS):
            palette[key] = _shift(BASE_PALETTE[key], tag, index)
        spec = {"schema": "ahos.model-spec.v1", "character_id": character_id,
                "class": klass, "height_m": round(height, 3),
                "eye_scale": round(0.95 + (int(tag[4:6], 16) / 255.0) * 0.35, 3),
                "palette": palette,
                "production_id": production_id,
                "style_palette": list(style_palette),
                "source": "cast_spec.build_specs"}
        canonical = json.dumps(spec, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"))
        spec["identity_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        rows.append(dict(row, spec=spec, identity_sha256=spec["identity_sha256"],
                         class_=klass, height_m=spec["height_m"]))
    if write_dir is not None and rows:
        root = Path(write_dir)
        for row in rows:
            if "spec" not in row:
                continue
            target = root / row["character_id"] / "spec.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(row["spec"], ensure_ascii=False, indent=2),
                              encoding="utf-8")
            row["spec_path"] = str(target)
    statuses: dict[str, int] = {}
    for row in rows:
        statuses[row["status"]] = statuses.get(row["status"], 0) + 1
    return {"production_id": production_id, "cast": rows, "summary": statuses,
            "problems": problems,
            "ready": [row["character_id"] for row in rows if row["status"] == "READY_SPEC"],
            "blocked": [row["character_id"] for row in rows
                        if row["status"] != "READY_SPEC"],
            "status": "CAST_READY" if not problems and rows and
            all(row["status"] == "READY_SPEC" for row in rows) else
            ("CAST_INVALID" if problems else "CAST_PARTIAL")}
