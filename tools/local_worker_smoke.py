"""Gerçek işçi görevi: apply_local → model seçimi → çıktı → artefakt kaydı (ücretsiz).

Kullanım: python tools/local_worker_smoke.py
Kanıt: artifacts/local-models/worker-smoke.json
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ahos_core"))

from ahos import model_registry                                   # noqa: E402
from ahos.document_executor import make_document_executor         # noqa: E402
from ahos.workforce_execution import WorkItem                     # noqa: E402


def main() -> int:
    out_root = ROOT / "artifacts" / "local-models" / "worker"
    free_mb = int(model_registry.memory_available_mb() or 0)
    routed = model_registry.apply_local("general", language="tr", free_ram_mb=max(free_mb, 0))
    if not routed.get("selected"):
        # Genel görev 4B düşünen modeli gerektiriyor olabilir; kod işçisiyle devam et.
        routed = model_registry.apply_local("code", language="tr", free_ram_mb=max(free_mb, 0))
    rows = {"generated_at": datetime.now(timezone.utc).isoformat(), "free_ram_mb": free_mb,
            "routing": routed}
    if not routed.get("selected"):
        rows["result"] = {"success": False, "reason": "RAM/görev uygun model yok (fail-closed)"}
        (ROOT / "artifacts" / "local-models" / "worker-smoke.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        print("NO_MODEL:", routed)
        return 2

    item = WorkItem(task_id=(sys.argv[1] if len(sys.argv) > 1 else "LOCAL-SMOKE-001"),
                    title="Yerel model işçi doğrulaması",
                    department="studio", required_capabilities=frozenset({"document"}))
    executor = make_document_executor(out_root)
    started = time.time()
    result = executor(item, "document-worker-local")
    rows["result"] = {"success": result.success, "summary": result.summary,
                      "artifacts": list(getattr(result, "artifacts", ()) or ()),
                      "seconds": round(time.time() - started, 1)}
    artifact = Path(result.artifacts[0]) if getattr(result, "artifacts", None) else None
    if artifact and artifact.exists():
        text = artifact.read_text(encoding="utf-8")
        rows["artifact"] = {"path": str(artifact), "chars": len(text),
                            "first_line": text.splitlines()[0][:120]}
    path = ROOT / "artifacts" / "local-models" / "worker-smoke.json"
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rows, ensure_ascii=False, indent=2)[:1200])
    return 0 if rows["result"]["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
