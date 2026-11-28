"""İzleyici yaşı yeni dizide kaybolmaz ve replik uzunluğu ölçülür (formülsüz dizi). Sahte model, ağ yok."""
import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import script_quality as sq
import showrunner as sr

LINES = [(i, "a", "bir iki üç".split()) for i in range(6)]


def raw(**extra):
    chars = [{"id": c, "name": c, "age": 6, "voice_hint": "x"} for c in ("su", "ata")]
    return dict({"title": "t", "characters": chars, "locations": [{"id": "bahce", "name": "b"}]}, **extra)


@pytest.mark.parametrize("extra,age", [({"age_band": "6-9"}, 9), ({"target_age": 12}, 12), ({"audience_age": "4-5", "age_band": "6-9"}, 5)])
def test_the_finished_bible_keeps_a_measurable_audience_age(extra, age):
    bible = sr.finish_bible(raw(**extra), "d")
    assert sq.audience_age(bible, None) == age
    assert sq.line_length(LINES, sq.audience_age(bible, None))["status"] != "OLCULEMEDI"


def test_a_series_formula_age_still_wins():
    assert sq.audience_age({"age_band": "3-6"}, {"kitle_yasi": "7-11"}) == 11


def test_no_age_anywhere_stays_unmeasured():
    assert sq.audience_age({}, None) is None


@pytest.mark.parametrize("bad", [{}, {"age_band": "küçükler"}])
def test_the_director_is_asked_again_when_the_audience_age_is_missing(monkeypatch, bad):
    answers = [raw(**bad), raw(age_band="6-9")]
    prompts = []

    def fake(_system, user, need=None):
        prompts.append(user)
        return answers.pop(0)
    monkeypatch.setattr(sr.wr, "llm_json", fake)
    out = sr.director_make_bible("iki arkadaşın bahçe maceraları dizisi")
    assert out["age_band"] == "6-9" and len(prompts) == 2 and "age_band" in prompts[1].split("YETERSİZDİ")[1]


def test_skipping_the_age_check_is_caught(monkeypatch):
    """Bilerek bozma: denetim kapatılırsa yaşsız ilk yanıt kabul edilir ve varsayılan sessizce kullanılır."""
    monkeypatch.setattr(sr, "audience_errors", lambda b: [])
    monkeypatch.setattr(sr.wr, "llm_json", lambda *a, **k: raw())
    assert "age_band" not in sr.director_make_bible("iki arkadaşın bahçe maceraları dizisi")
