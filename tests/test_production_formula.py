import copy, hashlib, json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import production_formula as P
import engine_gaps

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FULL = {"location": "fener", "light_time": "gece, fener ışığı", "characters": ["ece", "bora"],
        "action": "Ece merdivende fenerini kaldırıp tozlu ayak izlerini ve eski halatı dikkatle inceliyor",
        "acting": "omuzlar gergin, kaşlar çatık, gözler izde", "dialogue": "ece: Bak, iz var! | bora: Nerede?",
        "emotion": {"valence": 0.4, "arousal": 0.7, "intensity": 0.6}, "camera": "yakın plan, yavaş yaklaşma",
        "sound": "rüzgâr uğultusu, gıcırdayan basamak", "music": "gerilim teması alçak", "transition": "kesme"}
BIBLE = {"characters": [{"id": "ece"}, {"id": "bora"}]}


def test_gercek_depoda_baglanti_ve_okunmayan_alan_yazilim_isine_baglidir():
    w = P.wiring(REPO)
    st = {s["id"]: s["durum"] for s in w["asamalar"]}
    for sid in ("dizi_kurulumu", "senaryo", "senaryo_denetimi", "ses_dudak", "animatik", "karakter", "muzik_efekt", "render", "video_denetimi"):
        assert st[sid] == "BAGLI", sid
    assert st["teslim"] == "BAGLI_DEGIL"   # dürüst: bağlı olmayan aşama gizlenmez
    rep = engine_gaps.check(REPO)
    by = {r["id"]: r for r in rep["yetenekler"]}
    for f in w["alanlar"]:
        if f["durum"] == "OKUYAN_YOK":
            # okunmayan ayrıntı filme yansımaz: haritada VAR olmayan bir yetenek olarak Yazılım Şirketi'nin işidir
            assert f["yetenek"] in by and by[f["yetenek"]]["durum"] != "VAR", f["alan"]
    assert {"action", "dialogue", "camera", "emotion"} <= {f["alan"] for f in w["alanlar"] if f["durum"] == "OKUNUYOR"}


def test_baglanti_kanittan_hesaplanir(tmp_path):
    root = str(tmp_path)
    os.makedirs(os.path.join(root, "studio")); os.makedirs(os.path.join(root, "tools"))
    f = {"asamalar": [{"id": "a", "ad": "A", "isci": "w", "arac": "tools/m.py:run", "cikti": []},
                      {"id": "b", "ad": "B", "isci": "w", "arac": "tools/m.py:yok", "cikti": []}],
         "senaryo_detayi": {"alanlar": [{"alan": "acting", "kural": "dolu", "anlam": "x", "okuyan": ["tools/m.py"]}]}}
    open(os.path.join(root, "tools", "m.py"), "w").write("def run():\n    return b.get('camera')\n")
    w = P.wiring(root, f)
    assert [s["durum"] for s in w["asamalar"]] == ["BAGLI", "ARAC_YOK"] and w["okunmayan_alanlar"] == ["acting"]
    open(os.path.join(root, "tools", "m.py"), "w").write("def run():\n    return b.get('acting')\n")
    assert P.wiring(root, f)["okunmayan_alanlar"] == []


def test_senaryo_ayrinti_sozlesmesi():
    assert P.detail_errors([FULL, dict(FULL, dialogue="")], bible=BIBLE) == []
    cases = {"acting": "", "camera": "geniş", "music": "", "transition": "", "light_time": " ", "characters": [],
             "action": "Ece bakıyor", "sound": "ortam sesi (varsayılan)", "emotion": {"valence": 1},
             "dialogue": "Ece bak!"}
    for field, bad in cases.items():
        errs = P.detail_errors([FULL, dict(FULL, **{field: bad})], bible=BIBLE)
        assert len(errs) == 1 and errs[0].startswith("DETAY_%s: 1 vuruşta" % field.upper()) and "(ilk: 1)" in errs[0], (field, errs)
    errs = P.detail_errors([dict(FULL, dialogue="zeynep: Merhaba")], bible=BIBLE)
    assert errs and errs[0].startswith("DETAY_DIALOGUE")   # bible'da olmayan konuşan
    assert "acting" in P.detail_prompt() and "müzik" in P.detail_prompt()


