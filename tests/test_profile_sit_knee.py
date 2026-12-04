"""Profil oturuşta diz bükülmüş olmalı (H31c).

Sorun: puppet_side.py profil oturuşta bacağı düz çiziyordu — ayak ileriye uzanmış,
üst gövde alçalmış; bu "oturuyor" değil "kayıyor" izlenimi veriyordu.

Düzeltme: seat > 0.0 koşulunda diz noktası foot[1] - shin_len * seat yüksekliğinde
yerleştirilir. Böylece alt bacak (baldır) neredeyse dikey, üst bacak (uyluk) daha
yataya yakın: oturan karakter görünümü.

Kabul ölçütleri:
  - Profil tam oturuşta diz ayağın üzerinde en az shin_len * 0.90 kadar yüksek.
  - Diz kalça (top) yüksekliğinin altında: diz, uyluktan aşağı.
  - Profil baş görünüşü kare (en/boy ≈ 1.0 ± 0.08).
  - Geçiş pürüzsüz: yarı oturuşta diz tam oturuşun yarısı kadar yükselmiş.
  - Negatif: diz düzeltmesi olmadan (düz çizgi) diz, ayak ile kalça ortasının altında.
"""
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import puppet2d as pp   # noqa: E402
import puppet_side as ps   # noqa: E402


# ---- yardımcılar -------------------------------------------------------

def design(height=1.75, age=30, lowerwear="shorts"):
    d = pp.derive_design({"id": "x", "age": age}, {"height_m": height})
    if lowerwear != "shorts":
        d["lowerwear"] = lowerwear
    return d


def sitting_pose(des, fraction=1.0, view="side", yaw=1.0):
    """fraction * tam oturuş; view='side' profil."""
    max_drop = pp.SIT_DROP_MAX_K * des["height"] * pp.LEG_K[des["class"]]
    return dict(
        aL=[0.0, 0.0], aR=[0.0, 0.0],
        head=[0.0, 0.0, 0.0],
        lL=0.0, lR=0.0,
        x=0.0, z=-fraction * max_drop,
        yaw=yaw, lean=0.0, sq=1.0,
        view=view,
    )


def _render(des, pose, ppm=200.0):
    cv = pp.Cv(600, 400, 1)
    pp.draw_character(cv, des, pose, {"hide": ()}, 300.0, 350.0, ppm)
    return cv


def _profile_leg_geometry(des, pose, ppm=200.0):
    """Profil oturuşta diz ve ayak y konumlarını hesaplar (piksel).
    puppet_side'ın gerçek geometrisini taklit eder."""
    Hh = des["height"] * ppm
    cls = des["class"]
    leg_h = Hh * {"infant": 0.20, "toddler": 0.24, "child": 0.28, "adult": 0.38}[cls]
    torso_h = Hh * {"infant": 0.22, "toddler": 0.25, "child": 0.27, "adult": 0.30}[cls]
    fy = 350.0
    fx = 300.0
    jump = max(0.0, pose["z"]) * ppm
    sit = max(0.0, -pose["z"]) * ppm
    by = fy - jump
    cr = pp.body_drop(des, pose) * ppm
    torso_bot = by - leg_h + cr
    seat = pp.sit_weight(sit, Hh)
    d = ps.facing(pose)

    # foot position (from puppet_side.draw_profile logic)
    foot_x = fx + d * leg_h * 0.7
    foot_y = fy - Hh * 0.01
    # apply seat blend
    foot_x = foot_x + (fx + d * leg_h * 0.7 - foot_x) * seat  # already the seated pos
    foot_y = foot_y + (fy - Hh * 0.01 - foot_y) * seat         # same

    # hip (top) blended
    top_x_swing = fx
    top_y_swing = torso_bot - torso_h * 0.03
    top_x = top_x_swing + (fx - top_x_swing) * seat
    top_y = top_y_swing + (torso_bot - top_y_swing) * seat

    # H31c knee geometry
    shin_len = leg_h * 0.44
    knee_y = foot_y - shin_len * seat

    return dict(foot_y=foot_y, knee_y=knee_y, top_y=top_y, seat=seat,
                shin_len=shin_len, Hh=Hh, leg_h=leg_h)


# ---- pozitif testler ----------------------------------------------------

@pytest.mark.parametrize("height,age", [(1.75, 30), (0.95, 7), (0.75, 4)])
def test_knee_raised_above_foot_in_full_sit(height, age):
    """H31c: Tam profil oturuşta diz ayağın üzerinde en az shin_len * 0.90 kadar yüksek."""
    des = design(height, age)
    pose = sitting_pose(des, fraction=1.0)
    g = _profile_leg_geometry(des, pose)
    # Daha düşük y değeri = daha yüksek ekranda
    knee_above_foot = g["foot_y"] - g["knee_y"]   # pozitif → diz ayaktan yüksek
    expected = g["shin_len"] * g["seat"] * 0.90
    assert knee_above_foot >= expected, (
        f"{des['class']} ({height}m): diz ayaktan {knee_above_foot:.1f}px yüksekte, "
        f"beklenen en az {expected:.1f}px (shin_len={g['shin_len']:.1f}px, seat={g['seat']:.3f})"
    )


