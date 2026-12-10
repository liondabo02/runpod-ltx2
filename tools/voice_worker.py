#!/usr/bin/env python3
"""AHOS Ses + Dudak Senkronu işçisi (diziden bağımsız).

beat_sheet.json'daki her diyalog satırını edge-tts ile seslendirir, 16 kHz mono WAV'a çevirir,
Rhubarb ile viseme (ağız şekli) zamanları üretir, süre uygunluğunu denetler, SHA-256 kayıt tutar.
Ücretsiz; edge-tts Microsoft hizmet şartlarına bağlıdır -> licence_status = review_required.
AHOS_TTS=piper ile bir karakterin voice.piper sözlüğü, dil kodundan yerel model
adına eşler (örn. {"de": "de_DE-thorsten-medium"}). Model ve .onnx.json dosyası
AHOS_PIPER_DIR altında olmalı; açık seçim bulunamazsa satır başka sesle okunmaz.

Kullanım: python tools/voice_worker.py --episode-dir series/<id>/episodes/e001 --series series/<id>/series-bible.json
"""
import argparse, asyncio, hashlib, json, os, re, shutil, subprocess, sys, wave, datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FEMALE = re.compile(r"kız|kadın|anne|nine|teyze|abla|girl|woman|female|dişi", re.I)
VOICE_F, VOICE_M = "tr-TR-EmelNeural", "tr-TR-AhmetNeural"


def load_languages():
    path = os.path.join(ROOT, "studio", "pipeline", "languages.json")
    try:
        return json.load(open(path, encoding="utf-8"))["languages"]
    except Exception:
        return {"tr": {"female": VOICE_F, "male": VOICE_M, "child_female": VOICE_F, "child_male": VOICE_M}}


def pick_voice(char, lang="tr"):
    hint = " ".join(str(char.get(k, "")) for k in ("name", "role", "voice_hint")) + " " + str(char.get("voice", {}).get("hint", ""))
    female = bool(FEMALE.search(hint))
    age = char.get("age") or 30
    try: age = float(age)
    except Exception: age = 30
    table = load_languages().get(lang) or load_languages().get("tr")
    key = ("child_" if age <= 8 else "") + ("female" if female else "male")
    voice = table.get(key) or table.get("female" if female else "male") or (VOICE_F if female else VOICE_M)
    if age <= 8:   pitch, rate = "+35Hz", "+5%"      # çocuk tınısı
    elif age >= 60: pitch, rate = "-8Hz", "-10%"     # yaşlı
    else:          pitch, rate = "+0Hz", "+0%"
    v_ = char.get("voice") or {}
    if v_.get("pitch_hz") is not None and v_.get("rate_pct") is not None:      # bible'da açıkça tanımlı ses kimliği (kalıcı, dizi boyunca aynı)
        return voice, "%+d%%" % int(v_["rate_pct"]), "%+dHz" % int(v_["pitch_hz"])
    # karakter başına kalıcı ses kimliği: aynı cinsiyet/yaştaki iki karakter farklı duyulsun
    h = int(hashlib.sha1(str(char.get("id") or char.get("name") or "").encode("utf-8")).hexdigest()[:6], 16)
    dp, dr = (h % 25) - 12, ((h >> 5) % 13) - 6
    pitch = "%+dHz" % (int(re.sub(r"[^\d+-]", "", pitch) or 0) + dp)
    rate = "%+d%%" % (int(re.sub(r"[^\d+-]", "", rate) or 0) + dr)
    return voice, rate, pitch


def _num(v):
    return int(re.sub(r"[^\d+-]", "", v) or 0)


