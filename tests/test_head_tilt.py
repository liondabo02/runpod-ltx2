"""Senaryodaki 'başını yana eğer' notu filme yansır (ANI-14b): saç, göz, kaş, ağız ve başlık TEK parça olarak döner. Ölçü çizilen
pikselden: iki gözün merkezini birleştiren doğrunun açısı. İki sentetik proje (farklı boy ve dil). Model çağrısı yok."""
import math

import pytest
from PIL import ImageChops

import test_acting_notes as ta                # noqa: F401  (sys.path ayarı + sentetik proje kurucu)
import acting_notes as an
import face_visibility as fv
import puppet2d as pp
import render2d as r2

NEUTRAL = {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": 0.0, "brow": 0.0, "pulse": 0.0}
VIEWS = [v for v in fv.VIEWS if not v[0].startswith("side")]
DESIGNS = [pp.designs_for({"characters": [{"id": f"c{i}", "name": "C", "age": age}]}, "/yok")[f"c{i}"]
           for i, age in enumerate((2, 6, 40, 70))]


def centroid(mask, x_lo, x_hi):
    px = mask.load()
    pts = [(x, y) for y in range(mask.height) for x in range(max(0, x_lo), min(mask.width, x_hi)) if px[x, y]]
    assert len(pts) > 30, "öğe maskesi boş"
    return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)


def eye_line_deg(des, pose, item="eyes"):
    """Çizilen karede iki gözün (ya da kaşın) merkezlerini birleştiren doğrunun açısı (derece; artı: ekranda saat yönü)."""
    bare = dict(des, hair_style="bald", accessory="none")
    mask = fv._changed(fv.render(bare, pose, NEUTRAL), fv.render(bare, pose, dict(NEUTRAL, hide=(item,))))
    box = mask.getbbox()
    mid = (box[0] + box[2]) // 2
    left, right = centroid(mask, box[0], mid), centroid(mask, mid, box[2])
    return math.degrees(math.atan2(right[1] - left[1], right[0] - left[0]))


@pytest.mark.parametrize("des", DESIGNS, ids=[d["class"] for d in DESIGNS])
@pytest.mark.parametrize("item", ["eyes", "brows"])
def test_face_features_turn_with_the_tilted_head(des, item):
    upright = fv.pose("front", 0.0, 0.0)
    want = math.degrees(pp.HEAD_ROLL_MAX)
    assert want >= 10, "eğim karede okunacak kadar büyük olmalı"
    base = eye_line_deg(des, upright, item)
    for sign in (1.0, -1.0):
        got = eye_line_deg(des, dict(upright, roll=sign), item) - base
        assert abs(got - sign * want) < 2.5, (item, sign, got)


def test_the_whole_head_turns_as_one_piece_and_the_body_stays():
    for des in DESIGNS:
        des = dict(des, hair_style="bob", accessory="glasses")
        upright, tilted = fv.pose("front", 0.0, 0.0), dict(fv.pose("front", 0.0, 0.0), roll=1.0)
        a, b = fv.render(des, upright, NEUTRAL), fv.render(des, tilted, NEUTRAL)
        cx, ch, rx, ry = pp.face_ellipse(des, upright)
        ppm = fv.PPM_PX / des["height"]
        scr = lambda dx, h: (fv.SIZE[0] / 2 + dx * ppm, fv.SIZE[1] - 30 - h * ppm)
        sway = math.sin(des["age"]) * des["height"] * 0.004                       # t=0 gövde salınımı (çizimde var, ölçü elipsinde yok)
        pivot = scr(cx + sway, ch - pp.HEAD_PIVOT_K * 2 * ry / 1.04)
        back = b.rotate(math.degrees(pp.HEAD_ROLL_MAX), center=pivot)          # PIL artı açı = saat yönünün tersi
        x, y = scr(cx, ch)
        face_box = tuple(int(v) for v in (x - 0.7 * rx * ppm, y - 0.7 * ry * ppm, x + 0.7 * rx * ppm, y + 0.6 * ry * ppm))
        share = lambda i, j: fv._changed(i.crop(face_box), j.crop(face_box)).histogram()[255] / ((face_box[2] - face_box[0]) * (face_box[3] - face_box[1]))
        assert share(a, b) > 0.15, "eğim yüzde görünmüyor"
        assert share(a, back) < min(0.07, share(a, b) / 8), ("geri döndürülen eğik yüz dik yüzle örtüşmeli (öğeler başla birlikte döndü)", share(a, back))
        feet = (0, fv.SIZE[1] - 90, fv.SIZE[0], fv.SIZE[1])
        assert ImageChops.difference(a.crop(feet), b.crop(feet)).getbbox() is None


