"""Senaryonun 'sound' (SES-09) ve 'music' (MUZ-04) notları sese gerçekten yansır mı."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import numpy as np
import music_worker as MW, score_engine as SE, production_formula as PF

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SR = SE.SR


def _sheet(n=6, **notes):
    beats = [{"t_start": i * 8.0, "t_end": (i + 1) * 8.0, "scene_id": "s", "action": "bakıyor",
              "emotion": {"valence": 0.55, "arousal": 0.5, "intensity": 0.5}} for i in range(n)]
    for k, v in notes.items():            # ör. sound_4="yağmur", music_1="sessiz"
        field, i = k.rsplit("_", 1)
        beats[int(i)][field] = v
    return {"beats": beats}


def _rms(x, a, b):
    return float(np.sqrt(np.mean(np.asarray(x[int(a * SR):int(b * SR)], dtype=np.float64) ** 2)))


def test_ses_notundan_olaylar_ortam_ve_tek_seferlik():
    ev, un = MW.script_sound_events(_sheet(sound_1="yağmur ve gıcırdayan kapı", sound_2="ortam sesi (varsayılan)",
                                           sound_3="mor bir sessizlik", sound_4="kuş cıvıltısı, adım sesleri"))
    kinds = {(e["beat"], e["kind"], e["ambience"]) for e in ev}
    assert ("b1", "rain", True) in kinds and ("b1", "creak", False) in kinds and ("b1", "knock", False) in kinds
    assert ("b4", "birds", True) in kinds and any(e["kind"] == "step" and e["beat"] == "b4" for e in ev)
    assert not any(e["beat"] == "b2" for e in ev)                       # yer tutucu ses notu efekt sayılmaz
    assert un == [(3, "mor bir sessizlik")]                             # karşılığı olmayan not dürüstçe raporlanır
    assert all(8.0 <= e["t"] < 16.0 for e in ev if e["beat"] == "b1")   # efekt kendi vuruşunun içinde
    ids = [e["id"] for e in ev]
    assert len(ids) == len(set(ids)) and ids == [e["id"] for e in MW.script_sound_events(_sheet(
        sound_1="yağmur ve gıcırdayan kapı", sound_2="ortam sesi (varsayılan)", sound_3="mor bir sessizlik",
        sound_4="kuş cıvıltısı, adım sesleri"))[0]]                       # kararlı kimlik


def test_ses_notu_yataga_yalniz_kendi_vurusunda_ses_ekler():
    plain = MW.compose(_sheet(), "dizi").astype(np.float64)
    rainy = MW.compose(_sheet(sound_3="yağmur yağıyor"), "dizi").astype(np.float64)
    diff = rainy - plain
    assert _rms(diff, 24.5, 31.5) > 300                                 # yağmur vuruşu (24-32 sn) duyulur biçimde değişti
    assert _rms(diff, 0, 23.0) < 1 and _rms(diff, 33.0, 47.0) < 1       # başka yere ses taşmadı


def test_eylemden_calinan_efekt_ses_notuyla_iki_kez_calinmaz():
    sh = _sheet(sound_2="kapı sesi"); sh["beats"][2]["action"] = "kapıyı çalıyor"
    MW.compose(sh, "dizi")
    assert not any(e["kind"] == "knock" for e in MW.compose.last_script["events"])
    sh["beats"][2]["action"] = "bakıyor"
    MW.compose(sh, "dizi")
    assert any(e["kind"] == "knock" for e in MW.compose.last_script["events"])


def test_muzik_notu_besteye_uygulanir():
    base = SE.compose(_sheet(), "dizi")
    assert SE.compose.last_directives == {"applied": [], "unmatched": []}
    m = SE.compose(_sheet(music_1="müzik yok, sessiz", music_3="coşkulu kovalamaca", music_5="mavi bir his"), "dizi")
    assert _rms(m, 9.0, 15.0) < 0.002 < _rms(base, 9.0, 15.0)            # sessiz notu: müzik susar
    assert _rms(m, 25.0, 31.0) > _rms(base, 25.0, 31.0) * 1.1            # coşkulu notu: müzik yükselir
    assert SE.compose.last_directives["unmatched"] == [(5, "mavi bir his")]
    acc = SE.compose(_sheet(music_2="ani vurgu"), "dizi")
    assert _rms(acc, 16.0, 16.4) > _rms(base, 16.0, 16.4) * 1.3          # vurgu: vuruş başında darbe
    sad = SE.compose(_sheet(music_4="hüzünlü, alçak"), "dizi")
    assert _rms(sad, 33.0, 39.0) < _rms(base, 33.0, 39.0)                # alçak notu: müzik kısılır
    d, _ = SE.music_directives(_sheet(music_0="gerilim ama neşeli"))
    assert d == {0: {"minor"}}                                           # çelişkide hüzün kazanır, tek mod


def test_bolum_kaydi_ve_uretim_formulu_baglantisi(tmp_path):
    ep = tmp_path / "e001"; ep.mkdir()
    sh = _sheet(sound_1="kuş cıvıltısı", music_2="tema girer", music_3="pembe")
    sh["total_seconds"] = 48.0
    (ep / "beat_sheet.json").write_text(json.dumps(sh, ensure_ascii=False), encoding="utf-8")
    man = MW.run(str(ep), "dizi")
    assert man["script_sound"]["events"] >= 1 and man["script_music"]["applied"] == 1
    assert man["script_music"]["unmatched"] == [[3, "pembe"]] or man["script_music"]["unmatched"] == [(3, "pembe")]
    cues = json.load(open(ep / "audio" / "sfx_cues.json", encoding="utf-8"))["cues"]
    assert any(c.get("source") == "script.sound" and c["kind"] == "birds" for c in cues)
    assert PF.sync_errors(str(ep)) == []                                 # efektler vuruşlara bağlı, müzik güncel
    w = {f["alan"]: f["durum"] for f in PF.wiring(REPO)["alanlar"]}
    assert w["sound"] == "OKUNUYOR" and w["music"] == "OKUNUYOR"