def expressive(text, rate, pitch, seed=0):
    """Noktalamaya göre canlı tonlama (robotik düzlüğü kırar): ! heyecan, ? yükselen ton, ... yavaş/düşük."""
    r, p = _num(rate), _num(pitch)
    t = str(text)
    if t.rstrip().endswith("!"):
        r += 8; p += 14
    elif t.rstrip().endswith("?"):
        p += 10
    if "..." in t or "…" in t:
        r -= 10; p -= 6
    if len(t) < 14:
        r += 4                              # kısa tepkiler hızlı
    jitter = ((seed * 7919) % 11) - 5       # satırdan satıra küçük, kararlı değişim
    r += jitter * 0.8; p += jitter
    r = max(-25, min(25, r)); p = max(-30, min(60, p))
    return "%+d%%" % round(r), "%+dHz" % round(p)


def parse_dialogue(text, default_char, chars=None):
    """'Pelin: Bak! Tosun: Nerede?' veya 'pelin: ... | tosun: ...' -> [(id, metin), ...]. Ad VEYA id, büyük/küçük harf farketmez.
    default_char: str veya sahnedeki karakter listesi. Etiketsiz / tanınmayan etiketli satırlar listedeki karakterlere
    sırayla dağıtılır (hep ilk karakterin konuşması önlenir); etiket yazıdan çıkarılır."""
    text = str(text or "").strip()
    if not text: return []
    pool = [c for c in (default_char if isinstance(default_char, (list, tuple)) else [default_char]) if c]
    if chars:
        pool = [c for c in pool if c in chars] or pool
    rot = {"i": 0, "last": None}

    def nxt():
        if not pool: return None
        # önceki konuşandan farklı olan sıradaki karakter
        for _ in range(len(pool)):
            c = pool[rot["i"] % len(pool)]; rot["i"] += 1
            if c != rot["last"] or len(pool) == 1:
                rot["last"] = c; return c
        return pool[0]

    lookup = {}
    for cid, c in (chars or {}).items():
        lookup[cid.casefold()] = cid
        if c.get("name"): lookup[str(c["name"]).casefold()] = cid
    out = []
    for part in re.split(r"\s*\|\s*|\n", text):
        part = part.strip()
        if not part: continue
        # satır içinde birden çok 'Ad:' olabilir -> bölerek ele al
        pieces = [part]
        if lookup:
            pat = r"(?:(?<=^)|(?<=[\s]))(" + "|".join(re.escape(k) for k in sorted(lookup, key=len, reverse=True)) + r")\s*:\s*"
            marks = list(re.finditer(pat, part, re.I))
            if marks:
                pieces = []
                if marks[0].start() > 0 and part[:marks[0].start()].strip():
                    pieces.append((None, part[:marks[0].start()].strip()))
                for k, m in enumerate(marks):
                    end = marks[k + 1].start() if k + 1 < len(marks) else len(part)
                    seg = part[m.end():end].strip()
                    if seg: pieces.append((lookup[m.group(1).casefold()], seg))
                for cid, seg in pieces:
                    out.append((cid or nxt(), seg))
                    rot["last"] = out[-1][0]
                continue
        m = re.match(r"^([A-Za-zÇĞİÖŞÜçğıöşü0-9_ ]{1,30})\s*:\s*(.+)$", part, re.S)
        if m:                                    # tanınmayan etiket ('Nine:', 'Anlatıcı:')
            cid = lookup.get(m.group(1).strip().casefold())
            out.append((cid or nxt(), m.group(2).strip()))
        else:
            out.append((nxt(), part))
        rot["last"] = out[-1][0]
    return [(c, t) for c, t in out if c]


def wav_duration(path):
    with wave.open(path, "rb") as w:
        return w.getnframes() / float(w.getframerate())


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ---- gerçek motorlar (testte değiştirilebilir) ----
def piper_model(voice_hint=""):
    d = os.environ.get("AHOS_PIPER_DIR") or os.path.join(ROOT, "models", "piper")
    name = os.environ.get("AHOS_PIPER_MODEL", "tr_TR-dfki-medium")
    return os.path.join(d, name + ".onnx")


