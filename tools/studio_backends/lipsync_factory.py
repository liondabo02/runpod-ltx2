"""AHOS Lip-Sync Factory v0.2 — word-aligned viseme timeline from a WAV.

    python lipsync_factory.py --wav speech.wav --out visemes.json [--language tr]

WAV -> faster-whisper word timestamps -> heuristic viseme classes -> 24 fps mouth
curve. Supports Latin (tr/de/es/fr/pt/en/kmr), Arabic (ar), Cyrillic (ru),
Devanagari (hi). Word alignment + phonetic heuristics; every gate is measured.

YER-03: Dublaj dilinde dudak senkronu — 10 dil desteği.
"""
import argparse
import json
import math
import sys
import wave

FPS = 24.0

# --- Latin (TR / DE / ES / FR / PT / EN / KMR) ---
_VOWELS_LAT = {
    "a": "AA", "â": "AA", "ä": "AA", "á": "AA", "à": "AA", "ã": "AA",
    "e": "EE", "ê": "EE", "é": "EE", "è": "EE", "ë": "EE",
    "i": "IH", "ı": "IH", "î": "IH", "í": "IH", "ì": "IH", "ï": "IH",
    "o": "OH", "ö": "OH", "ô": "OH", "ó": "OH", "ò": "OH", "õ": "OH",
    "u": "OU", "ü": "OU", "û": "OU", "ú": "OU", "ù": "OU",
    "y": "IH",
}
_BILABIAL_LAT = set("mbpß")
_LABIODENT_LAT = set("fvw")
_SIBILANT_LAT = set("szşcçjxžšś")
_LIQUID_LAT = frozenset({"l", "r"})
_NASAL_LAT = set("nñng")

# --- Arapça (AR) ---
_VOWEL_AR = set("اوياأإآءئؤ")   # uzun ünlüler + alif varyantları
_BILABIAL_AR = set("بمپ")
_LABIODENT_AR = set("فو")
_SIBILANT_AR = set("سزشجصضظ")
_LIQUID_AR = frozenset({"ل", "ر"})
_NASAL_AR = set("نم")

# --- Kiril (RU) ---
_VOWEL_CYR = set("аеёиоуыэюя")
_BILABIAL_CYR = set("бпм")
_LABIODENT_CYR = set("вф")
_SIBILANT_CYR = set("зсжшщцч")
_LIQUID_CYR = frozenset({"л", "р"})
_NASAL_CYR = set("нм")

# --- Devanagari (HI) ---
_VOWEL_DEV = set("अआइईउऊएऐओऔ")
_VOWEL_MARK_DEV = set("ािीुूेैोौ")
_BILABIAL_DEV = set("पफबभम")
_LABIODENT_DEV = set("वफ")
_SIBILANT_DEV = set("सशषजझ")
_LIQUID_DEV = frozenset({"ल", "र"})
_NASAL_DEV = set("नमणञङ")

# Geriye dönük uyumluluk — eski kodu kullanan testler için
VOWELS = _VOWELS_LAT
BILABIAL = _BILABIAL_LAT
LABIODENTAL = _LABIODENT_LAT
SIBILANT = _SIBILANT_LAT
LIQUID = _LIQUID_LAT
NASAL = _NASAL_LAT


def _char_viseme(ch: str) -> str:
    """Tek karakter → viseme sınıfı. Dil-agnostik: alfabeyi karakterden çıkarır."""
    c = ch.lower()
    # --- Latin ---
    if c in _BILABIAL_LAT:
        return "MBP"
    if c in _LABIODENT_LAT:
        return "FV"
    if c in _SIBILANT_LAT:
        return "SZ"
    if c in _LIQUID_LAT:
        return "LL" if c == "l" else "RR"
    if c in _NASAL_LAT:
        return "NN"
    if c in _VOWELS_LAT:
        return _VOWELS_LAT[c]
    # --- Arapça ---
    if ch in _VOWEL_AR:
        if ch in "اأإآء":
            return "AA"
        if ch in "وؤ":
            return "OU"
        return "EE"   # ي / ئ
    if ch in _BILABIAL_AR:
        return "MBP"
    if ch in _LABIODENT_AR:
        return "FV"
    if ch in _SIBILANT_AR:
        return "SZ"
    if ch in _LIQUID_AR:
        return "LL" if ch == "ل" else "RR"
    if ch in _NASAL_AR:
        return "NN"
    # --- Kiril ---
    if c in _VOWEL_CYR:
        if c in "аяэ":
            return "AA"
        if c in "еёи":
            return "EE"
        if c == "о":
            return "OH"
        if c in "уюы":
            return "OU"
        return "IH"
    if c in _BILABIAL_CYR:
        return "MBP"
    if c in _LABIODENT_CYR:
        return "FV"
    if c in _SIBILANT_CYR:
        return "SZ"
    if c in _LIQUID_CYR:
        return "LL" if c == "л" else "RR"
    if c in _NASAL_CYR:
        return "NN"
    # --- Devanagari ---
    if ch in _VOWEL_DEV or ch in _VOWEL_MARK_DEV:
        if ch in "इईिी":
            return "EE"
        if ch in "उऊुू":
            return "OU"
        if ch in "एेऐै":
            return "EE"
        if ch in "ओोऔौ":
            return "OH"
        return "AA"
    if ch in _BILABIAL_DEV:
        return "MBP"
    if ch in _LABIODENT_DEV:
        return "FV"
    if ch in _SIBILANT_DEV:
        return "SZ"
    if ch in _LIQUID_DEV:
        return "LL" if ch == "ल" else "RR"
    if ch in _NASAL_DEV:
        return "NN"
    return "N"


