"""SEN-07: Çocuk programı yazım kalıpları (tekrar, çağrı-cevap, ödül anı)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
import script_quality as sq

CHILD_BIBLE = {"age_band": "4-8", "characters": []}
ADULT_BIBLE = {"age_band": "16+", "characters": []}

def _beat(action="", dialogue="", tags=""):
    return {"action": action, "dialogue": dialogue, "tags": tags,
            "t_start": 0, "t_end": 10, "characters": []}


def _full_beats():
    """Tüm çocuk kalıplarını karşılayan minimal beat listesi."""
    return [
        _beat("Ece çiçeği buldu", "Ece: Bu çiçek güzel!"),
        _beat("Ali çiçeğe bakıyor", "Ali: Bu çiçek güzel mi? Ece: Evet, çok güzel!"),
        _beat("Ece çiçeği tekrar buldu", "Ece: Bu çiçek güzel!", tags="motif"),
        _beat("hepsi kutladı",   "Ali: Yaşasın, başardık!"),
        _beat("eve döndüler",    "Ece: Harika iş çıkardık."),
        _beat("veda",            "Ali: Görüşürüz!"),
    ]


def test_child_no_bible_unmeasured():
    res = sq.child_patterns(_full_beats())
    assert res["status"] == "OLCULEMEDI"


def test_adult_bible_not_applicable():
    res = sq.child_patterns(_full_beats(), ADULT_BIBLE)
    assert res["status"] == "UYGULANMAZ"


def test_child_full_pass():
    res = sq.child_patterns(_full_beats(), CHILD_BIBLE)
    assert res["status"] == "GECTI", f"Beklenen GECTI: {res['why']}"


def test_child_no_repeat_fails():
    beats = [
        _beat("Ece çiçek aldı",  "Ece: Bu çiçek güzel!"),
        _beat("Ali baktı",       "Ali: Çiçek ne kadar güzel? Ece: Evet güzel."),
        _beat("hepsi kutladı",   "Ali: Yaşasın!"),
        _beat("b4", "X: a"), _beat("b5", "X: b"), _beat("b6", "X: c"),
    ]
    res = sq.child_patterns(beats, CHILD_BIBLE)
    assert res["status"] == "KALDI"
    assert "tekrar" in res["why"]


def test_child_no_call_response_fails():
    beats = [
        _beat("Ece çiçek aldı",  "Ece: Bu çiçek güzel!"),
        _beat("tekrar bakıyor",  "Ece: Bu çiçek güzel!", tags="motif"),
        _beat("hepsi kutladı",   "Ali: Yaşasın!"),
        _beat("b4", "X: a"), _beat("b5", "X: b"), _beat("b6", "X: c"),
    ]
    res = sq.child_patterns(beats, CHILD_BIBLE)
    assert res["status"] == "KALDI"
    assert "çağrı-cevap" in res["why"]


def test_child_no_reward_fails():
    beats = [
        _beat("Ece çiçek aldı",  "Ece: Bu çiçek güzel!"),
        _beat("Ali sordu",       "Ali: Bu ne? Ece: Çiçek!"),
        _beat("tekrar",          "Ece: Bu çiçek güzel!", tags="motif"),
        _beat("b4", "X: a"), _beat("b5", "X: b"), _beat("b6", "X: c"),
    ]
    res = sq.child_patterns(beats, CHILD_BIBLE)
    assert res["status"] == "KALDI"
    assert "ödül" in res["why"]


def test_child_in_full_evaluate_pass():
    report = sq.evaluate(_full_beats(), CHILD_BIBLE)
    assert "cocuk_kaliplari" in report["criteria"]


def test_child_data_fields():
    res = sq.child_patterns(_full_beats(), CHILD_BIBLE)
    assert "motif_beats" in res["data"]
    assert "call_response_count" in res["data"]
    assert "reward_beat_count" in res["data"]