def tts_piper(text, voice, rate, pitch, out_wav, model=None):
    """Yerel Piper sesi (piper-tts paketi GPL-3.0: yalnız ayrı süreç olarak çağrılır; SES MODELİ lisansı sese göre değişir ve burada denetlenir).
    Hız: length_scale; ton: ffmpeg ile perde kaydırma (çocuk/yaşlı). model verilmezse AHOS_PIPER_MODEL (varsayılan tr_TR-dfki-medium)."""
    model = model or piper_model()
    import voice_licence
    _name = os.path.splitext(os.path.basename(model))[0]
    _ok, _msg = voice_licence.check(voice_licence.PIPER_MODEL_KEYS.get(_name, "piper_" + _name))
    if not _ok:                                             # CC-BY-NC vb. ses ticari teslimde üretilmez
        raise RuntimeError(_msg)
    if not os.path.exists(model):
        raise RuntimeError("Piper modeli yok: python tools/get_piper_voice.py")
    tmp = out_wav[:-4] + ".piper.wav"
    ls = 1.0 / max(0.5, 1.0 + _num(rate) / 100.0)
    subprocess.run([sys.executable, "-m", "piper", "-m", model, "-f", tmp, "--length-scale", "%.3f" % ls],
                   input=text, text=True, encoding="utf-8", check=True, capture_output=True)
    k = max(0.7, min(1.5, 1.0 + _num(pitch) / 200.0))
    ff = shutil.which("ffmpeg") or "ffmpeg"
    with wave.open(tmp, "rb") as w:
        sr = w.getframerate()
    af = "asetrate=%d,aresample=16000,atempo=%.4f" % (int(sr * k), 1.0 / k)
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", tmp, "-af", af, "-ar", "16000", "-ac", "1", out_wav], check=True)
    os.remove(tmp)


def tts_real(text, voice, rate, pitch, out_wav):
    if os.environ.get("AHOS_TTS", "edge").lower() == "piper":
        return tts_piper(text, voice, rate, pitch, out_wav)
    return tts_real_edge(text, voice, rate, pitch, out_wav)


def tts_real_edge(text, voice, rate, pitch, out_wav):
    import edge_tts
    mp3 = out_wav[:-4] + ".mp3"
    asyncio.run(edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(mp3))
    ff = shutil.which("ffmpeg") or "ffmpeg"
    subprocess.run([ff, "-y", "-loglevel", "error", "-i", mp3, "-ar", "16000", "-ac", "1", out_wav], check=True)
    os.remove(mp3)


def find_rhubarb():
    for c in (os.environ.get("AHOS_RHUBARB_EXE"), shutil.which("rhubarb"),
              os.path.join(HERE, "rhubarb.cmd"),
              r"C:\actions-runner\_work\tools\rhubarb\Rhubarb-Lip-Sync-1.14.0-Windows\rhubarb.exe"):
        if c and os.path.exists(c): return c
    return None


def visemes_real(wav, out_json):
    exe = find_rhubarb()
    if not exe: raise RuntimeError("Rhubarb bulunamadı")
    subprocess.run([exe, "-f", "json", "-r", "phonetic", "-o", out_json, wav], check=True, capture_output=True)  # phonetic: İngilizce dışı diller
    return json.load(open(out_json, encoding="utf-8")).get("mouthCues", [])


import worker_events  # noqa: E402

IDENTITY_KEY = "voice_identity_chatterbox"


def identity_enabled(env=None):
    return (env or os.environ).get("AHOS_TTS", "edge").lower() == "identity"