def _episode(tmp_path):
    ep = tmp_path / "series" / "dizi" / "episodes" / "e001"; (ep / "audio").mkdir(parents=True)
    beats = [dict(FULL, t_start=0.0, t_end=8.0), dict(FULL, t_start=8.0, t_end=16.0, dialogue="bora: Kaçalım!")]
    (ep / "beat_sheet.json").write_text(json.dumps({"total_seconds": 16.0, "beats": beats}, ensure_ascii=False), encoding="utf-8")
    items = [{"beat": 0, "char": "ece", "text": "Bak, iz var!", "duration_s": 1.5, "mouth_cues": 6},
             {"beat": 0, "char": "bora", "text": "Nerede?", "duration_s": 1.0, "mouth_cues": 4},
             {"beat": 1, "char": "bora", "text": "Kaçalım!", "duration_s": 1.2, "mouth_cues": 5}]
    (ep / "voice_manifest.json").write_text(json.dumps({"status": "PASSED", "items": items}, ensure_ascii=False), encoding="utf-8")
    sha = hashlib.sha1((ep / "beat_sheet.json").read_bytes()).hexdigest()
    (ep / "audio" / "music_manifest.json").write_text(json.dumps({"status": "PASSED", "sheet_sha": sha, "seconds": 16.0}), encoding="utf-8")
    (ep / "audio" / "bed.wav").write_bytes(b"RIFF")
    (ep / "audio" / "sfx_cues.json").write_text(json.dumps({"cues": [{"id": "c1", "t": 3.0, "beat": "b0"}]}), encoding="utf-8")
    (ep.parent.parent / "series-bible.json").write_text(json.dumps(BIBLE), encoding="utf-8")
    return ep


def _w(p, d):
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_senkron_temiz_bolum_ve_bilerek_bozma(tmp_path):
    ep = _episode(tmp_path)
    assert P.sync_errors(str(ep)) == []
    vm = json.loads((ep / "voice_manifest.json").read_text(encoding="utf-8"))
    cases = [("SES_METNI_ESKI", lambda v: v["items"][2].update(text="Koşun!")),
             ("SES_VURUSA_SIGMIYOR", lambda v: v["items"][0].update(duration_s=7.5)),
             ("DUDAK_YOK", lambda v: v["items"][1].update(mouth_cues=0)),
             ("DIYALOG_SESSIZ", lambda v: v["items"].pop(2)),
             ("SES_VURUSU_YOK", lambda v: v["items"].append({"beat": 9, "text": "x", "mouth_cues": 1}))]
    for code, mut in cases:
        v = copy.deepcopy(vm); mut(v); _w(ep / "voice_manifest.json", v)
        assert any(e.startswith(code) for e in P.sync_errors(str(ep))), code
    _w(ep / "voice_manifest.json", vm)
    mm = json.loads((ep / "audio" / "music_manifest.json").read_text())
    _w(ep / "audio" / "music_manifest.json", dict(mm, seconds=30.0))
    assert any(e.startswith("MUZIK_SURESI") for e in P.sync_errors(str(ep)))
    _w(ep / "audio" / "music_manifest.json", mm)
    _w(ep / "audio" / "sfx_cues.json", {"cues": [{"id": "c9", "t": 99.0, "beat": "b0"}]})
    assert any(e.startswith("EFEKT_ZAMANI") for e in P.sync_errors(str(ep)))
    _w(ep / "audio" / "sfx_cues.json", {"cues": []})
    sheet = json.loads((ep / "beat_sheet.json").read_text(encoding="utf-8"))
    sheet["beats"][1]["t_start"] = 9.0                       # senaryo sonradan değişti: boşluk + müzik eskidi
    _w(ep / "beat_sheet.json", sheet)
    errs = P.sync_errors(str(ep))
    assert any(e.startswith("SENARYO_ZAMANI") for e in errs) and any(e.startswith("MUZIK_ESKI") for e in errs)


def test_asama_durumu(tmp_path):
    ep = _episode(tmp_path)
    st = {s["id"]: s for s in P.stage_status(str(ep), root=REPO)}
    assert st["senaryo"]["durum"] == "VAR" and st["ses_dudak"]["durum"] == "VAR" and st["muzik_efekt"]["durum"] == "VAR"
    assert st["dizi_kurulumu"]["durum"] == "VAR"            # dizi kökünden
    assert st["render"]["durum"] == "YOK" and st["animatik"]["durum"] == "YOK" and st["teslim"]["durum"] == "BAGLI_DEGIL"
    vm = json.loads((ep / "voice_manifest.json").read_text(encoding="utf-8")); vm["status"] = "NEEDS_REVISION"
    _w(ep / "voice_manifest.json", vm)
    assert {s["id"]: s for s in P.stage_status(str(ep), root=REPO)}["ses_dudak"]["durum"] == "HATALI"
    rep = P.episode_report(str(ep), root=REPO)
    assert rep["senaryo_detayi"] == [] and "sahiptedir" in rep["not"]
    assert P.main(["bolum", str(ep), "--yaz"]) == 0 and (ep / "production_status.json").exists()
    assert P.main(["baglanti"]) == 0
