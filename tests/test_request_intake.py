"""Konu aşaması (G-konu): sahibin isteği bölüm klasörüne yazılır, senaryo o kayda bağlanır, sahibin hazır vuruş listesinde replik,
süre ve karakter değişirse zincir bunu söyler ve teslim edilmez. İki sentetik proje; model, ağ ve video yok."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import production_formula as pf
import request_intake as ri
import showrunner as sr
import writers_room as wr
from test_showrunner import Mgr

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OWNER = {"mira": ("mira", "tan", "Bak, kapı açık!", "Hadi girelim."), "kirpi": ("pik", "luma", "Nerede bu fener?", "Burada, yaprağın altında.")}


def owner_sheet(key, seconds=480):
    a, b, one, two = OWNER[key]
    half = seconds / 2
    return {"total_seconds": seconds, "beats": [
        {"t_start": 0.0, "t_end": half, "location": "park", "characters": [a, b], "action": "yürürler", "dialogue": "%s: %s" % (a, one)},
        {"t_start": half, "t_end": float(seconds), "location": "park", "characters": [a, b], "action": "dururlar", "dialogue": "%s: %s" % (b, two)}]}


def codes(errs):
    return sorted({e.split(":")[0] for e in errs})


def konu_stage(ep):
    return next(s for s in pf.stage_status(str(ep)) if s["id"] == "konu")["durum"]


def make(tmp_path, key="mira"):
    ep = tmp_path / "series" / key / "episodes" / "e001"
    sheet = owner_sheet(key)
    rec = ri.record(str(ep), "%s kapıyı bulsun" % key, 480, series_id=key, owner_sheet=sheet)
    return ep, ri.stamp(str(ep), sheet, rec), rec


def edit(ep, fn):
    path = ep / "beat_sheet.json"
    d = json.loads(path.read_text(encoding="utf-8")); fn(d); path.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_the_formula_binds_the_topic_stage_to_a_real_tool():
    w = pf.wiring(REPO)
    assert next(s for s in w["asamalar"] if s["id"] == "konu")["durum"] == "BAGLI"
    assert not w["bagli_olmayan_asamalar"]


def test_an_episode_without_a_recorded_request_no_longer_counts_as_present(tmp_path):
    ep = tmp_path / "series" / "d" / "episodes" / "e001"; ep.mkdir(parents=True)
    (ep / "beat_sheet.json").write_text(json.dumps(owner_sheet("mira")), encoding="utf-8")
    assert konu_stage(ep) == "YOK"
    assert not [e for e in pf.sync_errors(str(ep)) if e.startswith("KONU")]      # eksiklik aşama durumunda; sahte senkron hatası yok


@pytest.mark.parametrize("key", sorted(OWNER))
def test_added_direction_is_fine_but_changed_lines_timing_or_cast_are_caught(tmp_path, key):
    ep, _sheet, _rec = make(tmp_path, key)
    assert konu_stage(ep) == "VAR" and ri.check(str(ep)) == []
    edit(ep, lambda d: [b.update(camera="yakın plan", acting="gülümser", sound="rüzgâr", music="neşeli") for b in d["beats"]])
    edit(ep, lambda d: d["beats"][0].update(dialogue="  " + d["beats"][0]["dialogue"].replace(" ", "  ") + " "))      # yalnız boşluk
    assert ri.check(str(ep)) == []
    pristine = (ep / "beat_sheet.json").read_bytes()
    breaks = {"KONU_REPLIK_DEGISTI": lambda d: d["beats"][1].update(dialogue=d["beats"][1]["dialogue"].rstrip(".!?") + " şimdi."),
              "KONU_SURE_DEGISTI": lambda d: (d["beats"][0].update(t_end=200.0), d["beats"][1].update(t_start=200.0)),
              "KONU_KARAKTER_DEGISTI": lambda d: d["beats"][0]["characters"].append("yabanci"),
              "KONU_VURUS_SAYISI": lambda d: d["beats"].pop(),
              "KONU_BAGI_YOK": lambda d: d.pop("request_sha"),
              "KONU_ESKI": lambda d: d.update(request_sha="0" * 40)}
    for code, fn in breaks.items():
        (ep / "beat_sheet.json").write_bytes(pristine)
        edit(ep, fn)
        assert code in codes(ri.check(str(ep))), (code, ri.check(str(ep)))
        assert code in codes(pf.sync_errors(str(ep))), "üretim formülü denetçisi (teslim kapısının okuduğu) bildirmeli: " + code


def test_a_hand_edited_record_and_a_changed_owner_script_are_rejected(tmp_path):
    ep = tmp_path / "series" / "d" / "episodes" / "e001"
    rec = ri.record(str(ep), "bu metni çek", 480, script_text="MIRA: Merhaba.\n")
    ri.stamp(str(ep), {"total_seconds": 480, "beats": []}, rec)
    assert rec["source"] == "sahip_senaryosu" and ri.check(str(ep)) == []
    (ep / "source_script.txt").write_text("MIRA: Güle güle.\n", encoding="utf-8")
    assert codes(ri.check(str(ep))) == ["KONU_METNI_DEGISTI"]
    data = json.loads((ep / "request.json").read_text(encoding="utf-8")); data["command"] = "başka istek"
    (ep / "request.json").write_text(json.dumps(data), encoding="utf-8")
    assert codes(ri.check(str(ep))) == ["KONU_KAYDI_BOZUK"]
    with pytest.raises(ValueError):
        ri.record(str(ep), "   ", 480)


def test_an_old_episode_can_be_bound_afterwards_without_touching_its_script(tmp_path, capsys):
    ep = tmp_path / "series" / "d" / "episodes" / "e001"; ep.mkdir(parents=True)
    (ep / "beat_sheet.json").write_text(json.dumps(owner_sheet("mira")), encoding="utf-8")
    before = (ep / "beat_sheet.json").read_bytes()
    assert ri.main([str(ep)]) == 2 and "KONU_KAYDI_YOK" in capsys.readouterr().out
    assert ri.main([str(ep), "--command", "eski bölümün isteği"]) == 0
    assert (ep / "beat_sheet.json").read_bytes() == before                       # render kaydı eskimez
    assert json.loads((ep / "request.json").read_text(encoding="utf-8"))["source"] == "sonradan"
    assert ri.main([str(ep), "--command", "üstüne yaz"]) == 2                    # kayıt ezilmez
    edit(ep, lambda d: d["beats"][0].update(action="koşarlar"))
    assert codes(ri.check(str(ep))) == ["KONU_ESKI"]


@pytest.fixture
def quiet_workers(monkeypatch):
    monkeypatch.setattr(wr, "llm_call", Mgr()); monkeypatch.setattr(wr.time, "sleep", lambda *_: None)
    monkeypatch.setattr(sr.vw, "run", lambda out, bible: {"status": "PASSED", "lines": 3, "problems": []})
    monkeypatch.setattr(sr.aw, "run", lambda out: {"status": "PASSED", "duration_s": 480, "voiced_lines": 3})
    monkeypatch.setattr(sr.cw, "run", lambda d, b: {"status": "PASSED", "characters": [], "approximations": []})
    monkeypatch.setattr(sr.rw, "run", lambda *a, **k: {"status": "BLOCKED", "error": "FAKE"})


def test_the_showrunner_records_the_topic_and_ties_the_written_script_to_it(tmp_path, quiet_workers):
    r = sr.run("a ve b parkta kayıp topu arasın", None, 480, str(tmp_path))
    ep = tmp_path / r["series_id"] / "episodes" / r["episode"]
    rec = json.loads((ep / "request.json").read_text(encoding="utf-8"))
    assert rec["command"] == "a ve b parkta kayıp topu arasın" and rec["source"] == "konu" and rec["seconds"] == 480
    assert json.loads((ep / "beat_sheet.json").read_text(encoding="utf-8"))["request_sha"] == rec["sha"]
    assert ri.check(str(ep)) == [] and r["production"]["asamalar"]["konu"] == "VAR"


def test_enrichment_that_rewrites_the_owners_line_is_caught_end_to_end(tmp_path, quiet_workers):
    first = sr.run("a ve b parkta", None, 480, str(tmp_path))
    owner = owner_sheet("mira")
    for b in owner["beats"]:
        b["characters"] = ["a", "b"]; b["dialogue"] = b["dialogue"].replace("mira:", "a:").replace("tan:", "b:")
    changed = json.loads(json.dumps(owner)); changed["beats"][0]["dialogue"] = "a: Kapı kapalı!"
    r = sr.run("sahibin listesi", first["series_id"], 480, str(tmp_path), beats_sheet=changed, owner_sheet=owner)
    ep = tmp_path / r["series_id"] / "episodes" / r["episode"]
    assert codes(ri.check(str(ep))) == ["KONU_REPLIK_DEGISTI"]
    assert json.loads((ep / "request.json").read_text(encoding="utf-8"))["source"] == "sahip_sahne_listesi"
