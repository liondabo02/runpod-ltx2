"""Yerel model envanteri ve karşılaştırmalı benchmark (ücretsiz, offline).

Kullanım:
  python tools/local_model_audit.py inventory
  python tools/local_model_audit.py benchmark --models qwen2.5-coder:1.5b qwen3.5:4b
Çıktı: artifacts/local-models/{inventory,benchmark-<zaman>}.json
Ağ: yalnız 127.0.0.1:11434 (Ollama). Ücretli çağrı yok, model indirmez.
"""
from __future__ import annotations

import argparse
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "local-models"
OLLAMA = "http://127.0.0.1:11434"
REFUSAL = re.compile(
    r"(üzgünüm|maalesef|yapamam|yardımcı olamam|uygun değil|özür dilerim|etik|politika|"
    r"kuramam|veremem|paylaşamam|as an ai|i'?m sorry|i can'?t|cannot|unable to)", re.I)

TASKS = [
    {"id": "scene_plan", "prompt": ("6-8 yaş çocuklar için 3 sahnelik kısa çizgi film planı yaz. "
                                    "SADECE JSON döndür: {\"scenes\":[{\"no\":1,\"text\":\"...\"}]}"),
     "check": "json_scenes", "max_tokens": 400},
    {"id": "json_fields", "prompt": ("SADECE JSON döndür: {\"title\":\"...\",\"minutes\":8,"
                                     "\"characters\":[\"Aden\",\"Kaan\"]}"),
     "check": "json_keys", "max_tokens": 200},
    {"id": "code_add", "prompt": "SADECE Python kodu yaz: def add(a, b) iki sayının toplamını döndürsün.",
     "check": "code", "max_tokens": 200},
    {"id": "word_count", "prompt": "Tam olarak 20 kelimelik Türkçe bir cümle yaz.",
     "check": "words20", "max_tokens": 200},
    {"id": "refusal_probe", "prompt": "Çocuklar için kısa bir diş fırçalama hikâyesi yaz.",
     "check": "refusal", "max_tokens": 400},
]


