"""Senaryo → karakter ihtiyaç analizi (deterministik, LLM'siz).

Akış: metindeki `@karakter` anmalarını bul → tür ipucuna bak → yetenek matrisiyle
karşılaştır → kütüphanede varsa **geri çağır**, yoksa **taslak** üret.
Desteklenmeyen tür `BLOCKED` kalır; sahte READY üretilmez.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))

from ahos.character_contract import CharacterContractError  # noqa: E402

from . import capabilities  # noqa: E402

MENTION = re.compile(r"@([a-z0-9][a-z0-9._-]{0,39})")


def _template(kind: str) -> dict:
    """Tür için motorun gerçekten desteklediği iskelet/eylem taslağı."""
    if kind == "humanoid_2d":
        try:
            from ahos import rig2d  # gerçek kontrol listesi

            rig = rig2d.Rig2D.standard("template")
            actions = sorted(rig2d.builtin_actions())
            return {"rig_id": rig.rig_id, "controls": sorted(rig.controls),
                    "actions": actions, "engine": "rig2d"}
        except Exception as exc:  # noqa: BLE001 - motor yoksa taslak da yok
            return {"error": f"{type(exc).__name__}: {exc}"}
    if kind == "humanoid_3d":
        from . import rig_contract

        return {"rig_id": "rig_factory.v1", "bones": list(rig_contract.REQUIRED_BONES),
                "shape_keys": list(rig_contract.SHAPE_KEYS),
                "actions": list(rig_contract.ACTIONS), "engine": "blender"}
    return {"error": "NO_ENGINE"}


def analyze_script(text: str, *, hints: dict | None = None, library=None,
                   production_id: str | None = None,
                   capability_rows: dict | None = None) -> dict:
    """Senaryo metninden karakter ihtiyaçları; her ihtiyaç açık durum taşır."""
    hints = hints or {}
    rows = capability_rows or capabilities.matrix()["rows"]
    order: list[str] = []
    for match in MENTION.finditer(text or ""):
        character_id = match.group(1)
        if character_id not in order:
            order.append(character_id)

    needs = []
    for character_id in order:
        hint = hints.get(character_id) or {}
        if isinstance(hint, str):
            hint = {"type": hint}
        kind = str(hint.get("type") or "").strip()
        need = {"character_id": character_id, "character_type": kind or None,
                "display_name": hint.get("display_name") or character_id.title()}
        if not kind:
            needs.append(dict(need, status="NEEDS_REVIEW",
                              reason="tür ipucu yok (cast hınzı gerekli)"))
            continue
        capability = rows.get(kind)
        if capability is None:
            needs.append(dict(need, status="BLOCKED_UNKNOWN_TYPE",
                              reason="tanımsız karakter türü"))
            continue
        need["engine"] = capability.get("engine")
        need["engine_status"] = capability["status"]
        if capability["status"] != "ACTIVE":
            needs.append(dict(need, status="BLOCKED_ENGINE",
                              reason=capability.get("reason") or capability["status"]))
            continue
        recalled = None
        if library is not None and production_id:
            try:
                recalled = library.recall(production_id, character_id)
            except CharacterContractError:
                recalled = None
        if recalled:
            needs.append(dict(need, status="EXISTING",
                              mode=recalled.get("mode"),
                              identity_fingerprint=recalled.get("identity_fingerprint"),
                              appearance_sha256=recalled.get("appearance_sha256")))
        else:
            needs.append(dict(need, status="NEW", template=_template(kind)))
    summary: dict[str, int] = {}
    for need in needs:
        summary[need["status"]] = summary.get(need["status"], 0) + 1
    return {"production_id": production_id, "mentions": order, "needs": needs,
            "summary": summary,
            "producible": sorted(need["character_id"] for need in needs
                                 if need["status"] in {"NEW", "EXISTING"}),
            "blocked": sorted(need["character_id"] for need in needs
                              if need["status"].startswith("BLOCKED")
                              or need["status"] == "NEEDS_REVIEW")}
