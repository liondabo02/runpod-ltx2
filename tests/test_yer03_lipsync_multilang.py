"""YER-03: Dublaj dilinde dudak senkronu — 10 dil viseme testi.

Her dil için gerçek harflerden viseme üretildiğini doğrular.
Hiçbir test faster-whisper veya gerçek WAV gerektirmez (harf düzeyinde unit test).
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'studio_backends'))

from lipsync_factory import letter_visemes, _char_viseme

# --- Latin alfabesi (TR/DE/ES/FR/PT/EN/KMR) ---

def test_tr_bilabial():
    assert "MBP" in letter_visemes("merhaba")

def test_tr_vowel_aa():
    assert "AA" in letter_visemes("anne")

def test_tr_vowel_ou():
    assert "OU" in letter_visemes("uçak")

def test_de_umlaut_ae():
    assert "AA" in letter_visemes("März")

def test_de_umlaut_oe():
    assert "OH" in letter_visemes("hören")

def test_de_umlaut_ue():
    assert "OU" in letter_visemes("über")

def test_es_accent():
    assert "AA" in letter_visemes("árbol")

def test_fr_nasal_n():
    assert "NN" in letter_visemes("non")

def test_pt_tilde():
    # "irmã" da ã 4. harf; letter_visemes cap=3 ile düşer. Karakter doğrudan test edilir.
    assert _char_viseme("ã") == "AA"
    assert _char_viseme("õ") == "OH"

def test_en_basic():
    assert "MBP" in letter_visemes("boy")

def test_kmr_latin():
    # Kurmancî Latin: x, q, w harfleri
    res = letter_visemes("xweşî")
    assert any(v != "N" for v in res), f"kmr word 'xweşî' all-N: {res}"

# --- Arapça ---

def test_ar_alif_vowel():
    assert _char_viseme("ا") == "AA"

def test_ar_waw_ou():
    assert _char_viseme("و") in ("OU", "FV")

def test_ar_ya_ee():
    assert _char_viseme("ي") == "EE"

def test_ar_bilabial_ba():
    assert _char_viseme("ب") == "MBP"

def test_ar_bilabial_mim():
    assert _char_viseme("م") == "MBP"

def test_ar_labiodent_fa():
    assert _char_viseme("ف") == "FV"

def test_ar_sibilant_sin():
    assert _char_viseme("س") == "SZ"

def test_ar_sibilant_shin():
    assert _char_viseme("ش") == "SZ"

def test_ar_liquid_lam():
    assert _char_viseme("ل") == "LL"

def test_ar_liquid_ra():
    assert _char_viseme("ر") == "RR"

def test_ar_nasal_nun():
    assert _char_viseme("ن") == "NN"

def test_ar_word_marhaba():
    res = letter_visemes("مرحبا")
    assert "MBP" in res or "RR" in res or "AA" in res, f"ar 'مرحبا': {res}"

# --- Kiril (Rusça) ---

def test_ru_vowel_a():
    assert _char_viseme("а") == "AA"

def test_ru_vowel_o():
    assert _char_viseme("о") == "OH"

def test_ru_vowel_u():
    assert _char_viseme("у") == "OU"

def test_ru_vowel_e():
    assert _char_viseme("е") == "EE"

def test_ru_bilabial_b():
    assert _char_viseme("б") == "MBP"

def test_ru_bilabial_m():
    assert _char_viseme("м") == "MBP"

def test_ru_labiodent_v():
    assert _char_viseme("в") == "FV"

def test_ru_labiodent_f():
    assert _char_viseme("ф") == "FV"

def test_ru_sibilant_z():
    assert _char_viseme("з") == "SZ"

def test_ru_sibilant_sh():
    assert _char_viseme("ш") == "SZ"

def test_ru_liquid_l():
    assert _char_viseme("л") == "LL"

def test_ru_liquid_r():
    assert _char_viseme("р") == "RR"

def test_ru_nasal_n():
    assert _char_viseme("н") == "NN"

def test_ru_word_privet():
    res = letter_visemes("привет")
    assert any(v != "N" for v in res), f"ru 'привет' all-N: {res}"

# --- Devanagari (Hintçe) ---

def test_hi_vowel_aa():
    assert _char_viseme("आ") == "AA"

def test_hi_vowel_ii():
    assert _char_viseme("ई") == "EE"

def test_hi_vowel_uu():
    assert _char_viseme("ऊ") == "OU"

def test_hi_vowel_o():
    assert _char_viseme("ओ") == "OH"

def test_hi_bilabial_pa():
    assert _char_viseme("प") == "MBP"

def test_hi_bilabial_ma():
    assert _char_viseme("म") == "MBP"

def test_hi_labiodent_va():
    assert _char_viseme("व") == "FV"

def test_hi_sibilant_sa():
    assert _char_viseme("स") == "SZ"

def test_hi_sibilant_sha():
    assert _char_viseme("श") == "SZ"

def test_hi_liquid_la():
    assert _char_viseme("ल") == "LL"

def test_hi_liquid_ra():
    assert _char_viseme("र") == "RR"

def test_hi_nasal_na():
    assert _char_viseme("न") == "NN"

def test_hi_word_namaste():
    res = letter_visemes("नमस्ते")
    assert "NN" in res or "MBP" in res or "SZ" in res, f"hi 'नमस्ते': {res}"

# --- Genel kalite kapısı: her dilde "N" oranı < %50 ---

def test_coverage_tr():
    words = ["merhaba", "nasılsın", "bugün", "güzel"]
    for w in words:
        res = letter_visemes(w)
        n_ratio = res.count("N") / len(res)
        assert n_ratio < 0.5, f"TR '{w}' N oranı yüksek: {res}"

def test_coverage_de():
    words = ["hallo", "schön", "über", "freunde"]
    for w in words:
        res = letter_visemes(w)
        n_ratio = res.count("N") / len(res)
        assert n_ratio < 0.5, f"DE '{w}' N oranı yüksek: {res}"

def test_coverage_ar():
    words = ["مرحبا", "كيف", "أنت"]
    for w in words:
        res = letter_visemes(w)
        n_ratio = res.count("N") / len(res)
        assert n_ratio < 0.5, f"AR '{w}' N oranı yüksek: {res}"

def test_coverage_ru():
    words = ["привет", "мир", "спасибо"]
    for w in words:
        res = letter_visemes(w)
        n_ratio = res.count("N") / len(res)
        assert n_ratio < 0.5, f"RU '{w}' N oranı yüksek: {res}"

def test_coverage_hi():
    words = ["नमस्ते", "भारत", "प्रेम"]
    for w in words:
        res = letter_visemes(w)
        n_ratio = res.count("N") / len(res)
        assert n_ratio < 0.5, f"HI '{w}' N oranı yüksek: {res}"
