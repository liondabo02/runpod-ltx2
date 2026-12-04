"""Senaryodan bağımsız kalite rubriği (SEN-06). İki sentetik proje (iki dil); her kusur bilerek eklenir ve yalnız ilgili
ölçüt tarafından yakalanır. Model çağrısı ve ağ yok."""
import copy
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import script_quality as sq          # noqa: E402
import writers_room as wr            # noqa: E402

TR = {
    "ids": ["su", "ata", "nil"], "age": "6-9",
    "rows": [
        ("Su bahçede mavi bir uçurtma bulur.", "su: Bak, bir uçurtma! | ata: Kuyruğu kopmuş.", 0.6, 0.4),
        ("Ata kopan kuyruğu arar.", "ata: Parçası nerede acaba? | nil: Ağaca bakalım.", 0.4, 0.4),
        ("Nil rüzgârda savrulan ipin peşine düşer.", "nil: Rüzgâr onu götürdü! | su: Hemen koşalım.", 0.1, 0.6),
        ("Üçü çalıların arasında yalnız eski bir düğme bulur.", "su: Bu sadece bir düğme. | ata: Üzüldüm şimdi.", -0.4, 0.3),
        ("Su kurdelesini çıkarıp yeni bir kuyruk yapmayı önerir.", "su: Kurdelemi kullanabiliriz. | nil: Harika bir fikir!", 0.2, 0.5),
        ("Ata düğümleri sıkıca bağlar.", "ata: Üç düğüm yeter. | nil: Ben tutuyorum.", 0.3, 0.6),
        ("Fırtına gibi bir esintide herkes birlikte çeker.", "nil: Şimdi tam zamanı! | su: Bırakma sakın!", 0.5, 0.9),
        ("Uçurtma yeni kuyruğuyla gökyüzünde süzülür.", "su: Uçurtma uçuyor! | ata: Kuyruk çok güzel oldu.", 0.9, 0.7),
    ],
}
EN = {
    "ids": ["max", "ivy", "bo"], "age": "5-8",
    "rows": [
        ("Max finds a wooden whistle under the porch.", "max: Look at this whistle! | ivy: Does it work?", 0.5, 0.3),
        ("Ivy blows into it but nothing happens.", "ivy: Not a single sound. | bo: Maybe something is stuck.", 0.2, 0.3),
        ("Bo shakes it over the kitchen table.", "bo: I can hear a rattle. | max: Shake it harder.", 0.1, 0.5),
        ("The lid rolls away beneath the sofa.", "max: Oh no, the cap! | ivy: It rolled away.", -0.5, 0.6),
        ("Everyone crawls around with a torch.", "ivy: Shine the light here. | bo: I see dust only.", -0.2, 0.4),
        ("A small pebble drops out of the pipe.", "bo: A pebble was inside! | max: That was the problem.", 0.4, 0.6),
        ("The dog races in and grabs the cap.", "max: Catch that puppy now! | ivy: He thinks it is a game.", 0.3, 0.9),
        ("Max plays the whistle and the dog sits down.", "max: We made it work! | bo: Even the puppy loves this whistle.", 0.9, 0.6),
    ],
}


def project(spec):
    bible = {"id": "p", "target_age": spec["age"], "characters": [{"id": c, "name": c.title()} for c in spec["ids"]]}
    beats = [{"t_start": 8 * i, "t_end": 8 * i + 8, "characters": list(spec["ids"]), "action": a, "dialogue": d,
              "emotion": {"valence": v, "arousal": ar}} for i, (a, d, v, ar) in enumerate(spec["rows"])]
    # İlk ve son vuruş: çocuk programı motifi — kasıtlı tekrar (cocuk_kaliplari için REPEAT_MIN=2 gerekli)
    beats[0]["motif"] = "giris-motifi"
    beats[-1]["motif"] = "giris-motifi"
    return beats, bible


def copy_lines(beats):
    for b in beats[2:6]:
        b["dialogue"] = beats[0]["dialogue"]


def copy_actions(beats):
    for b in beats[2:5]:
        b["action"] = beats[1]["action"]


def monopoly(beats):
    first = beats[0]["characters"][0]
    for b in beats:
        b["dialogue"] = first + ": " + " ".join(part.split(":", 1)[1].strip() for part in b["dialogue"].split("|"))


def long_lines(beats):
    for i, b in enumerate(beats[:3]):
        b["dialogue"] += " " + " ".join("kelime%d_%d" % (i, k) for k in range(25))


def no_callback(beats):
    for k, b in enumerate(beats[-2:]):
        b["action"] = "zzfinal%d qqson%d wwbitis%d" % (k, k, k)
        b["dialogue"] = "%s: yyveda%d xxelveda%d ttson%d" % (b["characters"][0], k, k, k) + " | %s: rrbay%d ppbay%d" % (b["characters"][1], k, k)


def flat_emotion(beats):
    for b in beats:
        b["emotion"] = {"valence": 0.6, "arousal": 0.5}


DEFECTS = {"tekrar_replik": copy_lines, "tekrar_eylem": copy_actions, "ses_dagilimi": monopoly, "replik_uzunlugu": long_lines,
           "bag_kurma": no_callback, "duygu_egrisi": flat_emotion}


@pytest.mark.parametrize("spec", [TR, EN], ids=["tr", "en"])
def test_a_sound_script_passes_every_criterion_but_is_not_called_good(spec):
    beats, bible = project(spec)
    before = copy.deepcopy(beats)
    rep = sq.evaluate(beats, bible)
    assert rep["verdict"] == "OLCULEBILIR_ESIKLER_GECTI" and not rep["failed"] and not rep["unmeasured"], rep
    assert rep["creative_approval"] == "OWNER_ONLY" and beats == before


