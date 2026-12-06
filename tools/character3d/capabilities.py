"""Karakter türü → motor yetenek matrisi.

Durumlar kanıta dayalıdır; hiçbir satır "READY" değildir. `ACTIVE` yalnız bu
makinede gerçek testle çalışan motorlar için kullanılır.
"""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))

from ahos.character_contract import CHARACTER_TYPES  # noqa: E402

from . import blender_runner  # noqa: E402


def _rows(blender: str | None) -> dict[str, dict]:
    humanoid3d_status = ("ENGINE_READY_BLENDER_MISSING" if blender is None
                         else "ENGINE_READY_UNTESTED")
    humanoid3d_reason = ("Blender kurulu değil: rig_factory/verify_rig çalıştırılamadı"
                         if blender is None else
                         "Blender var; üretim zinciri bu makinede henüz koşulmadı")
    shared_limited = ("rig_factory yalnız insan benzeri 24 kemik iskeleti üretir; "
                      "bu tür için kemik/ağırlık kuralları yok")
    return {
        "humanoid_2d": {
            "status": "ACTIVE",
            "engine": "rig2d (23 kontrol) + rig_render + ffmpeg",
            "supports": ["idle", "walk", "wave", "blink"],
            "rig": "puppet2d.basic",
            "evidence": ["ahos_core/tests/test_rig2d.py",
                         "ahos_core/tests/test_rig_render.py",
                         "ahos_core/tests/test_character_factory.py::"
                         "test_humanoid_2d_chain_model_rig_action_export_reopen"],
            "limitations": ["2D katman puppet; gerçek 3D deformasyon yok"],
            "reason": "",
        },
        "humanoid_3d": {
            "status": humanoid3d_status,
            "engine": "Blender rig_factory (24 kemik) + verify_rig + GLB denetleyici",
            "supports": ["idle", "walk", "wave", "blink", "head_turn", "arm_raise"],
            "rig": "rig_factory.v1 (24 kemik, 6 shape key, 3 action)",
            "evidence": ["tools/studio_backends/rig_factory.py",
                         "tools/studio_backends/verify_rig.py",
                         "tools/character3d/verify_character_3d.py"],
            "limitations": ["Blender executable gerekir"],
            "reason": humanoid3d_reason,
        },
        "quadruped": {"status": "BLOCKED_NO_ENGINE", "engine": None, "supports": [],
                      "rig": None, "evidence": [], "limitations": [shared_limited],
                      "reason": "dört ayak iskeleti/ağırlık kuralları yok"},
        "creature": {"status": "BLOCKED_NO_ENGINE", "engine": None, "supports": [],
                     "rig": None, "evidence": [], "limitations": [shared_limited],
                     "reason": "yaratık iskeleti/şekil kütüphanesi yok"},
        "robot": {"status": "BLOCKED_NO_ENGINE", "engine": None, "supports": [],
                  "rig": None, "evidence": [], "limitations": [shared_limited],
                  "reason": "sert yüzey/parça hiyerarşisi motoru yok"},
        "prop": {"status": "BLOCKED_NO_ENGINE", "engine": None, "supports": [],
                 "rig": None, "evidence": [],
                 "limitations": ["nesne rig/animasyon motoru yok"],
                 "reason": "prop rig ve animasyon motoru yok"},
        "narrator": {"status": "BLOCKED_VOICE_LICENSE",
                     "engine": "studio_voice (edge-tts)", "supports": ["tts"],
                     "rig": None, "evidence": [],
                     "limitations": ["görsel rig gerekmez; ses lisansı onaylı değil"],
                     "reason": "onaylı ticari ses bankası yok"},
    }


def matrix() -> dict:
    blender = blender_runner.find_blender()
    rows = _rows(blender)
    return {"blender": blender,
            "character_types": list(CHARACTER_TYPES),
            "rows": rows,
            "summary": {status: sum(1 for row in rows.values() if row["status"] == status)
                        for status in sorted({row["status"] for row in rows.values()})}}


def evaluate(kind: str) -> dict:
    """Tek tür için yetenek satırı; bilinmeyen tür fail-closed."""
    data = matrix()
    row = data["rows"].get(kind)
    if row is None:
        return {"character_type": kind, "status": "BLOCKED_UNKNOWN_TYPE",
                "producible": False, "reason": "tanımsız karakter türü",
                "engine": None, "supports": []}
    return dict(row, character_type=kind,
                producible=row["status"] == "ACTIVE")
