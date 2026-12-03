"""QA-05: Adversarial QA — bilerek eklenmiş hataları yakalayan bağımsız denetçi."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from qa_adversarial import (run_adversarial_suite, inject_fault,
                             check_tts_text_match, check_lip_sync_gaps,
                             check_language_tag, check_no_duplicate_episode,
                             check_cost_ceiling, MAX_LIP_GAP_S, MAX_COST_EUR)

GOOD = {
    "line_text":     "Merhaba, nasılsın?",
    "tts_text":      "Merhaba, nasılsın?",
    "visemes":       [{"t0": 0.0, "t1": 0.3}, {"t0": 0.3, "t1": 0.6}, {"t0": 0.6, "t1": 1.0}],
    "expected_lang": "tr",
    "produced_lang": "tr",
    "queue_entries": ["ep001"],
    "cost_eur":      0.0,
}

# --- bireysel denetçiler ---

def test_tts_match_pass():
    r = check_tts_text_match("Merhaba", "Merhaba")
    assert r["status"] == "GECTI"

def test_tts_match_short_fail():
    r = check_tts_text_match("Merhaba nasılsın bugün", "Me")
    assert r["status"] == "KALDI"

def test_tts_match_empty_unmeasured():
    r = check_tts_text_match("", "")
    assert r["status"] == "OLCULEMEDI"

def test_lip_sync_pass():
    visemes = [{"t0": 0.0, "t1": 0.1}, {"t0": 0.1, "t1": 0.2}]
    r = check_lip_sync_gaps(visemes)
    assert r["status"] == "GECTI"

def test_lip_sync_big_gap_fail():
    visemes = [{"t0": 0.0, "t1": 0.1}, {"t0": 0.1 + MAX_LIP_GAP_S + 0.1, "t1": 1.0}]
    r = check_lip_sync_gaps(visemes)
    assert r["status"] == "KALDI"

def test_lip_sync_empty_unmeasured():
    r = check_lip_sync_gaps([])
    assert r["status"] == "OLCULEMEDI"

def test_lang_tag_match():
    assert check_language_tag("tr", "tr")["status"] == "GECTI"
    assert check_language_tag("de", "de")["status"] == "GECTI"

def test_lang_tag_mismatch():
    assert check_language_tag("tr", "de")["status"] == "KALDI"

def test_no_duplicate_pass():
    r = check_no_duplicate_episode(["ep001", "ep002"])
    assert r["status"] == "GECTI"

def test_duplicate_episode_fail():
    r = check_no_duplicate_episode(["ep001", "ep001"])
    assert r["status"] == "KALDI"
    assert "ep001" in r["duplicates"]

def test_cost_pass():
    assert check_cost_ceiling(0.5)["status"] == "GECTI"
    assert check_cost_ceiling(MAX_COST_EUR)["status"] == "GECTI"

def test_cost_over_fail():
    assert check_cost_ceiling(MAX_COST_EUR + 0.01)["status"] == "KALDI"

# --- inject_fault ---

def test_inject_short_tts():
    data = inject_fault(dict(GOOD), "short_tts")
    assert len(data["tts_text"]) <= 5

def test_inject_big_gap():
    data = inject_fault(dict(GOOD), "big_lip_gap")
    gap = data["visemes"][-1]["t0"] - data["visemes"][-2]["t1"]
    assert gap > MAX_LIP_GAP_S

def test_inject_wrong_lang():
    data = inject_fault(dict(GOOD), "wrong_lang")
    assert data["produced_lang"] == "xx"

def test_inject_duplicate_ep():
    data = inject_fault(dict(GOOD), "duplicate_ep")
    assert data["queue_entries"].count("ep001") == 2

def test_inject_cost_over():
    data = inject_fault(dict(GOOD), "cost_over")
    assert data["cost_eur"] > MAX_COST_EUR

# --- suite ---

def test_suite_clean_pass():
    r = run_adversarial_suite(GOOD)
    assert r["adversarial_pass"] is True
    assert r["verdict"] == "GECTI"

def test_suite_adversarial_catches_short_tts():
    r = run_adversarial_suite(GOOD, inject=True, fault="short_tts")
    assert r["adversarial_pass"] is True
    assert "ses_ses_eslesmesi" in r["failed"]

def test_suite_adversarial_catches_big_gap():
    r = run_adversarial_suite(GOOD, inject=True, fault="big_lip_gap")
    assert r["adversarial_pass"] is True
    assert "lip_sync_hizalama" in r["failed"]

def test_suite_adversarial_catches_wrong_lang():
    r = run_adversarial_suite(GOOD, inject=True, fault="wrong_lang")
    assert r["adversarial_pass"] is True
    assert "dil_etiketi" in r["failed"]

def test_suite_adversarial_catches_duplicate():
    r = run_adversarial_suite(GOOD, inject=True, fault="duplicate_ep")
    assert r["adversarial_pass"] is True
    assert "duplicate_bolum" in r["failed"]

def test_suite_adversarial_catches_cost_over():
    r = run_adversarial_suite(GOOD, inject=True, fault="cost_over")
    assert r["adversarial_pass"] is True
    assert "maliyet_tavan" in r["failed"]

def test_suite_schema():
    r = run_adversarial_suite(GOOD)
    assert r["schema"] == "ahos.qa_adversarial.v1"
    assert "checks" in r
    assert "failed" in r
    assert "unmeasured" in r