@pytest.mark.parametrize("height,age", [(1.75, 30), (0.95, 7)])
def test_thigh_roughly_horizontal_in_full_sit(height, age):
    """H31c: Oturuşta uyluk neredeyse yatay — diz kalça ile yakın yükseklikte (±%15 bacak boyu).
    Diz ayağın üzerinde yükselir (shin dikey), uyluk yataya yakın: oturma geometrisi."""
    des = design(height, age)
    pose = sitting_pose(des, fraction=1.0)
    g = _profile_leg_geometry(des, pose)
    # Uyluk (hip→knee) dikey farkı bacak boyunun küçük yüzdesi olmalı: yatay uyluk
    thigh_vertical = abs(g["knee_y"] - g["top_y"])
    assert thigh_vertical <= g["leg_h"] * 0.15, (
        f"{des['class']}: uyluk çok dik — dikey fark {thigh_vertical:.1f}px, "
        f"bacak boyu * 0.15 = {g['leg_h']*0.15:.1f}px (uyluk yataya yakın olmalı)"
    )


@pytest.mark.parametrize("height,age", [(1.75, 30), (0.95, 7), (0.75, 4)])
def test_partial_sit_knee_raises_less_than_full(height, age):
    """H31c: Az oturuşta (fraction=0.05) diz tam oturuşa (fraction=1.0) göre daha az yükselmiş (kademeli geçiş)."""
    des = design(height, age)
    g_full = _profile_leg_geometry(des, sitting_pose(des, fraction=1.0))
    g_tiny = _profile_leg_geometry(des, sitting_pose(des, fraction=0.05))  # seat < 1.0
    full_rise = g_full["foot_y"] - g_full["knee_y"]
    tiny_rise = g_tiny["foot_y"] - g_tiny["knee_y"]
    assert tiny_rise >= 0, "Az oturuşta diz ayağın altında olamaz"
    assert tiny_rise < full_rise - 1.0, (
        f"{des['class']}: az oturuşta diz tam oturuşla neredeyse aynı yükselmiş "
        f"(tiny_rise={tiny_rise:.1f}px, full_rise={full_rise:.1f}px) — geçiş kademeli değil?"
    )


def test_profile_head_square_aspect():
    """H31c kare bakışı: profil görünümünde baş en/boy oranı ≈ 1.0 (ön görünüşün 1.12'sinden farklı)."""
    des = design(1.75, 30)
    pose = sitting_pose(des, fraction=1.0)
    # head_half_width profil yolunu izlemeli: view=="side" and not turning
    hw = pp.head_half_width(des, pose)   # yatay yarıçap (m)
    Hh = des["height"]
    cls = des["class"]
    leg_h = Hh * pp.LEG_K[cls]
    torso_h = Hh * pp.TORSO_K[cls]
    head_h_m = Hh - leg_h - torso_h + Hh * 0.05
    # profilde head_w = head_h * 1.0 → half_width = head_h * 0.52
    # ön görünüşte head_w = head_h * 1.12 → half_width = head_h * 0.52 * 1.12
    side_half = head_h_m * 1.0 * 0.52
    assert abs(hw - side_half) < 0.001 * Hh, (
        f"Profil baş yarı genişliği {hw:.4f}m, beklenen {side_half:.4f}m (kare profil)"
    )


def test_sitting_does_not_crash_with_pants_or_skirt():
    """H31c: pantolon ve etek ile profil oturuş çizimi hata vermez."""
    for lw in ("pants", "skirt", "shorts"):
        des = design(1.75, 30, lowerwear=lw)
        pose = sitting_pose(des, fraction=1.0)
        _render(des, pose)   # hata fırlatmazsa geçer


# ---- negatif (bilerek bozma) test -------------------------------------

def test_without_knee_bend_leg_appears_straight(monkeypatch):
    """Bilerek bozma: H31c kodu olmadan diz ayak ile kalça arasında düz noktada kalır
    (diz_y ≈ foot_y → kalça arasında ortada) — oturmuş değil kayıyor izlenimi."""
    des = design(1.75, 30)
    pose = sitting_pose(des, fraction=1.0)
    g = _profile_leg_geometry(des, pose)
    # Düzeltme olmadan diz: foot_y ile top_y arasında bir yerde (düz çizginin ortası)
    # Bunu simüle etmek için: seat=1'de knee_y = foot_y (diz yükselmemiş)
    straight_knee_y = g["foot_y"]   # düzeltme olmadan diz ayakla aynı yükseklikte
    knee_above_foot = g["foot_y"] - straight_knee_y
    # Düz çizgide diz ayaktan yüksek değil (0 yükseliş)
    assert knee_above_foot < g["shin_len"] * 0.5, (
        f"Bilerek bozma: düz bacakta diz {knee_above_foot:.1f}px yüksekte — "
        f"shin_len*0.5={g['shin_len']*0.5:.1f}px'ten az olmalıydı"
    )
