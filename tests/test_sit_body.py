"""Oturan oyuncunun gövdesi gerçekten alçalır (H31) ve profil oturuş 1 px alçalmada ayağı atlatmaz (H32). Ölçü çizim
çağrılarından: gövde çokgeninin üstü ve ayak elipsleri. Yalnız sentetik değerler."""
import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import puppet2d as pp
import shot_motion as sm

CAST = {"bebek": (1, 0.75, {}), "kucuk": (3, 0.95, {}), "cocuk": (6, 0.98, {}), "yetiskin": (35, 1.9, {"lowerwear": "pants"}),
        "etekli": (30, 1.65, {"lowerwear": "skirt"})}
VIEWS = ("front", "three_quarter", "side")
PPM_PX = 500.0          # karakterin ekrandaki boyu (px)
GROUND = 650.0


def design(name):
    age, h, spec = CAST[name]
    return pp.derive_design({"id": name, "age": age}, dict(spec, height_m=h))


def pose(view, z):
    p = pp._standing(0.0)
    p.update(z=z, head=[0.0, 0.0, 0.0], aL=[0.0, 0.25], aR=[0.0, -0.25], lL=0.0, lR=0.0, view=view,
             yaw={"front": 0.0, "three_quarter": 0.5, "side": 1.0}[view])
    return p


def drawn(des, p, monkeypatch):
    """(gövde üstü y, [ayak merkezleri], bütün çokgenlerin en alt y'si)."""
    tops, feet, lows = [], [], []
    real_poly, real_cel, real_ell = pp.Cv.poly, pp.Cv.poly_cel, pp.Cv.ellipse
    shoe = {tuple(pp.shade(des["accent"], 0.9 * k)) for k in (1.0, 0.80)}

    def cel(self, pts, fill, *a, **k):
        if tuple(fill) == tuple(des["shirt"]):
            tops.append(min(y for _x, y in pts))
        real_cel(self, pts, fill, *a, **k)

    def poly(self, pts, fill=None, *a, **k):
        if fill is not None and tuple(fill) == tuple(des["shirt"]):          # gövde ve etek (yer gölgesi sayılmaz)
            lows.append(max(y for _x, y in pts))
        real_poly(self, pts, fill, *a, **k)

    def ell(self, cx, cy, rx, ry, fill, *a, **k):
        if fill is not None and tuple(fill) in shoe and rx > ry * 1.5:
            feet.append((cx, cy))
        real_ell(self, cx, cy, rx, ry, fill, *a, **k)

    with monkeypatch.context() as m:
        m.setattr(pp.Cv, "poly_cel", cel); m.setattr(pp.Cv, "poly", poly); m.setattr(pp.Cv, "ellipse", ell)
        pp.draw_character(pp.Cv(700, 760, ss=1), des, p, {"mouth": "X", "blink": 0, "emotion": "neutral"}, 350, GROUND, PPM_PX / des["height"], 0.0)
    assert tops and len(feet) == 2, (tops, feet)
    return tops[0], sorted(feet), max(lows)


def seat_z(des):
    """Hareket motorunun oturuşta verdiği tam z (shot_motion 'sit')."""
    H = des["height"]
    return sm.pose_at("sit", 3.0, 4.0, 1, 0.0, 0.0, H, H * 0.45)["z"]


@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("name", sorted(CAST))
def test_sitting_lowers_the_drawn_body_while_feet_stay_on_the_floor(name, view, monkeypatch):
    des = design(name); ppm = PPM_PX / des["height"]
    up_top, up_feet, _ = drawn(des, pose(view, 0.0), monkeypatch)
    sit_top, sit_feet, low = drawn(des, pose(view, seat_z(des)), monkeypatch)
    expect = pp.SIT_DROP_MAX_K * pp.LEG_K[des["class"]] * PPM_PX
    assert sit_top - up_top == pytest.approx(expect, abs=1.5), (sit_top - up_top, expect)
    assert sit_top - up_top > 0.08 * PPM_PX                                   # gözle seçilir bir alçalma (eski çizim: 0)
    for (_x0, y0), (_x1, y1) in zip(up_feet, sit_feet):
        assert abs(y1 - y0) < 2.0, (y0, y1)                                    # ayak yerde
    assert low <= GROUND + 0.02 * PPM_PX, low                                  # etek / giysi yerin altına inmez
    assert pp.body_drop(des, pose(view, seat_z(des))) * ppm == pytest.approx(expect)


@pytest.mark.parametrize("z_k", [-0.003, -0.015, -0.05, -0.12, -0.39])
@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("name", sorted(CAST))
def test_every_measure_reads_the_drawn_geometry(name, view, z_k, monkeypatch):
    """Omuz, el ve (ön görünüşte) yüz elipsi ölçüleri çizimdeki gövdeyle aynı miktarda iner."""
    des = design(name); ppm = PPM_PX / des["height"]
    a, b = pose(view, 0.0), pose(view, z_k * des["height"])
    moved = drawn(des, b, monkeypatch)[0] - drawn(des, a, monkeypatch)[0]
    for side in "LR":
        for fn in (pp.shoulder_offset, pp.hand_offset):
            assert (fn(des, a, side)[1] - fn(des, b, side)[1]) * ppm == pytest.approx(moved, abs=1.5), (fn.__name__, side)
    if view != "side":
        assert (pp.face_ellipse(des, a)[1] - pp.face_ellipse(des, b)[1]) * ppm == pytest.approx(moved, abs=1.5)


@pytest.mark.parametrize("name", sorted(CAST))
def test_profile_foot_does_not_jump_at_the_first_pixel_of_a_drop(name, monkeypatch):
    des = design(name)
    still = drawn(des, pose("side", 0.0), monkeypatch)[1]
    tiny = drawn(des, pose("side", -0.004 * des["height"]), monkeypatch)[1]      # 2 px
    assert max(abs(t[0] - s[0]) for s, t in zip(still, tiny)) < 0.01 * PPM_PX    # eski çizim: bacak boyunun 0,7 katı ileri


def test_small_bob_keeps_straight_legs_and_a_seat_bends_the_knees():
    des = design("yetiskin")
    assert not pp.knees_bent(des, pose("front", -0.015 * des["height"]))
    assert pp.knees_bent(des, pose("front", seat_z(des)))


def test_the_old_cancelled_drop_is_caught(monkeypatch):
    """Bilerek bozma: alçalma sıfırlanırsa (eski davranış) oturan gövde ayaktaki yüksekliğinde kalır."""
    des = design("cocuk")
    monkeypatch.setattr(pp, "sit_drop", lambda d, p: 0.0)
    assert drawn(des, pose("front", seat_z(des)), monkeypatch)[0] == pytest.approx(drawn(des, pose("front", 0.0), monkeypatch)[0], abs=1.0)
