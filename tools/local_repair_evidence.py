"""1.5B'nin iki zayıf alanını onarım + fallback ile ölçer (gerçek model, ücretsiz).

Kullanım: python tools/local_repair_evidence.py
Kanıt: artifacts/local-models/repair-evidence.json
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ahos_core"))

from ahos.llm_executor import ModelError, ModelSettings      # noqa: E402
from ahos import local_ollama as lo                           # noqa: E402
from ahos import model_registry as registry                   # noqa: E402

SYSTEM = "Sen AHOS stüdyosunun yerel işçisisin. Kısa ve kuralına uygun yazarsın."


def cfg(model: str, max_tokens: int = 400) -> ModelSettings:
    return ModelSettings(base_url=lo.BASE, api_key="local-only", model=model,
                         max_usd_per_run=0, input_usd_per_1k=0, output_usd_per_1k=0,
                         timeout_seconds=240, max_tokens=max_tokens)


def fallbacks_for(task: str, primary: str) -> tuple[ModelSettings, ...]:
    free = registry.memory_available_mb() or 0
    rows = registry.local_candidates(task, language="tr", free_ram_mb=free)
    return tuple(cfg(row.id, 400) for row in rows if row.id != primary)


def word_case(primary: str) -> dict:
    started = time.time()
    try:
        text = lo.complete_text(
            SYSTEM, "Tam olarak 20 kelimelik Türkçe bir cümle yaz.",
            cfg(primary, 200),
            lambda t: lo.validate_word_count(t, 20),
            repair_prompt=("Yalnızca 20 kelimeden oluşan TEK bir Türkçe cümle yaz. "
                           "Ne eksik ne fazla; sayı belirtme, açıklama ekleme."),
            retries=1, fallbacks=fallbacks_for("general", primary))
        ok, detail = lo.validate_word_count(text, 20)
        return {"case": "word_limit", "ok": ok, "detail": detail,
                "text": text[:200], "seconds": round(time.time() - started, 1)}
    except ModelError as exc:
        return {"case": "word_limit", "ok": False, "detail": str(exc),
                "seconds": round(time.time() - started, 1)}


def code_case(primary: str) -> dict:
    started = time.time()

    def validator(text: str):
        try:
            lo.validate_code(text, entry="add")
            return True, "derlendi ve add tanımlı"
        except ModelError as exc:
            return False, str(exc)

    try:
        text = lo.complete_text(
            SYSTEM, "SADECE Python kodu: def add(a, b) toplamını döndürsün.",
            cfg(primary, 200), validator,
            repair_prompt=("Yalnızca ham Python kodu yaz. Fonksiyonun adı tam olarak `add` olmalı. "
                           "Markdown çiti, açıklama ve örnek yok."),
            retries=1, fallbacks=fallbacks_for("code", primary))
        return {"case": "code_entry", "ok": True, "detail": "add tanımlı",
                "text": text[:200], "seconds": round(time.time() - started, 1)}
    except ModelError as exc:
        return {"case": "code_entry", "ok": False, "detail": str(exc),
                "seconds": round(time.time() - started, 1)}


def main() -> int:
    primary = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5-coder:1.5b"
    report = {"generated_at": datetime.now(timezone.utc).isoformat(),
              "primary": primary, "free_ram_mb": registry.memory_available_mb()}
    report["word_limit"] = word_case(primary)
    report["code_entry"] = code_case(primary)
    report["passed"] = sum(1 for key in ("word_limit", "code_entry") if report[key]["ok"])
    path = ROOT / "artifacts" / "local-models" / "repair-evidence.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for key in ("word_limit", "code_entry"):
        row = report[key]
        print(f"{'PASS' if row['ok'] else 'FAIL'} {key}: {row['detail'][:100]} ({row['seconds']}s)")
    print("TOTAL", report["passed"], "/2 ->", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
