#!/usr/bin/env python3
"""Üretim formülü denetçisi: stüdyonun konudan teslime çalışma düzenini (studio/production_formula.json) kanıttan denetler.

Üç soru:
  1) Bağlantı: her aşamanın aracı kodda var mı; senaryonun her ayrıntı alanını formülde adı geçen motor GERÇEKTEN okuyor mu?
     (okumuyorsa o ayrıntı filme yansımaz -> Yazılım Şirketi'ne iş)
  2) Senaryo ayrıntısı: 'tam' ayrıntıda her vuruşta oyunculuk, kamera, ışık, ses, müzik, geçiş var mı?
  3) Bölüm: hangi aşamanın çıktısı var / eski / hatalı; ses, dudak, müzik, efekt ve senaryo aynı zaman çizgisinde mi?

Kullanım:
  python tools/production_formula.py baglanti
  python tools/production_formula.py bolum <bölüm klasörü> [--dizi <dizi klasörü>]
Yalnız standart kütüphane; dosya yazmaz (bolum --yaz ile production_status.json yazar).
"""
import argparse, ast, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import request_intake  # noqa: E402
ROOT = os.path.dirname(HERE)
FORMULA = os.path.join("studio", "production_formula.json")
DEFAULT_SOUND = "(varsayılan)"


def load(root=ROOT):
    with open(os.path.join(root, FORMULA), encoding="utf-8") as f:
        return json.load(f)


def _read(root, rel):
    try:
        with open(os.path.join(root, rel), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def _has_function(root, ref):
    mod, _, fn = ref.partition(":")
    text = _read(root, mod)
    if text is None:
        return False
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return False
    return any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fn for n in tree.body)


def wiring(root=ROOT, formula=None):
    """Aşama araçları ve ayrıntı alanı okuyucuları. Okuyucu: modül metninde alan adı tırnak içinde geçiyor mu (\"alan\" / 'alan')."""
    f = formula or load(root)
    stages = []
    for s in f["asamalar"]:
        ok = None if not s.get("arac") else _has_function(root, s["arac"])
        stages.append({"id": s["id"], "ad": s["ad"], "isci": s["isci"], "arac": s.get("arac"),
                       "durum": "BAGLI" if ok else ("BAGLI_DEGIL" if s.get("arac") is None else "ARAC_YOK")})
    fields = []
    for a in f["senaryo_detayi"]["alanlar"]:
        pat = re.compile(r"""["']%s["']""" % re.escape(a["alan"]))
        readers = [m for m in a.get("okuyan", []) if pat.search(_read(root, m) or "")]
        fields.append({"alan": a["alan"], "anlam": a["anlam"], "okuyan_beyan": a.get("okuyan", []), "okuyan_gercek": readers,
                       "durum": "OKUNUYOR" if readers else "OKUYAN_YOK", "yetenek": a.get("yetenek")})
    return {"asamalar": stages, "alanlar": fields,
            "okunmayan_alanlar": [x["alan"] for x in fields if x["durum"] == "OKUYAN_YOK"],
            "bagli_olmayan_asamalar": [x["id"] for x in stages if x["durum"] != "BAGLI"]}


def _words(t):
    return len(re.findall(r"\w+", str(t or ""), re.U))


def detail_errors(beats, formula=None, root=ROOT, bible=None):
    """'Tam' ayrıntı sözleşmesi. Döner: alan başına özet hata (ilk vuruş numarasıyla); boş = sözleşmeye uygun."""
    f = formula or load(root)
    chars = {c.get("id") for c in (bible or {}).get("characters", []) or []}
    errs = []
    for a in f["senaryo_detayi"]["alanlar"]:
        bad = []
        for i, b in enumerate(beats):
            v, k = b.get(a["alan"]), a["kural"]
            if k == "dolu":
                ok = bool(str(v or "").strip())
            elif k == "liste_dolu":
                ok = isinstance(v, list) and bool(v)
            elif k == "en_az_kelime":
                ok = _words(v) >= a.get("deger", 1)
            elif k == "efekt":
                ok = bool(str(v or "").strip()) and DEFAULT_SOUND not in str(v)
            elif k == "duygu":
                ok = isinstance(v, dict) and all(isinstance(v.get(x), (int, float)) for x in ("valence", "arousal", "intensity"))
            elif k == "bicim":
                lines = [x.strip() for x in str(v or "").split("|") if x.strip()]
                ok = all(re.match(r"^[a-z0-9_]{1,30}\s*:\s*\S", x) and (not chars or x.split(":")[0].strip() in chars) for x in lines)
            else:
                ok = True
            if not ok:
                bad.append(i)
        if bad:
            errs.append("DETAY_%s: %d vuruşta eksik/yetersiz (ilk: %d) — %s" % (a["alan"].upper(), len(bad), bad[0], a["anlam"]))
    return errs