@pytest.mark.parametrize("key", sorted(DEFECTS))
@pytest.mark.parametrize("spec", [TR, EN], ids=["tr", "en"])
def test_each_injected_defect_is_caught_by_its_own_criterion(spec, key):
    beats, bible = project(spec)
    DEFECTS[key](beats)
    rep = sq.evaluate(beats, bible)
    assert rep["verdict"] == "REVIZYON" and key in rep["failed"], (key, rep["failed"])
    row = rep["criteria"][key]
    assert row["why"] and row["beats"] and row["score"] < 10
    assert any(("KALITE %s:" % key) in f["issue"] for f in sq.findings(rep))


def test_a_character_who_is_always_there_and_never_speaks_is_reported():
    beats, bible = project(TR)
    for b in beats:
        b["dialogue"] = " | ".join(p for p in b["dialogue"].split(" | ") if not p.startswith("nil:"))
    row = sq.evaluate(beats, bible)["criteria"]["ses_dagilimi"]
    assert row["status"] == "KALDI" and "nil" in row["why"], row


def test_missing_data_is_never_a_pass():
    beats, bible = project(EN)
    del bible["target_age"]
    for b in beats:
        del b["emotion"]
    rep = sq.evaluate(beats, bible)
    # target_age silinince: replik_uzunlugu + cocuk_kaliplari (yaş bilinmiyor) → OLCULEMEDI; duygu → OLCULEMEDI
    assert rep["verdict"] == "EKSIK_VERI" and set(rep["unmeasured"]) == {"cocuk_kaliplari", "duygu_egrisi", "replik_uzunlugu"}, rep
    assert sq.evaluate([], bible)["verdict"] == "EKSIK_VERI"
    assert sq.evaluate(beats[:3], bible)["verdict"] != "OLCULEBILIR_ESIKLER_GECTI"


def test_motif_beats_may_repeat_and_quiet_formats_skip_dialogue_criteria():
    beats, bible = project(TR)
    for b in beats[2:6]:
        b["dialogue"], b["motif"] = beats[0]["dialogue"], "uc-kurali"
    assert "tekrar_replik" not in sq.evaluate(beats, bible)["failed"]
    quiet = {"kurallar": [{"tur": "diyalog_orani", "min": 0.0, "max": 0.2}]}
    for b in beats:
        b["dialogue"] = ""
    rep = sq.evaluate(beats, bible, quiet)
    # Quiet modda diyalog ölçütleri + cocuk_kaliplari → UYGULANMAZ
    assert {rep["criteria"][k]["status"] for k in ("tekrar_replik", "ses_dagilimi", "replik_uzunlugu", "cocuk_kaliplari")} == {"UYGULANMAZ"}
    assert not rep["failed"], rep["failed"]


def test_the_writers_own_claims_do_not_change_the_verdict():
    beats, bible = project(EN)
    copy_actions(beats)
    for b in beats:
        b["quality_score"], b["self_review"] = 100, "kusursuz"
    assert "tekrar_eylem" in sq.evaluate(beats, bible)["failed"]


def test_writers_room_sends_findings_to_repair_but_never_for_the_owners_script(monkeypatch):
    beats, bible = project(TR)
    flat_emotion(beats)
    monkeypatch.setitem(wr.SOURCE, "text", "")
    report, notes = wr.quality_check(beats, bible)
    assert report["verdict"] == "REVIZYON" and notes and "duygu_egrisi" in notes[0]["issue"]
    monkeypatch.setitem(wr.SOURCE, "text", "sahibin metni")
    report, notes = wr.quality_check(beats, bible)
    assert report["verdict"] == "REVIZYON" and notes == []


def test_saved_writers_room_report_carries_the_independent_verdict(tmp_path):
    beats, bible = project(EN)
    copy_lines(beats)
    wr.save(str(tmp_path), {"title": "t", "logline": "l"}, beats, 64, bible, [], [], 99)
    rep = json.loads((tmp_path / "writers_room_report.json").read_text(encoding="utf-8"))
    assert rep["final_score"] == 99 and "tekrar_replik" in rep["independent_quality"]["failed"]


def test_command_line_exit_codes(tmp_path, capsys):
    beats, bible = project(EN)
    (tmp_path / "b.json").write_text(json.dumps(bible))
    good, bad = tmp_path / "g.json", tmp_path / "k.json"
    good.write_text(json.dumps({"beats": beats}))
    flat_emotion(beats)
    bad.write_text(json.dumps({"beats": beats}))
    assert sq.main([str(good), "--bible", str(tmp_path / "b.json")]) == 0
    assert sq.main([str(bad), "--bible", str(tmp_path / "b.json"), "--json", str(tmp_path / "r.json")]) == 1
    assert sq.main([str(tmp_path / "yok.json")]) == 2
    assert "REVIZYON" in capsys.readouterr().out


def test_a_blind_similarity_measure_is_caught(monkeypatch):
    """Bilerek bozma: benzerlik ölçüsü kör edilirse kopya replik ve eylem kaçar; üstteki testler bu yüzden anlamlıdır."""
    beats, bible = project(EN)
    copy_lines(beats); copy_actions(beats)
    monkeypatch.setattr(sq, "_sim", lambda a, b: 0.0)
    assert not {"tekrar_replik", "tekrar_eylem"} & set(sq.evaluate(beats, bible)["failed"])
