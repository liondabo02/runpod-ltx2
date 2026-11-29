"""Gerçek işçi smoke testleri dizisi: görev → router → model → doğrulama → artefakt.

Her koşu için ayrı JSON yazar (üzerine yazmaz): artifacts/local-models/smoke-<task>.json
Kullanım: python tools/worker_smoke_series.py [task_id ...]
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ahos_core"))

from ahos import model_registry                                  # noqa: E402
from ahos.document_executor import make_document_executor        # noqa: E402
from ahos.workforce_execution import WorkItem                    # noqa: E402

OUT = ROOT / "artifacts" / "local-models"
PROMPTS = {
    "A": ("Çizgi film stüdyosu için 3 sahnelik kısa bir plan hazırla.", "studio"),
    "B": ("Yerel model işçi doğrulaması", "studio"),
    "C": ("Bölüm teslim kontrol listesi yaz.", "kalite"),
}


def run_one(task_id: str, department: str = "studio", prefer: str = "general") -> dict:
    free = int(model_registry.memory_available_mb() or 0)
    routed = model_registry.apply_local(prefer, language="tr", free_ram_mb=free)
    if not routed.get("selected"):
        routed = model_registry.apply_local("code", language="tr", free_ram_mb=free)
    row = {"generated_at": datetime.now(timezone.utc).isoformat(), "task_id": task_id,
           "department": department, "free_ram_mb": free, "routing": routed,
           "exit_code": None}
    if not routed.get("selected"):
        row.update({"success": False, "reason": "RAM/görev uygun model yok (fail-closed)",
                    "exit_code": 2})
        return row
    executor = make_document_executor(OUT / "worker")
    started = time.time()
    result = executor(WorkItem(task_id=task_id, title="Yerel model işçi görevi",
                               department=department,
                               required_capabilities=frozenset({"document"})),
                      "document-worker-local")
    row.update({"success": bool(result.success), "summary": result.summary,
                "artifacts": list(getattr(result, "artifacts", ()) or ()),
                "seconds": round(time.time() - started, 1),
                "exit_code": 0 if result.success else 1})
    artifact = Path(result.artifacts[0]) if getattr(result, "artifacts", None) else None
    if artifact and artifact.exists():
        text = artifact.read_text(encoding="utf-8")
        row["artifact"] = {"path": str(artifact), "chars": len(text)}
    return row


def main() -> int:
    ids = sys.argv[1:] or ["LOCAL-SMOKE-101"]
    rows = [run_one(task_id) for task_id in ids]
    path = OUT / "smoke-series.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(f"{row['task_id']}: success={row['success']} exit={row['exit_code']} "
              f"model={row['routing'].get('model')} summary={str(row.get('summary'))[:80]}")
    return 0 if all(row["success"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