def detail_prompt(formula=None, root=ROOT):
    f = formula or load(root)
    return ("SENARYO AYRINTI SÖZLEŞMESİ (her vuruş eksiksiz): " + "; ".join(
        "%s = %s%s" % (a["alan"], a["anlam"], (" (en az %d kelime)" % a["deger"]) if a["kural"] == "en_az_kelime" else "")
        for a in f["senaryo_detayi"]["alanlar"]) + ".")


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _sha1(path):
    try:
        return hashlib.sha1(open(path, "rb").read()).hexdigest()
    except OSError:
        return None


def _lines(dialogue):
    out = []
    for x in str(dialogue or "").split("|"):
        if ":" in x:
            cid, text = x.split(":", 1)
            if text.strip():
                out.append((cid.strip(), text.strip()))
    return out


def _norm(t):
    return re.sub(r"\W+", " ", str(t or "").lower(), flags=re.U).strip()


def sync_errors(episode_dir):
    """Aşamalar aynı zaman çizgisinde mi? Yalnız var olan çıktılar denetlenir (olmayan aşama stage_status'ta görünür)."""
    sheet = _json(os.path.join(episode_dir, "beat_sheet.json"))
    if not sheet:
        return ["SENARYO_YOK: beat_sheet.json okunamadı"]
    errs = request_intake.check(episode_dir, sheet)           # senaryo hangi istekten çıktı; sahibin replik/süre/karakteri duruyor mu
    beats = sheet.get("beats", [])
    total = float(sheet.get("total_seconds") or (beats[-1].get("t_end", 0) if beats else 0))
    for i in range(1, len(beats)):
        a, b = float(beats[i - 1].get("t_end", 0)), float(beats[i].get("t_start", 0))
        if abs(a - b) > 0.05:
            errs.append("SENARYO_ZAMANI: vuruş %d->%d arası %+.2f sn" % (i - 1, i, b - a)); break
    vm = _json(os.path.join(episode_dir, "voice_manifest.json"))
    if vm is not None:
        per_beat, voiced = {}, set()
        for it in vm.get("items", []):
            bi = it.get("beat")
            if not isinstance(bi, int) or not (0 <= bi < len(beats)):
                errs.append("SES_VURUSU_YOK: ses satırı vuruş %r'e bağlı" % bi); continue
            per_beat[bi] = per_beat.get(bi, 0.0) + float(it.get("duration_s") or 0)
            voiced.add(bi)
            want = {_norm(t) for _, t in _lines(beats[bi].get("dialogue"))}
            if _norm(it.get("text")) not in want:
                errs.append("SES_METNI_ESKI: vuruş %d sesi senaryodaki replikle aynı değil (%r)" % (bi, str(it.get("text"))[:40]))
            if not it.get("mouth_cues"):
                errs.append("DUDAK_YOK: vuruş %d %s satırında ağız şekli yok" % (bi, it.get("char")))
        for bi, used in sorted(per_beat.items()):
            dur = float(beats[bi].get("t_end", 0)) - float(beats[bi].get("t_start", 0))
            if used > dur + 0.05:
                errs.append("SES_VURUSA_SIGMIYOR: vuruş %d konuşma %.2f sn > vuruş %.2f sn" % (bi, used, dur))
        silent = [i for i, b in enumerate(beats) if _lines(b.get("dialogue")) and i not in voiced]
        if silent:
            errs.append("DIYALOG_SESSIZ: %d vuruşta replik var ama ses yok (ilk: %d)" % (len(silent), silent[0]))
    mm = _json(os.path.join(episode_dir, "audio", "music_manifest.json"))
    if mm is not None:
        cur = _sha1(os.path.join(episode_dir, "beat_sheet.json"))
        if mm.get("sheet_sha") and mm["sheet_sha"] != cur:
            errs.append("MUZIK_ESKI: müzik senaryonun eski bir sürümünden üretilmiş")
        if mm.get("seconds") is not None and total and abs(float(mm["seconds"]) - total) > 1.0:
            errs.append("MUZIK_SURESI: müzik %.1f sn, bölüm %.1f sn" % (float(mm["seconds"]), total))
    sc = _json(os.path.join(episode_dir, "audio", "sfx_cues.json"))
    if sc is not None:
        keys = {b.get("id") or "b%d" % i for i, b in enumerate(beats)}
        bad = [c for c in sc.get("cues", []) if not (0 <= float(c.get("t", -1)) <= total + 0.05) or (c.get("beat") and c["beat"] not in keys)]
        if bad:
            errs.append("EFEKT_ZAMANI: %d efekt bölüm dışında ya da bilinmeyen vuruşa bağlı (ilk: %s)" % (len(bad), bad[0].get("id")))
    return errs


