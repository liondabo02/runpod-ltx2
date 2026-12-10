#!/usr/bin/env python3
"""AHOS Yerelleştirme (Dublaj) işçisi — diziden ve dilden bağımsız.

Bir bölümün diyaloglarını hedef dillere çevirir (LLM), her satırı orijinal satırın süresine sığdırır
(uzunsa kısaltma turu), o dilin sesleriyle seslendirir, o dilin ağız şekillerini üretir ve her dil için ayrı bir
çalışma klasörü (episodes/eNNN/lang/<kod>/) hazırlar. Görüntü render'ı o klasörden yapılır (ağız o dile uyar).

Kullanım: python tools/localisation_worker.py --episode-dir out/test003 --series series/x/series-bible.json --langs en,de
"""
import argparse, json, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import writers_room as wr  # noqa: E402
import voice_worker as vw  # noqa: E402

SYS = ("Sen profesyonel bir çizgi film DUBLAJ çevirmenisin. Çocuk dizisi diyaloglarını hedef dile çevir. Kurallar: "
       "doğal, konuşma dilinde, çocuğa uygun; her satır ORİJİNALİNDEN UZUN OLMASIN (ağız süresine sığmalı); "
       "karakter kimliklerini (char) AYNEN koru; özel adları çevirme. Bildirme cümlesini emre/çağrıya dönüştürme; "
       "soruyu, olumluluk derecesini, belirsizliği ve kimin ne yaptığını koru. Yeni eylem, hareket veya adres ekleme. "
       "Kelimesi kelimesine değil, "
       "o dilde bir çocuğun söyleyeceği gibi çevir. SADECE JSON döndür: "
       '{"lines":[{"i":0,"text":"..."}]}')


def source_lines(sheet, chars):
    out = []
    for bi, b in enumerate(sheet["beats"]):
        for li, (cid, text) in enumerate(vw.parse_dialogue(b.get("dialogue"), b.get("characters") or None, chars)):
            if cid in chars:
                out.append({"beat": bi, "li": li, "char": cid, "text": text})
    return out


def _ask(llm, lang_name, items):
    """items: [{'char','text','max_chars'}]; yerel numara 0..n-1. Döner: {yerel_i: metin}"""
    user = "Hedef dil: %s\nSatırlar (i, konuşan, metin, en fazla karakter):\n" % lang_name + json.dumps(
        [dict(i=k, **it) for k, it in enumerate(items)], ensure_ascii=False)
    options = {}
    if llm is wr.llm_json and os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1":
        line = wr._json_object({"i": {"type": "integer", "minimum": 0, "maximum": len(items) - 1},
                                "text": {"type": "string"}})
        options = {"schema": wr._json_object({"lines": {"type": "array", "items": line,
                                                       "minItems": len(items), "maxItems": len(items)}}),
                   "max_tokens": max(220, 80 * len(items)), "tries": 2}
    try:
        data = llm(SYS, user, temperature=0.25, need=["lines"], **options)
    except Exception:
        return {}
    arr = data.get("lines") if isinstance(data, dict) else None
    if not isinstance(arr, list):
        return {}
    got, taken, duplicates = {}, set(), set()
    for x in arr:
        if not isinstance(x, dict):
            continue
        k, t = x.get("i"), x.get("text")
        if type(k) is not int or not 0 <= k < len(items):
            continue
        if k in taken:
            duplicates.add(k)
            continue
        taken.add(k)
        if not isinstance(t, str) or not t.strip() or any(c in t for c in "|:\n\r"):
            continue
        t = t.strip()
        source = items[k]["text"].strip()
        if t.casefold() == source.casefold() and len(source.split()) > 1:
            continue
        got[k] = t
    # No positional fallback: a missing/duplicate index must be requested again.
    return {k: t for k, t in got.items() if k not in duplicates}


def translate(lines, lang_name, budgets, llm=None, chunk=8):
    llm = llm or wr.llm_json
    res = {}
    for s in range(0, len(lines), chunk):
        part = lines[s:s + chunk]
        items = [{"char": l["char"], "text": l["text"], "max_chars": budgets[s + k]} for k, l in enumerate(part)]
        got = _ask(llm, lang_name, items)
        for _try in range(2):                                   # eksikleri tek tek tekrar dene
            miss = [k for k in range(len(part)) if k not in got]
            if not miss:
                break
            for k in miss:
                one = _ask(llm, lang_name, [items[k]])
                if 0 in one:
                    got[k] = one[0]
        for k, t in got.items():
            res[s + k] = t
    return res


