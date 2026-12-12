#!/usr/bin/env python3
"""AHOS Yazarlar Odası işçisi: Yazar -> Eleştirmen -> Düzeltmen (en çok 2 tur).

Yalnız standart kütüphane. LLM'e OpenAI uyumlu uçtan (OmniRoute) bağlanır.
Kullanım:
  python tools/writers_room.py --series series/<id>/series-bible.json \
      --idea "bir cümlelik fikir" --out out/s01e002 [--seconds 480]
Ortam: AHOS_LLM_BASE (varsayılan http://localhost:20128/v1), AHOS_LLM_KEY (varsa),
       AHOS_LLM_MODEL (varsayılan auto), AHOS_WRITER_STRUCTURED_JSON=1 (uyumlu uçlar, ör. Ollama)
Ücretli çağrı yapmaz; yaratıcı onay VERMEZ (status her zaman DRAFT_FOR_OWNER_APPROVAL).
"""
import argparse, hashlib, json, os, re, sys, time, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from validate_beat_sheet import validate  # noqa: E402
import lessons  # noqa: E402
import llm_guard  # noqa: E402
import worker_events as we  # noqa: E402
import series_formula as sfm  # noqa: E402
import production_formula as pf  # noqa: E402
import script_quality as squal  # noqa: E402
import acting_notes  # noqa: E402

ACT_SECONDS = 40
PASS_SCORE = 80


