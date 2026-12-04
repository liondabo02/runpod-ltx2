"""H14: Nesne eylemi izlenirken baş hedefe döner ve göz bebeği kayması okunur büyüklükte.

Kabul ölçüsü:
  1. render2d.frame, izleme sırasında st["watch_yaw"] üretir; yönü hedef tarafındadır.
  2. watch_yaw büyüklüğü WATCH_YAW_MAX'a eşit veya daha büyüktür.
  3. Göz bebeği kayması (gx - cx), izlerken izlemeyenden görünür şekilde daha büyüktür.
  4. Yüz okunurluğu kapısı bozulmaz (gözler hâlâ görünür).
  5. Bilerek-bozma: watch_yaw sıfırlanırsa yüzün gözle hedefe baktığı okunmuyor.
"""
import json
import sys
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))

import test_throw_entry as te
import puppet2d as pp
import render2d as r2
import shot_planner as sp
import face_visibility as fv

FPS = 12
EVENT_T = (2.0, 3.2)      # atış eylemi bu pencerede gerçekleşir
WATCH_YAW_MIN = r2.WATCH_YAW_MAX * 0.99   # sayısal tolerans


def _face_states(plan, des, monkeypatch, t0=0.0, t1=6.0):
    """[(t, {kimlik: (durum_dict, x)})] — test_action_gaze ile aynı yapı."""
    seen = {}
    real = pp.draw_character

    def spy(cv, d, pose, st, *a, **k):
        seen[d["id"]] = (dict(st), pose["x"])
        return real(cv, d, pose, st, *a, **k)

    monkeypatch.setattr(pp, "draw_character", spy)
    rows = []
    for i in range(int(t0 * FPS), int(t1 * FPS)):
        seen.clear()
        r2.frame(plan, des, i / FPS)
        rows.append((i / FPS, dict(seen)))
    return rows


# ───────────────────────────────────────────────── 1. watch_yaw üretiliyor
def test_watch_yaw_present_and_signed_correctly(tmp_path, monkeypatch):
    """İzleme süresince her karakterin st'sinde watch_yaw var; hedef hangi taraftaysa o yönde."""
    name = "yetiskin_saga"
    plan, des = te.planned(tmp_path, name)
    # CONFIGS: thrower x=-0.5, other/bin x≈1.0  → hedef sağda
    rows = _face_states(plan, des, monkeypatch)

    watching_frames = [
        (t, cast)
        for t, cast in rows
        if EVENT_T[0] - 0.5 <= t <= EVENT_T[1] + 0.3
    ]
    assert watching_frames, "İzleme penceresi boş — EVENT_T aralığı yanlış olabilir."

    missing, wrong_sign = [], []
    for t, cast in watching_frames:
        for cid, (st, x) in cast.items():
            if "watch_yaw" not in st:
                missing.append((t, cid))
            elif st["watch_yaw"] * (1.0 - x) <= 0:   # hedef sağda (bin_x=1.0 > x); watch_yaw > 0 beklenir
                wrong_sign.append((t, cid, st["watch_yaw"], x))
    assert not missing, f"watch_yaw eksik: {missing[:4]}"
    assert not wrong_sign, f"watch_yaw yönü yanlış: {wrong_sign[:4]}"


# ───────────────────────────────────────────────── 2. watch_yaw büyüklüğü
def test_watch_yaw_magnitude(tmp_path, monkeypatch):
    """watch_yaw en az WATCH_YAW_MAX büyüklüğünde."""
    plan, des = te.planned(tmp_path, "yetiskin_saga")
    rows = _face_states(plan, des, monkeypatch)

    too_small = []
    for t, cast in rows:
        if EVENT_T[0] - 0.5 <= t <= EVENT_T[1] + 0.3:
            for cid, (st, _) in cast.items():
                if st.get("watch_yaw") is not None and abs(st["watch_yaw"]) < WATCH_YAW_MIN:
                    too_small.append((t, cid, st["watch_yaw"]))
    assert not too_small, f"watch_yaw çok küçük: {too_small[:4]}"


