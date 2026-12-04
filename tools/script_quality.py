#!/usr/bin/env python3
"""Senaryodan BAĞIMSIZ kalite değerlendirmesi (rubrik). Yazan işçinin kendi puanını/iddiasını okumaz; yalnız vuruş
listesine (beat sheet), karakter listesine ve varsa dizi formülüne bakar. Model çağrısı, ağ ve harcama yok.

Ölçütler (her biri 0-10 puan + sade dille bulgu + vuruş numaraları):
  tekrar_replik    : aynı / neredeyse aynı replik tekrar tekrar söyleniyor mu (formülün 'motif' etiketli vuruşları sayılmaz)
  tekrar_eylem     : eylem tarifleri birbirinin kopyası mı
  ses_dagilimi     : tek karakter konuşmayı yutuyor mu; çok sahnede görünen karakter hiç konuşmuyor mu
  replik_uzunlugu  : replikler izleyici yaşı için fazla uzun mu (kitle yaşı bible/formülden)
  bag_kurma        : başta kurulan bir şey (nesne ya da söz) sonda geri dönüyor mu
  duygu_egrisi     : duygu düz mü gidiyor; doruk bölümün ikinci yarısında mı
Durumlar: GECTI | KALDI | OLCULEMEDI (veri yok; geçti sayılmaz) | UYGULANMAZ (ör. sözsüz tür).
Sonuç 'REVIZYON' | 'EKSIK_VERI' | 'OLCULEBILIR_ESIKLER_GECTI'. Bu, senaryonun İYİ olduğu anlamına gelmez: mizah,
anlam ve zevk ölçülmez; yaratıcı onay sahiptedir. Eşikler sezgiseldir. Sözcük eşleştirme dilden bağımsız kaba bir
yöntemdir (ilk 5 harf); eş anlamlıyı görmez.

Kullanım: python tools/script_quality.py <beat_sheet.json> [--bible series-bible.json] [--json r.json]
Çıkış kodu: 0 ölçülebilir eşikler geçti, 1 revizyon ya da eksik veri, 2 okunamadı.
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

MIN_BEATS = 6                 # bundan kısa metinde yapı ölçütleri (bağ, duygu eğrisi, dağılım) anlamlı değil
DUP_LINE_SIM = 0.85           # iki replik bu benzerlikte ise aynı sayılır
DUP_LINE_MIN_WORDS = 3        # "Evet!" gibi kısa karşılıklar tekrar sayılmaz
DUP_LINE_MAX_SHARE = 0.08     # kopya replik payı
DUP_ACTION_SIM = 0.75
DUP_ACTION_MAX_SHARE = 0.10
MONOPOLY_SHARE = 0.70         # üç ve daha çok konuşabilen karakterde tek kişinin sözcük payı
SILENT_PRESENCE = 0.30        # vuruşların bu kadarında görünüp hiç konuşmayan karakter
LINE_WORDS_BY_AGE = ((6, 12), (10, 18), (200, 28))     # (izleyici yaşının üst sınırı, replik başına sözcük)
LONG_LINE_MAX_SHARE = 0.10
VALENCE_MIN_RANGE = 0.35      # duygu değerinin en düşük-en yüksek farkı
PEAK_FROM = 0.45              # en yüksek canlılık (arousal) bölümün bu noktasından sonra da görülmeli
STEM = 5


def _words(text):
    return re.findall(r"\w+", str(text or "").replace("İ", "i").casefold())          # casefold 'İ' -> 'i' + ayrı nokta yapardı


def _sim(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a and b else 0.0


def _lines(beats, chars):
    """[(vuruş no, konuşan | None, sözcükler)] - ses işçisi ve diyalog kapısıyla aynı ayrıştırıcı."""
    from voice_worker import parse_dialogue
    out = []
    for i, b in enumerate(beats):
        for who, text in parse_dialogue(b.get("dialogue"), list(b.get("characters") or []), chars):
            out.append((i, who, _words(text)))
    return out


def _result(score, ok, why="", beats=(), data=None):
    return {"status": "GECTI" if ok else "KALDI", "score": max(0, min(10, int(round(score)))), "why": "" if ok else why,
            "beats": [] if ok else sorted(set(beats))[:20], "data": data or {}}


def _na(status, why):
    return {"status": status, "score": None, "why": why, "beats": [], "data": {}}


def repeated_lines(beats, lines, fmt):
    motif = {i for i, b in enumerate(beats) if str(b.get("motif") or "").strip()}
    seen, dup, pool = [], [], 0
    for i, _who, w in lines:
        if len(w) < DUP_LINE_MIN_WORDS or i in motif:
            continue
        pool += 1
        if any(_sim(w, s) >= DUP_LINE_SIM for s in seen):
            dup.append(i)
        seen.append(w)
    if pool < 4:
        return _na("OLCULEMEDI", "karşılaştırılacak yeterli replik yok")
    share = len(dup) / pool
    return _result(10 - 40 * share, share <= DUP_LINE_MAX_SHARE,
                   "repliklerin %%%.0f'i daha önce söylenmiş bir repliğin kopyası" % (100 * share), dup, {"share": round(share, 3)})


def repeated_actions(beats):
    seen, dup, pool = [], [], 0
    for i, b in enumerate(beats):
        w = _words(b.get("action"))
        if len(w) < 3:
            continue
        pool += 1
        if any(_sim(w, s) >= DUP_ACTION_SIM for s in seen):
            dup.append(i)
        seen.append(w)
    if pool < MIN_BEATS:
        return _na("OLCULEMEDI", "eylem tarifi olan vuruş sayısı %d (< %d)" % (pool, MIN_BEATS))
    share = len(dup) / pool
    return _result(10 - 30 * share, share <= DUP_ACTION_MAX_SHARE,
                   "eylemlerin %%%.0f'i önceki bir eylemin kopyası (aynı şey yeniden oynanıyor)" % (100 * share), dup, {"share": round(share, 3)})


def voice_balance(beats, lines):
    seen = {}
    for i, b in enumerate(beats):
        for c in b.get("characters") or []:
            seen.setdefault(c, set()).add(i)
    if len(seen) < 2:
        return _na("UYGULANMAZ", "tek karakterli metin")
    said = {}
    for _i, who, w in lines:
        if who:
            said[who] = said.get(who, 0) + len(w)
    total = sum(said.values())
    if not total:
        return _na("OLCULEMEDI", "konuşan belirlenemedi")
    top, n = max(said.items(), key=lambda kv: kv[1])
    problems, where = [], []
    if len(seen) >= 3 and n / total > MONOPOLY_SHARE:
        problems.append("%s bütün sözlerin %%%.0f'ini söylüyor" % (top, 100 * n / total))
        where += [i for i, who, _w in lines if who == top]
    mute = sorted(c for c, s in seen.items() if c not in said and len(s) / len(beats) >= SILENT_PRESENCE)
    if mute:
        problems.append("%s sahnelerin büyük bölümünde var ama hiç konuşmuyor" % ", ".join(mute))
        where += [i for c in mute for i in seen[c]]
    return _result(10 - 4 * len(problems) - (2 if problems else 0), not problems, "; ".join(problems), where,
                   {"top_share": round(n / total, 3), "silent": mute})


def audience_age(bible, fmt):
    """İzleyici yaşının üst sınırı: formülün kitle_yasi ('6-10') ya da bible'ın target_age / audience_age / age_band alanı."""
    for src in (fmt or {}, bible or {}):
        for key in ("kitle_yasi", "target_age", "audience_age", "age_band"):
            nums = [int(x) for x in re.findall(r"\d+", str(src.get(key) or ""))]
            if nums:
                return max(nums)
    return None


