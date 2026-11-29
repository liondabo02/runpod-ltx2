"""Kısa ve DOĞRULANABİLİR kod görevi: üretilen kodu çalıştırıp sonucu ölçer.

Fark: önceki ölçüm yalnız derliyordu; burada `add(2, 3) == 5` gerçekten çalıştırılır.
Kullanım: python tools/code_probe.py [model]
Kanıt: artifacts/local-models/code-probe.json
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ahos_core"))

from ahos.llm_executor import ModelError, ModelSettings   # noqa: E402
from ahos import local_ollama as lo                        # noqa: E402
from ahos import model_registry as registry                # noqa: E402

SYSTEM = "Sen kısa kod yazan bir asistansın. Yalnızca istenen kodu verirsin."


def cfg(model: str, max_tokens: int = 160) -> ModelSettings:
    return ModelSettings(base_url=lo.BASE, api_key="local-only", model=model,
                         max_usd_per_run=0, input_usd_per_1k=0, output_usd_per_1k=0,
                         timeout_seconds=180, max_tokens=max_tokens)


def probe(text: str):
    """Kodu derler, `add` tanımını bulur ve GERÇEKTEN çalıştırır; istisna yutulmaz."""
    try:
        code = lo.validate_code(text, entry="add")
        namespace: dict = {}
        exec(compile(code, "<worker>", "exec"), namespace)  # noqa: S102 - doğrulama amaçlı
        result = namespace["add"](2, 3)
        return result == 5, f"add(2, 3) = {result}"
    except Exception as exc:  # noqa: BLE001 - doğrulama sonucu, istisna değil
        return False, f"{type(exc).__name__}: {exc}"


def main() -> int:
    primary = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5-coder:1.5b"
    free = registry.memory_available_mb() or 0
    fallbacks = tuple(cfg(row.id, 160) for row in registry.local_candidates("code", language="tr",
                                                                          free_ram_mb=free)
                      if row.id != primary)
    started = time.time()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "primary": primary,
              "free_ram_mb": free, "fallbacks": [c.model for c in fallbacks]}
    try:
        text = lo.complete_text(SYSTEM, "SADECE kod: def add(a, b) iki sayının toplamını döndürsün.",
                                cfg(primary), probe,
                                repair_prompt=("Yalnızca ham Python kodu yaz; fonksiyon adı tam olarak "
                                               "`add` olsun; markdown çiti ve açıklama yok."),
                                retries=1, fallbacks=fallbacks)
        ok, detail = probe(text)
        report.update({"ok": ok, "detail": detail, "code": text[:300]})
    except ModelError as exc:
        report.update({"ok": False, "detail": str(exc)})
    report["seconds"] = round(time.time() - started, 1)
    path = ROOT / "artifacts" / "local-models" / "code-probe.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:700])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