def say(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def llm_call(system, user, temperature=0.7, *, response_format=None, max_tokens=None):
    base = os.environ.get("AHOS_LLM_BASE", "http://localhost:20128/v1").rstrip("/")
    key = os.environ.get("AHOS_LLM_KEY", "")
    g = llm_guard.check(os.environ.get("AHOS_LLM_MODEL", "auto"), base)
    if not g["ok"]:
        raise RuntimeError("LLM_ODENEK_ENGELI: " + g["reason"])
    body = {"model": os.environ.get("AHOS_LLM_MODEL", "auto"), "temperature": temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if response_format is not None:
        body["response_format"] = response_format
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    data = json.dumps(body).encode()
    hdr = {"Content-Type": "application/json", **({"Authorization": "Bearer " + key} if key else {})}
    last = None
    for attempt in range(1, 7):          # ücretsiz modeller takılabilir: yeniden dene (auto her seferinde başka hedef seçebilir)
        we.note("yazı modeline istek gönderdi, yanıt bekliyor" + (" (deneme %d)" % attempt if attempt > 1 else ""))
        req = urllib.request.Request(base + "/chat/completions", data, hdr)
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                choice = json.load(r)["choices"][0]
                if response_format and choice.get("finish_reason") == "length":
                    raise RuntimeError(f"JSON yanıtı {max_tokens} token sınırında kesildi")
                txt = choice["message"]["content"]
                if txt and str(txt).strip():
                    return txt
                last = "LLM boş yanıt döndürdü"
        except urllib.error.HTTPError as e:
            last = f"LLM HTTP {e.code}: {e.read()[:300]!r}"
            if e.code not in (401, 408, 429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError) as e:
            last = f"LLM bağlantı hatası: {e}"
        time.sleep(min(3 * attempt, 20))
    raise RuntimeError(last)


def extract_json(text):
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    s = m.group(1) if m else text
    a = min([i for i in (s.find("{"), s.find("[")) if i >= 0] or [0])
    b = max(s.rfind("}"), s.rfind("]"))
    raw = s[a:b + 1]
    try:
        return json.loads(raw)
    except ValueError:
        return json.loads(repair_json(raw))


def repair_json(raw):
    """Ücretsiz modellerin sık yaptığı hatalar: eksik virgül, fazla virgül, kesik kapanış, akıllı tırnak."""
    t = raw.replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r'([}\]"0-9el])\s*\n\s*(["{\[])', r'\1,\n\2', t)        # satır sonunda eksik virgül
    t = re.sub(r'}\s*{', '},{', t)
    t = re.sub(r',\s*([}\]])', r'\1', t)                                  # fazla virgül
    stack = []; instr = False; esc = False
    for ch in t:
        if instr:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == '"': instr = False
        elif ch == '"': instr = True
        elif ch in "{[": stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack: stack.pop()
    if instr: t += '"'
    return t + "".join(reversed(stack))



def llm_json(system, user, temperature=0.7, need=None, tries=7, *, schema=None, max_tokens=1600):
    """LLM'den JSON iste; bozuk/boş/eksik anahtarlı yanıtta yeniden dene (ücretsiz modeller sık takılır)."""
    last = None
    options = {}
    if os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1":
        fmt = {"type": "json_object"}
        if schema is not None:
            fmt = {"type": "json_schema", "json_schema": {"name": "writer_output", "schema": schema}}
        options = {"response_format": fmt, "max_tokens": max_tokens}
        tries = min(tries, 3)
    for i in range(tries):
        try:
            txt = llm_call(system, user + ("\n\nÖNEMLİ: yalnızca geçerli JSON döndür, başka metin yok." if i else ""),
                           max(0.1, temperature - 0.15 * i), **options)
            data = json.loads(txt) if options else extract_json(txt)
            if need and not (isinstance(data, dict) and all(k in data for k in need)):
                raise ValueError(f"eksik anahtar: {need}")
            return data
        except (ValueError, KeyError, TypeError, RuntimeError) as e:
            last = e
            time.sleep(min(4 * (i + 1), 25))
    raise RuntimeError(f"LLM geçerli JSON üretemedi ({tries} deneme): {last}")

def formula_of(bible):
    """Bible bir dizi formülü (studio/formats) taşıyorsa onu döndürür; yoksa ya da okunamazsa None (eski davranış)."""
    try:
        return sfm.of_bible(bible)
    except (OSError, ValueError) as e:
        say("Dizi formülü okunamadı, formülsüz devam: %s" % e)
        return None


def _quiet(fmt):
    """Formül az diyalog istiyorsa (ör. sessiz kovalamaca) genel 'her vuruşta diyalog' kuralı uygulanmaz."""
    return bool(fmt) and any(r["tur"] == "diyalog_orani" and r["max"] <= 0.3 for r in fmt.get("kurallar", []))


def detail_on(bible):
    """Senaryo 'tam' ayrıntıyla mı yazılacak (üretim formülü: oyunculuk, kamera, ışık, ses, müzik, geçiş her vuruşta)."""
    return ((bible or {}).get("production") or {}).get("senaryo_detayi") == "tam"


def formula_check(errs, beats, bible, seconds):
    """Doğrulayıcı hatalarına üretim formülünün ayrıntı sözleşmesini ve (varsa) tür formülünü ekler.
    Döner: (hatalar, formül uyarıları). Ayrıntı eksiği her zaman hatadır (sahibin senaryosunda da: replik değişmez,
    yalnız kamera/oyunculuk/ses/müzik notu eklenir). Sahibin senaryosunda tür formülü yalnız UYARI verir."""
    if detail_on(bible):
        errs = errs + ["DETAY " + e for e in pf.detail_errors(beats, bible=bible)]
    fmt = formula_of(bible)
    if not fmt:
        return errs, []
    if _quiet(fmt):
        errs = [e for e in errs if not e.startswith("diyalog çok az")]
    ferr = ["FORMUL " + e for e in sfm.episode_errors(beats, fmt, bible, seconds)]
    if SOURCE["text"]:
        return errs, ferr
    return errs + ferr, []


def quality_check(beats, bible):
    """Yazandan bağımsız ölçülebilir kalite rubriği (tools/script_quality.py). Döner: (rapor, onarım turuna girecek bulgular).
    Sahibin senaryosunda bulgular yalnız rapordur; metin kalite ölçüsü için yeniden yazılmaz."""
    report = squal.evaluate(beats, bible, formula_of(bible))
    return report, [] if SOURCE["text"] else squal.findings(report)


def acting_check(beats, bible):
    """Oyunculuk notları animasyona gerçekten yansıyacak mı (tools/acting_notes.py; render ile AYNI okuyucu)? Döner: (rapor, onarım
    bulguları). Bulgu yalnız notunun HİÇBİR parçası uygulanamayan vuruş içindir; kısmen uygulananlar yalnız raporlanır. Onarım
    yalnız 'tam' ayrıntılı dizide istenir; sahibin senaryosunda metin değiştirilmez. Taslağın onayını engellemez."""
    names = {c.get("id"): c.get("name") or c.get("id") for c in (bible or {}).get("characters", []) or []}
    with_note, dead, unmatched = 0, [], []
    for i, b in enumerate(beats):
        note = str(b.get("acting") or "").strip()
        cast = [c for c in b.get("characters") or [] if c in names]
        if not note or not cast:
            continue
        with_note += 1
        got = acting_notes.parse(note, cast, names)
        unmatched += [dict(u, beat=i) for u in got["unmatched"]]
        if not any(any(p for p in a["phases"]) for a in got["actors"].values()):
            dead.append(i)
    report = {"with_note": with_note, "applied_beats": with_note - len(dead), "dead_beats": dead, "unmatched": unmatched}
    if SOURCE["text"] or not detail_on(bible):
        return report, []
    why = {i: "; ".join(sorted({u["why"] for u in unmatched if u["beat"] == i})) for i in dead}
    return report, [{"beat": i, "issue": "OYUNCULUK vuruş %d: 'acting' notu animasyona hiç yansımıyor (%s). Karakter adını büyük harfle yaz ve "
                     "oynanabilir ifadeler kullan: gülümser / üzgün / şaşkın; öne eğilir / omuzları düşer / başını eğer; "
                     "Ad'a bakar; sakin / heyecanlı." % (i, why[i] or "karşılığı yok")} for i in dead]


def bible_summary(bible):
    chars = [{"id": c["id"], "name": c.get("name"), "age": c.get("age"), "role": c.get("role"),
              "safety_notes": c.get("safety_notes", [])} for c in bible.get("characters", [])]
    locs = [{"id": l["id"], "name": l.get("name")} for l in bible.get("locations", [])]
    return json.dumps({"series": bible.get("title"), "age_band": bible.get("age_band"),
                       "tone": bible.get("tone"), "characters": chars, "locations": locs},
                      ensure_ascii=False)


WRITER_SYS = ("Sen bir çocuk çizgi filmi senaristisin. SADECE geçerli JSON döndür. "
              "Kamerada görünen somut eylem yaz; diyalog az olabilir; dersi sloganla değil davranışla göster. "
              "Yetişkin kontrolü olmadan bebeğe ip, şerit, küçük parça verme. Bible dışında karakter/mekân kullanma. "
              "DİL: sade, doğru, günlük Türkçe; kelime UYDURMA, İngilizce kelime/kamera jargonu (worm's-eye vb.) kullanma, kamerayı Türkçe yaz. "
              "ÇEŞİTLİLİK: art arda iki vuruşta aynı eylemi yazma; her vuruşta yeni bir somut olay, tepki veya espri olsun. "
              "DİYALOG: karakterler konuşsun; her 2-3 vuruştan en az birinde 1-2 kısa, karaktere özgü cümle olsun (çocuk dili, tek cümle 8 kelimeyi geçmesin). Diyalog biçimi KESİN: \"karakter_id: cümle\" ; birden fazla konuşan varsa ' | ' ile ayır (örn. \"pelin: Bak! | tosun: Nerede?\"). karakter_id bible'daki id olmalı. "
              "YAPI VE EĞLENCE: bölümde net bir amaç, engel ve çözüm olsun (kuru anlatım değil); her 3-4 vuruşta bir görsel espri/şaşırtma (kayma, yanlış anlama, abartılı tepki) koy; "
              "bölüm sonunda küçük bir sürpriz veya sıcak kapanış olsun. "
              "GÖRÜNÜRLÜK: 'action' metninde olay örgüsünün nesnelerini adıyla yaz (tohum, taş, şapka, şişe, kürek, çiçek...) ve karakterin ne yaptığını fiille söyle; çizim motoru bu kelimeleri sahnede gösterir. "
              "MEKÂN: bible'daki mekânlar arasında geçiş yap (en az iki farklı mekân kullan), her mekânda farklı eylem olsun.")
CRITIC_SYS = ("Sen KATI, bağımsız bir senaryo eleştirmenisin. SADECE JSON döndür: "
              '{"scores":{"merak":0-20,"yas_uygunluk":0-20,"kimlik_surekliligi":0-20,"eylem_cesitliligi":0-15,'
              '"ses_duygu":0-15,"guvenlik":0-10},"findings":[{"beat":int,"priority":"P0|P1|P2","issue":"","fix":""}]}. '
              "KURALLAR: findings'e YALNIZ sorunları yaz; övgü YAZMA. Her bulgu için somut 'fix' öner. "
              "Anlamsız/bozuk Türkçe cümle, tekrar eden eylem, yaşa uygun olmayan içerik, karakter tutarsızlığı birer sorundur. "
              "Ortalama bir senaryo 60-75 alır; 85 üstü yalnız kusursuz işe verilir. Beat numaraları listedeki sıraya göre 0'dan başlar.")




def _cache_load(out_dir, key):
    try:
        d = json.load(open(os.path.join(out_dir, "acts_cache.json"), encoding="utf-8"))
        return d if d.get("key") == key else {"key": key, "outline": None, "acts": {}}
    except Exception:
        return {"key": key, "outline": None, "acts": {}}


def _cache_save(out_dir, c):
    os.makedirs(out_dir, exist_ok=True)
    json.dump(c, open(os.path.join(out_dir, "acts_cache.json"), "w", encoding="utf-8"), ensure_ascii=False)


def need_beats(t0, t1):
    return max(1, round((t1 - t0) / 7.5))


def split_long(beats, t0, t1, max_len=9.5):
    """Son çare: model yeterli vuruş yazmadıysa uzun vuruşları kodla böl (diyalog satırları sırayla dağıtılır)."""
    out = []
    for b in beats:
        try:
            d = float(b.get("t_end")) - float(b.get("t_start"))
        except Exception:
            d = 8.0
        parts = max(1, int(-(-d // max_len)))
        if parts == 1:
            out.append(b); continue
        lines = [x.strip() for x in str(b.get("dialogue") or "").split("|") if x.strip()]
        for k in range(parts):
            c = dict(b)
            c["dialogue"] = " | ".join(lines[k::parts]) if lines else ""
            if k:
                c["action"] = f"Sahne sürüyor ({k+1}/{parts}): " + str(b.get("action", ""))
            c["t_start"], c["t_end"] = 0, 8       # normalize_act süreleri yeniden hesaplar
            out.append(c)
    return out


SOURCE = {"text": None}   # sahibin senaryosu; doluysa yazarlar METNE SADIK kalır


def set_source(text):
    SOURCE["text"] = text or None


FAITHFUL = ("SADAKAT MODU: Sahibin yazdığı senaryo KANUNDUR. Olayları, sırayı, mekânları, karakter adlarını ve repliklerini DEĞİŞTİRME, "
            "yeni olay/karakter/replik UYDURMA, hiçbir olayı atlama. Görevin yalnız metni vuruşlara bölmek, kamerayı/eylemi görünür hâle getirmek "
            "ve replikleri biçime çevirmektir. Metinde olmayan şeyi yalnız geçiş/hareket gerekiyorsa ekle.")


def _source_slice(act_no, n_acts):
    paras = [p for p in re.split(r"\n\s*\n", SOURCE["text"] or "") if p.strip()]
    if not paras:
        return ""
    a = int(len(paras) * (act_no - 1) / n_acts); b = max(a + 1, int(round(len(paras) * act_no / n_acts)))
    return "\n\n".join(paras[a:b])


def _json_object(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _id_value(entries):
    ids = [e["id"] for e in entries]
    return {"type": "string", "enum": ids} if ids else {"type": "string"}


def write_outline(bible, idea, seconds):
    n = max(1, round(seconds / ACT_SECONDS))
    text = {"type": "string"}
    act = _json_object(dict(act={"type": "integer"}, summary=text,
                            location_id=_id_value(bible.get("locations", [])), goal=text, obstacle=text))
    schema = _json_object(dict(title=text, logline=text, acts={"type": "array", "items": act,
                                                             "minItems": n, "maxItems": n}))
    options = ({"schema": schema, "max_tokens": 360 + 260 * n}
               if os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1" else {})
    if SOURCE["text"]:
        u = (f"Bible: {bible_summary(bible)}\nSAHİBİN SENARYOSU:\n{SOURCE['text'][:12000]}\nToplam {seconds} sn, {n} perde. Perdeleri senaryonun sırasına göre böl. "
             f'JSON: {{"title":"","logline":"","acts":[{{"act":1,"summary":"","location_id":"","goal":"","obstacle":""}}]}}')
        return llm_json(WRITER_SYS + " " + FAITHFUL + lessons.prompt_block("writer"), u, need=["acts"], **options)
    fmt = formula_of(bible)
    u = (f"Bible: {bible_summary(bible)}\nFikir: {idea}\nToplam {seconds} sn, {n} perde. "
         + (sfm.writer_block(fmt, seconds) + " Perde özetlerini bu iskelete göre kur. " if fmt else "")
         + f'JSON: {{"title":"","logline":"","acts":[{{"act":1,"summary":"","location_id":"","goal":"","obstacle":""}}]}}')
    return llm_json(WRITER_SYS + lessons.prompt_block("writer"), u, need=["acts"], **options)


def _act_schema(bible, count, detail, formula):
    text = {"type": "string"}
    number = {"type": "number"}
    props = dict(t_start=number, t_end=number, scene_id=text,
                 location=_id_value(bible.get("locations", [])), light_time=text,
                 characters={"type": "array", "items": _id_value(bible.get("characters", []))},
                 action=text, dialogue=text,
                 emotion=_json_object(dict(valence=number, arousal=number, intensity=number)),
                 camera=text, sound=text, safety_note=text)
    if detail:
        props.update(acting=text, music=text, transition=text)
    if formula:
        props.update(formula_slot=text, gag_motif=text)
    return _json_object({"beats": {"type": "array", "items": _json_object(props),
                                  "minItems": count, "maxItems": count}})


def write_act(bible, outline, act_no, t0, t1, notes=None, prev_tail=None, *, segment=None):
    a = outline["acts"][act_no - 1]
    src = _source_slice(act_no, len(outline["acts"])) if SOURCE["text"] else ""
    fmt = formula_of(bible)
    total = outline.get("_seconds") or (t1 * len(outline["acts"]) / max(1, act_no))  # build() yazar
    talk = ("diyalog oranı aşağıdaki formüle uysun (anlatım görsel, müzik ve ses efektiyle)" if _quiet(fmt)
            else "her vuruşta en az bir diyalog satırı olsun")
    extra = ""
    if detail_on(bible):
        extra += pf.detail_prompt() + " Ayrıntı repliği değiştirmez; görüntüyü, oyunculuğu ve sesi tarif eder.\n"
    if fmt:
        extra += sfm.writer_block(fmt, total, t0, t1) + " Formül kuralları genel yazım kurallarından önce gelir.\n"
    brief = (outline.get("_brief") or "").strip()
    count = segment[2] if segment else need_beats(t0, t1)
    segment_hint = ""
    if segment:
        offset, full_count, _ = segment
        segment_hint = (f"Bu çağrı yalnız perdenin {offset + 1}–{offset + count}/{full_count} vuruşları. "
                        "Öncesinin gerçekleşmiş eyleminden devam et; özetleme, aynı eylemi yeniden kurma. "
                        "Eylem ve kamera tek kısa cümle, ses ve replik kısa olsun. "
                        + ("Perdenin bütün sonucunu bu parçada bitirme.\n" if offset + count < full_count
                           else "Bu parçada perde hedefine var.\n"))
    u = (f"Bible: {bible_summary(bible)}\n"
         + (f"SAHİBİN ASIL FİKRİ (perde özetiyle çelişirse bunu koru): {brief}\n" if brief and not src else "")
         + f"Perde {act_no}/{len(outline['acts'])}: {json.dumps(a, ensure_ascii=False)}\n"
         f"{('BU PERDENİN SENARYO METNİ (sadık kal):' + chr(10) + src + chr(10)) if src else ''}"
         f"Zaman aralığı: {t0}-{t1} sn. TAM OLARAK {count} vuruş yaz (vuruş başına 6-9 sn), aralıksız ve kesintisiz; {talk}.\n"
         + segment_hint + extra
         + (f"Önceki perde sonu: {prev_tail}\n" if prev_tail else "")
         + (f"Düzeltilecek eleştiriler: {json.dumps(notes, ensure_ascii=False)}\n" if notes else "")
         + 'JSON: {"beats":[{"t_start":0,"t_end":6,"scene_id":"","location":"<bible id>","light_time":"",'
           '"characters":["<bible id>"],"action":"","dialogue":"","emotion":{"valence":0,"arousal":0,"intensity":0},'
           '"camera":"","sound":"","safety_note":""' + (',"acting":"","music":"","transition":""' if detail_on(bible) else "")
           + (',"formula_slot":"","gag_motif":""' if fmt else "") + '}]}')
    options = {}
    if os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1":
        options = {"schema": _act_schema(bible, count, detail_on(bible), bool(fmt)),
                   "max_tokens": max(800, 360 * count + 200)}
    return llm_json(WRITER_SYS + (" " + FAITHFUL if SOURCE["text"] else "") + lessons.prompt_block("writer"),
                    u, need=["beats"], **options)["beats"]




def _lev1(a, b):
    """Düzenleme mesafesi <= 1 mi? (yazım hatası tespiti)"""
    if a == b: return False
    if abs(len(a) - len(b)) > 1: return False
    i = j = d = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1; j += 1
        else:
            d += 1
            if d > 1: return False
            if len(a) > len(b): i += 1
            elif len(a) < len(b): j += 1
            else: i += 1; j += 1
    return d + (len(a) - i) + (len(b) - j) <= 1


def fix_names(beats, bible):
    """Modelin karakter adlarını yanlış yazması (Tosan -> Tosun) kodla düzeltilir; modele güvenilmez."""
    names = {}
    for c in bible.get("characters", []):
        nm = (c.get("name") or "").strip()
        if len(nm) >= 4 and " " not in nm:
            names[nm.casefold()] = nm
    if not names: return 0
    fixed = 0
    def repl(m):
        nonlocal fixed
        w = m.group(0); wl = w.casefold()
        if wl in names: return names[wl] if w[0].isupper() else names[wl].lower() if False else w
        for k, nm in names.items():
            if _lev1(wl, k) and w[0].isupper() and wl[0] == k[0]:   # özel ad gibi büyük harfli VE ilk harf aynı ('Gelin'->'Pelin' yanlışını önler)
                fixed += 1
                return nm
        return w
    for b in beats:
        for key in ("action", "dialogue"):
            if isinstance(b.get(key), str):
                b[key] = re.sub(r"[A-ZÇĞİÖŞÜ][\wçğıöşüÇĞİÖŞÜ]+", repl, b[key])
    return fixed


PROOF_SYS = ("Sen 3–6 yaş çizgi filmi için Türkçe dil editörüsün. Replikleri sesli okur gibi denetle. "
             "Bozuk söz dizimini, yapay/argo hitapları ve günlük konuşmaya uymayan soru biçimlerini MUTLAKA düzelt. "
             "Örnek: 'Bre, çok ötede!' → 'Çok uzakta!' ; 'Ben de anlıyor muyum? Ama deneyelim!' → "
             "'Pek anlamadım. Ama deneyelim!' ; 'Görebiliyor musun?' doğal, aynen kalır. "
             "Aynen kopyalamak yalnız doğal replik için doğru. Kısa, sade ve çocuk ağzıyla yaz. "
             "Konuşanın niyetini, sayıları, nesneleri ve olayları koru. Yeni bilgi veya yeni replik ekleme. "
             "Belirsiz nesne adını tahmin etme. Satırın note ve max_words alanlarına uy. Her i aynı repliğe aittir. "
             "Konuşan etiketi olmadan yalnız geçerli JSON: {\"lines\":[{\"i\":0,\"text\":\"…\"}]}.")

_DIALOGUE_SEGMENT = re.compile(r"\s*([\w-]+)\s*:\s*(.+?)\s*", re.UNICODE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")

_COLLOQUIAL_CALL = re.compile(r"\b(?:ula|bre)\b", re.IGNORECASE)
_POSSIBLE_RHETORICAL = re.compile(r"\b(?:ben|biz) de \w+yor m[ıiuü]\w*\?", re.IGNORECASE)


def _line_editor_hint(text):
    hints = []
    if _COLLOQUIAL_CALL.search(text):
        hints.append("Ağız taklidi amaçlanmıyorsa baştaki hitabı çıkar; mesafe/duygu bilgisini bırak.")
    if _POSSIBLE_RHETORICAL.search(text):
        hints.append("Bu bir bilgi sorusu değilse ve tereddüt ifade ediyorsa, tereddüdü sade bir cümleyle söyle; sonraki öneriyi koru.")
    return " ".join(hints)


def _dialogue_parts(value):
    """Yalnız her konuşanı açık, bölünebilir replikleri düzenle."""
    if not isinstance(value, str) or not value.strip() or "\n" in value or "\r" in value:
        return []
    parts = [_DIALOGUE_SEGMENT.fullmatch(p) for p in value.split("|")]
    return [p.groups() for p in parts] if all(parts) else []


def proofread(beats, chunk=12, *, premise=None):
    """Edit words only; disallow new or lost speakers, beats, actions and timing."""
    changed = 0
    for s0 in range(0, len(beats), chunk):
        part = beats[s0:s0 + chunk]
        parts = [_dialogue_parts(b.get("dialogue")) for b in part]
        payload = []
        coords = {}
        for j, entries in enumerate(parts):
            for k, (speaker, text) in enumerate(entries):
                i = len(payload)
                coords[i] = (j, k)
                item = {"i": i, "speaker": speaker, "text": text, "max_words": len(text.split())}
                hint = _line_editor_hint(text)
                if hint:
                    item["note"] = hint
                payload.append(item)
        if not payload:
            continue
        data_in = {"lines": payload}
        if premise:
            data_in["premise"] = premise[:700]
        schema = _json_object({"lines": {"type": "array", "items": _json_object(
            {"i": {"type": "integer", "minimum": 0, "maximum": len(payload) - 1}, "text": {"type": "string"}}),
            "minItems": len(payload), "maxItems": len(payload)}})
        try:
            data = llm_json(PROOF_SYS, "Düzelt ve aynı yapıda döndür: " + json.dumps(data_in, ensure_ascii=False),
                            temperature=0.15, need=["lines"], tries=2, schema=schema,
                            max_tokens=max(220, 72 * len(payload)))
        except RuntimeError:
            continue
        lines = data["lines"]
        if not isinstance(lines, list) or not all(isinstance(x, dict) and type(x.get("i")) is int
                                                  for x in lines):
            continue
        # A partial, duplicate or unrecognized batch has no safe mapping.
        indices = [it["i"] for it in lines]
        if len(indices) != len(coords) or set(indices) != set(coords):
            continue
        dirty = set()
        for it in lines:
            j, k = coords[it["i"]]
            speaker, old = parts[j][k]
            new = it.get("text")
            if not isinstance(new, str):
                continue
            new = new.strip()
            if (not new or new == old or any(c in new for c in ":|\r\n")
                    or _NUMBER.findall(old) != _NUMBER.findall(new)
                    or len(new.split()) > len(old.split())
                    or not 0.45 <= len(new) / len(old) <= 1.65):
                continue
            parts[j][k] = (speaker, new)
            dirty.add(j)
            changed += 1
        for j in dirty:
            part[j]["dialogue"] = " | ".join(f"{speaker}: {text}" for speaker, text in parts[j])
    return changed


def normalize_act(beats, t0, t1, act_no, default_loc=None, valid_locs=None):
    """Modelin zaman kodlarına güvenme: süreleri kodla yeniden hesapla, eksik zorunlu alanları işaretle."""
    beats = [b for b in beats if isinstance(b, dict)]
    if not beats:
        return beats
    durs = []
    for b in beats:
        try:
            d = float(b.get("t_end")) - float(b.get("t_start"))
        except Exception:
            d = 8.0
        durs.append(min(10.0, max(5.0, d)))
    k = (t1 - t0) / sum(durs)
    t = float(t0)
    for i, (b, d) in enumerate(zip(beats, durs)):
        b["t_start"] = round(t, 1)
        t += d * k
        b["t_end"] = round(t if i < len(beats) - 1 else float(t1), 1)
        b.setdefault("scene_id", f"act{act_no}")
        if not b.get("scene_id"):
            b["scene_id"] = f"act{act_no}"
        if not b.get("sound"):
            b["sound"] = "ortam sesi (varsayılan)"
        if default_loc and (not b.get("location") or (valid_locs and b["location"] not in valid_locs)):
            b["location"] = default_loc
        b.setdefault("dialogue", "")
    return beats

def _act_number(beat, seconds, n):
    # Match build's rounded cut points, including non-divisible lengths.
    from bisect import bisect_right
    step = seconds / n
    return bisect_right([round(i * step) for i in range(1, n)], float(beat["t_start"])) + 1


def _handoff(beat):
    return {k: beat[k] for k in ("action", "dialogue", "characters", "location") if k in beat}


def _repair_emotion_beat(beats, i, brief):
    """Produce one compact creative edit; production metadata stays untouched."""
    beat = beats[i]
    fields = ("valence", "arousal", "intensity")
    schema = _json_object({
        "action": {"type": "string"},
        "emotion": _json_object({k: {"type": "number"} for k in fields}),
    })
    cast = beat.get("characters") or []
    context = {"fikir": brief, "mekan": beat.get("location"), "karakterler": cast,
               "önceki_eylem": beats[i - 1].get("action") if i else None,
               "değiştirilecek_eylem": beat.get("action"), "mevcut_replik_değişmeyecek": beat.get("dialogue"),
               "sonraki_eylem": beats[i + 1].get("action") if i + 1 < len(beats) else None}
    system = (
        "Bir çocuk çizgi filminin tek sahne hareketini düzelt; hikâyeyi özetleme. "
        "action: tek kısa Türkçe cümlede, mevcut sahne eylemi sırasında kısa bir duraksama, "
        "tereddüt veya şaşkınlık göster. Fiziksel tepkiyi yaz: bir adım geri çekilme, bakış veya yüz ifadesi. "
        "Önceki/sonraki olayları, onların nesnelerini ve çözümü tekrar anlatma. Diyalog veya yeni karakter ekleme. "
        "Duygu sayıları bu yeni hareketi yansıtsın: üzülme/şaşırma ile sevinç aynı değil. "
        "valence -1..1 (olumsuzdan olumluya), arousal ve intensity 0..1. "
        'Yalnız JSON: {"action":"","emotion":{"valence":0,"arousal":0,"intensity":0}}.'
    )
    c = llm_json(system, json.dumps(context, ensure_ascii=False), temperature=0.35,
                 need=["action", "emotion"], tries=1, schema=schema, max_tokens=180)
    action, emotion = c["action"], c["emotion"]
    if (not isinstance(action, str) or not action.strip() or len(action) > 220
            or re.search(r"[|:\r\n]", action)
            or action.strip().casefold() == (beat.get("action") or "").strip().casefold()
            or not isinstance(emotion, dict) or set(emotion) != set(fields)
            or any(type(emotion[k]) not in (int, float)
                   or not (-1 if k == "valence" else 0) <= emotion[k] <= 1 for k in fields)):
        raise RuntimeError("Kısa duygu düzeltmesi geçerli sahne hareketi üretmedi")
    return dict(beat, action=action.strip(), emotion=emotion)


def _emotion_repair_blockers(before, after, bible, seconds):
    """Reject trades between quality measures even when their failure count is equal."""
    def rules(beats):
        errs = validate({"beats": beats}, bible, seconds)[0]
        return set(formula_check(errs, beats, bible, seconds)[0])
    old = quality_check(before, bible)[0]
    new = quality_check(after, bible)[0]
    issues = sorted(rules(after) - rules(before))
    if new["criteria"].get("duygu_egrisi", {}).get("status") != "GECTI":
        issues.append("duygu_egrisi")
    # An unchecked criterion is not a successful substitute for a checked one.
    for name, result in new["criteria"].items():
        old_status = old["criteria"].get(name, {}).get("status")
        if ((result["status"] == "KALDI" and old_status != "KALDI")
                or (result["status"] == "OLCULEMEDI" and old_status in {"KALDI", "GECTI"})):
            issues.append(name)
    return sorted(set(issues))


def _short_local_segments(bible, seconds):
    """Bound the known short, local structured writer path; leave other modes alone."""
    from urllib.parse import urlsplit
    host = urlsplit(os.environ.get("AHOS_LLM_BASE", "")).hostname
    return (os.environ.get("AHOS_WRITER_STRUCTURED_JSON") == "1"
            and host in {"localhost", "127.0.0.1", "::1"} and 30 <= seconds <= 120
            and not SOURCE["text"] and not detail_on(bible))


def _write_segments(bible, outline, i, t0, t1, notes, tail, default_loc, locs):
    count = need_beats(t0, t1)
    result = []
    for start in range(0, count, 2):
        end = min(start + 2, count)
        # One shared boundary formula; uneven partitions never shift the requested end.
        a = round(t0 + (t1 - t0) * start / count, 1)
        b = round(t0 + (t1 - t0) * end / count, 1)
        got = write_act(bible, outline, i, a, b, notes or None, tail,
                        segment=(start, count, end - start))
        if not isinstance(got, list) or len(got) != end - start or any(not isinstance(x, dict) for x in got):
            raise RuntimeError(f"Perde {i}, vuruş {start + 1}–{end}: sahne sayısı geçersiz")
        beats = normalize_act(got, a, b, i, default_loc, locs)
        fix_names(beats, bible)
        result.extend(beats)
        tail = "Gerçekleşen son vuruş: " + json.dumps(_handoff(result[-1]), ensure_ascii=False)
    return result


def build(bible, outline, seconds, notes_by_act=None, cache=None, out_dir=None, *, previous_beats=None):
    """Write independent acts; in repair mode reuse acts without findings verbatim."""
    from concurrent.futures import ThreadPoolExecutor
    n = len(outline["acts"]); step = seconds / n
    outline["_seconds"] = seconds                 # dizi formülü iskeleti bölümün toplam süresine göre çizilir
    locs = {l["id"] for l in bible.get("locations", [])}
    segmented = _short_local_segments(bible, seconds)
    lock = __import__("threading").Lock()
    done = {}
    prior = {}
    for b in previous_beats or []:
        prior.setdefault(_act_number(b, seconds, n), []).append(b)

    # One grounded scene edit when the only episode finding is the emotion
    # curve; other findings still go through the existing act repair path.
    notes_all = [(act, f) for act, fs in (notes_by_act or {}).items() for f in fs]
    if (previous_beats and not SOURCE["text"] and not detail_on(bible) and len(notes_all) == 1
            and notes_all[0][1].get("compact_emotion_repair") is True):
        act, finding = notes_all[0]
        i = finding["beat"]
        if 0 <= i < len(previous_beats) and _act_number(previous_beats[i], seconds, n) == act:
            say(f"Perde {act}/{n}: yalnız duygu vuruşu {i} deneniyor.")
            try:
                beats = list(previous_beats)
                beats[i] = _repair_emotion_beat(previous_beats, i, outline.get("_brief") or "")
                blockers = _emotion_repair_blockers(previous_beats, beats, bible, seconds)
                if not blockers:
                    return beats
                say("Tek vuruş önerisi reddedildi: " + ", ".join(blockers))
            except RuntimeError as e:
                say("Tek vuruş önerisi kullanılamadı: " + str(e))
            # Do not promote a partial fix; retain the existing scoped act revision.

    def gen(i):
        t0, t1 = round((i - 1) * step), round(i * step)
        if previous_beats is not None and i not in (notes_by_act or {}) and i in prior:
            say(f"Perde {i}/{n}: önceki taslak aynen korundu.")
            return i, prior[i]
        if cache is not None and previous_beats is None and not notes_by_act and str(i) in cache["acts"]:
            say(f"Perde {i}/{n}: önceki denemeden alındı.")
            res = cache["acts"][str(i)]
            fix_names(res, bible)
            return i, res
        say(f"Perde {i}/{n} yazılıyor ({t0}-{t1} sn)...")
        prev = outline["acts"][i - 2].get("summary") if i > 1 else None
        tail = ("önceki perdenin özeti: " + str(prev)) if prev else None
        dl = outline["acts"][i - 1].get("location_id")
        notes = list((notes_by_act or {}).get(i, []))
        if previous_beats is not None:
            if prior.get(i - 1) and i - 1 not in (notes_by_act or {}):
                tail = ("Değişmeyen önceki perdenin gerçek sonu; aynı eylemi tekrarlama: "
                        + json.dumps(_handoff(prior[i - 1][-1]), ensure_ascii=False))
            if prior.get(i + 1) and i + 1 not in (notes_by_act or {}):
                notes.append({"issue": "Sonraki perde değişmiyor; onun açılışını tekrar etme, ona bağlan.",
                              "next_act_opener": _handoff(prior[i + 1][0])})
            if prior.get(i):
                notes.append({"issue": "Bu perdenin taslağında yalnız bulguların gerektirdiği değişikliği yap. "
                                       "Diğer olayları ve konuşanları koru.",
                              "current_act": prior[i]})
        if segmented:
            if done.get(i - 1):
                tail = "Gerçekleşen önceki perdenin sonu: " + json.dumps(_handoff(done[i - 1][-1]), ensure_ascii=False)
            res = _write_segments(bible, outline, i, t0, t1, notes, tail, dl if dl in locs else None, locs)
        else:
            got = write_act(bible, outline, i, t0, t1, notes or None, tail)
            want = need_beats(t0, t1)
            for _ in range(2):                       # model az vuruş yazdıysa sayıyı açıkça isteyip tekrar dene
                if len([x for x in got if isinstance(x, dict)]) >= want * 0.8:
                    break
                try:
                    got = write_act(bible, outline, i, t0, t1, notes + [{"issue": f"Yalnız {len(got)} vuruş yazdın; TAM {want} vuruş yaz, her biri 6-9 sn."}], tail)
                except RuntimeError:
                    break
            if len([x for x in got if isinstance(x, dict)]) < want * 0.8:
                got = split_long([x for x in got if isinstance(x, dict)], t0, t1)
            res = normalize_act(got, t0, t1, i, dl if dl in locs else None, locs)
            fix_names(res, bible)
        if cache is not None and previous_beats is None and not notes_by_act:
            with lock:
                cache["acts"][str(i)] = res
                _cache_save(out_dir, cache)
        say(f"Perde {i}/{n} hazır.")
        return i, res

    if segmented:
        for i in range(1, n + 1):
            j, done_part = gen(i)
            done[j] = done_part
    else:
        workers = max(1, int(os.environ.get("AHOS_ACT_PARALLEL", "3")))
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(gen, i) for i in range(1, n + 1)]
            errs = []
            for f in futs:
                try:
                    i, res = f.result(); done[i] = res
                except Exception as e:   # biri düşerse kalanlar yine de önbelleğe yazılır; sonra hata verilir
                    errs.append(e)
        if errs:
            raise errs[0]
    beats = []
    for i in range(1, n + 1):
        beats += done[i]
    return beats


def critique(beats, bible):
    u = f"Bible: {bible_summary(bible)}\nBeats: {json.dumps(beats, ensure_ascii=False)}"
    c = llm_json(CRITIC_SYS + lessons.prompt_block("critic"), u, temperature=0.2, need=["scores"])
    total = sum(c["scores"].values())
    return total, c


def extract_handoff(payload):
    """Storyboard annotations only; do not rewrite dialogue, cast or premise."""
    ids = list(payload["cast"])
    schema = _json_object({"prop": {"type": "string", "enum": ["", *payload["props"]]},
                           "holders": {"type": "array", "items": {"type": "string", "enum": ids},
                                       "maxItems": 5},
                           "reacquire_quote": {"type": "string"}})
    system = ("Türkçe sahne metnindeki açık nesne devrini bul. "
              "holders: ilk tutan karakter, sonra her yeni tutan karakter sırayla. "
              "Nesnenin önceki sahibi varsa önce onu dikkate al. Aynı kimlik art arda gelmez. "
              "Bir karakter nesneyi açıkça yeniden yakalıyor veya geri alıyorsa bunu gösteren kısa parçayı "
              "metinden aynen reacquire_quote alanına kopyala. Örnek: 'Ana onu yakalayarak tekrar Can'a uzatır' "
              "için reacquire_quote 'onu yakalayarak'; yoksa boş dize. "
              "Belirsizse boş prop ve boş liste ver; sahneye eylem uydurma. Yalnız JSON.")
    return llm_json(system, json.dumps(payload, ensure_ascii=False), temperature=0.1,
                    need=["prop", "holders"], tries=2, schema=schema, max_tokens=170)


def save(out_dir, outline, beats, seconds, bible, history, errs, total):
    os.makedirs(out_dir, exist_ok=True)
    sheet = {"schema": "ahos.beat_sheet.v1", "status": "DRAFT_FOR_OWNER_APPROVAL",
             "series_id": bible.get("series_id"), "title": outline.get("title"), "logline": outline.get("logline"),
             "total_seconds": seconds, "requested_seconds": seconds, "beats": beats}
    with open(os.path.join(out_dir, "beat_sheet.json"), "w", encoding="utf-8") as f:
        json.dump(sheet, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "writers_room_report.json"), "w", encoding="utf-8") as f:
        json.dump({"history": history, "final_validator_errors": errs, "final_score": total,
                   "independent_quality": squal.evaluate(beats, bible, formula_of(bible)),
                   "acting_readability": acting_check(beats, bible)[0],
                   "creative_approval": "OWNER_ONLY"}, f, ensure_ascii=False, indent=2)
    return sheet


def _revision_notes(crit, errs, qfind, beats, seconds, n):
    notes = {}
    def add(i, f):
        notes.setdefault(_act_number(beats[i], seconds, n), []).append(f)
    from itertools import chain
    for f, independent in chain(((f, False) for f in crit.get("findings", [])),
                                ((f, True) for f in qfind)):
        if not isinstance(f, dict):
            continue
        f = {k: v for k, v in f.items() if k != "compact_emotion_repair"}
        i = f.get("beat")
        if (independent and not SOURCE["text"] and beats
                and str(f.get("issue", "")).startswith("KALITE duygu_egrisi:")):
            # A flat curve is episode-wide; the rubric's first peak isn't necessarily
            # the scene to fix. Revise the later obstacle/climax against the preserved start.
            i = min(len(beats) - 1, (len(beats) + 1) // 2)
            f = dict(f, beat=i, compact_emotion_repair=True, issue=f["issue"] + " İlk perdedeki duyguyu tekrar etme. "
                     "Burada engel ve tepkiyi kısa replik ve görülebilir hareketle göster; "
                     "duygu sayılarını oynanan tepkiye göre yaz. Yalnız sayıları değiştirme.")
        if type(i) is int and 0 <= i < len(beats):
            add(i, f)
    for e in errs[:20]:
        m = re.search(r"(?:beat\[(\d+)\]|\bvuruş (\d+)\b)", e)
        i = int(m.group(1) or m.group(2)) if m else -1
        if 0 <= i < len(beats):
            add(i, {"beat": i, "issue": e})
        else:
            # A truly global validator error has no safely identifiable act.
            for act in range(1, n + 1):
                notes.setdefault(act, []).append({"issue": e})
    return notes


def _save_revision(out_dir, r, beats, errs, quality):
    """Preserve the candidate separately, never replacing the best checked draft."""
    pending = os.path.join(out_dir, "writers_room_revision_pending.json")
    with open(pending + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"round": r, "critic": "PENDING", "validator_errors": errs,
                   "independent_quality": quality, "beats": beats}, f, ensure_ascii=False, indent=2)
    os.replace(pending + ".tmp", pending)
    return pending


def run(bible, idea, seconds, out_dir, rounds=2):
    key = hashlib.sha1(json.dumps([bible.get("series_id"), idea, seconds], ensure_ascii=False).encode()).hexdigest()[:12]
    cache = _cache_load(out_dir, key)
    if cache.get("outline"):
        say("Perde planı önceki denemeden alındı.")
        outline = cache["outline"]
    else:
        say("Taslak (perde planı) yazılıyor...")
        outline = write_outline(bible, idea, seconds)
        cache["outline"] = outline; _cache_save(out_dir, cache)
    outline = dict(outline, _brief=idea or "")  # sahneler sadece model özetine değil, asıl fikre de bağlı kalır
    beats = build(bible, outline, seconds, cache=cache, out_dir=out_dir)
    history, best = [], None
    n = len(outline["acts"])
    for r in range(rounds + 1):
        errs, warns = validate({"beats": beats}, bible, seconds)
        errs, fwarn = formula_check(errs, beats, bible, seconds)
        quality, qfind = quality_check(beats, bible)
        qfind = qfind + acting_check(beats, bible)[1]
        # CPU inference for the critic can be interrupted. Keep the actual
        # validator result and draft, without claiming a score or approval.
        if r == 0 and not os.path.isfile(os.path.join(out_dir, "beat_sheet.json")):
            pending = [{"round": r, "validator_errors": errs, "critic": "PENDING",
                        "proofreading": "PENDING", "formula_warnings": fwarn}]
            save(out_dir, outline, beats, seconds, bible, pending, errs, None)
        pending_revision = _save_revision(out_dir, r, beats, errs, quality) if r else None
        say(f"Tur {r}: doğrulayıcı hata {len(errs)}, kalite rubriği {quality['verdict']}; eleştirmen puanlıyor...")
        try:
            total, crit = critique(beats, bible)
        except RuntimeError as e:           # eleştirmen cevap vermezse doğrulayıcıya güven
            total, crit = 0, {"scores": {}, "findings": [], "note": str(e)}
        safety_ok = crit["scores"].get("guvenlik", 10) >= 10
        say(f"Tur {r}: puan {total}, hata {len(errs)}")
        history.append({"round": r, "validator_errors": errs, "score": total, "findings": crit.get("findings", []),
                        "quality": {"verdict": quality["verdict"], "failed": quality["failed"], "unmeasured": quality["unmeasured"]},
                        **({"formula_warnings": fwarn} if fwarn else {})})
        key = (len(errs), len(qfind), -total)
        if best is None or key < best[0]:
            best = (key, beats, errs, total)
            save(out_dir, outline, beats, seconds, bible, history, errs, total)   # kontrol noktası
        if pending_revision:
            os.unlink(pending_revision)
        if not errs and not qfind and total >= PASS_SCORE and safety_ok:
            break
        if r == rounds:
            break
        notes = _revision_notes(crit, errs, qfind, beats, seconds, n)
        if not notes:
            history.append({"round": r + 1, "repair_skipped": "NO_ACTIONABLE_FINDINGS"})
            break
        try:
            beats = build(bible, outline, seconds, notes, previous_beats=beats)
        except RuntimeError as e:
            history.append({"round": r + 1, "repair_failed": str(e)})
            break
    _, beats, errs, total = best
    say("Dil editörü metni düzeltiyor...")
    # A model edit is a candidate, not an approved change in meaning. Preserve
    # the production sheet until the localized wording is actually reviewed.
    from copy import deepcopy
    edited = deepcopy(beats)
    n_suggested = 0 if SOURCE["text"] else proofread(edited, premise=idea)
    suggestions = [{"beat": i, "before": a.get("dialogue"), "after": b.get("dialogue")}
                   for i, (a, b) in enumerate(zip(beats, edited))
                   if a.get("dialogue") != b.get("dialogue")]
    with open(os.path.join(out_dir, "dialogue_review.json"), "w", encoding="utf-8") as f:
        json.dump({"status": "REVIEW_REQUIRED" if suggestions else "NO_CHANGES",
                   "suggested_lines": n_suggested, "changes": suggestions}, f, ensure_ascii=False, indent=2)
    n_fix = 0
    n_names = 0  # build() already normalized names; no relabeling after dialogue edit
    errs, _ = validate({"beats": beats}, bible, seconds)
    errs, fwarn = formula_check(errs, beats, bible, seconds)
    history.append({"proofread_changes": n_fix, "proofread_suggestions": n_suggested, "name_fixes": n_names, **({"formula_warnings": fwarn} if fwarn else {})})
    sheet = save(out_dir, outline, beats, seconds, bible, history, errs, total)
    last = {"validator_errors": errs, "score": total, "proofread_changes": n_fix, "name_fixes": n_names}
    return sheet, [h for h in history if "score" in h] + [last]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--series", required=True); p.add_argument("--idea", required=True)
    p.add_argument("--out", required=True); p.add_argument("--seconds", type=int, default=480)
    a = p.parse_args()
    bible = json.load(open(a.series, encoding="utf-8"))
    sheet, hist = run(bible, a.idea, a.seconds, a.out)
    last = hist[-1]
    print(f"Tur: {len(hist)} | Doğrulayıcı hata: {len(last['validator_errors'])} | Eleştirmen puanı: {last['score']}")
    print("Çıktı:", os.path.join(a.out, "beat_sheet.json"))
    print("Durum: DRAFT_FOR_OWNER_APPROVAL (yaratıcı onay yalnız sahibindedir)")


if __name__ == "__main__":
    main()