def char_budget(orig_text, factor=1.25):
    return max(12, int(len(orig_text) * factor) + 6)


def build_lang_dir(episode_dir, bible, code, lang_info, llm=None, tts=vw.tts_real, visemes=vw.visemes_real, shorten_rounds=2):
    sheet = json.load(open(os.path.join(episode_dir, "beat_sheet.json"), encoding="utf-8"))
    chars = {c["id"]: c for c in bible["characters"]}
    lines = source_lines(sheet, chars)
    budgets = [char_budget(l["text"]) for l in lines]
    tr = translate(lines, lang_info.get("name", code), budgets, llm)
    for _ in range(shorten_rounds):                       # fazla uzun satırları kısalt
        long = [i for i, t in tr.items() if len(t) > budgets[i] * 1.15]
        if not long:
            break
        sub = [dict(lines[i], text=tr[i]) for i in long]
        fix = translate(sub, lang_info.get("name", code), [budgets[i] for i in long], llm, chunk=len(sub) or 1)
        for k, i in enumerate(long):
            if k in fix:
                tr[i] = fix[k]
    ldir = os.path.join(episode_dir, "lang", code)
    os.makedirs(ldir, exist_ok=True)
    out = json.loads(json.dumps(sheet))
    out["language"] = code                                  # bölüm kopyasının dili: ses listesi bununla denetlenir (yanlış dil sesi)
    per_beat = {}
    for i, l in enumerate(lines):
        per_beat.setdefault(l["beat"], []).append("%s: %s" % (l["char"], tr.get(i, l["text"])))
    for bi, b in enumerate(out["beats"]):
        if bi in per_beat:
            b["dialogue"] = " | ".join(per_beat[bi])
    out["untranslated_beats"] = sorted({l["beat"] for i, l in enumerate(lines) if i not in tr})     # bu vuruşlarda metin kaynak dilde kaldı: render kapısı durdurur
    json.dump(out, open(os.path.join(ldir, "beat_sheet.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if lang_info.get("tts") == "mms":
        import tts_mms, voice_licence
        _ok, _msg = voice_licence.check("mms_tts")
        if not _ok:                                      # CC-BY-NC ses ticari teslimde kullanılmaz: yalnız metin/altyazı
            lang_info = dict(lang_info, tts="none", tts_note=_msg)
        elif tts_mms.available():
            mid = lang_info["mms_model"]
            tts = lambda text, voice, rate, pitch, out_wav, _m=mid: tts_mms.synth(text, _m, out_wav)  # noqa: E731
        else:
            lang_info = dict(lang_info, tts="none", tts_note="torch/transformers kurulu değil (tts_mms.py başlığına bak)")
    if lang_info.get("tts") == "none":   # bu dil için ses motoru bağlı değil: Türkçe sesle okutma, dürüstçe sadece metin
        missing = [i for i in range(len(lines)) if i not in tr]
        rep = {"lang": code, "status": "TEXT_ONLY" if not missing else "NEEDS_REVISION", "lines": len(lines), "untranslated": missing,
               "voice_problems": [lang_info.get("tts_note", "ses motoru yok")], "dir": ldir, "licence_status": None}
        if lang_info.get("native_review_required"):
            rep["native_review_required"] = True
            rep["quality_note"] = lang_info.get("quality_note", "anadili konuşan biri okumalı")
            if rep["status"] == "TEXT_ONLY":
                rep["status"] = "REVIEW_REQUIRED"
        json.dump(rep, open(os.path.join(ldir, "localisation_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return rep
    missing = [i for i in range(len(lines)) if i not in tr]
    if missing:
        msg = "Çeviri eksik; kaynak dil hedef sesle okutulmadı."
        rep = {"lang": code, "status": "NEEDS_REVISION", "lines": 0, "untranslated": missing,
               "dir": ldir, "voice_problems": [msg], "tts_engine": "not_run", "licence_status": None}
        with open(os.path.join(ldir, "voice_manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({"lang": code, "status": "NEEDS_REVISION", "items": [], "problems": [msg],
                       "tts_engine": "not_run"}, handle, ensure_ascii=False)
        with open(os.path.join(ldir, "localisation_report.json"), "w", encoding="utf-8") as handle:
            json.dump(rep, handle, ensure_ascii=False, indent=2)
        return rep
    import tts_local
    loc = (tts_local.resolve(code, lang_info, local_only=tts_local.enabled())
           if lang_info.get("tts") != "mms" else {"engine": "mms", "note": ""})
    if loc["engine"] == "blocked":
        missing = [i for i in range(len(lines)) if i not in tr]
        rep = {"lang": code, "status": "TEXT_ONLY" if not missing else "NEEDS_REVISION",
               "lines": 0, "untranslated": missing, "dir": ldir,
               "voice_problems": [loc["note"]], "licence_status": "blocked",
               "tts_engine": "piper:blocked", "tts_note": loc["note"]}
        # Do not let an old language run be mistaken for this failed attempt.
        with open(os.path.join(ldir, "voice_manifest.json"), "w", encoding="utf-8") as handle:
            json.dump({"lang": code, "status": "NEEDS_REVISION", "items": [],
                       "problems": rep["voice_problems"], "tts_engine": "piper:blocked"}, handle, ensure_ascii=False)
        with open(os.path.join(ldir, "localisation_report.json"), "w", encoding="utf-8") as handle:
            json.dump(rep, handle, ensure_ascii=False, indent=2)
        return rep
    if loc["engine"] == "piper":                         # yerel, lisansı denetlenmiş ses (dil başına model)
        tts = lambda text, voice, rate, pitch, out_wav, _m=loc["model"]: vw.tts_piper(text, voice, rate, pitch, out_wav, model=_m)  # noqa: E731
    man = vw.run(ldir, bible, tts=tts, visemes=visemes, lang=code, engine=tts_local.engine_info(loc) if loc["engine"] == "piper" else None)
    missing = [i for i in range(len(lines)) if i not in tr]
    rep = {"lang": code, "status": man["status"] if not missing else "NEEDS_REVISION", "lines": len(lines), "untranslated": missing,
           "voice_problems": man["problems"], "dir": ldir, "licence_status": man.get("licence_status"), "tts_engine": man.get("tts_engine"),
           "tts_note": loc.get("note", ""), "voice_sources": man.get("voice_sources")}
    if lang_info.get("native_review_required"):
        rep["native_review_required"] = True
        rep["quality_note"] = lang_info.get("quality_note", "anadili konuşan biri okumalı")
        if rep["status"] in ("PASSED", "TEXT_ONLY"):
            rep["status"] = "REVIEW_REQUIRED"
    json.dump(rep, open(os.path.join(ldir, "localisation_report.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    return rep


def _blocked_target(code, reason, message):
    return {"lang": code, "status": "BLOCKED", "reason_code": reason, "lines": 0,
            "untranslated": [], "voice_problems": [message], "dir": None,
            "tts_engine": "not_run", "licence_status": None}


def run(episode_dir, bible, langs=None, **kw):
    with open(os.path.join(ROOT, "studio", "pipeline", "languages.json"), encoding="utf-8") as handle:
        cfg = json.load(handle)
    src = cfg.get("source", "tr")
    catalog = cfg["languages"]
    todo = langs or [c for c, v in catalog.items() if v.get("enabled") and c != src]
    reports = []
    for code in todo:
        info = catalog.get(code)
        if info is None:
            reports.append(_blocked_target(code, "UNKNOWN_LANGUAGE", "Dil dublaj kataloğunda tanımlı değil."))
        elif info.get("dub_blocker"):
            reports.append(_blocked_target(code, "DUB_NOT_READY", info["dub_blocker"]))
        else:
            reports.append(build_lang_dir(episode_dir, bible, code, info, **kw))
    return reports


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode-dir", required=True); ap.add_argument("--series", required=True); ap.add_argument("--langs")
    a = ap.parse_args()
    with open(a.series, encoding="utf-8") as handle:
        bible = json.load(handle)
    reports = run(a.episode_dir, bible, [code.strip() for code in a.langs.split(",")] if a.langs is not None else None)
    for r in reports:
        if r["status"] == "BLOCKED":
            print("%s: BLOCKED [%s] | %s" % (r["lang"], r["reason_code"], r["voice_problems"][0]))
        else:
            print("%s: %s | %d satır | çevrilmeyen: %d | ses sorunu: %d" % (r["lang"], r["status"], r["lines"], len(r["untranslated"]), len(r["voice_problems"])))
    return 2 if any(r["status"] == "BLOCKED" for r in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
