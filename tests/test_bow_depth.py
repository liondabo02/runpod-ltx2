"""ANI-14c: önden bakışta "öne eğilme" yalnız baş alçalması olarak değil derinlik olarak okunur (gövde kısalır, omuz genişler, yaklaşan baş
büyür); kalça ve ayaklar yerinde kalır; el/omuz ölçüleri, yüz elipsi ve yakın plan kadrajı çizilen eğik gövdeyi okur. Sentetik oyuncular."""
import pytest
from PIL import ImageChops

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import acting_notes as an
import pose_blend
import puppet2d as pp
import render2d as r2
from test_acting_notes import PROJECTS, build, changed_share, pose_of

BODIES = [(1, 0.75), (3, 0.95), (6, 1.1), (40, 1.9)]
PPM_PX = 500.0
FX, FY = 640, 650.0


def body(age, height):
    des = pp.derive_design({"id": "x", "age": age}, {"height_m": height})
    des.update(shirt=(10, 200, 40), lower_color=(200, 20, 200), shorts=(200, 20, 200), accent=(250, 240, 10), skin=(240, 200, 170),
               hair=(90, 60, 30), accessory="none", lowerwear="pants")
    return des


def noted(cue, yaw=0.0, view="front"):
    base = pp._standing(0.0)
    base.update(head=[0.0, 0.0, 0.0], aL=[0.0, 0.25], aR=[0.0, -0.25], lL=0.0, lR=0.0, view=view, yaw=yaw)
    if not cue:
        return base
    row = an.parse("Su " + cue + ".", ["su"], {"su": "Su"})["actors"]["su"]
    return an.apply_body(base, an.state({"t_start": 0, "t_end": 8, "acting": {"su": row}}, "su", 3.0))


def draw(des, pose, hide=()):
    cv = pp.Cv(ss=1)
    st = {"mouth": "X", "blink": 0, "emotion": "neutral", "gaze": 0.0, "brow": 0.0, "hide": ("shadow",) + tuple(hide)}
    pp.draw_character(cv, des, pose, st, FX, FY, PPM_PX / des["height"], 0.0)
    return cv.done().convert("RGB")


def colour_box(img, colour, tol=8):
    """Verilen renge boyalı piksellerin kutusu (x0, y0, x1, y1) ve sayısı."""
    diff = ImageChops.difference(img, _flat(img, colour))
    r, g, b = diff.split()
    mask = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: 255 if v <= tol else 0)
    return mask.getbbox(), mask.histogram()[255]


def _flat(img, colour):
    from PIL import Image
    return Image.new("RGB", img.size, colour)


def skin_width(des, pose, img):
    """Çizilen başın ten renginde genişliği (yüz + kulak); yalnız çenenin üstündeki satırlar (eller girmez)."""
    cut = FY - (pp.chin_height(des, pose) / des["height"] + 0.10) * PPM_PX
    box, _n = colour_box(img.crop((0, 0, 1280, int(cut))), des["skin"])
    return box[2] - box[0]


@pytest.mark.parametrize("age,height", BODIES)
def test_leaning_in_reads_as_depth_not_as_a_lowered_head(age, height):
    des = body(age, height)
    poses = [noted(c) for c in (None, "başını eğer", "öne eğilir")]
    still, down, lean = (draw(des, p) for p in poses)
    w_still, w_down, w_lean = (skin_width(des, p, i) for p, i in zip(poses, (still, down, lean)))
    assert w_down == pytest.approx(w_still, abs=3)                                        # baş eğmek başı büyütmez
    assert w_lean >= w_still * 1.07                                                       # yaklaşan baş büyür
    shirt_top = {k: colour_box(v, des["shirt"])[0] for k, v in (("still", still), ("lean", lean))}
    assert shirt_top["lean"][2] - shirt_top["lean"][0] > (shirt_top["still"][2] - shirt_top["still"][0]) * 1.03    # omuz genişler
    assert changed_share(down, lean) > 0.30


