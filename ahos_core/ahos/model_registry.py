"""Kod modeli seçimi: katmanlı, ücretsizden başlayan, ölçülebilir yönlendirme.

Sorun: tek bir yerel 7B modelle kod görevleri başarısız oluyordu. Profesyonel
çözüm tek model değil, **katmanlı yedekleme**:

1. `local`     — ollama (qwen2.5-coder:7b)        0 $, çevrimdışı
2. `nim`       — NVIDIA NIM ücretsiz kademe        0 $ (kredi), 40 istek/dk
                  qwen/qwen3-coder-480b-a35b-instruct (ajanlı kod için eğitilmiş)
3. `openrouter`— :free SKU'lar                     0 $, model başına ~200 istek/gün
4. `deepseek`  — ücretli son çare                  ~0,25 $/M çıktı

Bu modül anahtarların varlığına bakar, erişilebilirliği ölçer ve **görev sınıfına**
göre (kod / belge / genel) en iyi kullanılabilir sağlayıcıyı seçer. Seçim
`AHOS_LLM_BASE_URL`, `AHOS_LLM_MODEL`, `AHOS_LLM_API_KEY` değişkenlerine yazılır;
böylece mevcut yürütücü kodu değişmeden çalışır.

Ücretli sağlayıcı yalnızca `AHOS_ALLOW_PAID_LLM=1` ise seçilir.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    model: str
    api_key_env: str
    tier: str                 # local | free | paid
    best_for: tuple[str, ...]  # code | document | general
    note: str = ""


PROVIDERS: tuple[Provider, ...] = (
    Provider(
        name="local",
        base_url="http://127.0.0.1:11500/v1",
        model="qwen2.5-coder:7b",
        api_key_env="AHOS_LLM_API_KEY",
        tier="local",
        best_for=("code", "document", "general"),
        note="tünel/ollama; 0 $, çevrimdışı, küçük görevler",
    ),
    Provider(
        name="nim",
        base_url="https://integrate.api.nvidia.com/v1",
        model="qwen/qwen3-coder-480b-a35b-instruct",
        api_key_env="NVIDIA_NIM_API_KEY",
        tier="free",
        best_for=("code",),
        note="ücretsiz kademe; 480B sınıfı, 40 istek/dk, ajanlı kod için eğitilmiş",
    ),
    Provider(
        name="openrouter-free",
        base_url="https://openrouter.ai/api/v1",
        model="qwen/qwen3-coder:free",
        api_key_env="OPENROUTER_API_KEY",
        tier="free",
        best_for=("code", "general"),
        note="ücretsiz SKU; model başına ~200 istek/gün",
    ),
    Provider(
        name="deepseek",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        api_key_env="DEEPSEEK_API_KEY",
        tier="paid",
        best_for=("code", "document", "general"),
        note="son çare; ~0,25 $/M çıktı tokenı",
    ),
)


def _has_key(provider: Provider) -> bool:
    value = os.environ.get(provider.api_key_env, "").strip()
    if provider.tier == "local":
        return True
    return bool(value)


def _reachable(provider: Provider, timeout: float = 4.0) -> bool:
    """Sağlayıcı erişilebilir mi (yalnız GET /models; ücret oluşturmaz)."""

    request = urllib.request.Request(
        provider.base_url.rstrip("/") + "/models",
        headers={"Authorization": f"Bearer {os.environ.get(provider.api_key_env, 'x')}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return False


def candidates(task: str = "code", *, probe: bool = False) -> list[Provider]:
    """Görev sınıfına uygun, anahtarı tanımlı sağlayıcılar (ücretsiz önce)."""

    allow_paid = os.environ.get("AHOS_ALLOW_PAID_LLM", "0").strip().lower() in {"1", "true", "yes", "on"}
    order = {"local": 0, "free": 1, "paid": 2}
    found = [
        provider for provider in PROVIDERS
        if task in provider.best_for and _has_key(provider)
        and (provider.tier != "paid" or allow_paid)
    ]
    found.sort(key=lambda provider: (order.get(provider.tier, 9), PROVIDERS.index(provider)))
    if probe:
        found = [provider for provider in found if _reachable(provider)]
    return found


def choose(task: str = "code", *, probe: bool = True) -> Provider | None:
    options = candidates(task, probe=probe)
    if options:
        return options[0]
    # erişim ölçümü hepsini düşürdüyse en az birini yine de dene
    fallback = candidates(task, probe=False)
    return fallback[0] if fallback else None


def apply(provider: Provider) -> dict:
    """Seçilen sağlayıcıyı mevcut yürütücü değişkenlerine yaz."""

    os.environ["AHOS_LLM_BASE_URL"] = provider.base_url
    os.environ["AHOS_LLM_MODEL"] = provider.model
    key = os.environ.get(provider.api_key_env, "").strip()
    if key:
        os.environ["AHOS_LLM_API_KEY"] = key
    os.environ["AHOS_LLM_FREE"] = "1" if provider.tier != "paid" else "0"
    return {
        "provider": provider.name,
        "tier": provider.tier,
        "base_url": provider.base_url,
        "model": provider.model,
        "key_from": provider.api_key_env,
        "has_key": bool(key) or provider.tier == "local",
        "note": provider.note,
    }


def status(*, probe: bool = True) -> dict:
    rows = []
    for provider in PROVIDERS:
        rows.append({
            "name": provider.name,
            "tier": provider.tier,
            "model": provider.model,
            "has_key": _has_key(provider),
            "reachable": _reachable(provider) if probe else None,
            "note": provider.note,
        })
    chosen = choose("code", probe=probe)
    return {
        "providers": rows,
        "chosen_for_code": chosen.name if chosen else None,
        "paid_allowed": os.environ.get("AHOS_ALLOW_PAID_LLM", "0"),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):  # pragma: no cover
        pass

    parser = argparse.ArgumentParser(prog="ahos-model", description="kod modeli seçimi")
    parser.add_argument("--status", action="store_true", help="sağlayıcı durumları")
    parser.add_argument("--choose", choices=["code", "document", "general"], default=None)
    parser.add_argument("--apply", action="store_true", help="seçimi ortama yaz")
    parser.add_argument("--no-probe", action="store_true")
    args = parser.parse_args(argv)

    if args.choose:
        provider = choose(args.choose, probe=not args.no_probe)
        if provider is None:
            print(json.dumps({"ok": False, "reason": "kullanılabilir sağlayıcı yok"}, ensure_ascii=False))
            return 2
        result = apply(provider) if args.apply else {"provider": provider.name, "model": provider.model}
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    print(json.dumps(status(probe=not args.no_probe), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# --------------------------------------------------------------- yerel katalog
# Kurulu yerel modellerin yetenek kataloğu. Model adları kodda değil,
# `studio/pipeline/local-models.json` içinde tutulur. Router; görev + dil +
# boş RAM'e göre seçim yapar, böylece aynı anda RAM'e sığmayan model yüklenmez.

DEFAULT_LOCAL_MODELS = (
    Path(__file__).resolve().parents[2] / "studio" / "pipeline" / "local-models.json"
)


@dataclass(frozen=True)
class LocalModel:
    """Tek bir yerel model kaydı (config'ten okunur)."""

    id: str
    provider: str
    transport: str
    tasks: tuple[str, ...]
    languages: tuple[str, ...]
    context: int
    max_output: int
    ram_mb: int
    thinking: bool
    priority: int
    license: str
    license_status: str
    note: str = ""

    @property
    def usable(self) -> bool:
        """Doğrulanmamış ağırlık/lisans ile üretime gidilmez (fail-closed)."""
        return self.license_status in {"verified", "unverified"} and self.ram_mb > 0


def local_models(path: Path | str | None = None) -> list[LocalModel]:
    """Katalog dosyasını okur; eksik/bozuksa boş liste (sessiz uydurma yok)."""

    target = Path(path or os.environ.get("AHOS_LOCAL_MODELS_JSON") or DEFAULT_LOCAL_MODELS)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found: list[LocalModel] = []
    for row in raw.get("models", []):
        try:
            found.append(
                LocalModel(
                    id=str(row["id"]),
                    provider=str(row.get("provider", "ollama")),
                    transport=str(row.get("transport", "ollama-http")),
                    tasks=tuple(str(t) for t in row.get("tasks", ())),
                    languages=tuple(str(l) for l in row.get("languages", ())),
                    context=int(row.get("context", 0)),
                    max_output=int(row.get("max_output", 0)),
                    ram_mb=int(row.get("ram_mb", 0)),
                    thinking=bool(row.get("thinking", False)),
                    priority=int(row.get("priority", 100)),
                    license=str(row.get("license", "")),
                    license_status=str(row.get("license_status", "unverified")),
                    note=str(row.get("note", "")),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(found, key=lambda model: (model.priority, model.id))


def memory_available_mb() -> int | None:
    """Boş fiziksel RAM (MiB); ölçülemezse ``None`` (kısıt uygulanmaz)."""

    try:
        from .local_ollama import memory_available

        return int(memory_available() // (1024 * 1024))
    except Exception:  # noqa: BLE001 - ölçüm yoksa çağıran karar verir
        return None


def local_candidates(
    task: str = "general",
    *,
    language: str | None = "tr",
    free_ram_mb: int | None = None,
    models: list[LocalModel] | None = None,
    include_heavy: bool = False,
) -> list[LocalModel]:
    """Göreve uygun, RAM'e sığan yerel modeller (öncelik sırasıyla)."""

    catalog = local_models() if models is None else models
    budget = memory_available_mb() if free_ram_mb is None else free_ram_mb
    chosen: list[LocalModel] = []
    for model in catalog:
        if not model.usable:
            continue
        if task not in model.tasks:
            continue
        if language and language not in model.languages and "multi" not in model.languages:
            continue
        if model.thinking and not include_heavy and budget is not None and model.ram_mb > budget:
            continue
        if budget is not None and model.ram_mb > budget:
            continue
        chosen.append(model)
    return chosen


def choose_local(
    task: str = "general",
    *,
    language: str | None = "tr",
    free_ram_mb: int | None = None,
    models: list[LocalModel] | None = None,
) -> LocalModel | None:
    """En uygun yerel modeli döndürür; hiçbiri sığmıyorsa ``None``."""

    options = local_candidates(task, language=language, free_ram_mb=free_ram_mb, models=models)
    return options[0] if options else None


def apply_local(
    task: str = "general",
    *,
    language: str | None = "tr",
    free_ram_mb: int | None = None,
    models: list[LocalModel] | None = None,
) -> dict:
    """Seçilen yerel modeli işçilerin okuduğu ortam değişkenlerine yazar.

    İşçi ajanları ``llm_executor.load_settings`` üzerinden okur; böylece ayrı bir
    model sunucusu/paralel altyapı gerekmez. Hiçbir model sığmıyorsa ortam
    değiştirilmez ve ``selected: False`` döner (fail-closed).
    """

    model = choose_local(task, language=language, free_ram_mb=free_ram_mb, models=models)
    if model is None:
        return {"selected": False, "task": task, "language": language,
                "reason": "göreve uygun ve RAM'e sığan yerel model yok"}
    os.environ["AHOS_LLM_BASE_URL"] = "http://127.0.0.1:11434/v1"
    os.environ["AHOS_LLM_MODEL"] = model.id
    os.environ["AHOS_LLM_API_KEY"] = "local-only"
    os.environ["AHOS_LLM_FREE"] = "1"          # ücretsiz yerel uç: ücretli kapı açılmaz
    return {"selected": True, "task": task, "language": language, "model": model.id,
            "ram_mb": model.ram_mb, "thinking": model.thinking,
            "license": model.license, "license_status": model.license_status,
            "fallbacks": [row.id for row in local_candidates(task, language=language,
                                                             free_ram_mb=free_ram_mb,
                                                             models=models)][1:]}