def test_face_ellipse_follows_the_drawn_head():
    for des in DESIGNS:
        upright, tilted = fv.pose("front", 0.0, 0.0), dict(fv.pose("front", 0.0, 0.0), roll=1.0)
        a, b = pp.face_ellipse(des, upright), pp.face_ellipse(des, tilted)
        assert b[0] - a[0] > 0.15 * a[3] * pp.HEAD_ROLL_MAX and b[1] < a[1], "saat yönünde eğilen başın merkezi sağa ve biraz aşağı gelir"


@pytest.mark.parametrize("view", VIEWS, ids=[v[0] for v in VIEWS])
def test_tilted_face_stays_readable(view):
    """Yüz okunurluğu kapısının eşikleri eğik başta da tutar (eşik değişmedi)."""
    for des in DESIGNS:
        for emotion in ("neutral", "surprise", "sad", "angry"):
            for roll in (1.0, -1.0):
                p = dict(fv.pose(*view), roll=roll)
                st = dict(NEUTRAL, emotion=emotion)
                bare = dict(des, hair_style="bald", accessory="none")
                ref, real = fv.render(bare, p, st), fv.render(des, p, st)
                for item, floor in fv.MIN_VISIBLE.items():
                    gone = dict(st, hide=(item,))
                    mask = fv._changed(ref, fv.render(bare, p, gone))
                    seen = fv._changed(real, fv.render(des, p, gone))
                    n = mask.histogram()[255]
                    assert n >= fv.MIN_MASK_PX
                    ratio = ImageChops.darker(mask, seen).histogram()[255] / n
                    assert ratio >= floor - 0.02, (des["class"], emotion, roll, item, ratio)


def test_profile_draws_no_roll():
    for des in DESIGNS:
        side = dict(fv.pose("side_r", 0.9, 0.0))
        assert pp.head_roll(dict(side, roll=1.0)) == 0.0
        assert ImageChops.difference(fv.render(des, side, NEUTRAL), fv.render(des, dict(side, roll=1.0), NEUTRAL)).getbbox() is None


@pytest.mark.parametrize("project,note", [("yetiskin_cocuk", "Mira başını yana eğer."), ("iki_kucuk", "Bo tilts her head.")])
def test_the_script_note_tilts_the_drawn_head_in_the_film(tmp_path, project, note):
    ids, heights = ta.PROJECTS[project]
    plan, des = ta.build(tmp_path / "n", note, ids, heights)
    assert not plan["beats"][0].get("acting_unmatched"), plan["beats"][0]["acting_unmatched"]
    plain, _ = ta.build(tmp_path / "p", None, ids, heights)
    pose = ta.pose_of(plan, des, ids[0], 4.0)
    assert pose["roll"] == pytest.approx(1.0) and "roll" not in ta.pose_of(plain, des, ids[0], 4.0)
    assert "roll" not in ta.pose_of(plan, des, ids[1], 4.0)                       # notta adı olmayan oyuncu eğilmez
    assert r2.hidden_acting(plan, des) == []


def test_the_tilt_slides_between_phases_without_popping(tmp_path):
    plan, des = ta.build(tmp_path, "Mira gülümser, sonra başını yana eğer.")
    ts = [k / 24 for k in range(int(8 * 24) - 1)]
    rolls = [ta.pose_of(plan, des, "mira", t).get("roll", 0.0) for t in ts]
    assert rolls[0] == 0.0 and rolls[-1] == pytest.approx(1.0)
    assert max(abs(b - a) for a, b in zip(rolls, rolls[1:])) < 0.2, "eğim tek karede atlıyor"
    import readability as rd
    assert not rd.pose_jump_problems(rd.pose_jumps(plan, des))


def test_a_tilt_that_profile_hides_is_reported_not_counted_silently(tmp_path, monkeypatch):
    plan, des = ta.build(tmp_path, "Mira başını yana eğer.")
    monkeypatch.setattr(r2, "side_view_at", lambda *a, **k: True)                  # oyuncu vuruş boyunca profil
    hidden = r2.hidden_acting(plan, des)
    assert [(c, w) for _i, c, w in hidden] == [("mira", an.SIDE_HIDDEN)]
    rep = an.report(plan, hidden)
    assert rep["unmatched"] == 1 and rep["beats"][0]["unmatched"][0]["why"] == an.SIDE_HIDDEN