@pytest.mark.parametrize("age,height", BODIES)
@pytest.mark.parametrize("yaw", [0.0, 0.5])
def test_hips_and_feet_stay_and_measures_read_the_drawn_body(age, height, yaw):
    des = body(age, height)
    lean = noted("öne eğilir", yaw)
    flat = {k: v for k, v in lean.items() if k != "bow"}                                   # aynı poz, yalnız derinlik ipucu yok
    below_hip = (FX - 70, int(FY - PPM_PX * pp.LEG_K[des["class"]] * 0.55), FX + 70, 720)
    legs = lambda p: draw(des, dict(p, aL=[0.0, 1.4], aR=[0.0, -1.4])).crop(below_hip)     # kollar yana: bacak bandına girmesin
    assert ImageChops.difference(legs(flat), legs(lean)).getbbox() is None
    for side in "LR":
        (sx0, sh0), (sx1, sh1) = (pp.shoulder_offset(des, p, side) for p in (flat, lean))
        assert sh1 < sh0 - 0.02 * height and abs(sx1) > abs(sx0) * 1.08
        assert pp.hand_offset(des, lean, side)[1] < pp.hand_offset(des, flat, side)[1]
    if yaw == 0.0:
        moved = (pp.chin_height(des, flat) - pp.chin_height(des, lean)) * PPM_PX / height
        assert pp.bow_sink(des, lean) * PPM_PX / height == pytest.approx(moved) and moved > 0.04 * PPM_PX
    assert pp.bow_sink(des, flat) == 0.0
    assert pp.chin_height(des, lean) > r2.hip_height(des)                                  # eğik baş kalçanın altına inmez


def test_profile_keeps_its_own_lean_and_unnoted_poses_have_no_bow():
    des = body(6, 1.1)
    side = noted("öne eğilir", 1.0, "side")
    assert pp.bow_of(side) == 0.0
    assert ImageChops.difference(draw(des, side), draw(des, {k: v for k, v in side.items() if k != "bow"})).getbbox() is None
    for cue in (None, "omuzları düşer", "başını eğer", "dikleşir", "geri çekilir"):
        assert "bow" not in noted(cue), cue


def test_bow_glides_between_poses_and_phases():
    flat, lean = noted(None), noted("öne eğilir")
    assert 0.0 < pose_blend.blend(flat, lean, 0.5, 1.1)["bow"] < 1.0
    assert 0.0 < pose_blend.blend(lean, flat, 0.5, 1.1)["bow"] < 1.0
    row = an.parse("Su dikleşir, sonra öne eğilir.", ["su"], {"su": "Su"})["actors"]["su"]
    beat = {"t_start": 0, "t_end": 8, "acting": {"su": row}}
    bows = [an.state(beat, "su", k / 24.0)["bow"] for k in range(192)]
    assert bows[0] == 0.0 and bows[-1] == 1.0 and max(b - a for a, b in zip(bows, bows[1:])) < 0.2


@pytest.mark.parametrize("project", sorted(PROJECTS))
def test_a_close_framing_never_cuts_the_lowered_chin(tmp_path, project):
    ids, hs = PROJECTS[project]
    plan, des = build(tmp_path, f"{ids[0].title()} öne eğilir.", ids, hs, camera="yakın")
    pose = pose_of(plan, des, ids[0], 3.0)
    assert pose["bow"] == 1.0
    needs = r2.shot_needs(plan, des, ids[0], [(plan["beats"][0], 2.0, 4.0)])
    assert needs["chin"] == pytest.approx(pp.chin_height(des[ids[0]], pose), abs=0.03)
    for zoom, cy in ((2.4, 0.9 * hs[0]), (3.2, 0.8 * hs[0])):
        cy2, z2, _mode = r2.crop_safe_framing(cy, zoom, des[ids[0]], 220.0, needs)
        assert cy2 - (pp.H / 2) / (220.0 * z2) <= needs["chin"] + 1e-6


def test_dropping_the_depth_cue_is_caught(monkeypatch):
    """Bilerek bozma: derinlik ipucu kapatılınca (eski çizim) öne eğilen baş büyümez."""
    des = body(40, 1.9)
    monkeypatch.setattr(pp, "bow_of", lambda pose: 0.0)
    w = lambda p: skin_width(des, p, draw(des, p))
    assert w(noted("öne eğilir")) < w(noted(None)) * 1.03


@pytest.mark.parametrize("age,height", BODIES)
def test_the_face_ellipse_matches_the_drawn_head_when_bowed(age, height):
    des = body(age, height)
    ppm = PPM_PX / height
    for pose in (noted(None), noted("öne eğilir")):
        cx, cy, rx, ry = pp.face_ellipse(des, pose)
        img = draw(des, pose, hide=("mouth", "nose", "eyes", "brows"))
        strip = img.crop((int(FX - rx * ppm * 0.3), 0, int(FX + rx * ppm * 0.3), int(FY - PPM_PX * 0.2)))
        boxes = [colour_box(strip, c)[0] for c in (des["skin"], pp.shade(des["skin"], 0.86))]       # yüz iki tonlu boyanır
        chin = max(b[3] for b in boxes if b)
        assert chin == pytest.approx(FY - (cy - ry) * ppm, abs=0.035 * PPM_PX), (boxes, FY - (cy - ry) * ppm)
