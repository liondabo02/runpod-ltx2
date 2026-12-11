#!/usr/bin/env python3
"""AHOS Showrunner (yönetici işçi): sahibin düz Türkçe komutunu ekibe dağıtır.

Sahip komutu yazar; yönetici işi parçalara böler, işçilere verir, sonuçları denetler, raporlar.
Yönetici hiçbir yaratıcı içerik ÜRETMEZ: dizi bible'ını Director işçisi, senaryoyu Yazarlar Odası üretir.
Henüz bağlı olmayan işçi aşamaları dürüstçe NOT_CONNECTED yazılır, sahte başarı yok.

Kullanım:
  python tools/showrunner.py --command "Şu karakterlerle şöyle bir dizi, ilk bölümde ..." [--series-id id] [--seconds 480]
  (series/<id>/ varsa komut, o dizinin YENİ BÖLÜM fikri sayılır; karakterler ve süreklilik korunur)
Ortam: AHOS_LLM_BASE / AHOS_LLM_KEY / AHOS_LLM_MODEL (writers_room ile aynı).
"""
import argparse, datetime, hashlib, json, os, re, sys, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import writers_room as wr  # noqa: E402
from validate_beat_sheet import validate  # noqa: E402
import voice_worker as vw  # noqa: E402
import animatic_worker as aw  # noqa: E402
import character_worker as cw  # noqa: E402
import render_worker as rw  # noqa: E402
import video_qa as vqa  # noqa: E402
import series_memory as sm  # noqa: E402
import script_fidelity as sf  # noqa: E402
import series_formula as sfm  # noqa: E402
import production_formula as pf  # noqa: E402
import delivery_worker as dw  # noqa: E402
import worker_events as we  # noqa: E402

ROOT = os.path.dirname(HERE)

# Yönetici -> işçi -> skill -> aşama. 'connected' = bu seri için çalıştırılabilir bağ var mı.
PIPELINE = [
    ("director",       "studio-screenwriting",          "dizi bible'ı + bölüm fikri",      True),
    ("research",       "studio-capability-scout",        "eksik yetenek önerisi",            False),
    ("character_model","studio-character-design",       "karakter modeli (Blender, insansı yaklaşım)", True),
    ("rig",            "studio-character-rig",           "iskelet/rig",                      False),
    ("scene",          "studio-scene-camera",            "mekân, ışık, kamera",              False),
    ("animation",      "studio-animation-acting",        "oyunculuk animasyonu",             False),
    ("voice",          "studio-voice-lipsync",           "diyalog sesleri",                  True),
    ("lipsync",        "studio-voice-lipsync",           "dudak senkronu",                   True),
    ("render",         "studio-render",                  "2D çizgi film render (yerel, Blender)", True),
    ("edit",           "studio-editing-sound",           "kurgu (animatik); müzik/efekt render aşamasında karışır", True),
    ("security",       "studio-rights-licence",          "telif/lisans geçidi",              False),
    ("finance",        "studio-budget-control",          "maliyet denetimi",                 False),
    ("qa",             "studio-independent-qa",          "bağımsız kalite denetimi",         True),
    ("distribution",   "studio-localisation-delivery",   "teslim paketi (film + altyazı + özet kaydı; yayınlamaz)", True),
]


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def slug(text):
    t = unicodedata.normalize("NFKD", text.lower().replace("ı", "i")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40] or "dizi"


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Ledger:
    """İş defteri: her işçi eylemi tek satır, silinmez (append-only)."""
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def add(self, worker, status, detail="", artifact=None):
        row = {"at": now(), "worker": worker, "status": status, "detail": detail, "cost_eur": 0}
        if artifact and os.path.exists(artifact):
            row["artifact"] = os.path.relpath(artifact, ROOT)
            row["sha256"] = sha_file(artifact)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return row


DIRECTOR_SYS = ("Sen bir çocuk dizisi yaratıcı direktörüsün. SADECE geçerli JSON döndür. "
                "Sahibin komutundan dizinin bible'ını çıkar. Karakter ve mekânları kendin tasarla; "
                "orijinal olsun, bilinen bir karakteri/eseri kopyalama. Sade, doğru Türkçe. Yaş bandına uygun, güvenli.")


