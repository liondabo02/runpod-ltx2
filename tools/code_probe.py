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


def probe(text: str, function: str = "add", params: int = 2,
          args=(2, 3), expect=5):
    """Sözleşmedeki imzayı AST ile doğrular, sonra kodu GERÇEKTEN çalıştırır."""
    try:
        code = lo.validate_code(text, entry=function, params=params)
        namespace: dict = {}
        exec(compile(code, "<worker>", "exec"), namespace)  # noqa: S102 - doğrulama amaçlı
        result = namespace[function](*args)
        return result == expect, f"{function}{tuple(args)} = {result} (beklenen {expect})"
    except Exception as exc:  # noqa: BLE001 - doğrulama sonucu, istisna değil
        return False, f"{type(exc).__name__}: {exc}"


def main() -> int:
    primary = sys.argv[1] if len(sys.argv) > 1 else "qwen2.5-coder:1.5b"
    contract = lo.task_contract("code.add")
    signature = contract.get("function") or {}
    function = str(signature.get("name", "add"))
    params = int(signature.get("params", 2))
    probe_spec = contract.get("probe") or {}
    args = tuple(probe_spec.get("args") or (2, 3))
    expect = probe_spec.get("expect", 5)
    instruction = contract.get("instruction") or (
        "SADECE kod: def add(a, b) iki sayının toplamını döndürsün.")
    repair = contract.get("repair_instruction") or (
        "Yalnızca ham Python kodu yaz; fonksiyon adı tam olarak `add` olsun.")

    def validator(text: str):
        return probe(text, function, params, args, expect)

    free = registry.memory_available_mb() or 0
    fallbacks = tuple(cfg(row.id, 160) for row in registry.local_candidates("code", language="tr",
                                                                          free_ram_mb=free)
                      if row.id != primary)
    started = time.time()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "primary": primary,
              "contract": "code.add", "function": function, "params": params,
              "probe": {"args": list(args), "expect": expect},
              "free_ram_mb": free, "fallbacks": [c.model for c in fallbacks]}
    try:
        text = lo.complete_text(SYSTEM, instruction, cfg(primary), validator,
                                repair_prompt=repair, retries=1, fallbacks=fallbacks)
        ok, detail = validator(text)
        report.update({"ok": ok, "detail": detail, "code": text[:300]})
    except ModelError as exc:
        report.update({"ok": False, "detail": str(exc)})
        # Başarısızlıkta ham çıktıyı sakla: "neden def add üretmedi" sorusunun kanıtı.
        try:
            raw = lo.transport(SYSTEM, instruction, cfg(primary))
            report["raw_output"] = raw[:600]
        except Exception as raw_exc:  # noqa: BLE001
            report["raw_error"] = f"{type(raw_exc).__name__}: {raw_exc}"
    report["seconds"] = round(time.time() - started, 1)
    path = ROOT / "artifacts" / "local-models" / "code-probe.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2)[:700])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
