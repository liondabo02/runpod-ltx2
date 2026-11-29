"""Proje bağlı olmayan departmanlar için belge üretici yürütücü.

Kod projesi olmayan departmanlar (veri, finans, güvenlik, kalite, araştırma,
pazarlama, satış, destek, operasyon, altyapı, holding, stüdyo) için gerçek üretim
yapan tek yol: modelden profesyonel bir belge istemek ve diske yazmak.

Kurallar:
* Model yoksa başarısız döner (sahte başarı yok).
* Çıktı 200 karakterden kısaysa teslim sayılmaz.
* Dosya artefakt olarak kaydedilir; bağımsız ``_document_qa`` bunu doğrular.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROMPT_SYSTEM = (
    "Sen bir holding departmanının kıdemli uzmanısın. Türkçe, net ve "
    "profesyonel yazarsın. Yalnızca istenen belgeyi üretirsin."
)

PROMPT_TEMPLATE = (
    "Departman: {department}\n"
    "Görev: {title}\n"
    "İş kimliği: {task_id}\n\n"
    "Bu görev için kısa ve kullanılabilir bir teslim belgesi yaz.\n"
    "Kurallar:\n"
    "- Markdown başlıkları kullan.\n"
    "- 150-200 kelime yeter; boş cümle yerine somut madde ver.\n"
    "- En az 3 uygulanabilir öneri ekle.\n"
    "- Sonuna '## Özet' bölümü koy.\n"
)


def validate_deliverable(text: str, contract: dict | None = None) -> dict:
    """Belge sözleşmesini ölçer: uzunluk, başlıklar, madde sayısı, istem yankısı.

    Dönen sözlük her kuralın sayısal/sözel kanıtını ve ``ok`` kararını taşır.
    Sözleşme yoksa yalnız eski 200 karakter kuralı uygulanır (``contract_missing``).
    """
    body = (text or "").strip()
    words = [w for w in re.split(r"\s+", body) if w]
    headings = re.findall(r"^#{1,3}\s+.+$", body, re.M)
    bullets = re.findall(r"^\s*[-*]\s+\S+", body, re.M)
    facts = {
        "chars": len(body),
        "words": len(words),
        "headings": len(headings),
        "bullets": len(bullets),
        "contract_missing": contract is None,
    }
    if not contract:
        facts["ok"] = len(body) >= 200
        return facts

    missing = [h for h in contract.get("required_headings", ())
               if h.lower() not in body.lower()]
    hits = [p for p in contract.get("forbidden_phrases", ()) if p.lower() in body.lower()]
    facts.update({
        "missing_headings": missing,
        "forbidden_hits": hits,
        "min_chars": contract.get("min_chars", 0),
        "min_words": contract.get("min_words", 0),
        "min_bullets": contract.get("min_bullets", 0),
    })
    facts["ok"] = (
        len(body) >= int(contract.get("min_chars", 0))
        and len(words) >= int(contract.get("min_words", 0))
        and not missing
        and not hits
        and len(bullets) >= int(contract.get("min_bullets", 0))
    )
    return facts


def make_document_executor(artifacts_root: str | Path, *, settings=None):
    """Return a WorkerExecutor that writes a real markdown deliverable."""

    root = Path(artifacts_root)

    def _execute(item, worker_id: str):
        from .llm_executor import ModelError, http_transport, load_settings
        from .worker_runtime import WorkerExecutionResult

        active = settings or load_settings()
        routed = {"selected": True, "reason": "çağıran ayarı verdi"}
        if active is None:
            # Görev türüne göre model seçimi: önce düzyazı (`document`), yoksa küçük model.
            from . import model_registry as registry
            for task in ("document", "general", "code"):
                routed = registry.apply_local(task, language="tr")
                if routed.get("selected"):
                    active = load_settings()
                    break
            if active is None:
                return WorkerExecutionResult(
                    task_id=item.task_id,
                    worker_id=worker_id,
                    success=False,
                    summary=("belge üretici: BLOCKED — uygun yerel model yok ya da RAM yetersiz "
                             f"({routed.get('reason', 'seçim yapılamadı')})"),
                )

        # Uzun yanıt tünelde zaman aşımına düşüyordu: 700 token + 300 sn sınır.
        from dataclasses import replace as _replace

        active = _replace(
            active,
            max_tokens=700,
            timeout_seconds=max(float(active.timeout_seconds), 300.0),
            response_format="text",   # belge işçisi düz metin ister, JSON şeması değil
        )

        prompt = PROMPT_TEMPLATE.format(
            department=item.department,
            title=item.title,
            task_id=item.task_id,
        )
        try:
            raw = http_transport(PROMPT_SYSTEM, prompt, active)
        except ModelError as exc:
            return WorkerExecutionResult(
                task_id=item.task_id,
                worker_id=worker_id,
                success=False,
                summary=f"belge üretici model hatası: {exc}",
            )

        text = (raw or "").strip()
        try:
            from .local_ollama import task_contract
            contract = task_contract("doc.deliverable") or None
        except Exception:  # noqa: BLE001 - sözleşme yoksa eski kural
            contract = None
        facts = validate_deliverable(text, contract)
        if not facts["ok"]:
            return WorkerExecutionResult(
                task_id=item.task_id,
                worker_id=worker_id,
                success=False,
                summary=("belge sözleşmesi geçmedi: "
                         f"{json.dumps(facts, ensure_ascii=False)[:300]}"),
            )

        safe_task = re.sub(r"[^A-Za-z0-9._-]+", "_", item.task_id).strip("._") or "task"
        destination = root / safe_task
        destination.mkdir(parents=True, exist_ok=True)
        path = destination / "deliverable.md"
        path.write_text(
            f"# {item.title}\n\n"
            f"- Görev: {item.task_id}\n- Departman: {item.department}\n"
            f"- İşçi: {worker_id}\n\n{text}\n",
            encoding="utf-8",
        )

        return WorkerExecutionResult(
            task_id=item.task_id,
            worker_id=worker_id,
            success=True,
            summary=(
                f"belge üretildi ({len(text)} karakter); çıktı: {path.name}; "
                f"sözleşme: {facts['words']} kelime, {facts['headings']} başlık, "
                f"{facts['bullets']} madde"
            ),
            artifacts=(str(path),),
        )

    return _execute
