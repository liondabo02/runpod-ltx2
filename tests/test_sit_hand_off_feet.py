"""Oturuşta sarkan el ayakkabıya inmesin (H31b).

Küçük karakterler (toddler 0.75 m, child 0.95 m) tam oturduğunda bacak kısalığından
vücut alçalır, omuz ve el aşağı iner; düzeltme olmadan el ayakkabıya değer.
draw_character() artık sit>0 ve yalnız oturuş durumunda keep_hand_off_feet'i çağırıyor.

Testler:
  - Pozitif: Toddler ve çocuk tam oturuşta elin yüksekliği eşiğin (CROUCH_HAND_H_K) üstünde.
  - Pozitif: Ayakta duran karakterde düzeltme uygulanmaz (yan etki yok).
  - Pozitif: Nesne taşıyan kol düzeltme sonrası yerinde kalır.
  - Pozitif: Dönüş/devir sırasında çift çağrı sorunu yok (hem oturuş hem çömelme).
  - Negatif: Düzeltme kapatılınca toddler tam oturuşta el eşiğin altında kalır.
"""
import math

import pytest

import test_kneel_handoff as kh
import puppet2d as pp


# ---- yardımcılar -------------------------------------------------------

def _make_des(height, age):
    return kh.design(height, age)


def _sitting_pose(des, fraction=1.0):
    """'fraction' oranında tam oturuş: z = -fraction * sit_drop_max."""
    max_drop = pp.SIT_DROP_MAX_K * des["height"] * pp.LEG_K[des["class"]]
    pose = dict(
        aL=[0.0, 0.0], aR=[0.0, 0.0],
        head=[0.0, 0.0, 0.0],
        lL=0.0, lR=0.0,
        x=0.0, z=-fraction * max_drop,
        yaw=0.0, lean=0.0, sq=1.0,
    )
    return pose


def _apply_fix(des, pose, ppm=200.0):
    """draw_character'ın H31b bloğunu kopyalar; birimin doğruluğunu test eder."""
    sit = pp.sit_drop(des, pose) * ppm
    Hh = des["height"] * ppm
    if sit > 0.0 and pp.view_of(pose) != "side" and pp.crouch_of(des, pose) == 0.0:
        sw = pp.sit_weight(sit, Hh)
        for s in "LR":
            pp.keep_hand_off_feet(des, pose, s, sw)


def _hand_min_h(des, pose):
    return min(pp.hand_offset(des, pose, s)[1] for s in "LR")


THRESHOLD_K = pp.CROUCH_HAND_H_K     # 0.17 — keep_hand_off_feet'in hedefi


# ---- pozitif testler ----------------------------------------------------

@pytest.mark.parametrize("height,age", [(0.75, 4), (0.95, 7)])
def test_sitting_hand_clears_shoe_top(height, age):
    """H31b: Tam oturuşta el yüksekliği CROUCH_HAND_H_K * boy eşiğini geçmeli."""
    des = _make_des(height, age)
    pose = _sitting_pose(des, fraction=1.0)
    _apply_fix(des, pose)
    min_h = _hand_min_h(des, pose)
    threshold = THRESHOLD_K * des["height"]
    assert min_h >= threshold - 1e-9, (
        f"{des['class']} ({height}m): el yüksekliği {min_h:.4f} m, eşik {threshold:.4f} m"
    )


def test_standing_pose_not_affected():
    """H31b: Ayakta duran karakterde fix uygulanmaz (z=0, sit_drop=0)."""
    des = _make_des(0.75, 4)
    pose = _sitting_pose(des, fraction=0.0)   # z=0 → oturuş yok
    before_L = list(pose["aL"]); before_R = list(pose["aR"])
    _apply_fix(des, pose)
    assert pose["aL"] == before_L and pose["aR"] == before_R, \
        "Ayakta durma kolları değişmemeli"


def test_object_holding_arm_not_disturbed():
    """H31b: Nesne tutan kol (high aL) oturuş sırasında düzeltme tarafından indirilmez."""
    des = _make_des(0.95, 7)
    # aL yüksekte (nesne tutuş): [0.0, 2.0]; aR normal sarkan
    pose = _sitting_pose(des, fraction=1.0)
    pose["aL"] = [0.0, 2.0]   # yüksek → keep_hand_off_feet dokunmaz (zaten hedefin üstünde)
    before_aL = list(pose["aL"])
    _apply_fix(des, pose)
    assert pose["aL"] == before_aL, \
        f"Nesne tutan sol kol düzeltilmemeli; önceki={before_aL}, sonraki={pose['aL']}"
    # Sağ kol (sarkan) ise düzelmiş olmalı
    assert pp.hand_offset(des, pose, "R")[1] >= THRESHOLD_K * des["height"] - 1e-9, \
        "Sarkan sağ kol eşiğin üstüne çıkmış olmalı"


def test_half_sit_weight_is_partial():
    """H31b: Oturuş yarı dolduğunda ağırlık 1'den küçük, el tam eşiğe ulaşmayabilir ama yükselir."""
    des = _make_des(0.75, 4)
    pose_full = _sitting_pose(des, fraction=1.0)
    pose_half = _sitting_pose(des, fraction=0.5)
    # El yüksekliği: düzeltme olmadan her ikisi de düşük
    h_before_half = _hand_min_h(des, _sitting_pose(des, fraction=0.5))
    _apply_fix(des, pose_half)
    h_after_half = _hand_min_h(des, pose_half)
    _apply_fix(des, pose_full)
    h_after_full = _hand_min_h(des, pose_full)
    assert h_after_half > h_before_half, "Yarı oturuşta el yükselmeli"
    # Tam oturuş tam eşiğe ulaşır, yarı oturuş en fazından az veya eşit
    assert h_after_half <= h_after_full + 1e-9


def test_crouch_only_not_double_applied():
    """H31b: Çömelme varken oturuş yoksa H31b kodu çalışmaz (render2d.py zaten çömelmeyi işler)."""
    des = _make_des(0.95, 7)
    pose = dict(
        aL=[0.0, 0.0], aR=[0.0, 0.0],
        head=[0.0, 0.0, 0.0],
        lL=0.0, lR=0.0,
        x=0.0, z=0.0,            # oturuş yok
        yaw=0.0, lean=0.0, sq=1.0,
        crouch=0.4,               # çömelme var
    )
    before_L = list(pose["aL"]); before_R = list(pose["aR"])
    _apply_fix(des, pose)         # crouch_of > 0 → daldan çıkmaz
    assert pose["aL"] == before_L and pose["aR"] == before_R, \
        "Yalnız çömelme durumunda H31b bloğu çalışmamalı (render2d'e bırakılmış)"


# ---- negatif (bilerek bozma) test -------------------------------------

@pytest.mark.parametrize("height,age", [(0.75, 4), (0.95, 7)])
def test_without_fix_hand_reaches_shoe_level(height, age):
    """Bilerek bozma: keep_hand_off_feet'i devre dışı bırakınca el eşiğin altına iner."""
    des = _make_des(height, age)
    pose = _sitting_pose(des, fraction=1.0)
    # Fix uygulanmaz — el başlangıç konumunda kalır
    min_h = _hand_min_h(des, pose)
    threshold = THRESHOLD_K * des["height"]
    assert min_h < threshold, (
        f"Bilerek bozma: düzeltme olmadan el {min_h:.4f} m, eşik {threshold:.4f} m — el zaten eşiğin üstünde?"
    )
