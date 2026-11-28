"""Güçlü dönük yüzde yanak allığı baş dış çizgisini aşmaz (H30). Ölçü çizim çağrılarından: allık elipsinin her noktası
baş elipsinin içindedir. Yalnız sentetik değerler."""
import math

import pytest

import test_far_eye_inside_head as fe          # sys.path ayarı da buradan
import puppet2d as pp

CHEEK = (255, 150, 150)                          # allık rengi (blush=1.0 iken tam bu renk)
YAWS = (-0.75, -0.65, -0.6, -0.45, 0.0, 0.45, 0.6, 0.65, 0.75)
TURNS = (-1.0, -0.5, 0.0, 0.5, 1.0)


def draw(des, yaw, turn, monkeypatch):
    """(baş elipsi, [allık elipsleri soldan sağa], dış çizgi kalınlığı)."""
    p = pp._standing(0.0)
    p.update(head=[0.0, 0.0, turn], aL=[0.0, 0.1], aR=[0.0, -0.1], lL=0.0, lR=0.0, yaw=yaw, view="three_quarter" if yaw else "front")
    heads, cheeks, real_cel, real = [], [], pp.Cv.ellipse_cel, pp.Cv.ellipse

    def spy_cel(self, cx, cy, rx, ry, fill, *a, **k):
        if tuple(fill) == tuple(des["skin"]):
            heads.append((cx, cy, rx, ry))
        real_cel(self, cx, cy, rx, ry, fill, *a, **k)

    def spy(self, cx, cy, rx, ry, fill, *a, **k):
        if tuple(fill) == CHEEK:
            cheeks.append((cx, cy, rx, ry))
        real(self, cx, cy, rx, ry, fill, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(pp.Cv, "ellipse_cel", spy_cel)
        m.setattr(pp.Cv, "ellipse", spy)
        pp.draw_character(pp.Cv(600, 700, ss=1), des, p, {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": 0.0}, 300, 660, 560.0 / des["height"], 0.0)
    assert len(cheeks) == 2 and heads, (heads, cheeks)
    return heads[-1], sorted(cheeks), max(3.0, 560.0 * 0.019)


def sweep(name, monkeypatch):
    des = fe.design(name, blush=1.0)
    for yaw in YAWS:
        for turn in TURNS:
            yield (yaw, turn), draw(des, yaw, turn, monkeypatch)


@pytest.mark.parametrize("name", sorted(fe.CAST))
def test_cheek_blush_stays_inside_the_head(name, monkeypatch):
    bad = [(key, round(fe.worst_outside(head, c), 1)) for key, (head, cheeks, _ow) in sweep(name, monkeypatch)
           for c in cheeks if fe.worst_outside(head, c) > -0.5]
    assert not bad, bad[:6]


@pytest.mark.parametrize("name", sorted(fe.CAST))
def test_front_face_cheeks_keep_their_place(name, monkeypatch):
    """Düz bakan yüzde allık eski yerinde: baş genişliğinin 0,33'ü kadar iki yanda, simetrik."""
    head, (left, right), _ow = draw(fe.design(name, blush=1.0), 0.0, 0.0, monkeypatch)
    assert math.isclose(head[0] - left[0], right[0] - head[0], abs_tol=1e-6)
    assert math.isclose((right[0] - left[0]) / 2, head[2] / 0.52 * 0.33, rel_tol=1e-6)


def test_switching_off_the_pull_in_is_caught(monkeypatch):
    """Bilerek bozma: içeri alma kapatılınca ölçü allığın dışarı taştığını bulur."""
    monkeypatch.setattr(pp, "cheek_inside_head", lambda cx, cy, rx, ry, head, margin: cx, raising=False)
    worst = max(fe.worst_outside(head, c) for name in fe.CAST for _k, (head, cheeks, _ow) in sweep(name, monkeypatch) for c in cheeks)
    assert worst > 2.0, worst
