"""C3a: Uzun nesneler göğüs tutuşunda yüzü kapatmasın.

Görev: Şapka, balon, kürek devirinin okunabilirliği.
Ek: Uzun nesneler (mikrofon ayağı, balon, uçurtma, uzun çiçek) göğüs tutuşunda
yüzün önünden geçebilir; yüzden kaçınma kuralı yalnız kısa nesnede yeterli.

Bu test dosyası:
  1. _chest_hold_works() fonksiyonunun uzun nesneleri doğru biçimde reddettiğini doğrular.
  2. Kısa nesnelerin (şişe, şapka) yetişkinde göğüs tutuşunda sorun çıkarmadığını doğrular.
  3. Çizilen nesne yüksekliğini (props2d.extent) tutularak hesaplanan boyutla karşılaştırır.
"""
import os, sys, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import render2d
import puppet2d as pp
import props2d
import object_state

# ─── Yardımcı ─────────────────────────────────────────────────────────────────

def _adult_des():
    return {"height": 1.80, "class": "adult", "face_w": 1.0}

def _child_des():
    return {"height": 0.85, "class": "child", "face_w": 1.0}

def _pose():
    return {"x": 0.0, "z": 0.0, "yaw": 0.0, "lean": 0.0, "sq": 1.0, "head": [0, 0, 0]}

def _chest_params(des, pose, hand="R"):
    """Göğüs tutuşu için tx_ ve shh_ değerlerini üret (render2d mantığıyla)."""
    shx_, shh_ = pp.shoulder_offset(des, pose, hand)
    arm = des["height"] * 0.27
    dn = 1.0 if hand == "R" else -1.0
    tx_ = shx_ + dn * 0.12 * arm
    return tx_, shh_


# ─── _chest_hold_works: uzun nesneler False döner ─────────────────────────────

def test_balloon_chest_hold_blocked_adult():
    """Yetişkinde balon tutulursa göğüs tutuşu engellenmeli (balon ~59 cm uzanır)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "balloon", 0.55)
    assert not result, "Yetişkinde balon: göğüs tutuşu yüzü kapatır, False bekleniyor"


def test_kite_chest_hold_blocked_adult():
    """Yetişkinde uçurtma tutulursa göğüs tutuşu engellenmeli (uçurtma ~79 cm uzanır)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "kite", 0.55)
    assert not result, "Yetişkinde uçurtma: göğüs tutuşu yüzü kapatır, False bekleniyor"


def test_mic_chest_hold_blocked_adult():
    """Yetişkinde mikrofon ayağı tutulursa göğüs tutuşu engellenmeli (~54 cm uzanır)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "mic", 0.55)
    assert not result, "Yetişkinde mikrofon: göğüs tutuşu yüzü kapatır, False bekleniyor"


def test_balloon_chest_hold_blocked_child():
    """Çocukta balon tutulursa göğüs tutuşu engellenmeli."""
    des = _child_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "balloon", 0.55)
    assert not result, "Çocukta balon: göğüs tutuşu yüzü kapatır, False bekleniyor"


def test_kite_chest_hold_blocked_child():
    """Çocukta uçurtma tutulursa göğüs tutuşu engellenmeli."""
    des = _child_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "kite", 0.55)
    assert not result, "Çocukta uçurtma: göğüs tutuşu yüzü kapatır, False bekleniyor"


# ─── _chest_hold_works: kısa nesneler True döner ──────────────────────────────

def test_bottle_chest_hold_ok_adult():
    """Yetişkinde şişe tutulursa göğüs tutuşu çalışmalı (~20 cm uzanır)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "bottle", 0.55)
    assert result, "Yetişkinde şişe: göğüs tutuşu çalışır, True bekleniyor"


def test_hat_chest_hold_ok_adult():
    """Yetişkinde şapka tutulursa göğüs tutuşu çalışmalı (~13 cm uzanır)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "hat", 0.55)
    assert result, "Yetişkinde şapka: göğüs tutuşu çalışır, True bekleniyor"


def test_flower_chest_hold_ok_adult():
    """Yetişkinde çiçek tutulursa göğüs tutuşu çalışmalı (~2 cm uzanır — kısa nesne)."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "flower", 0.55)
    assert result, "Yetişkinde çiçek: göğüs tutuşu çalışır, True bekleniyor"


def test_hat_chest_hold_ok_child():
    """Çocukta şapka tutulursa göğüs tutuşu çalışmalı."""
    des = _child_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    result = render2d._chest_hold_works(des, pose, tx_, shh_, "hat", 0.55)
    assert result, "Çocukta şapka: göğüs tutuşu çalışır, True bekleniyor"


# ─── Çizilen nesne yüksekliği: uzun nesneler yeterince uzun ───────────────────

def test_long_props_extend_above_grip():
    """Uzun nesneler grip noktasının üstüne yeterince uzanır (en az 40 cm, scale=0.55)."""
    long_props = ["balloon", "kite", "mic"]
    for prop in long_props:
        below, above, half = props2d.extent(prop, 0.55)
        grip = object_state.grip_of(prop, 0.55)
        extend = above - grip
        assert extend >= 0.40, (
            f"{prop}: grip üstüne uzanma {extend:.3f} m < 0.40 m "
            f"(above={above:.3f}, grip={grip:.3f})"
        )


def test_short_props_dont_extend_much():
    """Kısa nesneler grip noktasının üstüne 25 cm'den fazla uzanmaz (scale=0.55)."""
    short_props = ["hat", "flower"]
    for prop in short_props:
        below, above, half = props2d.extent(prop, 0.55)
        grip = object_state.grip_of(prop, 0.55)
        extend = max(0.0, above - grip)
        assert extend < 0.25, (
            f"{prop}: grip üstüne uzanma {extend:.3f} m >= 0.25 m "
            f"(beklenmedik uzun nesne davranışı)"
        )


# ─── floor_h hesabı: taban sınırı mantığı ─────────────────────────────────────

def test_floor_limit_constant():
    """CHEST_HOLD_FLOOR_K sabiti 0.90 olmalı (el omuz hizasının 90% altına inemez)."""
    assert render2d.CHEST_HOLD_FLOOR_K == 0.90, (
        f"CHEST_HOLD_FLOOR_K={render2d.CHEST_HOLD_FLOOR_K} != 0.90"
    )


def test_balloon_exceeds_floor_at_face():
    """Yetişkinde balon: taban sınırında tutulsa bile nesne yüzü aşar."""
    des = _adult_des(); pose = _pose()
    tx_, shh_ = _chest_params(des, pose)
    arm = des["height"] * 0.27
    floor_h = shh_ - render2d.CHEST_HOLD_FLOOR_K * arm
    below, above, half = props2d.extent("balloon", 0.55)
    grip = object_state.grip_of("balloon", 0.55)
    top_at_floor = floor_h + max(0.0, above - grip)
    lim = pp.below_face(des, pose, tx_ - half, tx_ + half)
    assert lim is not None, "Balon x-aralığı yüzle çakışmalı"
    assert top_at_floor > lim, (
        f"Taban sınırında balon tepesi={top_at_floor:.3f} > lim={lim:.3f} olmalı"
    )