def identity_batch(jobs_in, bible, episode_dir, lang, env=None, runner=subprocess.run):
    """Ses kimliği motoru (V12): bölümün TÜM replikleri tek süreçte üretilir (model bir kez yüklenir).
    jobs_in: [(ad, karakter_id, metin)]. Dönüş: ({ad: ham_wav}, sorunlar). Kaynak ses / ayrı ortam yoksa SESSİZCE başka sese düşmez."""
    env = env or os.environ
    src = env.get("AHOS_VOICE_SOURCE") or os.path.join(os.path.expanduser("~"), ".ahos", "voice_source", "kaynak.wav")
    py = env.get("AHOS_VOICE_PY") or os.path.join(os.path.expanduser("~"), ".ahos", "venv_ses", "Scripts" if os.name == "nt" else "bin",
                                                  "python.exe" if os.name == "nt" else "python")
    if not os.path.exists(src):
        return {}, ["SES_KIMLIGI_KAYNAK_YOK: sahibin kaynak ses kaydı yok (%s)" % src]
    if not os.path.exists(py):
        return {}, ["SES_KIMLIGI_ORTAM_YOK: ses ortamı Python'u yok (%s)" % py]
    import voice_licence, voice_identity as vi
    ok, msg = voice_licence.check(IDENTITY_KEY)
    if not ok:
        return {}, [msg]
    x, sr = _read_any(src)
    f0 = vi.median_f0(x, sr) if x is not None else None
    if not f0:
        return {}, ["SES_KIMLIGI_KAYNAK_OLCULEMEDI: kaynak sesin perdesi ölçülemedi"]
    scenes = sorted({tuple(sorted({c for _, c, _ in jobs_in}))})
    ids = vi.identities(list(bible.get("characters", [])), f0, scenes=[list(s) for s in scenes])
    problems = [p for p in ids["problems"] if any(("%s:" % c) in p or (" %s " % c) in p for _, c, _ in jobs_in)]
    vi.write(episode_dir, ids, {"source_f0_hz": round(f0, 1), "source": "AHOS_VOICE_SOURCE (depoda değil)"})
    raw_dir = os.path.join(episode_dir, "audio", "_kimlik_ham"); os.makedirs(raw_dir, exist_ok=True)
    jobs, out = [], {}
    for name, cid, text in jobs_in:
        prm = ids["identities"].get(cid)
        if not prm:
            problems.append("SES_KIMLIGI_KART_EKSIK: %s" % cid); continue
        raw = os.path.join(raw_dir, name + ".wav"); out[name] = raw
        jobs.append({"text": text, "lang": lang, "params": prm, "out": raw})
    jpath = os.path.join(raw_dir, "jobs.json"); rpath = os.path.join(raw_dir, "report.json")
    json.dump(jobs, open(jpath, "w", encoding="utf-8"), ensure_ascii=False)
    r = runner([py, os.path.join(HERE, "voice_backend.py"), "--jobs", jpath, "--ref", src, "--report", rpath], capture_output=True, text=True)
    rep = json.load(open(rpath, encoding="utf-8")) if os.path.exists(rpath) else {}
    if r.returncode not in (0, 3) or not rep:
        problems.append("SES_KIMLIGI_MOTOR_HATASI: çıkış %s %s" % (r.returncode, (r.stderr or "")[-200:]))
        return {}, problems
    for it in rep.get("items", []):
        if it.get("status") != "OK":
            problems.append("SES_KIMLIGI_SATIR_HATASI: %s %s" % (os.path.basename(it.get("out", "")), it.get("error", "")))
    return {k: v for k, v in out.items() if os.path.exists(v)}, problems


def _read_any(path):
    try:
        import audio_qa
        return audio_qa.read_wav(path)
    except Exception:  # noqa: BLE001
        return None, None