_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"})


def _slug_id(v, taken, fallback):
    t = unicodedata.normalize("NFKD", str(v or "").lower().translate(_TR)).encode("ascii", "ignore").decode()
    t = re.sub(r"_?id$", "", re.sub(r"[^a-z0-9]+", "_", t)).strip("_")[:26] or fallback
    base, k = t, 2
    while t in taken:
        t = f"{base}_{k}"; k += 1
    taken.add(t)
    return t


def normalize_bible(raw):
    """Ücretsiz LLM'ler id'leri bozuk yazabiliyor (Türkçe harf, _id eki): düzelt, atıf yapan alanları da eşle."""
    raw = dict(raw)
    cmap, taken = {}, set()
    for n, c in enumerate(raw.get("characters", []) or []):
        old = c.get("id")
        c["id"] = _slug_id(old or c.get("name"), taken, f"karakter{n+1}")
        cmap[str(old)] = c["id"]
    for c in raw.get("characters", []) or []:
        rel = c.get("relationships")
        if isinstance(rel, dict):
            c["relationships"] = {cmap.get(str(k), _slug_id(k, set(), "x")): v for k, v in rel.items()}
    taken = set()
    for n, l in enumerate(raw.get("locations", []) or []):
        l["id"] = _slug_id(l.get("id") or l.get("name"), taken, f"mekan{n+1}")
    return raw


def director_make_bible(command, series_id=None):
    fid = sfm.detect(command)                      # dizi formülü (gizem-komedi, sessiz kovalamaca, köy topluluğu...) ya da None
    fmt = sfm.load(fid) if fid else None
    user = (f"Sahibin komutu: {command}\n"
            + (sfm.director_block(fmt) + "\n" if fmt else "")
            + ("EN AZ 2 karakter (formüldeki rol sayılarına uy; hayvan karakterlerde species alanını yaz)" if fmt else "EN AZ 2 karakter (biri çocuk)")
            + ", EN AZ 2 mekân yaz. id'ler yalnız küçük ASCII harf/rakam/alt çizgi (ör. pelin, kaan, bahce); Türkçe harf KULLANMA.\n"
            'JSON: {"title":"","tone":"","age_band":"3-6","visual_style":{"look":"","palette":["#hex"]},'
            '"characters":[{"id":"kucuk_harf_id","name":"","age":5,"gender":"female|male","species":"human","role":"","personality":"",'
            + ('"formula_role":"","ozellik":"",' if fmt else "") +
            '"look":"siluet, oran, renk, ayırt edici özellik","relationships":{},"voice_hint":"yaş/cinsiyet/ton",'
            '"safety_notes":[]}],'
            '"locations":[{"id":"kucuk_harf_id","name":"","light_by_time":{"sabah":"","aksam":""}}]}')
    last = None
    for _ in range(3):
        raw = normalize_bible(wr.llm_json(DIRECTOR_SYS, user, need=["title", "characters", "locations"]))
        if fid:
            raw["format_id"] = fid
        last = raw
        voice_errs = voice_card_errors(raw)
        cast_errs = sfm.cast_errors(raw, fmt) if fmt else []
        age_errs = [] if fmt and fmt.get("kitle_yasi") else audience_errors(raw)
        if len(raw.get("characters", [])) >= 2 and len(raw.get("locations", [])) >= 1 and not voice_errs and not cast_errs and not age_errs:
            return raw
        user += "\nÖNCEKİ DENEME YETERSİZDİ: en az 2 karakter ve 2 mekân yaz." + (
            " Her karakter için sayısal 'age' ve 'gender' alanını ('female' ya da 'male') yaz: " + "; ".join(voice_errs) if voice_errs else "") + (
            " Dizi formülü sorunları: " + "; ".join(cast_errs) if cast_errs else "") + (" " + "; ".join(age_errs) if age_errs else "")
    return last


def audience_errors(b):
    """Replik uzunluğu ölçüsü izleyici yaşını ister; yönetmen yazmazsa finish_bible'ın varsayılanı sessizce kullanılmasın."""
    ok = any(re.search(r"\d", str(b.get(k) or "")) for k in ("target_age", "audience_age", "age_band"))
    return [] if ok else ["İzleyici yaş aralığını 'age_band' alanına sayıyla yaz (ör. 6-9)."]


