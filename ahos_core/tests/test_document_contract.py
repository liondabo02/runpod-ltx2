"""Belge kalite sözleşmesi testleri: olumlu (APPROVED) ve olumsuz (REJECTED/NEEDS_REVIEW)."""
from __future__ import annotations

import json
from pathlib import Path

from ahos.document_executor import echo_ratio, repetition_ratio, validate_deliverable

CONTRACT = {
    "min_chars": 300, "min_words": 120, "required_headings": ["## Özet"],
    "min_bullets": 3, "max_echo_ratio": 0.35, "max_repetition_ratio": 0.30,
    "forbidden_phrases": ["Markdown başlıkları kullan", "150-200 kelime yeter"],
}
PROMPT = ("Departman: studio\nGörev: plan\nKurallar:\n- Markdown başlıkları kullan.\n"
          "- 150-200 kelime yeter; boş cümle yerine somut madde ver.\n")


def _good_text() -> str:
    body = ["# Bölüm Planı", ""]
    body += [f"- Öneri {i}: sahne akışı ve ritim için somut adım." for i in range(1, 5)]
    body += ["", " ".join(f"kelime{i}" for i in range(140))]
    body += ["", "## Özet", "Plan üç sahnede ilerler ve teslim kontrolü içerir."]
    return "\n".join(body)


def test_approved_document_passes_contract() -> None:
    facts = validate_deliverable(_good_text(), CONTRACT, PROMPT)
    assert facts["verdict"] == "APPROVED", facts
    assert facts["ok"] is True
    assert facts["words"] >= 120 and facts["bullets"] >= 3
    assert facts["missing_headings"] == [] and facts["forbidden_hits"] == []


def test_missing_heading_is_rejected() -> None:
    text = _good_text().replace("## Özet", "## Ozet yok")
    facts = validate_deliverable(text, CONTRACT, PROMPT)
    assert facts["verdict"] == "REJECTED"
    assert facts["missing_headings"]


def test_too_short_is_rejected() -> None:
    facts = validate_deliverable("# T\n\n- bir\n\n## Özet\nkısa", CONTRACT, PROMPT)
    assert facts["verdict"] == "REJECTED"


def test_prompt_echo_is_not_approved() -> None:
    # Modelin talimatı neredeyse birebir tekrarladığı gerçekçi durum.
    text = "# Plan\n\n- bir\n- iki\n- üç\n\n" + PROMPT * 4 + "\n## Özet\nözet\n"
    facts = validate_deliverable(text, CONTRACT, PROMPT)
    assert facts["echo_ratio"] > 0.35, facts["echo_ratio"]
    assert facts["verdict"] != "APPROVED"


def test_forbidden_phrase_is_rejected() -> None:
    text = _good_text() + "\n- Markdown başlıkları kullan."
    facts = validate_deliverable(text, CONTRACT, PROMPT)
    assert facts["forbidden_hits"]
    assert facts["verdict"] == "REJECTED"


def test_repetition_marks_needs_review_not_approved() -> None:
    loop = "aynı cümle tekrar ediyor " * 60
    text = "# T\n\n- a\n- b\n- c\n\n" + loop + "\n\n## Özet\nözet"
    facts = validate_deliverable(text, CONTRACT, PROMPT)
    assert facts["repetition_ratio"] > 0.30
    assert facts["verdict"] != "APPROVED"


def test_contract_missing_gives_needs_review() -> None:
    facts = validate_deliverable("x" * 250)
    assert facts["contract_missing"] is True and facts["verdict"] == "NEEDS_REVIEW"


def test_echo_and_repetition_helpers() -> None:
    assert echo_ratio("aynı kelimeler burada", "aynı kelimeler burada") == 1.0
    assert echo_ratio("tamamen farklı cümle", "başka bir istem") == 0.0
    assert repetition_ratio("a b c d e f " * 10) > 0.0
    assert repetition_ratio("her kelime farklı burada duruyor") == 0.0


def test_live_contract_file_is_parseable() -> None:
    path = Path(__file__).resolve().parents[2] / "studio" / "pipeline" / "task-contracts.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    contract = data["contracts"]["doc.deliverable"]
    assert contract["min_chars"] >= 200 and contract["min_bullets"] >= 1
    assert contract["required_headings"] and contract["forbidden_phrases"]