def stage_status(episode_dir, series_dir=None, formula=None, root=ROOT):
    """Her aşama: VAR / YOK / HATALI (durum alanı başarı değil) / BAGLI_DEGIL. Eski çıktı sync_errors'ta görünür."""
    f = formula or load(root)
    series_dir = series_dir or os.path.dirname(os.path.dirname(os.path.abspath(episode_dir)))
    out = []
    for s in f["asamalar"]:
        if not s.get("arac"):
            out.append({"id": s["id"], "ad": s["ad"], "durum": "BAGLI_DEGIL"}); continue
        base = series_dir if s.get("kok") == "dizi" else episode_dir
        files = [os.path.join(base, *c.split("/")) for c in s["cikti"]]
        if not files:
            out.append({"id": s["id"], "ad": s["ad"], "durum": "CIKTI_TANIMSIZ"}); continue
        missing = [c for c, p in zip(s["cikti"], files) if not os.path.exists(p)]
        if missing:
            out.append({"id": s["id"], "ad": s["ad"], "durum": "YOK", "eksik": missing}); continue
        st = "VAR"
        if s.get("durum_alani"):
            js = next((p for p in files if p.endswith(".json")), None)
            val = (_json(js) or {}).get(s["durum_alani"]) if js else None
            if val is not None and str(val).upper() not in ("PASSED", "PASS", "DONE", "DONE_DRAFT"):
                st = "HATALI"
                out.append({"id": s["id"], "ad": s["ad"], "durum": st, s["durum_alani"]: val}); continue
        out.append({"id": s["id"], "ad": s["ad"], "durum": st})
    return out


def episode_report(episode_dir, series_dir=None, root=ROOT):
    sheet = _json(os.path.join(episode_dir, "beat_sheet.json")) or {}
    bible = _json(os.path.join(series_dir or os.path.dirname(os.path.dirname(os.path.abspath(episode_dir))), "series-bible.json"))
    return {"asamalar": stage_status(episode_dir, series_dir, root=root), "senkron": sync_errors(episode_dir),
            "senaryo_detayi": detail_errors(sheet.get("beats", []), root=root, bible=bible) if sheet else ["SENARYO_YOK"],
            "not": "teknik zincir denetimi; yaratıcı kalite, ses dinleme ve görünüm onayı sahiptedir"}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Üretim formülü denetçisi")
    ap.add_argument("--root", default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("baglanti")
    b = sub.add_parser("bolum"); b.add_argument("episode_dir"); b.add_argument("--dizi"); b.add_argument("--yaz", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "baglanti":
        w = wiring(a.root)
        for s in w["asamalar"]:
            print("%-16s %-12s %s" % (s["id"], s["durum"], s["arac"] or "-"))
        for x in w["alanlar"]:
            print("alan %-11s %-11s %s" % (x["alan"], x["durum"], ", ".join(os.path.basename(m) for m in x["okuyan_gercek"]) or "-"))
        return 0
    rep = episode_report(a.episode_dir, a.dizi, a.root)
    for s in rep["asamalar"]:
        print("%-16s %s" % (s["id"], s["durum"]))
    for e in rep["senkron"] + rep["senaryo_detayi"]:
        print(e)
    if a.yaz:
        with open(os.path.join(a.episode_dir, "production_status.json"), "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    return 1 if rep["senkron"] else 0


if __name__ == "__main__":
    sys.exit(main())
