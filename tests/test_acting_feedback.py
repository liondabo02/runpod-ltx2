"""Animasyona yansımayacak oyunculuk notu yazarlar odasında yakalanır ve onarıma döner (ANI-14d). Sahte model; çağrı yok."""
import json

import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import writers_room as wr

BIBLE = {"series_id": "p", "production": {"senaryo_detayi": "tam"}, "characters": [{"id": "mira", "name": "Mira"}, {"id": "tan", "name": "Tan"}]}


def beats(*notes):
    return [{"t_start": 8 * i, "t_end": 8 * i + 8, "characters": ["mira", "tan"], "action": "a", "dialogue": "", "acting": n}
            for i, n in enumerate(notes)]


def test_only_notes_that_reach_the_animation_pass(monkeypatch):
    monkeypatch.setitem(wr.SOURCE, "text", "")
    rep, notes = wr.acting_check(beats("Mira gülümser, Tan yere bakar.", "Duygusal ve akıcı bir an.", "Gülümser.",
                                       "Mira üzgün. Tan perende atar gibi yapar.", ""), BIBLE)
    assert rep["with_note"] == 4 and rep["applied_beats"] == 2 and rep["dead_beats"] == [1, 2]
    assert [n["beat"] for n in notes] == [1, 2] and "özne belirsiz" in notes[1]["issue"]
    assert any(u["beat"] == 3 and "perende" in u["text"] for u in rep["unmatched"])       # kısmi eksik yalnız rapor


@pytest.mark.parametrize("source,bible", [("sahibin metni", BIBLE), ("", dict(BIBLE, production={}))])
def test_owners_script_and_old_series_are_only_reported(monkeypatch, source, bible):
    monkeypatch.setitem(wr.SOURCE, "text", source)
    rep, notes = wr.acting_check(beats("Duygusal bir an."), bible)
    assert rep["dead_beats"] == [0] and notes == []


def test_saved_report_carries_acting_readability(tmp_path):
    wr.save(str(tmp_path), {"title": "t", "logline": "l"}, beats("Mira şaşırır.", "Güzel bir an."), 16, BIBLE, [], [], 90)
    rep = json.loads((tmp_path / "writers_room_report.json").read_text(encoding="utf-8"))
    assert rep["acting_readability"]["dead_beats"] == [1]


def run_room(tmp_path, monkeypatch, repaired):
    """Yazarlar odasının gerçek döngüsü, sahte yazım: ilk taslakta okunmayan not, onarımda 'repaired'."""
    seen = []

    def build(bible, outline, seconds, notes=None, **_k):
        seen.append(notes)
        return beats(repaired if notes else "Duygusal bir an.")
    monkeypatch.setitem(wr.SOURCE, "text", "")
    monkeypatch.setattr(wr, "build", build)
    monkeypatch.setattr(wr, "write_outline", lambda *a: {"acts": [{}], "title": "t", "logline": "l"})
    monkeypatch.setattr(wr, "validate", lambda *a: ([], []))
    monkeypatch.setattr(wr, "formula_check", lambda errs, *a: (errs, []))
    monkeypatch.setattr(wr, "quality_check", lambda *a: ({"verdict": "x", "failed": [], "unmeasured": []}, []))
    monkeypatch.setattr(wr, "critique", lambda *a: (95, {"scores": {"guvenlik": 10}, "findings": []}))
    monkeypatch.setattr(wr, "proofread", lambda *a: 0)
    monkeypatch.setattr(wr, "fix_names", lambda *a: 0)
    sheet, _hist = wr.run(BIBLE, "fikir", 8, str(tmp_path))
    return sheet, seen


def test_the_room_sends_the_dead_note_back_and_keeps_the_readable_draft(tmp_path, monkeypatch):
    sheet, seen = run_room(tmp_path, monkeypatch, "Mira gülümser.")
    assert len(seen) == 2 and "OYUNCULUK vuruş 0" in seen[1][1][0]["issue"]
    assert sheet["beats"][0]["acting"] == "Mira gülümser."


def test_without_the_feedback_the_dead_note_slips_through(tmp_path, monkeypatch):
    """Bilerek bozma: geri bildirim kapatılırsa oda ilk taslakta durur ve okunmayan not filme gider."""
    monkeypatch.setattr(wr, "acting_check", lambda *a: ({}, []))
    sheet, seen = run_room(tmp_path, monkeypatch, "Mira gülümser.")
    assert len(seen) == 1 and sheet["beats"][0]["acting"] == "Duygusal bir an."
