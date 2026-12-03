"""SEN-07: Çocuk programı yazım kalıpları testleri."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from script_quality import child_patterns, MIN_BEATS

def _beats(n=8, action="karakter bir şey yapıyor", dialogue="", reward=False):
    bs = [{"action": action, "dialogue": dialogue, "characters": ["A"]} for _ in range(n)]
    if reward:
        bs[-1]["action"] = "karakter başardı ve aferin aldı"
    return bs

def _beats_full():
    """Tüm kalıpları içeren beat listesi."""
    bs = []
    # 3 tekrarlı eylem
    for _ in range(3):
        bs.append({"action": "karakter zıplar ve döner", "dialogue": "", "characters": ["A"]})
    # soru-cevap
    bs.append({"action": "bekleme", "dialogue": "Nereye gidiyorsun?", "characters": ["A"]})
    bs.append({"action": "cevap", "dialogue": "Parka gidiyorum.", "characters": ["B"]})
    # ödül anı
    bs.append({"action": "karakter başardı ve bravo aldı", "dialogue": "", "characters": ["A"]})
    # dolgu
    bs.append({"action": "bitti", "dialogue": "", "characters": ["A"]})
    return bs

def test_adult_audience_not_applicable():
    r = child_patterns(_beats_full(), age=15)
    assert r["status"] == "UYGULANMAZ"

def test_too_few_beats():
    r = child_patterns(_beats(n=3), age=6)
    assert r["status"] == "OLCULEMEDI"

def test_all_patterns_pass():
    r = child_patterns(_beats_full(), age=8)
    assert r["status"] == "GECTI", f"Beklenen GECTI, alınan: {r}"

def test_no_repeat_fails():
    bs = _beats_full()
    # eylem tekrarını kır
    for i, b in enumerate(bs):
        b["action"] = f"farklı eylem {i}"
    r = child_patterns(bs, age=8)
    assert r["status"] == "KALDI"
    assert "tekrar kalıbı yok" in r["why"]

def test_no_call_response_fails():
    bs = [{"action": "zıplar", "dialogue": "merhaba", "characters": ["A"]} for _ in range(8)]
    bs[-1]["action"] = "başardı aferin"
    for _ in range(2):
        bs.append({"action": "zıplar", "dialogue": "merhaba", "characters": ["A"]})
    r = child_patterns(bs, age=8)
    assert r["status"] == "KALDI"
    assert "çağrı-cevap yok" in r["why"]

def test_no_reward_fails():
    bs = []
    for _ in range(3):
        bs.append({"action": "zıplar döner", "dialogue": "", "characters": ["A"]})
    bs.append({"action": "bekle", "dialogue": "Nereye?", "characters": ["A"]})
    bs.append({"action": "cevap", "dialogue": "Parka.", "characters": ["B"]})
    bs += [{"action": "normal", "dialogue": "", "characters": ["A"]} for _ in range(3)]
    r = child_patterns(bs, age=8)
    assert r["status"] == "KALDI"
    assert "ödül anı yok" in r["why"]

def test_data_has_repeat_count():
    r = child_patterns(_beats_full(), age=8)
    assert "repeat_count" in r["data"]

def test_score_in_range():
    for bs, age in [(_beats_full(), 8), (_beats(n=8), 7)]:
        r = child_patterns(bs, age=age)
        if r["score"] is not None:
            assert 0 <= r["score"] <= 10