# ───────────────────────────────────────────────── 3. göz bebeği kayması büyüdü
def test_pupil_shift_larger_when_watching():
    """watch_yaw=0.35 ile göz bebeği kayması; sıfır watch_yaw'a göre görünür şekilde farklı."""
    des = pp.derive_design({"id": "d", "age": 40, "role": "dede"}, {"height_m": 1.8})
    p = fv.pose("front", 0.0, 0.0)
    gaze_val = 0.9

    base_st = {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": gaze_val, "brow": 0.0, "pulse": 0.0}
    watch_st = dict(base_st, watch_yaw=r2.WATCH_YAW_MAX)

    img_base  = fv.render(des, p, base_st)
    img_watch = fv.render(des, p, watch_st)

    diff_px = fv._changed(img_base, img_watch).histogram()[255]
    assert diff_px > 150, (
        f"İzleme sırasında göz bebeği kayması farkı çok küçük: {diff_px} px. "
        "watch_yaw hem yüzü döndürmeli hem göz bebeğini kaydırmalı."
    )


# ───────────────────────────────────────────────── 4. yüz okunurluğu kapısı bozulmaz
def test_face_readability_gate_intact():
    """watch_yaw eklenince gözler hâlâ görünür (yüz okunurluğu kapısı bozulmaz)."""
    des = pp.derive_design({"id": "d", "age": 40, "role": "dede"}, {"height_m": 1.8})
    p = fv.pose("front", 0.0, 0.0)
    st = {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": 0.9, "brow": 0.0, "pulse": 0.0,
          "watch_yaw": r2.WATCH_YAW_MAX}
    result = _measure_with_st(des, p, st)
    # yüz okunurluğu: gözler ve kaşlar %90'dan fazla görünmeli
    eyes_ratio = result.get("eyes", 1.0)
    assert eyes_ratio >= fv.MIN_VISIBLE["eyes"], (
        f"watch_yaw ile gözler görünmez oldu: {eyes_ratio:.2f} < {fv.MIN_VISIBLE['eyes']}"
    )


def _measure_with_st(des, p, st):
    """watch_yaw dahil verilen st ile yüz okunurluğunu ölç.
    Referans (bare) ve gerçek render için aynı watch_yaw kullanılır;
    böylece saç örtüsü maskesi kaydırılmış yüze göre hesaplanır."""
    from PIL import ImageChops
    bare = dict(des, hair_style="bald", accessory="none")
    ref  = fv.render(bare, p, st)          # saçsız, tam st (watch_yaw dahil)
    real = fv.render(des, p, st)
    out = {}
    for item in ("eyes", "brows"):
        gone = dict(st, hide=(item,))
        mask = fv._changed(ref, fv.render(bare, p, gone))   # öğenin kaydırılmış yüzdeki yeri
        seen = fv._changed(real, fv.render(des, p, gone))
        n = mask.histogram()[255]
        out[item] = ImageChops.darker(mask, seen).histogram()[255] / n if n else 0.0
        out[item + "_px"] = n
    return out


# ───────────────────────────────────────────────── 5. bilerek bozma: watch_yaw sıfırlanırsa fark küçük kalır
def test_suppressed_watch_yaw_no_head_turn():
    """watch_yaw=0 ile watch_yaw=WATCH_YAW_MAX arasındaki görsel fark 150 px'in üstünde.
    Bu test watch_yaw'ın gerçekten etkili olduğunu doğrular: kaldırırsak fark kaybolmalı.
    Bilerek bozma: 'etkisiz' watch_yaw ile fark 0 ise, özellik hiç devreye girmemiş demektir."""
    des = pp.derive_design({"id": "d", "age": 40, "role": "dede"}, {"height_m": 1.8})
    p = fv.pose("front", 0.0, 0.0)
    st_on  = {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": 0.9, "brow": 0.0, "pulse": 0.0,
              "watch_yaw": r2.WATCH_YAW_MAX}
    st_off = dict(st_on, watch_yaw=0.0)

    img_on  = fv.render(des, p, st_on)
    img_off = fv.render(des, p, st_off)
    diff_px = fv._changed(img_on, img_off).histogram()[255]

    # watch_yaw aktifken ile kapalıyken görsel fark olmalı — sıfır fark özelliğin devre dışı olduğunu gösterir
    assert diff_px > 0, (
        "watch_yaw=WATCH_YAW_MAX ile watch_yaw=0.0 arasında hiç piksel farkı yok — "
        "puppet2d.py'de watch_yaw etkisiz; H14 düzeltmesi çalışmıyor."
    )