def _profile_piper(char, lang, fallback, cache):
    """voice.piper maps a language to a model stem, never an arbitrary path."""
    import tts_local, voice_licence

    profile = (char.get("voice") or {}).get("piper", {})
    if not isinstance(profile, dict):
        raise ValueError("voice.piper bir dil-model eşlemesi olmalı")
    explicit = lang in profile
    if explicit:
        name = profile[lang]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z]{2,3}_[A-Z]{2}-[A-Za-z0-9][A-Za-z0-9_-]*", name):
            raise ValueError("yerel Piper model adı geçersiz; dosya yolu verilmez")
        if name.split("_", 1)[0] != lang.split("-", 1)[0]:
            raise ValueError("yerel Piper modelinin dili istenen dille eşleşmiyor")
    else:
        name = None
    key = (explicit, name)
    if key in cache:
        return cache[key]
    if explicit:
        directory = os.path.realpath(tts_local.model_dir())
        model = os.path.join(directory, name + ".onnx")
        for path in (model, model + ".json"):
            if os.path.commonpath((directory, os.path.realpath(path))) != directory:
                raise ValueError("yerel Piper dosyası model dizininin dışına çıkıyor")
        local = tts_local.resolve(lang, {"piper": {"model": name}}, local_only=True)
    else:
        local = fallback
    if local["engine"] != "piper":
        raise RuntimeError(local["note"] or "yerel Piper sesi hazır değil; bulut sesi çağrılmadı")
    eng = tts_local.engine_info(local)
    if explicit:
        if eng["licence_status"] == "review_required" and voice_licence.commercial_mode():
            raise ValueError("Piper modelinin ticari lisansı doğrulanmadı")
        with open(local["model"] + ".json", encoding="utf-8") as handle:
            config = json.load(handle)
        actual = config.get("language", {}).get("code", "")
        if not isinstance(actual, str) or re.split(r"[-_]", actual.lower())[0] != lang.split("-", 1)[0]:
            raise ValueError("Piper yapılandırmasının dili istenen dille eşleşmiyor")
    model_path = os.path.realpath(local["model"])
    hash_key = ("sha256", model_path)
    if hash_key not in cache:
        cache[hash_key] = sha(model_path)
    selected = (local["model"], eng, cache[hash_key])
    cache[key] = selected
    return selected


def describe_voice_sources(items, engine):
    """Report source reuse, not a listening-based naturalness verdict.

    A single Piper model (no speaker selection in this worker) is the same
    voice source for each character, even when rate and pitch are different.
    """
    sources, model_ids = {}, {}
    for item in items:
        cid, source = item.get("char"), item.get("voice")
        if cid and source:
            sources.setdefault(source, set()).add(cid)
            if source.startswith("piper:"):
                digest = item.get("voice_model_sha256")
                record = model_ids.setdefault(digest or source, {"names": set(), "characters": set()})
                record["names"].add(source)
                record["characters"].add(cid)
    local_piper = engine.startswith("piper:") and engine != "piper:blocked"
    shared = []
    for identity, record in sorted(model_ids.items()):
        if not local_piper or len(record["characters"]) < 2:
            continue
        names = sorted(record["names"])
        entry = {"source": names[0], "characters": sorted(record["characters"])}
        if identity not in names:
            entry.update(model_sha256=identity, aliases=names)
        shared.append(entry)
    return {"sources": [{"source": s, "characters": sorted(cs)} for s, cs in sorted(sources.items())],
            "shared_piper_sources": shared,
            "distinct_piper_model_count": len({i["voice_model_sha256"] for i in items if i.get("voice_model_sha256")}),
            "character_timbre": "SHARED_PIPER_SOURCE" if shared else "NOT_EVALUATED",
            "naturalness": "NOT_EVALUATED"}