def letter_visemes(word: str) -> list:
    """Kelime → viseme listesi (en fazla 3, collapse edilmiş)."""
    glyphs = [ch for ch in word if ch.isalpha()]
    if not glyphs:
        return ["N"]
    out = [_char_viseme(ch) for ch in glyphs]
    collapsed: list[str] = []
    for viseme in out:
        if not collapsed or collapsed[-1] != viseme:
            collapsed.append(viseme)
    return collapsed[:3] or ["N"]


def audio_duration(path):
    with wave.open(str(path), "rb") as handle:
        frames = handle.getnframes()
        rate = handle.getframerate() or 1
    return frames / float(rate)


def transcribe(wav, language, model_size):
    from faster_whisper import WhisperModel
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, info = model.transcribe(str(wav), language=language, word_timestamps=True,
                                      vad_filter=False, beam_size=1)
    words = []
    for segment in segments:
        for word in getattr(segment, "words", []) or []:
            text = (word.word or "").strip()
            if text:
                words.append({"text": text, "start": float(word.start),
                              "end": float(word.end)})
    return words, getattr(info, "language", language), getattr(info, "duration", None)


def build_timeline(words, duration):
    visemes = []
    for word in words:
        shapes = letter_visemes(word["text"])
        span = max(0.02, word["end"] - word["start"])
        step = span / len(shapes)
        for index, shape in enumerate(shapes):
            visemes.append({"t0": round(word["start"] + index * step, 4),
                            "t1": round(word["start"] + (index + 1) * step, 4),
                            "viseme": shape, "word": word["text"]})
    curve = []
    for frame in range(int(math.ceil(duration * FPS)) + 1):
        t = frame / FPS
        active = next((v for v in visemes if v["t0"] <= t < v["t1"]), None)
        shape = active["viseme"] if active else "N"
        if shape in ("AA", "OU", "OH"):
            opening = 0.9
        elif shape in ("EE", "IH"):
            opening = 0.55
        elif shape == "MBP":
            opening = 0.12
        else:
            opening = 0.3
        curve.append({"frame": frame, "t": round(t, 3), "viseme": shape,
                      "mouth_open": round(opening, 3)})
    return visemes, curve


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--wav", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--language", default="tr")
    parser.add_argument("--model", default="tiny")
    ns = parser.parse_args(argv)

    duration = audio_duration(ns.wav)
    try:
        words, language, info_duration = transcribe(ns.wav, ns.language, ns.model)
    except Exception as exc:
        payload = {"schema": "ahos.lipsync.v1", "status": "BLOCKED",
                   "reason": "transcription_failed", "error": str(exc)[:300],
                   "wav": ns.wav, "duration": round(duration, 3)}
        with open(ns.out, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
        print("LIPSYNC_BLOCKED transcription_failed")
        return 2

    visemes, curve = build_timeline(words, duration)
    gaps = [round(second["t0"] - first["t1"], 4)
            for first, second in zip(visemes, visemes[1:])]
    covered = max((item["t1"] for item in visemes), default=0.0)
    payload = {
        "schema": "ahos.lipsync.v1",
        "status": "PASSED" if visemes else "BLOCKED",
        "wav": ns.wav, "language": language, "model": ns.model,
        "duration_seconds": round(duration, 3),
        "whisper_duration": round(float(info_duration or 0.0), 3),
        "fps": FPS, "words": words, "visemes": visemes, "mouth_curve": curve,
        "metrics": {"word_count": len(words), "viseme_count": len(visemes),
                    "coverage_seconds": round(covered, 3),
                    "max_gap_seconds": max(gaps) if gaps else 0.0,
                    "tail_gap_seconds": round(max(0.0, duration - covered), 3)},
        "method": "word alignment (faster-whisper) + heuristic phoneme classes (v0.2 multilang)",
    }
    with open(ns.out, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
    print("LIPSYNC_OK words=%d visemes=%d max_gap=%.3fs"
          % (len(words), len(visemes), payload["metrics"]["max_gap_seconds"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