def voice_card_errors(b):
    """Ses kimliği motoru (voice_identity) her karakter için yaş ister; 10 yaş ve üstünde cinsiyet de (tahmin edilmez).
    Dizi/film fark etmez: eksikse karakter sesleri ayrışmaz, bu yüzden bible aşamasında yakalanır."""
    errs = []
    for c in b.get("characters", []) or []:
        cid, age, g = c.get("id"), c.get("age"), str(c.get("gender") or "").strip().lower()
        try:
            a = float(age)
        except (TypeError, ValueError):
            errs.append(f"{cid}: yaş sayı değil ya da yok ({age!r})"); continue
        if a >= 10 and g not in ("female", "male"):
            errs.append(f"{cid}: {age} yaşında, cinsiyet ('female'/'male') yok")
    return errs


def check_bible(b):
    errs = voice_card_errors(b) + sfm.cast_errors(b)   # formülsüz dizide cast_errors boş döner
    ids = [c.get("id") for c in b.get("characters", [])]
    if not ids: errs.append("karakter yok")
    if len(set(ids)) != len(ids): errs.append("karakter id'leri tekrar ediyor")
    for i in ids:
        if not re.fullmatch(r"[a-z0-9_]{1,30}", str(i)): errs.append(f"geçersiz karakter id: {i}")
    lids = [l.get("id") for l in b.get("locations", [])]
    if not lids: errs.append("mekân yok")
    for i in lids:
        if not re.fullmatch(r"[a-z0-9_]{1,30}", str(i)): errs.append(f"geçersiz mekân id: {i}")
    return errs