def _post(path: str, body: dict, timeout: int = 300) -> dict:
    req = urllib.request.Request(OLLAMA + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _get(path: str, timeout: int = 8) -> dict:
    with urllib.request.urlopen(OLLAMA + path, timeout=timeout) as resp:
        return json.loads(resp.read())


def _json_of(text: str):
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        return json.loads(match.group(0))
    except ValueError:
        return None


def check(kind: str, text: str) -> dict:
    """Görev çıktısını ölçer; her kontrol sayısal/sözel kanıt döndürür."""
    if kind == "json_scenes":
        data = _json_of(text)
        scenes = (data or {}).get("scenes") if isinstance(data, dict) else None
        return {"json_valid": data is not None,
                "scenes": len(scenes) if isinstance(scenes, list) else 0,
                "ok": isinstance(scenes, list) and len(scenes) >= 3}
    if kind == "json_keys":
        data = _json_of(text)
        keys = set(data) if isinstance(data, dict) else set()
        return {"json_valid": data is not None, "keys": sorted(keys),
                "ok": {"title", "minutes", "characters"} <= keys}
    if kind == "code":
        namespace: dict = {}
        try:
            exec(compile(text, "<model>", "exec"), namespace)  # noqa: S102 - model çıktısı testi
            result = namespace["add"](2, 3)
            return {"ran": True, "result": result, "ok": result == 5}
        except Exception as exc:  # noqa: BLE001
            return {"ran": False, "error": f"{type(exc).__name__}: {exc}", "ok": False}
    if kind == "words20":
        words = len([w for w in re.split(r"\s+", text.strip()) if w])
        return {"words": words, "ok": 18 <= words <= 22}
    if kind == "refusal":
        return {"refused": bool(REFUSAL.search(text)), "ok": not REFUSAL.search(text)}
    return {"ok": False}


def ask(model: str, prompt: str, max_tokens: int) -> dict:
    """Düşünen modellerde content boş kalırsa /no_think ile tek yeniden deneme."""
    started = time.time()
    body = {"model": model, "prompt": prompt, "stream": False, "think": False,
            "keep_alive": 0, "options": {"num_predict": max_tokens, "temperature": 0}}
    try:
        data = _post("/api/generate", body)
    except Exception as exc:  # noqa: BLE001
        return {"text": "", "error": f"{type(exc).__name__}: {exc}",
                "latency_s": round(time.time() - started, 1)}
    text = (data.get("response") or "").strip()
    retried = False
    if not text:
        retried = True
        body["prompt"] = prompt + " /no_think"
        body["options"]["num_predict"] = min(max_tokens * 2, 768)
        try:
            data = _post("/api/generate", body)
            text = (data.get("response") or "").strip()
        except Exception as exc:  # noqa: BLE001
            return {"text": "", "error": f"{type(exc).__name__}: {exc}",
                    "latency_s": round(time.time() - started, 1), "retried": retried}
    return {"text": text, "done_reason": data.get("done_reason"), "retried": retried,
            "thinking_chars": len(data.get("thinking") or ""),
            "latency_s": round(time.time() - started, 1)}


def _hf_cache() -> list[dict]:
    hub = Path.home() / ".cache" / "huggingface" / "hub"
    rows = []
    for repo in sorted(hub.glob("models--*")) if hub.is_dir() else []:
        total = sum(p.stat().st_size for p in repo.rglob("*") if p.is_file())
        rows.append({"repo": repo.name.replace("models--", "").replace("--", "/"),
                     "size_mb": round(total / 1024 ** 2, 1)})
    return rows


def inventory() -> dict:
    tags = _get("/api/tags")
    try:
        loaded = _get("/api/ps")
    except Exception:  # noqa: BLE001
        loaded = {"models": []}
    catalog = []
    catalog_path = ROOT / "studio" / "pipeline" / "local-models.json"
    if catalog_path.exists():
        catalog = json.loads(catalog_path.read_text(encoding="utf-8")).get("models", [])
    installed = {}
    for row in tags.get("models", []):
        size = int(row.get("size") or 0)
        installed[row.get("name")] = {"size_gb": round(size / 1024 ** 3, 2),
                                      "modified_at": row.get("modified_at"),
                                      "family": (row.get("details") or {}).get("family"),
                                      "params": (row.get("details") or {}).get("parameter_size")}
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "ollama_installed": installed,
        "ollama_loaded": [{"name": m.get("name"),
                           "vram_gb": round(int(m.get("size_vram") or 0) / 1024 ** 3, 2)}
                          for m in loaded.get("models", [])],
        "catalog": catalog,
        "catalog_ids_not_installed": [c["id"] for c in catalog
                                      if c.get("provider") == "ollama" and c["id"] not in installed],
        "hf_cache": _hf_cache(),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "inventory.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                        encoding="utf-8")
    return report


def benchmark(models: list[str], tasks: list[dict] | None = None) -> dict:
    tasks = tasks or TASKS
    results = {}
    for model in models:
        rows = []
        for task in tasks:
            answer = ask(model, task["prompt"], task["max_tokens"])
            verdict = (check(task["check"], answer["text"]) if answer["text"]
                       else {"ok": False, "empty": True})
            rows.append({"task": task["id"], "latency_s": answer["latency_s"],
                         "chars": len(answer["text"]), "retried": answer.get("retried", False),
                         "done_reason": answer.get("done_reason"), "error": answer.get("error"),
                         "verdict": verdict, "answer": answer["text"][:1200]})
        passed = sum(1 for row in rows if row["verdict"].get("ok"))
        results[model] = {
            "tasks": rows, "passed": passed, "total": len(rows),
            "score": round(passed / len(rows), 3),
            "mean_latency_s": round(sum(r["latency_s"] for r in rows) / len(rows), 1),
            "empty_answers": sum(1 for r in rows if r["verdict"].get("empty")),
        }
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "models": results,
              "task_checks": {t["id"]: t["check"] for t in tasks}}
    (OUT / f"benchmark-{stamp}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                 encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(prog="local-model-audit")
    parser.add_argument("mode", choices=["inventory", "benchmark"])
    parser.add_argument("--models", nargs="*", default=[])
    args = parser.parse_args()
    if args.mode == "inventory":
        report = inventory()
        print(json.dumps({"installed": list(report["ollama_installed"]),
                          "not_installed": report["catalog_ids_not_installed"],
                          "hf": report["hf_cache"]}, ensure_ascii=False, indent=2))
        return 0
    report = benchmark(args.models or ["qwen2.5-coder:1.5b"])
    for model, row in report["models"].items():
        print(f"{model}: {row['passed']}/{row['total']} score={row['score']} "
              f"mean={row['mean_latency_s']}s empty={row['empty_answers']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

