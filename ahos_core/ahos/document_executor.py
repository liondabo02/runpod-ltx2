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


def _trigrams(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", (text or "").lower())
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def echo_ratio(text: str, prompt: str) -> float:
    """Çıktının istemle ortak 3'lü kelime öbeği oranı (istem yankısı ölçüsü)."""
    out, src = _trigrams(text), _trigrams(prompt)
    if not out or not src:
        return 0.0
    return round(len(out & src) / len(out), 3)


def repetition_ratio(text: str, n: int = 6) -> float:
    """Aynı n'li kelime öbeğinin tekrar oranı (döngü/tekrar ölçüsü)."""
    words = re.findall(r"\w+", (text or "").lower())
    grams = [tuple(words[i:i + n]) for i in range(max(0, len(words) - n + 1))]
    if not grams:
        return 0.0
    return round(1 - len(set(grams)) / len(grams), 3)


def validate_deliverable(text: str, contract: dict | None = None, prompt: str | None = None) -> dict:
    """Belge sözleşmesini ölçer ve karar verir: APPROVED / NEEDS_REVIEW / REJECTED.

    Sayısal eşikler + başlık/madde/istem-yankısı kuralları birlikte değerlendirilir.
    Yankı veya tekrar şüphesi varsa APPROVED verilmez (en fazla NEEDS_REVIEW).
    """
    body = (text or "").strip()
    words = [w for w in re.split(r"\s+", body) if w]
    headings = re.findall(r"^#{1,3}\s+.+$", body, re.M)
    bullets = re.findall(r"^\s*[-*]\s+\S+", body, re.M)
    facts = {"chars": len(body), "words": len(words), "headings": len(headings),
             "bullets": len(bullets), "contract_missing": contract is None}
    if prompt:
        facts["echo_ratio"] = echo_ratio(body, prompt)
    facts["repetition_ratio"] = repetition_ratio(body)

    if not contract:
        facts["verdict"] = "NEEDS_REVIEW" if len(body) >= 200 else "REJECTED"
        facts["ok"] = facts["verdict"] == "NEEDS_REVIEW"
        return facts

    missing = [h for h in contract.get("required_headings", ()) if h.lower() not in body.lower()]
    hits = [p for p in contract.get("forbidden_phrases", ()) if p.lower() in body.lower()]
    facts.update({"missing_headings": missing, "forbidden_hits": hits,
                  "min_chars": contract.get("min_chars", 0),
                  "min_words": contract.get("min_words", 0),
                  "min_bullets": contract.get("min_bullets", 0)})
    numbers_ok = (len(body) >= int(contract.get("min_chars", 0))
                  and len(words) >= int(contract.get("min_words", 0))
                  and len(bullets) >= int(contract.get("min_bullets", 0)))
    content_ok = not missing and not hits
    echo = facts.get("echo_ratio")
    suspicious = (echo is not None and echo >= float(contract.get("max_echo_ratio", 0.35))) \
        or facts["repetition_ratio"] >= float(contract.get("max_repetition_ratio", 0.30))

    if not (numbers_ok and content_ok):
        facts["verdict"] = "REJECTED"
    elif suspicious:
        facts["verdict"] = "NEEDS_REVIEW"
    else:
        facts["verdict"] = "APPROVED"
    facts["ok"] = facts["verdict"] == "APPROVED"
    return facts


def _section_check(text: str, spec: dict, prompt_text: str) -> tuple[bool, dict]:
    """Bölüm çıktısını ölçer: boş/anlamsız içerik geçmez, yankı ve tekrar da elenir."""
    body = (text or "").strip()
    words = [w for w in re.split(r"\s+", body) if w]
    facts = {"chars": len(body), "words": len(words),
             "echo_ratio": echo_ratio(body, prompt_text),
             "repetition_ratio": repetition_ratio(body)}
    ok = (len(words) >= int(spec.get("min_words", 20))
          and facts["echo_ratio"] < 0.35
          and facts["repetition_ratio"] < 0.30)
    facts["ok"] = ok
    return ok, facts


def generate_sections(call, active, item, contract):
    """Bölümleri kısa ve ayrı üretir; başlıkları AHOS deterministik yerleştirir.

    Her bölüm: sınırlı token bütçesi → kontrol → en fazla bir onarım.
    Başarısız bölüm varsa ``(None, rapor)`` döner (fail-closed).
    """
    from dataclasses import replace as _replace

    parts: list[tuple[str, str]] = []
    report: list[dict] = []
    for spec in contract.get("sections", ()):
        prompt = (f"Görev: {item.title}\nDepartman: {item.department}\n"
                  f"{spec.get('prompt', '')}\n"
                  f"En az {spec.get('min_words', 20)} kelime yaz. Başlık ve istem tekrarı yok.")
        facts: dict = {}
        ok = False
        text = ""
        for attempt in range(2):
            prompt_try = prompt if attempt == 0 else (
                prompt + "\nÖnceki yanıt kurala uymadı: tekrar etme, istemi kopyalama, daha öz yaz.")
            try:
                text = (call(PROMPT_SYSTEM, prompt_try,
                             _replace(active, max_tokens=int(spec.get("max_tokens", 320)))) or "").strip()
            except Exception as exc:  # noqa: BLE001 - bölüm hatası işçiyi çökertmez
                facts = {"chars": 0, "words": 0, "echo_ratio": 0.0, "repetition_ratio": 0.0,
                         "ok": False, "error": f"{type(exc).__name__}: {exc}"}
                continue
            ok, facts = _section_check(text, spec, prompt)
            if ok:
                break
        report.append({"id": spec.get("id"), "heading": spec.get("heading"),
                       "attempts": attempt + 1, **facts})
        if not ok:
            return None, report
        parts.append((str(spec.get("heading", "")), text))
    return parts, report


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
            max_tokens=1024,          # 700 token 1.5B'de kesiliyordu (301/302 kanıtı)
            timeout_seconds=max(float(active.timeout_seconds), 300.0),
            response_format="text",   # belge işçisi düz metin ister, JSON şeması değil
        )

        prompt = PROMPT_TEMPLATE.format(
            department=item.department,
            title=item.title,
            task_id=item.task_id,
        )
        try:
            from .local_ollama import task_contract
            contract = task_contract("doc.deliverable") or None
        except Exception:  # noqa: BLE001 - sözleşme yoksa tek parça yol
            contract = None
        use_sections = bool(contract and contract.get("sections"))
        raw = ""
        if not use_sections:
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

        sections_report = []
        if contract and contract.get("sections"):
            parts, sections_report = generate_sections(http_transport, active, item, contract)
            if parts is None:
                return WorkerExecutionResult(
                    task_id=item.task_id, worker_id=worker_id, success=False,
                    summary=("belge bölümü doğrulanamadı: "
                             f"{json.dumps(sections_report, ensure_ascii=False)[:300]}"),
                )
            body = "\n\n".join(f"{heading}\n\n{content}" for heading, content in parts)
            text = body
        else:
            text = (raw or "").strip()
        facts = validate_deliverable(text, contract, prompt)
        facts["sections"] = sections_report
        if facts["verdict"] != "APPROVED":
            # Reddedilen içerik de kanıt olarak saklanır; aksi hâlde tekrar/yankı analizi yapılamaz.
            safe_task = re.sub(r"[^A-Za-z0-9._-]+", "_", item.task_id).strip("._") or "task"
            rejected_dir = root / safe_task
            rejected_dir.mkdir(parents=True, exist_ok=True)
            rejected_path = rejected_dir / "rejected.md"
            rejected_path.write_text(text, encoding="utf-8")
            facts["rejected_path"] = str(rejected_path)
            return WorkerExecutionResult(
                task_id=item.task_id,
                worker_id=worker_id,
                success=False,
                summary=(f"belge {facts['verdict']}: "
                         f"{json.dumps(facts, ensure_ascii=False)[:400]}"),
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
