"""YER-03: Dublaj dilinde dudak senkronu — 10 dil viseme testi.

Her dil için gerçek harflerden viseme üretildiğini doğrular.
Hiçbir test faster-whisper veya gerçek WAV gerektirmez (harf düzeyinde unit test).
"""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools', 'studio_backends'))

from lipsync_factory import letter_visemes, _char_viseme

# --- Latin: Türkçe (TR) ---

def test_tr_bilabial_m():
    assert "MBP" in letter_visemes("merhaba")

def test_tr_vowel_aa():
    assert "AA" in letter_visemes("anne")

def test_tr_vowel_ou():
    assert "OU" in letter_visemes("uçak")

def test_tr_vowel_oh():
    assert "OH" in letter_visemes("okul")

def test_tr_sibilant():
    assert "SZ" in letter_visemes("şeker")

# --- Latin: Almanca (DE) ---

def test_de_umlaut_ae():
    assert _char_viseme("ä") == "AA"

def test_de_umlaut_oe():
    assert _char_viseme("ö") == "OH"

def test_de_umlaut_ue():
    assert _char_viseme("ü") == "OU"

def test_de_sz():
    assert _char_viseme("ß") == "MBP"

def test_de_word():
    res = letter_visemes("hören")
    assert any(v != "N" for v in res), f"DE 'hören' all-N: {res}"

# --- Latin: İspanyolca (ES) ---

def test_es_accent_a():
    assert _char_viseme("á") == "AA"

def test_es_accent_e():
    assert _char_viseme("é") == "EE"

def test_es_tilde_n():
    assert _char_viseme("ñ") == "NN"

# --- Latin: Fransızca (FR) ---

def test_fr_e_grave():
    assert _char_viseme("è") == "EE"

def test_fr_nasal_n():
    assert "NN" in letter_visemes("non")

# --- Latin: Portekizce (PT) ---

def test_pt_tilde_a():
    assert _char_viseme("ã") == "AA"

def test_pt_tilde_o():
    assert _char_viseme("õ") == "OH"

# --- Latin: İngilizce (EN) ---

def test_en_bilabial_b():
    assert "MBP" in letter_visemes("boy")

def test_en_labiodent_v():
    assert "FV" in letter_visemes("very")

# --- Latin: Kürtçe Kurmancî (KMR) ---

def test_kmr_x():
    assert _char_viseme("x") == "SZ"

def test_kmr_w():
    assert _char_viseme("w") == "FV"

def test_kmr_word():
    res = letter_visemes("xweşî")
    assert any(v != "N" for v in res), f"KMR 'xweşî' all-N: {res}"

# --- Arapça (AR) ---

def test_ar_alif_aa():
    assert _char_viseme("ا") == "AA"

def test_ar_alif_hamza_above():
    assert _char_viseme("أ") == "AA"

def test_ar_alif_hamza_below():
    assert _char_viseme("إ") == "AA"

def test_ar_alif_madda():
    assert _char_viseme("آ") == "AA"

def test_ar_waw_ou():
    assert _char_viseme("و") == "OU"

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
    assert "MBP" in res or "RR" in res or "AA" in res, f"AR 'مرحبا': {res}"

# --- Kiril / Rusça (RU) ---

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
    assert any(v != "N" for v in res), f"RU 'привет' all-N: {res}"

# --- Devanagari / Hintçe (HI) ---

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
    assert "NN" in res or "MBP" in res or "SZ" in res, f"HI 'नमस्ते': {res}"

# --- Coverage: her dilde N oranı < %50 ---

def test_coverage_tr():
    for w in ["merhaba", "nasılsın", "bugün", "güzel"]:
        res = letter_visemes(w)
        assert res.count("N") / len(res) < 0.5, f"TR '{w}': {res}"

def test_coverage_de():
    for w in ["hallo", "schön", "über", "freunde"]:
        res = letter_visemes(w)
        assert res.count("N") / len(res) < 0.5, f"DE '{w}': {res}"

def test_coverage_ar():
    for w in ["مرحبا", "كيف", "أنت"]:
        res = letter_visemes(w)
        assert res.count("N") / len(res) < 0.5, f"AR '{w}': {res}"

def test_coverage_ru():
    for w in ["привет", "мир", "спасибо"]:
        res = letter_visemes(w)
        assert res.count("N") / len(res) < 0.5, f"RU '{w}': {res}"

def test_coverage_hi():
    for w in ["नमस्ते", "भारत", "प्रेम"]:
        res = letter_visemes(w)
        assert res.count("N") / len(res) < 0.5, f"HI '{w}': {res}"