def finish_bible(raw, series_id):
    """Yönetici yalnız teknik alanları doldurur (hash kilitleri, onay durumu); yaratıcı alanlara dokunmaz."""
    b = {"schema": "ahos.series_bible.v1", "series_id": series_id, "title": raw.get("title", ""),
         "language_default": "tr", "age_band": raw.get("age_band", "3-6"), "tone": raw.get("tone", ""),
         "visual_style": {**raw.get("visual_style", {}), "frame_rate": 24, "render_style": "2d_flat_puppet_12fps"},
         "characters": [], "locations": raw.get("locations", []),
         "continuity": {"episodes": [], "running_facts": []},
         "episode_defaults": {"max_cost_eur": 1.0},
         "owner_approval": {"identity": "PENDING", "episode_final": "PENDING"}}
    for key in ("target_age", "audience_age"):
        if raw.get(key):
            b[key] = raw[key]                           # yönetmen yazdıysa kaybolmasın
    if raw.get("format_id"):
        b["format_id"] = raw["format_id"]               # dizi formülü: senaryo odası ve denetçi bununla çalışır
    b["production"] = {"senaryo_detayi": "tam"}         # üretim formülü: her vuruşta oyunculuk, kamera, ışık, ses, müzik, geçiş
    for c in raw.get("characters", []):
        c = dict(c)
        c["identity_lock"] = {"reference_png": "", "sha256": "", "model_hash": "", "rig_hash": ""}
        c["voice"] = {"profile_id": "", "hint": c.pop("voice_hint", ""), "engine": "edge-tts", "licence_status": "review_required"}
        c.setdefault("safety_notes", [])
        b["characters"].append(c)
    return b


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class StepLog(list):
    """Adımlar eklendikçe studio/queue/progress.json'a yazar (sanal ofis hangi işçinin bittiğini böyle gösterir)."""
    def append(self, item):
        super().append(item)
        try:
            q = os.environ.get("AHOS_QUEUE_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "studio", "queue")
            os.makedirs(q, exist_ok=True)
            json.dump({"done": [x.get("worker") for x in self if x.get("status") not in ("FAILED", "BLOCKED")],
                       "failed": [x.get("worker") for x in self if x.get("status") in ("FAILED", "BLOCKED")],
                       "at": time.time()}, open(os.path.join(q, "progress.json"), "w", encoding="utf-8"))
        except Exception:
            pass





_FULL_REQUIRED = {"render": "DONE_DRAFT", "qa(video)": "PASS", "distribution": "DONE_DRAFT"}


def _full_package_ready(steps):
    status = {step["worker"]: step["status"] for step in steps}
    return all(status.get(worker) == expected for worker, expected in _FULL_REQUIRED.items())


def _reserve_episode(sdir, bible):
    # Attempts have distinct directories even if no story has been accepted.
    ids = {e["id"] for e in bible["continuity"]["episodes"]}
    episodes = os.path.join(sdir, "episodes")
    os.makedirs(episodes, exist_ok=True)
    ids.update(os.listdir(episodes))
    n = max((int(x[1:]) for x in ids if re.fullmatch(r"e[0-9]+", x)), default=0) + 1
    while True:
        eid = f"e{n:03d}"
        out = os.path.join(episodes, eid)
        try:
            os.mkdir(out)
            return eid, out
        except FileExistsError:
            n += 1


def _record_completed_draft(sdir, bible_path, bible, eid, sheet):
    sm.record_episode(sdir, eid, sheet)
    continuity = bible["continuity"]
    if not any(ep["id"] == eid for ep in continuity["episodes"]):
        continuity["episodes"].append({"id": eid, "title": sheet.get("title"),
                                        "logline": sheet.get("logline"), "status": "DONE_DRAFT"})
    fact = f"{eid}: {sheet['logline']}" if sheet.get("logline") else None
    if fact and fact not in continuity["running_facts"]:
        continuity["running_facts"].append(fact)
    write_json(bible_path, bible)


def run(command, series_id=None, seconds=480, base=None, render_seconds=12, script_text=None, beats_sheet=None):
    base = base or os.path.join(ROOT, "series")
    report = {"command": command, "steps": StepLog(), "series_id": None, "episode": None}
    # 1) Dizi var mı?
    sid = series_id
    bible_path = os.path.join(base, sid, "series-bible.json") if sid else None
    new_series = not (bible_path and os.path.exists(bible_path))
    if new_series:
        with we.working("director", "yeni dizinin karakter ve mekânlarını tasarlıyor") as act:
            raw = director_make_bible(command, series_id)
            sid = series_id or slug(raw.get("title", "dizi"))
            bible_path = os.path.join(base, sid, "series-bible.json")
            errs = check_bible(raw)
            if errs:
                act.failed("dizi tasarımı geçersiz: " + "; ".join(errs))
            else:
                act.done("dizi tasarımı hazır (taslak, onay bekliyor)")
        led = Ledger(os.path.join(base, sid, "ledger.jsonl"))
        if errs:
            led.add("director", "FAILED", "bible geçersiz: " + "; ".join(errs))
            report["steps"].append({"worker": "director", "status": "FAILED", "errors": errs})
            return report
        bible = finish_bible(raw, sid)
        write_json(bible_path, bible)
        led.add("director", "DONE_DRAFT", f"yeni dizi bible'ı: {len(bible['characters'])} karakter, {len(bible['locations'])} mekân", bible_path)
        report["steps"].append({"worker": "director", "status": "DONE_DRAFT", "what": "dizi bible'ı üretti (kimlik onayı: PENDING)"})
    else:
        with we.working("director", "mevcut dizi bilgisini açıyor") as act:
            bible = json.load(open(bible_path, encoding="utf-8"))
            act.done("mevcut karakterler korunuyor")
        led = Ledger(os.path.join(base, sid, "ledger.jsonl"))
        led.add("director", "REUSED", "mevcut dizi bible'ı kullanıldı (süreklilik)", bible_path)
        report["steps"].append({"worker": "director", "status": "REUSED", "what": "mevcut dizi, karakterler korunuyor"})
    report["series_id"] = sid

    # 2) Bölüm klasörü
    sdir = os.path.join(base, sid)
    eid, out = _reserve_episode(sdir, bible)
    report["episode"] = eid
    idea = command
    if bible["continuity"]["running_facts"]:
        idea += "\nÖnceki bölümlerden süreklilik: " + " | ".join(bible["continuity"]["running_facts"][-5:])

    ctx = sm.context_block(sdir)                      # dizi hafızası: önceki bölümlerin olguları
    if ctx:
        idea += "\n" + ctx
    wr.set_source(script_text)                        # sahibin senaryosu varsa yazarlar metne sadık kalır
    if script_text:
        os.makedirs(out, exist_ok=True); open(os.path.join(out, "source_script.txt"), "w", encoding="utf-8").write(script_text)
    # 3) Yazarlar Odası
    try:
        if beats_sheet:                                   # sahibin senaryosundan deterministik vuruşlar (LLM yok)
            os.makedirs(out, exist_ok=True); sheet = beats_sheet; write_json(os.path.join(out, "beat_sheet.json"), sheet)
            _e = validate(sheet, bible, seconds)[0]
            hist = [{"score": "n/a (sahip senaryosu)", "validator_errors": _e}]
            we.emit("writers_room", "note", "sahibin hazır sahne listesi kullanıldı (yazım yapılmadı)")
        else:
            with we.working("writers_room", "%s senaryosunu yazıyor" % eid) as act:
                sheet, hist = wr.run(bible, idea, seconds, out)
                _n = len(hist[-1]["validator_errors"])
                (act.done if not _n else act.failed)("senaryo taslağı: %d sahne vuruşu, %d kural hatası" % (len(sheet.get("beats", [])), _n))
        sheet = dict(sheet, requested_seconds=seconds)
        if (not beats_sheet and not script_text and not hist[-1]["validator_errors"]
                and os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1"):
            import action_staging
            try:
                annotated = action_staging.bind_handoffs(
                    sheet, sdir, {c["id"]: c for c in bible["characters"]}, wr.extract_handoff)
                if annotated != sheet:
                    sheet = annotated
                    led.add("action_staging", "DONE_DRAFT", "Nesne devirleri yapım verisine bağlandı")
                    report["steps"].append({"worker": "action_staging", "status": "DONE_DRAFT"})
            except RuntimeError as e:
                # The renderer still checks the untouched script and reports
                # any action without real choreography. Never add a waiver.
                led.add("action_staging", "BLOCKED", str(e)[:250])
                report["steps"].append({"worker": "action_staging", "status": "BLOCKED", "error": str(e)[:250]})
        write_json(os.path.join(out, "beat_sheet.json"), sheet)
        last = hist[-1]
        status = "DONE_DRAFT" if not last["validator_errors"] else "NEEDS_REVISION"
        led.add("writers_room", status, f"{eid}: skor {last['score']}, doğrulayıcı hata {len(last['validator_errors'])}",
                os.path.join(out, "beat_sheet.json"))
        report["steps"].append({"worker": "writers_room", "status": status, "score": last["score"],
                                "validator_errors": len(last["validator_errors"])})
    except RuntimeError as e:
        led.add("writers_room", "FAILED", str(e)[:300])
        report["steps"].append({"worker": "writers_room", "status": "FAILED", "error": str(e)[:300]})
        status = "FAILED"
        sheet = None

    # 4) Bağımsız doğrulama (kodla, üretici değil)
    if sheet:
        try:
            drift = sm.lock_canon(sdir, bible)
            led.add("memory", "DONE_DRAFT" if not drift else "NEEDS_REVISION",
                    f"Varlık kilidi denetlendi; kilit kayması: {len(drift)}", os.path.join(sdir, "memory.json"))
            report["steps"].append({"worker": "series_memory", "status": "DONE_DRAFT" if not drift else "NEEDS_REVISION", "drift": drift})
        except Exception as e:  # noqa: BLE001
            led.add("memory", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
        if script_text:
            fid = sf.check(script_text, sheet["beats"])
            write_json(os.path.join(out, "script_fidelity.json"), fid)
            led.add("fidelity", fid["status"], f"replik kapsamı {fid['coverage']}", os.path.join(out, "script_fidelity.json"))
            report["steps"].append({"worker": "script_fidelity", "status": fid["status"], "coverage": fid["coverage"]})
        with we.working("validator", "senaryoyu süre ve kurallara göre denetliyor") as act:
            errs, warns = validate(sheet, bible, seconds)
            (act.done if not errs else act.failed)("%d hata, %d uyarı" % (len(errs), len(warns)))
        # Score the actual selected sheet, never a discarded repair or an LLM score.
        independent = wr.quality_check(sheet["beats"], bible)[0]
        story_required = render_seconds < 0 and not script_text and not beats_sheet
        story_ok = independent["verdict"] == "OLCULEBILIR_ESIKLER_GECTI"
        qa = {"verdict": "PASS" if not errs and (not story_required or story_ok) else "NEEDS_REVISION",
              "errors": errs, "warnings": warns, "story_required": story_required,
              "independent_story": independent, "creative": "NOT_EVALUATED", "cost_eur": 0, "generated_at": now()}
        write_json(os.path.join(out, "quality_report.json"), qa)
        led.add("qa", qa["verdict"], f"{len(errs)} hata, {len(warns)} uyarı", os.path.join(out, "quality_report.json"))
        report["steps"].append({"worker": "qa", "status": qa["verdict"], "errors": len(errs),
                                "story_verdict": independent["verdict"], "story_failed": independent["failed"],
                                "story_unmeasured": independent["unmeasured"]})

    # 5) Ses + dudak senkronu işçisi (bağlı)
    voiced = False
    if sheet:
        try:
            with we.working("voice", "replikleri seslendiriyor ve ağız zamanlarını çıkarıyor") as act:
                man = vw.run(out, bible)
                (act.done if man["status"] == "PASSED" else act.failed)("%s satır, %d sorun" % (man["lines"], len(man["problems"])))
            vstatus = "DONE_DRAFT" if man["status"] == "PASSED" else "NEEDS_REVISION"
            led.add("voice", vstatus, f"{man['lines']} satır, {len(man['problems'])} sorun", os.path.join(out, "voice_manifest.json"))
            led.add("lipsync", vstatus, "viseme zamanları voice_manifest içinde")
            report["steps"].append({"worker": "voice+lipsync", "status": vstatus, "lines": man["lines"],
                                    "problems": len(man["problems"])})
            voiced = man["status"] == "PASSED"
        except Exception as e:                         # motor yoksa çökme, dürüstçe BLOCKED yaz
            led.add("voice", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
            report["steps"].append({"worker": "voice+lipsync", "status": "BLOCKED", "error": str(e)[:200]})

    # A full production run must not spend render time on a blocked script or
    # soundtrack. Preview/diagnostic calls retain the draft-only behavior.
    stop_render = sheet and render_seconds < 0 and (
        not voiced or qa["verdict"] != "PASS" or any(
            step["worker"] == "action_staging" and step["status"] == "BLOCKED"
            for step in report["steps"]))
    if stop_render:
        reason = "Tam üretim için senaryo, sahneleme veya ses denetimi geçmedi."
        led.add("render", "BLOCKED", reason)
        report["steps"].append({"worker": "render", "status": "BLOCKED", "error": reason})

    # 5b) Animatik (kurgu aşamasının ilk hâli)
    if sheet and not stop_render:
        try:
            with we.working("animatic", "ön izleme videosunu kuruyor") as act:
                am = aw.run(out)
                (act.done if am["status"] == "PASSED" else act.failed)("ön izleme %s sn, %s" % (am.get("duration_s"), am["status"]))
            astatus = "DONE_DRAFT" if am["status"] == "PASSED" else "NEEDS_REVISION"
            led.add("edit", astatus, f"animatik {am['duration_s']} sn, {am['voiced_lines']} sesli satır", os.path.join(out, "animatic.mp4"))
            report["steps"].append({"worker": "edit(animatic)", "status": astatus, "seconds": am["duration_s"]})
        except Exception as e:
            led.add("edit", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
            report["steps"].append({"worker": "edit(animatic)", "status": "BLOCKED", "error": str(e)[:200]})

    # 5c) Karakter Tasarımcısı (var olan 2D çizici ve yüz okunurluğu kontrolü)
    if sheet and not stop_render:
        try:
            with we.working("character", "karakter tasarımlarını hazırlıyor") as act:
                cr = cw.run(os.path.join(base, sid), bible, engine="2d")
                (act.done if cr["status"] in ("DONE", "DONE_DRAFT", "PASSED") else act.failed)("%d karakter, durum %s" % (len(cr["characters"]), cr["status"]))
            led.add("character_model", cr["status"], f"{len(cr['characters'])} karakter; yaklaşık: {cr['approximations']}",
                    os.path.join(base, sid, "assets", "character_plan.json"))
            report["steps"].append({"worker": "character_model", "status": cr["status"],
                                    "approximations": cr["approximations"]})
            write_json(bible_path, bible)
        except Exception as e:
            led.add("character_model", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
            report["steps"].append({"worker": "character_model", "status": "BLOCKED", "error": str(e)[:200]})

    # 5d) Render (yerel Blender, kare kare; render_seconds=0 atlar, -1 tüm bölüm) + bağımsız video denetimi
    if sheet and render_seconds and not stop_render:
        t1 = float(seconds) if render_seconds < 0 else min(float(render_seconds), float(seconds))
        try:
            with we.working("render", "ilk %d saniyenin karelerini çiziyor" % int(t1)) as act:
                rm = rw.run(out, bible, 0.0, t1, os.path.join(base, sid))
                if rm.get("status") == "PASSED":
                    act.done("%s kare çizildi" % rm.get("frames"))
                else:
                    act.failed("engellendi: %s %s" % (rm.get("error"), "; ".join(map(str, rm.get("problems", [])[:2]))))
            if rm.get("status") == "PASSED":
                led.add("render", "DONE_DRAFT", f"{rm['frames']} kare, {rm.get('sec_per_frame')} sn/kare, 8 dk tahmini {rm.get('estimate_hours_for_480s')} saat", rm["clip"])
                with we.working("video_qa", "videoyu teknik olarak denetliyor") as act:
                    vq = vqa.check(rm["clip"], t1)
                    (act.done if vq["verdict"] == "PASS" else act.failed)("sonuç %s %s" % (vq["verdict"], "; ".join(vq["problems"][:2])))
                write_json(os.path.join(out, "video_quality_report.json"), vq)
                led.add("qa_video", vq["verdict"], "; ".join(vq["problems"]) or "otomatik kontroller geçti (yaratıcı kalite: sahip izler)", rm["clip"])
                report["steps"].append({"worker": "render", "status": "DONE_DRAFT", "clip": rm["clip"],
                                        "estimate_hours_480s": rm.get("estimate_hours_for_480s")})
                report["steps"].append({"worker": "qa(video)", "status": vq["verdict"], "problems": vq["problems"]})
            else:
                led.add("render", "BLOCKED", str(rm.get("error")))
                report["steps"].append({"worker": "render", "status": "BLOCKED", "error": rm.get("error")})
        except Exception as e:
            led.add("render", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
            report["steps"].append({"worker": "render", "status": "BLOCKED", "error": str(e)[:200]})

    # 5e) Teslim paketi: yalnız bütün zincir hazırsa çıkar; engel nedeni olduğu gibi yazılır
    if sheet and render_seconds:
        try:
            with we.working("distribution", "teslim paketini hazırlıyor") as act:
                dm = dw.run(out, bible, os.path.join(base, sid))
                (act.done if dm["status"] == "PASSED" else act.failed)(
                    "teslim paketi hazır (sahip onayı bekliyor)" if dm["status"] == "PASSED" else "engellendi: " + "; ".join(dm["problems"][:2]))
            dstatus = "DONE_DRAFT" if dm["status"] == "PASSED" else "BLOCKED"
            led.add("distribution", dstatus, "; ".join(dm["problems"][:3]) or "paket hazır; yayınlama kararı sahipte",
                    os.path.join(out, "delivery", "manifest.json"))
            report["steps"].append({"worker": "distribution", "status": dstatus, "problems": dm["problems"][:10]})
        except Exception as e:
            led.add("distribution", "BLOCKED", f"{type(e).__name__}: {str(e)[:200]}")
            report["steps"].append({"worker": "distribution", "status": "BLOCKED", "error": str(e)[:200]})

    if sheet and render_seconds < 0:
        if _full_package_ready(report["steps"]):
            try:
                _record_completed_draft(sdir, bible_path, bible, eid, sheet)
                report["steps"].append({"worker": "series_continuity", "status": "RECORDED_TECHNICAL_DRAFT"})
                led.add("continuity", "RECORDED_TECHNICAL_DRAFT", "Doğrulanan taslak gelecek bölüme aktarılabilir; yayın onayı değil")
            except (OSError, KeyError, TypeError, ValueError) as e:
                report["steps"].append({"worker": "series_continuity", "status": "BLOCKED", "error": str(e)[:200]})
                led.add("continuity", "BLOCKED", str(e)[:200])
        else:
            report["steps"].append({"worker": "series_continuity", "status": "ATTEMPT_ONLY"})

    # 6) Kalan aşamalar: dürüst durum
    for wid, skill, what, connected in PIPELINE:
        if wid in ("director", "qa") or connected:
            continue
        led.add(wid, "NOT_CONNECTED", f"{what}: bu dizi için işçi bağlantısı henüz yok")
    report["not_connected"] = [w for w, _, _, c in PIPELINE if not c]
    try:                                               # üretim formülü: aşama zinciri + senkron + senaryo ayrıntısı (dürüst durum)
        prod = pf.episode_report(out, os.path.join(base, sid))
        write_json(os.path.join(out, "production_status.json"), prod)
        report["production"] = {"asamalar": {s["id"]: s["durum"] for s in prod["asamalar"]},
                                "senkron_sorunu": len(prod["senkron"]), "detay_sorunu": len(prod["senaryo_detayi"])}
        led.add("production", "REPORTED", "senkron sorunu %d, senaryo ayrıntı sorunu %d" % (len(prod["senkron"]), len(prod["senaryo_detayi"])),
                os.path.join(out, "production_status.json"))
    except Exception as e:                             # denetim raporu üretimi durdurmaz
        report["production"] = {"error": "%s: %s" % (type(e).__name__, str(e)[:200])}
    write_json(os.path.join(out, "manager_report.json"), report)
    return report


def tell(report):
    L = [f"Dizi: {report['series_id']} · Bölüm: {report['episode']}"]
    for s in report["steps"]:
        L.append(f"- {s['worker']}: {s['status']}" + (f" (skor {s['score']})" if "score" in s else ""))
    if report.get("not_connected"):
        L.append("Henüz bağlı olmayan işçiler: " + ", ".join(report["not_connected"]))
    L.append("Yaratıcı onay yalnız sahibindedir. Hiçbir şey yayınlanmadı, harcama: 0 EUR.")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--command", required=True); p.add_argument("--series-id")
    p.add_argument("--seconds", type=int, default=480)
    p.add_argument("--render-seconds", type=int, default=12, help="0=render yok, -1=tüm bölüm (teslim paketi yoksa komut başarısız olur)")
    p.add_argument("--script-file", help="sahibin senaryo metni (sadık mod)")
    p.add_argument("--beats-file", help="hazır beat_sheet.json (LLM yazımı atlanır)")
    p.add_argument("--enrich", action="store_true", help="sahip senaryosunu bozmadan görsel yaşam ekle (tepki, arka plan, şaka, ses); öneriler ayrı belgeye yazılır")
    p.add_argument("--no-llm-enrich", action="store_true")
    a = p.parse_args()
    bs = json.load(open(a.beats_file, encoding="utf-8")) if a.beats_file else None
    if bs and a.enrich:
        import script_enrich as se_
        _b = json.load(open(os.path.join(ROOT, "series", a.series_id, "series-bible.json"), encoding="utf-8"))
        bs, _rep = se_.enrich(bs, _b, use_llm=not a.no_llm_enrich)
        se_.write_report(_rep, os.path.splitext(a.beats_file)[0] + "_ENRICHMENT.md")
    txt = open(a.script_file, encoding="utf-8").read() if a.script_file else None
    report = run(a.command, a.series_id, a.seconds, render_seconds=a.render_seconds, script_text=txt, beats_sheet=bs)
    print(tell(report))
    # A full production command must not be reported as a successful job until
    # the existing delivery worker has assembled and verified its draft package.
    # Preview-only callers keep their historical diagnostic behavior.
    if a.render_seconds < 0 and not _full_package_ready(report["steps"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
