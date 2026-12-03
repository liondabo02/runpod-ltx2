"""QA-05: Bilerek eklenmiş hataları yakalayan bağımsız QA.

Adversarial QA — üretilen çıktıda kasıtlı hatalar bırakarak sistemin gerçekten
denetlediğini doğrular. 'Sahte PASS' riskini önler.

Mevcut denetçiler:
  - ses_ses_eslesmesi : TTS çıktısı senaryo repliğiyle eşleşmeli (STT'siz, karakter sayısıyla)
  - lip_sync_hizalama : Viseme zaman çizelgesi boşluğu eşiğini geçmemeli
  - dil_etiketi       : TTS çıktısı beklenen dil etiketiyle üretilmeli
  - duplicate_bolum   : Aynı bölüm iki kez render kuyruğuna girmemeli
  - maliyet_tavan     : Toplam maliyet bütçe tavanını aşmamalı

Kullanım:
    from qa_adversarial import run_adversarial_suite, inject_fault
    report = run_adversarial_suite(episode_data, inject=True)
    assert report["adversarial_pass"]
"""
from __future__ import annotations

import json
from typing import Any

# --- eşikler ---
MAX_LIP_GAP_S    = 0.25   # viseme zaman çizelgesinde izin verilen en uzun boşluk (sn)
MAX_COST_EUR     = 1.0    # bölüm başına maksimum maliyet
CHAR_COUNT_RATIO = 0.6    # TTS metninin senaryo metninin en az bu oranında karakter içermesi


class QAFault(Exception):
    """Kasıtlı bozukluk; test tarafından yakalanmalı."""


# --- bireysel denetçiler ---

def check_tts_text_match(line_text: str, tts_text: str) -> dict:
    """Ses işçisinin ürettiği metin senaryo repliğiyle uyumlu mu?"""
    if not line_text or not tts_text:
        return {"check": "ses_ses_eslesmesi", "status": "OLCULEMEDI", "why": "metin boş"}
    ratio = len(tts_text) / max(1, len(line_text))
    ok = ratio >= CHAR_COUNT_RATIO
    return {
        "check": "ses_ses_eslesmesi",
        "status": "GECTI" if ok else "KALDI",
        "ratio": round(ratio, 3),
        "why": "" if ok else f"TTS metni çok kısa ({ratio:.2f} < {CHAR_COUNT_RATIO})",
    }


def check_lip_sync_gaps(visemes: list[dict]) -> dict:
    """Viseme zaman çizelgesinde büyük boşluk var mı?"""
    if not visemes:
        return {"check": "lip_sync_hizalama", "status": "OLCULEMEDI", "why": "viseme listesi boş"}
    gaps = [
        round(visemes[i]["t0"] - visemes[i - 1]["t1"], 4)
        for i in range(1, len(visemes))
    ]
    max_gap = max(gaps) if gaps else 0.0
    ok = max_gap <= MAX_LIP_GAP_S
    return {
        "check": "lip_sync_hizalama",
        "status": "GECTI" if ok else "KALDI",
        "max_gap_s": max_gap,
        "why": "" if ok else f"Viseme boşluğu {max_gap:.3f}s > {MAX_LIP_GAP_S}s",
    }


def check_language_tag(expected_lang: str, produced_lang: str) -> dict:
    """TTS çıktısı beklenen dille üretildi mi?"""
    ok = (expected_lang or "").lower() == (produced_lang or "").lower()
    return {
        "check": "dil_etiketi",
        "status": "GECTI" if ok else "KALDI",
        "expected": expected_lang, "produced": produced_lang,
        "why": "" if ok else f"Dil uyuşmazlığı: beklenen {expected_lang}, üretilen {produced_lang}",
    }


def check_no_duplicate_episode(queue_entries: list[str]) -> dict:
    """Kuyrukta aynı bölüm birden fazla kez var mı?"""
    seen, dups = set(), []
    for ep in queue_entries:
        if ep in seen:
            dups.append(ep)
        seen.add(ep)
    ok = not dups
    return {
        "check": "duplicate_bolum",
        "status": "GECTI" if ok else "KALDI",
        "duplicates": dups,
        "why": "" if ok else f"Tekrarlı bölüm: {dups}",
    }


def check_cost_ceiling(cost_eur: float) -> dict:
    """Maliyet bütçe tavanını aşıyor mu?"""
    ok = cost_eur <= MAX_COST_EUR
    return {
        "check": "maliyet_tavan",
        "status": "GECTI" if ok else "KALDI",
        "cost_eur": round(cost_eur, 4),
        "why": "" if ok else f"Maliyet {cost_eur:.4f} EUR > {MAX_COST_EUR} EUR tavan",
    }


# --- hata enjeksiyonu ---

def inject_fault(data: dict, fault: str) -> dict:
    """Test amaçlı: bilinen bir hatayı veri yapısına ekler."""
    data = json.loads(json.dumps(data))  # derin kopya
    if fault == "short_tts":
        data.setdefault("tts_text", "")
        data["tts_text"] = data.get("tts_text", "")[:5]
    elif fault == "big_lip_gap":
        vs = data.get("visemes", [{"t0": 0.0, "t1": 0.1}])
        if len(vs) >= 2:
            vs[-1]["t0"] = vs[-2]["t1"] + MAX_LIP_GAP_S + 0.5
        data["visemes"] = vs
    elif fault == "wrong_lang":
        data["produced_lang"] = "xx"
    elif fault == "duplicate_ep":
        q = data.get("queue_entries", ["ep001"])
        data["queue_entries"] = q + q
    elif fault == "cost_over":
        data["cost_eur"] = MAX_COST_EUR + 0.5
    else:
        raise QAFault(f"Bilinmeyen hata tipi: {fault}")
    return data


# --- süit çalıştırıcı ---

def run_adversarial_suite(data: dict, *, inject: bool = False, fault: str | None = None) -> dict:
    """Tüm denetçileri çalıştır; inject=True ile fault enjekte et ve KALDI bekle.

    data anahtarları:
        line_text      : senaryo repliği (str)
        tts_text       : TTS çıktı metni (str)
        visemes        : [{t0, t1, viseme}]
        expected_lang  : "tr", "de", ...
        produced_lang  : TTS'nin ürettiği dil etiketi
        queue_entries  : [episode_id, ...]
        cost_eur       : float
    """
    if inject and fault:
        data = inject_fault(data, fault)

    checks = [
        check_tts_text_match(data.get("line_text", ""), data.get("tts_text", "")),
        check_lip_sync_gaps(data.get("visemes", [])),
        check_language_tag(data.get("expected_lang", ""), data.get("produced_lang", "")),
        check_no_duplicate_episode(data.get("queue_entries", [])),
        check_cost_ceiling(data.get("cost_eur", 0.0)),
    ]

    failed = [c for c in checks if c["status"] == "KALDI"]
    unmeasured = [c for c in checks if c["status"] == "OLCULEMEDI"]

    if inject and fault:
        # Adversarial modda en az bir KALDI beklenir
        adversarial_pass = len(failed) >= 1
    else:
        adversarial_pass = len(failed) == 0

    return {
        "schema": "ahos.qa_adversarial.v1",
        "adversarial_mode": inject,
        "adversarial_pass": adversarial_pass,
        "checks": checks,
        "failed": [c["check"] for c in failed],
        "unmeasured": [c["check"] for c in unmeasured],
        "verdict": "GECTI" if adversarial_pass else "KALDI",
    }
