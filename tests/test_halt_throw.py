"""Tepkiyle yarıda duran oyuncunun atış mesafesi ÇİZİLEN konumdan hesaplanır (H33): eski çözücü varılmayan x1'i okuyup
'ok' diyor ya da çizilmeyecek bir yürüyüş yazıp 'adjusted' diyordu. Yalnız sentetik veri."""
import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import shot_motion as sm
import staging

DUR = 8.0
TRACK = [{"t": 0, "holder": "a"}, {"t": 4.0, "holder": "a"}, {"t": 4.8, "at": "kutu", "hide": True}]


def solve(height, x0, x1, bin_x, t_react):
    motion = {"a": {"kind": "walk", "x0": x0, "x1": x1}}
    sm.mark_halt(motion, {"a": {"t": t_react, "kind": "surprise"}} if t_react is not None else {})
    notes = staging.resolve(motion, [{"prop": "bottle", "track": TRACK}], {"a": height}, {"kutu": (bin_x, 0.0)}, dur=DUR)
    return motion, [n for n in notes if n["rule"] == "throw_distance"]


def ideal_bin(height, x1):
    lo, hi = staging.throw_range(height, 0.5)
    return x1 + (lo + hi) / 2


@pytest.mark.parametrize("height", [0.98, 1.9])
def test_a_thrower_stopped_far_away_is_never_reported_ok(height):
    bin_x = ideal_bin(height, 0.5)                        # x1'den okunur mesafede; frenlenen konumdan çok uzakta
    motion, notes = solve(height, -5.0, 0.5, bin_x, 0.6)
    drawn = abs(bin_x - sm.motion_x(motion["a"], 4.0, DUR, height))
    assert drawn > staging.throw_range(height, 0.5)[1] + 0.5, drawn
    assert [n["kind"] for n in notes] == ["conflict"], notes
    assert "yarıda kesiyor" in notes[0]["why"] and "%.2f m" % drawn in notes[0]["why"], notes[0]
    assert motion["a"]["x1"] == 0.5 and "walk_s" not in motion["a"]          # çizilmeyecek yürüyüş yazılmadı


@pytest.mark.parametrize("height", [0.98, 1.9])
def test_a_stop_inside_the_readable_range_is_ok_with_the_drawn_distance(height):
    probe, _ = solve(height, -2.0, 3.0, 99.0, 1.5)
    stop = sm.motion_x(probe["a"], 4.0, DUR, height)
    bin_x = ideal_bin(height, stop)                       # frenlenen konumdan okunur, x1'den değil
    motion, notes = solve(height, -2.0, 3.0, bin_x, 1.5)
    assert [n["kind"] for n in notes] == ["ok"], notes
    assert "%.2f m" % abs(bin_x - stop) in notes[0]["why"], notes[0]


@pytest.mark.parametrize("t_react", [None, 5.5])
def test_without_an_interruption_before_release_the_walk_target_is_used(t_react):
    """Tepki yoksa ya da atıştan sonraysa eski davranış: x1 okunur, gerekirse atan yürütülür."""
    motion, notes = solve(1.9, -3.0, -1.0, -0.8, t_react)          # x1 hedefe fazla yakın
    assert [n["kind"] for n in notes] == ["adjusted"], notes


def test_ignoring_the_halt_is_caught(monkeypatch):
    """Bilerek bozma: durma bilgisi yok sayılırsa uzakta duran atan için yine 'ok' denir."""
    monkeypatch.setattr(staging, "_halted", lambda *a, **k: False)
    assert [n["kind"] for n in solve(1.9, -5.0, 0.5, ideal_bin(1.9, 0.5), 0.6)[1]] == ["ok"]
