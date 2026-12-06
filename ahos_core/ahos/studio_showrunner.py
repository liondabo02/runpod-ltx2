"""Yapım planlayıcı (showrunner): dizi / film / belgesel iskeleti.

Yeni motor değil; mevcut sözleşmeleri ve yetenek matrisini birleştirir.
Plan geçerli olsa bile sağlayıcı yoksa `production_readiness=BLOCKED` yazar.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

FORMATS = ("series", "film", "documentary")
# Süre yapımcının isteğine bağlıdır: 1 dakika da olur, 4 saat de. Aralıklar yalnız
# matematik/QA saçmalamasını engeller (0 sn, negatif, 12 saat gibi).
RANGES = {"series": (30.0, 3600.0), "film": (60.0, 14400.0),
          "documentary": (60.0, 14400.0)}
SETTINGS = ("Park", "Ev", "Sokak", "Köprü", "Okul", "Pazar", "Sahil", "Orman",
            "Meydan", "Tepe", "Arşiv", "Atölye")


@dataclass(frozen=True)
class ProductionBrief:
    production_id: str
    title: str
    format: str
    language: str = "tr"
    target_seconds: float = 0.0
    age_band: str = "7+"
    episode_seconds: float = 180.0
    episode_count: int = 1
    cast: tuple[str, ...] = ()
    research_topic: str = ""
    universe_id: str = ""


@dataclass(frozen=True)
class Claim:
    claim_id: str
    text: str
    evidence_ids: tuple[str, ...] = ()


def _scene(index: int, seconds: float, cast: tuple[str, ...], act: int = 0) -> dict:
    return {"index": index + 1, "setting": SETTINGS[index % len(SETTINGS)],
            "seconds": round(seconds, 2), "shots": 3, "characters": list(cast),
            "act": act}


def plan_production(brief: ProductionBrief, *, claims: tuple[Claim, ...] = (),
                    evidence_ids: set[str] | None = None,
                    cast_types: dict[str, str] | None = None,
                    capability_rows: dict | None = None,
                    art_provider_ready: bool = False,
                    voice_licensed: bool = False) -> dict:
    problems: list[str] = []
    if brief.format not in FORMATS:
        problems.append(f"FORMAT_UNSUPPORTED:{brief.format}")
        return {"production_id": brief.production_id, "format": brief.format,
                "plan_status": "PLAN_INVALID", "problems": problems,
                "production_readiness": "BLOCKED", "blocked": ["plan:INVALID"]}
    low, high = RANGES[brief.format]
    target = float(brief.target_seconds or 0.0)
    cast = tuple(dict.fromkeys(brief.cast))
    if not brief.production_id.strip():
        problems.append("PRODUCTION_ID_EMPTY")
    if not cast:
        problems.append("CAST_EMPTY")

    episodes: list[dict] = []
    total = 0.0
    if brief.format == "series":
        count = max(1, int(brief.episode_count))
        if not 1 <= count <= 200:
            problems.append(f"EPISODE_COUNT_INVALID:{brief.episode_count}")
        if not low <= brief.episode_seconds <= high:
            problems.append(f"EPISODE_SECONDS_OUT_OF_RANGE:{brief.episode_seconds}")
        total = round(count * brief.episode_seconds, 2)
        scenes = max(3, int(math.ceil(brief.episode_seconds / 60.0)))
        for number in range(1, count + 1):
            episodes.append({
                "number": number, "seconds": round(brief.episode_seconds, 2),
                "scenes": [_scene(i, brief.episode_seconds / scenes, cast)
                           for i in range(scenes)]})
    elif brief.format == "film":
        if not low <= target <= high:
            problems.append(f"FILM_SECONDS_OUT_OF_RANGE:{target}")
        count = max(6, int(math.ceil(target / 120.0)))
        per = target / count
        scenes = []
        for index in range(count):
            act = 1 if index < count * 0.25 else (2 if index < count * 0.75 else 3)
            scenes.append(_scene(index, per, cast, act))
        total = round(target, 2)
        episodes.append({"number": 1, "seconds": total, "scenes": scenes})
    else:
        if not low <= target <= high:
            problems.append(f"DOCUMENTARY_SECONDS_OUT_OF_RANGE:{target}")
        if not brief.research_topic.strip():
            problems.append("RESEARCH_TOPIC_MISSING")
        if not claims:
            problems.append("RESEARCH_CLAIMS_MISSING")
        known = evidence_ids if evidence_ids is not None else set()
        for claim in claims:
            if not claim.evidence_ids:
                problems.append(f"CLAIM_WITHOUT_EVIDENCE:{claim.claim_id}")
            for evidence in claim.evidence_ids:
                if evidence not in known:
                    problems.append(f"EVIDENCE_NOT_FOUND:{claim.claim_id}:{evidence}")
        chapters = max(4, int(round(target / 300.0)))
        per = target / chapters
        rows = []
        for index in range(chapters):
            row = _scene(index, per, cast)
            row["claim_ids"] = ([claims[index % len(claims)].claim_id]
                                if claims else [])
            rows.append(row)
        total = round(target, 2)
        episodes.append({"number": 1, "seconds": total, "chapters": rows,
                         "scenes": rows})

    delta = round(total - target, 2) if brief.format != "series" else 0.0
    if brief.format != "series" and abs(delta) > max(1.0, 0.02 * target):
        problems.append(f"DURATION_MISMATCH:{delta}")

    cast_rows = []
    for character_id in cast:
        kind = (cast_types or {}).get(character_id, "humanoid_2d")
        capability = (capability_rows or {}).get(kind) or {}
        cast_rows.append({"character_id": character_id, "character_type": kind,
                          "engine_status": capability.get("status", "UNKNOWN")})
    readiness = {
        "art_provider": "READY" if art_provider_ready else "BLOCKED_PROVIDER",
        "voice": "READY" if voice_licensed else "BLOCKED_VOICE_LICENSE",
        "rig": "READY" if cast_rows and all(row["engine_status"] == "ACTIVE"
                                            for row in cast_rows) else "BLOCKED_ENGINE",
        "plan": "READY" if not problems else "INVALID",
    }
    blocked = [f"{stage}:{status}" for stage, status in readiness.items()
               if status != "READY"]
    return {"production_id": brief.production_id, "title": brief.title,
            "format": brief.format, "language": brief.language,
            "universe_id": brief.universe_id, "cast": cast_rows,
            "research_topic": brief.research_topic,
            "claims": [{"claim_id": c.claim_id, "text": c.text,
                        "evidence_ids": list(c.evidence_ids)} for c in claims],
            "structure": {"episodes": episodes, "total_seconds": total,
                          "target_seconds": target, "delta": delta},
            "plan_status": "PLAN_READY" if not problems else "PLAN_INVALID",
            "problems": problems, "readiness": readiness, "blocked": blocked,
            "production_readiness": "READY" if not problems and not blocked
            else "BLOCKED"}
