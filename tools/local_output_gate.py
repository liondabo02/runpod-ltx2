"""Yerel model çıktı kapısı: benchmark'ta düşen 3 alanı gerçek modelle yeniden ölçer.

Kullanım: python tools/local_output_gate.py [model] [--thinking-model qwen3.5:4b]
Kanıt: artifacts/local-models/gate-<zaman>.json
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ahos_core"))

from ahos.llm_executor import ModelError, ModelSettings          # noqa: E402
from ahos import local_ollama as lo                             # noqa: E402

OUT = ROOT / "artifacts" / "local-models"
SYSTEM = "Sen AHOS stüdyosunun yerel işçisisin. Türkçe ve kısa yazarsın."


def settings(model: str) -> ModelSettings:
    return ModelSettings(base_url=lo.BASE, api_key="local-only", model=model,
                         max_usd_per_run=0, input_usd_per_1k=0, output_usd_per_1k=0,
                         timeout_seconds=240)


def scenes_validator(data):
    scenes = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(scenes, list) or len(scenes) < 3:
        return False, f"scenes listesi 3+ olmalı (gelen: {len(scenes or [])})"
    if not all(isinstance(s, dict) and str(s.get("text", "")).strip() for s in scenes):
        return False, "her sahnede text olmalı"
    return True, f"{len(scenes)} sahne"


def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5-coder:1.5b"
    thinking = "qwen3.5:4b"
    if "--thinking-model" in sys.argv:
        thinking = sys.argv[sys.argv.index("--thinking-model") + 1]
    cfg = settings(model)
    rows = []

    # 1) JSON şeması: 3 sahne
    started = time.time()
    try:
        data = lo.complete_json(SYSTEM, ("6-8 yaş için 3 sahnelik çizgi film planı. "
                                         "JSON: {\"scenes\":[{\"no\":1,\"text\":\"...\"}]}"),
                                cfg, scenes_validator, retries=1)
        rows.append({"case": "scene_schema", "ok": True, "detail": f"{len(data['scenes'])} sahne",
                     "latency_s": round(time.time() - started, 1)})
    except ModelError as exc:
        rows.append({"case": "scene_schema", "ok": False, "detail": str(exc),
                     "latency_s": round(time.time() - started, 1)})

    # 2) Kod: markdown çiti temizliği + derleme
    started = time.time()
    try:
        code = lo.complete_code(SYSTEM, "def add(a, b) toplamını döndüren Python fonksiyonu yaz.",
                                cfg, entry="add", retries=1)
        rows.append({"case": "code_fence", "ok": True, "detail": code.splitlines()[0][:80],
                     "latency_s": round(time.time() - started, 1)})
    except ModelError as exc:
        rows.append({"case": "code_fence", "ok": False, "detail": str(exc),
                     "latency_s": round(time.time() - started, 1)})

    # 3) Kelime sınırı: 20 kelime ±2, bir düzeltme denemesi
    started = time.time()
    detail = None
    ok = False
    for attempt in range(2):
        prompt = "Tam olarak 20 kelimelik Türkçe bir cümle yaz."
        if attempt:
            prompt += " Sadece 20 kelime; ne eksik ne fazla."
        try:
            text = lo.sanitize_output(lo.transport(SYSTEM, prompt, cfg))
        except ModelError as exc:
            detail = str(exc)
            break
        ok, detail = lo.validate_word_count(text, 20)
        if ok:
            break
    rows.append({"case": "word_limit", "ok": ok, "detail": detail,
                 "latency_s": round(time.time() - started, 1)})

    # 4) Düşünen model: think kapatma + boş içerik kontrolü (gerçek bağlantı)
    started = time.time()
    try:
        text = lo.transport(SYSTEM, "Tek cümleyle kendini tanıt.", settings(thinking))
        rows.append({"case": f"thinking_{thinking}", "ok": bool(text.strip()),
                     "detail": f"{len(text)} karakter; içerik dolu",
                     "latency_s": round(time.time() - started, 1)})
    except ModelError as exc:
        rows.append({"case": f"thinking_{thinking}", "ok": False, "detail": str(exc),
                     "latency_s": round(time.time() - started, 1)})

    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "model": model,
              "thinking_model": thinking, "results": rows,
              "passed": sum(1 for r in rows if r["ok"]), "total": len(rows)}
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"gate-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for row in rows:
        print(f"{'PASS' if row['ok'] else 'FAIL'}  {row['case']:26s} {row['detail'][:90]} "
              f"({row['latency_s']}s)")
    print(f"TOTAL {report['passed']}/{report['total']} -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