def line_length(lines, age):
    if age is None:
        return _na("OLCULEMEDI", "izleyici yaşı bible'da ya da formülde yok (age_band / target_age / kitle_yasi)")
    if len(lines) < 4:
        return _na("OLCULEMEDI", "yeterli replik yok")
    limit = next(w for a, w in LINE_WORDS_BY_AGE if age <= a)
    long_ = [i for i, _who, w in lines if len(w) > limit]
    share = len(long_) / len(lines)
    return _result(10 - 30 * share, share <= LONG_LINE_MAX_SHARE,
                   "repliklerin %%%.0f'i %d yaşa kadar izleyici için uzun (> %d sözcük)" % (100 * share, age, limit), long_,
                   {"limit": limit, "share": round(share, 3)})


def callbacks(beats, bible):
    """Kurulum -> geri dönüş: ilk çeyrekte geçen, her yerde geçmeyen bir nesne/sözcük son çeyrekte yeniden geçiyor mu."""
    n = len(beats)
    if n < MIN_BEATS:
        return _na("OLCULEMEDI", "metin %d vuruştan kısa" % MIN_BEATS)
    names = set()
    for c in (bible or {}).get("characters", []) or []:
        for key in ("id", "name"):
            names.update(w[:STEM] for w in _words(c.get(key)))
    for b in beats:
        names.update(w[:STEM] for c in b.get("characters") or [] for w in _words(c))
    bags = []
    for b in beats:
        bag = {w[:STEM] for key in ("action", "dialogue") for w in _words(b.get(key)) if len(w) >= 4}
        bag -= names
        bag |= {"prop:" + str(o.get("prop")) for o in (b.get("choreo") or {}).get("objects", []) or [] if o.get("prop")}
        bags.append(bag)
    q = max(1, n // 4)
    everywhere = {t for t in set().union(*bags) if sum(t in bag for bag in bags) > 0.6 * n}
    setup = set().union(*bags[:q]) - everywhere
    payoff = set().union(*bags[-q:])
    back = sorted(setup & payoff)
    return _result(min(10, 4 + 2 * len(back)) if back else 0, bool(back),
                   "ilk çeyrekte kurulan hiçbir nesne ya da söz son çeyrekte geri dönmüyor", list(range(n - q, n)), {"returned": back[:10]})


def emotion_curve(beats):
    if len(beats) < MIN_BEATS:
        return _na("OLCULEMEDI", "metin %d vuruştan kısa" % MIN_BEATS)
    pts = []
    for i, b in enumerate(beats):
        e = b.get("emotion")
        if isinstance(e, dict) and all(isinstance(e.get(k), (int, float)) for k in ("valence", "arousal")):
            pts.append((i, float(e["valence"]), float(e["arousal"])))
    if len(pts) < max(MIN_BEATS, 0.8 * len(beats)):
        return _na("OLCULEMEDI", "vuruşların çoğunda sayısal duygu (valence, arousal) yok")
    span = max(v for _i, v, _a in pts) - min(v for _i, v, _a in pts)
    peak = max(a for _i, _v, a in pts)
    late = any(a >= peak - 1e-9 and i >= PEAK_FROM * (len(beats) - 1) for i, _v, a in pts)
    problems = []
    if span < VALENCE_MIN_RANGE:
        problems.append("duygu düz gidiyor (değer farkı %.2f < %.2f)" % (span, VALENCE_MIN_RANGE))
    if not late:
        problems.append("en canlı an bölümün ilk kısmında kalıyor, sonrası sönük")
    return _result(10 - 5 * len(problems), not problems, "; ".join(problems), [i for i, _v, a in pts if a >= peak - 1e-9],
                   {"valence_range": round(span, 3), "peak_late": late})


def child_patterns(beats, age, fmt=None):
    """SEN-07: Çocuk programı kalıpları (tekrar, çağrı-cevap, ödül anı).

    age: izleyici yaşı üst sınırı (<=10 → çocuk programı; büyükse UYGULANMAZ)
    Tekrar: benzer eylem/replik 2+ kez (formülün 'motif' etiketlisi sayılmaz)
    Çağrı-cevap: beat'te '?' ve sonraki beat'te en az 1 sözcüklü cevap
    Ödül anı: 'başardı/kazandı/yaptı/aferin/harika/bravo/tebrik/great/wonderful/awesome/yay/hooray' geçiyor mu
    """
    if age is None or age > 10:
        return _na("UYGULANMAZ", "hedef kitle yetişkin")
    if len(beats) < MIN_BEATS:
        return _na("OLCULEMEDI", "beat sayısı yetersiz")
    quiet = bool(fmt) and any(r.get("tur") == "diyalog_orani" and r.get("max", 1) <= 0.3 for r in fmt.get("kurallar", []))
    if quiet:
        return _na("UYGULANMAZ", "az diyaloglu tür (formül)")

    actions = [b.get("action", "") for b in beats]
    stems_a = [_words(a)[:3] for a in actions if a]
    repeat_count = sum(
        1 for i, stem in enumerate(stems_a)
        if any(_sim(stem, stems_a[j]) > 0.7 for j in range(i))
    )
    has_repeat = repeat_count >= 2

    call_response = 0
    for i in range(len(beats) - 1):
        d  = str(beats[i].get("dialogue", "") or "")
        nd = str(beats[i + 1].get("dialogue", "") or "")
        if "?" in d and len(_words(nd)) >= 1:
            call_response += 1
    has_call_response = call_response >= 1

    reward_words = {"başardı", "kazandı", "yaptı", "aferin", "harika", "bravo", "tebrik",
                    "great", "wonderful", "awesome", "yay", "hooray"}
    has_reward = any(
        any(w in _words(str(b.get("action", "")) + " " + str(b.get("dialogue", "") or ""))
            for w in reward_words)
        for b in beats
    )

    score = has_repeat * 4 + has_call_response * 3 + has_reward * 3
    ok = has_repeat and has_call_response and has_reward
    why_parts = (["tekrar kalıbı yok"] if not has_repeat else []) + \
                (["çağrı-cevap yok"] if not has_call_response else []) + \
                (["ödül anı yok"] if not has_reward else [])
    return _result(score, ok, "; ".join(why_parts) if why_parts else "",
                   data={"repeat_count": repeat_count,
                         "call_response": call_response,
                         "has_reward": has_reward})


def evaluate(beats, bible=None, fmt=None):
    """Rubrik raporu. Girdi değiştirilmez."""
    beats = [b for b in (beats or []) if isinstance(b, dict)]
    if not beats:
        return {"verdict": "EKSIK_VERI", "criteria": {}, "failed": [], "unmeasured": ["vurus_yok"], "creative_approval": "OWNER_ONLY"}
    chars = {c["id"]: c for c in (bible or {}).get("characters", []) or [] if c.get("id")}
    lines = _lines(beats, chars or None)
    quiet = bool(fmt) and any(r.get("tur") == "diyalog_orani" and r.get("max", 1) <= 0.3 for r in fmt.get("kurallar", []))
    crit = {"tekrar_eylem": repeated_actions(beats), "bag_kurma": callbacks(beats, bible), "duygu_egrisi": emotion_curve(beats)}
    for key, fn in (("tekrar_replik", lambda: repeated_lines(beats, lines, fmt)), ("ses_dagilimi", lambda: voice_balance(beats, lines)),
                    ("replik_uzunlugu", lambda: line_length(lines, audience_age(bible, fmt)))):
        crit[key] = _na("UYGULANMAZ", "az diyaloglu tür (formül)") if quiet else fn()
    age = audience_age(bible, fmt)
    crit["child_patterns"] = child_patterns(beats, age, fmt)
    failed = sorted(k for k, r in crit.items() if r["status"] == "KALDI")
    unmeasured = sorted(k for k, r in crit.items() if r["status"] == "OLCULEMEDI")
    verdict = "REVIZYON" if failed else "EKSIK_VERI" if unmeasured else "OLCULEBILIR_ESIKLER_GECTI"
    return {"verdict": verdict, "criteria": crit, "failed": failed, "unmeasured": unmeasured, "creative_approval": "OWNER_ONLY"}


def findings(report):
    """Onarım turu / rapor için sade dille bulgular: [{'beat', 'issue'}] (beat: ilk ilgili vuruş)."""
    return [{"beat": (r["beats"] or [0])[0], "issue": "KALITE %s: %s" % (k, r["why"])}
            for k, r in sorted(report.get("criteria", {}).items()) if r["status"] == "KALDI"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bağımsız senaryo kalite rubriği")
    ap.add_argument("beat_sheet")
    ap.add_argument("--bible")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    try:
        with open(a.beat_sheet, encoding="utf-8") as f:
            sheet = json.load(f)
        bible = None
        if a.bible:
            with open(a.bible, encoding="utf-8") as f:
                bible = json.load(f)
        import series_formula
        report = evaluate(sheet.get("beats"), bible, series_formula.of_bible(bible))
    except (OSError, ValueError, AttributeError) as e:
        print("okunamadi: %s" % e)
        return 2
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    enc = sys.stdout.encoding or "utf-8"
    out = ["sonuc: %s (yaraticilik onayi sahibinde)" % report["verdict"]]
    out += ["  %-16s %-11s %s %s" % (k, r["status"], "-" if r["score"] is None else r["score"], r["why"]) for k, r in sorted(report["criteria"].items())]
    print("\n".join(out).encode(enc, "replace").decode(enc, "replace"))
    return 0 if report["verdict"] == "OLCULEBILIR_ESIKLER_GECTI" else 1


if __name__ == "__main__":
    sys.exit(main())
