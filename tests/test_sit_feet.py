"""Otur / kalk geçişinde ayak tek karede atlamaz (H27). Ölçü çizim geometrisinden (puppet2d.leg_lines); ayak kayması ölçüsü
(readability.foot_slides) oturma anlarını (z<0) da kapsar. Tamamen sentetik projeler (test_pose_jumps düzeni)."""
import math

import pytest

import test_pose_jumps as pj          # sys.path ayarı da buradan
import puppet2d as pp
import readability as rd
import render2d as r2

SCENES = {
    "otur": dict(kind="sit"),
    "otur_sonra_el_salla": dict(kind="sit", next_kind="wave"),
    "bekle_sonra_otur": dict(kind="idle", next_kind="sit"),
    "otururken_sasir": dict(kind="sit", react="surprise", hold="bottle"),
    "otur_iki_yetiskin": dict(kind="sit", next_kind="idle", heights=(1.9, 1.7)),
}
PPM = 100.0
HIP = {"infant": 0.30, "toddler": 0.28, "child": 0.25, "adult": 0.22}


def drawn_feet(des, pose):
    """Çizilen iki ayağın ekran noktası, boy oranı (ayak ortası = 0,0)."""
    Hh = des["height"] * PPM; cls = des["class"]
    leg_h, torso_h = Hh * pp.LEG_K[cls], Hh * pp.TORSO_K[cls]
    torso_w = Hh * HIP[cls] * des.get("build", 1.0) / max(0.7, pose.get("sq", 1.0)) ** 0.5
    jump = pose["z"] * PPM; sit = max(0.0, -pose["z"]) * PPM
    legs = pp.leg_lines(pose, pose["x"] * PPM, 0.0, Hh, leg_h, torso_h, torso_w, -jump - leg_h - sit, jump, sit)
    return {s: (legs[s][1][0] / Hh, legs[s][1][1] / Hh) for s in "LR"}, torso_w / Hh


def worst_step(plan, des, fps=48, kind_z=0.002):
    """Gövde yerdeyken (zıplamıyorken) ardışık iki örnek arasında çizilen ayağın en büyük adımı."""
    worst, prev = (0.0, None), {}
    for k in range(int(11.9 * fps)):
        for it in r2.poses_at(plan, des, k / fps):
            if it[0] != "a" or pp.view_of(it[2]) == "side":
                continue
            feet, _w = drawn_feet(it[1], it[2])
            for side, p in feet.items():
                old = prev.get((id(it[1]), side))
                if old and old[0] == k - 1 and max(it[2]["z"], old[2]) <= kind_z:
                    step = math.dist(p, old[1])
                    if step > worst[0]:
                        worst = (step, (round(k / fps, 3), side))
                prev[(id(it[1]), side)] = (k, p, it[2]["z"])
    return worst


@pytest.mark.parametrize("name", sorted(SCENES))
def test_no_single_frame_foot_hop_when_sitting_or_standing_up(tmp_path, name):
    plan, des = pj.build(tmp_path, **SCENES[name])[:2]
    step, where = worst_step(plan, des)
    assert step < 0.022, (step, where)          # eski çizimde oturuşun ilk karesinde 0,037-0,042


@pytest.mark.parametrize("name", sorted(SCENES))
def test_slide_measure_covers_sitting_and_finds_nothing(tmp_path, name):
    plan, des = pj.build(tmp_path, **SCENES[name])[:2]
    assert rd.foot_slides(plan, des) == []


@pytest.mark.parametrize("z", [-0.003, -0.02, -0.05, -0.12, -0.25])
@pytest.mark.parametrize("planted", [True, False])
def test_measured_foot_is_the_drawn_foot_while_sitting(z, planted):
    des = pp.derive_design({"id": "q", "age": 6}, {"height_m": 1.0})
    pose = {"x": 0.4, "z": z, "yaw": 0.0, "sq": 1.0, "lL": -0.8, "lR": -0.8}
    if planted:
        pose.update(fL=0.05, fR=-0.03, hL=0.0, hR=0.0)
    feet, torso_w = drawn_feet(des, pose)
    for side, sg in (("L", -1), ("R", 1)):
        x, _lift = rd.drawn_foot(des, pose, side)
        assert math.isclose(feet[side][0] - sg * torso_w * pp.HIP_HALF_K, x, abs_tol=1e-6), side


def test_a_small_downward_bob_does_not_move_the_feet():
    """Gülme / nefes: gövde birkaç milimetre alçalır. Eski çizim 1 px alçalmada ayakları oturuş yerine atıyordu."""
    des = pp.derive_design({"id": "q", "age": 35}, {"height_m": 1.75})
    pose = {"x": 0.0, "z": 0.0, "yaw": 0.0, "sq": 1.0, "lL": 0.0, "lR": 0.0, "fL": 0.0, "fR": 0.0, "hL": 0.0, "hR": 0.0}
    still, _ = drawn_feet(des, pose)
    bob, _ = drawn_feet(des, dict(pose, z=-0.015 * 1.75))
    assert max(abs(still[s][0] - bob[s][0]) for s in "LR") < 0.005


def test_snapping_into_the_seat_is_caught_by_the_slide_gate(tmp_path, monkeypatch):
    """Bilerek bozma: oturuş ağırlığı tek karede açılırsa (eski davranışın benzeri) hem çizim ölçüsü hem kayma ölçüsü yakalar."""
    monkeypatch.setattr(pp, "sit_weight", lambda sit, Hh: 1.0 if sit > 0.003 * Hh else 0.0)
    monkeypatch.setattr(pp, "sit_spread", lambda torso_w, Hh: torso_w * 0.20)
    plan, des = pj.build(tmp_path, **SCENES["bekle_sonra_otur"])[:2]
    assert worst_step(plan, des)[0] > 0.035
    rows = rd.foot_slides(plan, des)
    assert rows and rd.foot_slide_problems(rows)[0]["rule"] == "FOOT_SLIDE", rows