def run(episode_dir, bible, tts=tts_real, visemes=visemes_real, margin=0.3, lang="tr", engine=None,
        *, piper_language_info=None):
    """Synthesize the episode; local Piper may use the caller's language entry."""
    sheet = json.load(open(os.path.join(episode_dir, "beat_sheet.json"), encoding="utf-8"))
    chars = {c["id"]: c for c in bible["characters"]}
    adir = os.path.join(episode_dir, "audio"); vdir = os.path.join(episode_dir, "visemes")
    os.makedirs(adir, exist_ok=True); os.makedirs(vdir, exist_ok=True)
    items, problems = [], []
    local = None
    model_cache, used_piper_engines = {}, {}
    if tts is tts_real and os.environ.get("AHOS_TTS", "edge").lower() == "piper":
        # Explicit local runs stay local. Select the model for the requested
        # language, not the historical Turkish default for every language.
        import tts_local
        info = load_languages().get(lang, {}) if piper_language_info is None else piper_language_info
        if lang == "tr" and "piper" not in info:
            name = os.environ.get("AHOS_PIPER_MODEL", "tr_TR-dfki-medium")
            info = dict(info, piper={"model": name})
        local = tts_local.resolve(lang, info, local_only=True)

    if local is None and identity_enabled() and tts is tts_real:            # ses kimliği motoru: önce bütün replikler tek seferde
        plan = []
        for bi, b in enumerate(sheet["beats"]):
            for li, (cid, text) in enumerate(parse_dialogue(b.get("dialogue"), [c for c in b.get("characters", [])] or None, chars)):
                if cid in chars:
                    plan.append((f"b{bi:03d}_{li}_{cid}", cid, text))
        made, iprob = identity_batch(plan, bible, episode_dir, lang)
        problems += iprob
        ff = shutil.which("ffmpeg") or "ffmpeg"
        def tts(text, voice, rate, pitch, out_wav, _made=made):   # noqa: E306  üretilmiş ham sesi 16 kHz mono'ya çevirir
            raw = _made.get(os.path.splitext(os.path.basename(out_wav))[0])
            if not raw:
                raise RuntimeError("ses kimliği bu repliği üretmedi")
            subprocess.run([ff, "-y", "-loglevel", "error", "-i", raw, "-ar", "16000", "-ac", "1", out_wav], check=True)
        import voice_licence
        engine = engine or {"engine": "voice_identity (chatterbox-multilingual + WORLD)", "licence_status": "review_required",
                            "licence_note": voice_licence.check(IDENTITY_KEY)[1] or "doğrulandı"}
    for bi, b in enumerate(sheet["beats"]):
        speakers = [c for c in b.get("characters", [])]
        lines = parse_dialogue(b.get("dialogue"), speakers or None, chars)
        budget = float(b["t_end"]) - float(b["t_start"])
        used = 0.0
        for li, (cid, text) in enumerate(lines):
            if cid not in chars:
                problems.append(f"beat[{bi}]: bilinmeyen konuşan '{cid}'"); continue
            voice, rate, pitch = pick_voice(chars[cid], lang)
            rate, pitch = expressive(text, rate, pitch, bi * 7 + li)
            name = f"b{bi:03d}_{li}_{cid}"
            wav = os.path.join(adir, name + ".wav"); vj = os.path.join(vdir, name + ".json")
            try:
                worker_events.note('%s repliğini seslendiriyor: "%s"' % (chars[cid].get("name") or cid, text[:70]))
                model_digest = line_engine = None
                if local is not None:
                    model, line_engine, model_digest = _profile_piper(chars[cid], lang, local, model_cache)
                    tts_piper(text, voice, rate, pitch, wav, model=model)
                else:
                    tts(text, voice, rate, pitch, wav)
                import audio_qa                            # HAM TTS çıktısı denetlenir (cila uçlara fade ekler, kesilmeyi gizler)
                _x, _sr = audio_qa.read_wav(wav)
                _bad, _st = audio_qa.validate_speech(_x, _sr, text, lang)
                if _bad:                                   # sessiz/kesik/eksik/clipping dosya BAŞARILI sayılmaz
                    problems.append(f"beat[{bi}] {cid}: ses denetimi: {'; '.join(_bad)}"); continue
                try:                                   # baş/son sessizliği kırp + seviye eşitle (ölü boşluk ve kayık senkron kaynağı)
                    import audio_polish
                    audio_polish.polish_wav(wav)
                except ImportError:
                    pass
                dur = wav_duration(wav)
                cues = visemes(wav, vj)
            except Exception as e:
                problems.append(f"beat[{bi}] {cid}: {type(e).__name__}: {str(e)[:120]}"); continue
            used += dur
            actual_voice = engine["engine"] if engine and engine["engine"].startswith("piper:") else voice
            items.append({"beat": bi, "char": cid, "text": text, "voice": actual_voice, "wav": os.path.relpath(wav, episode_dir),
                          "sha256": sha(wav), "duration_s": round(dur, 2), "mouth_cues": len(cues),
                          "visemes": os.path.relpath(vj, episode_dir) if os.path.exists(vj) else None})
            if line_engine is not None:
                actual = line_engine["engine"]
                used_piper_engines[actual] = line_engine
                items[-1].update(voice=actual, voice_model_sha256=model_digest,
                                 voice_licence_status=line_engine["licence_status"])
            if len(cues) == 0:
                problems.append(f"beat[{bi}] {cid}: viseme üretilemedi")
        if used > budget - margin and used > 0:
            problems.append(f"beat[{bi}]: konuşma {used:.1f}s, vuruş {budget:.1f}s -> yazar kısaltmalı")
    status = "PASSED" if items and not problems else "NEEDS_REVISION"
    if local is not None:
        engines = [used_piper_engines[k] for k in sorted(used_piper_engines)]
        if not engines:
            engine = {"engine": "piper:blocked", "licence_status": "blocked",
                      "licence_note": "Yerel ses üretilemedi; bulut sesi çağrılmadı"}
        elif len(engines) == 1:
            engine = engines[0]
        else:
            statuses = {e["licence_status"] for e in engines}
            status_order = ("noncommercial_only", "review_required", "card_cc0_verified")
            engine = {"engine": "piper:mixed", "licence_status": next(k for k in status_order if k in statuses),
                      "licence_note": " | ".join(e["engine"] + ": " + e["licence_note"] for e in engines)}
    eng = engine or {"engine": "edge-tts", "licence_status": "review_required",
                     "licence_note": "edge-tts Microsoft hizmet şartlarına bağlı; ticari kullanım sahibin kararına kadar kapalı"}
    man = {"stage": "voice+lipsync", "status": status, "cost_eur": 0, "tts_engine": eng["engine"], "licence_status": eng["licence_status"],
           "licence_note": eng["licence_note"],
           "lang": lang, "lines": len(items), "problems": problems, "items": items,
           "voice_sources": describe_voice_sources(items, eng["engine"]),
           "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    with open(os.path.join(episode_dir, "voice_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=2)
    # ders hafızası: yazar için geri bildirim (işçileri eğitme döngüsü)
    lessons = [p for p in problems if "kısaltmalı" in p]
    if lessons:
        mem = os.path.join(ROOT, "studio", "agents", "memory"); os.makedirs(mem, exist_ok=True)
        with open(os.path.join(mem, "director.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"status": "LESSON", "from": "voice", "lesson": "diyalog vuruş süresine sığmadı; kısa yaz",
                                "count": len(lessons), "at": man["generated_at"]}, ensure_ascii=False) + "\n")
    return man


def main():
    p = argparse.ArgumentParser(); p.add_argument("--episode-dir", required=True); p.add_argument("--series", required=True)
    p.add_argument("--lang", default=None, help="Hazır diyalogun dili; verilmezse bölüm/dizi dili")
    a = p.parse_args()
    bible = json.load(open(a.series, encoding="utf-8"))
    with open(os.path.join(a.episode_dir, "beat_sheet.json"), encoding="utf-8") as handle:
        sheet = json.load(handle)
    lang = a.lang or sheet.get("language") or bible.get("language_default") or "tr"
    m = run(a.episode_dir, bible, lang=lang)
    print(f"Ses/dudak senkronu: {m['status']} | satır: {m['lines']} | sorun: {len(m['problems'])}")
    for x in m["problems"][:10]: print(" -", x)
    return 0 if m["status"] == "PASSED" else 2


if __name__ == "__main__":
    sys.exit(main())
