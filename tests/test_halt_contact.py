"""Tepkiyle yarıda duran yürüyüşten sonraki el değiştirme sessiz erişim hatası olmaz (H28): planlayıcı serbest tarafı
yürütür ya da sebebi sade dille 'conflict' olarak bildirir ve sözleşme kapısı render'ı durdurur. Tamamen sentetik projeler."""
import json

import pytest

import test_pose_jumps as pj          # sys.path ayarı da buradan
import puppet2d as pp
import readability as rd
import render_worker
import scene_contract as sc
import shot_motion as sm
import shot_planner as sp
import staging

HEIGHTS = [(1.0, 1.75), (1.75, 1.0), (1.75, 1.7)]
HAND = [{"t": 0, "holder": "a"}, {"t": 4.8, "holder": "a"}, {"t": 5.5, "holder": "b"}, {"t": 8, "holder": "b"}]
WALK_A = {"kind": "walk", "x0": -2.2, "x1": -0.4}
WALK_B = {"kind": "walk", "x0": 2.2, "x1": -0.9}
SCENES = {
    # ad: (hareket, tepki verenler)
    "alan_durdu": ({"a": {"kind": "idle", "x0": -1.8}, "b": WALK_B}, ("b",)),
    "veren_durdu": ({"a": WALK_A, "b": {"kind": "idle", "x0": 1.2}}, ("a",)),
    "ikisi_de_durdu": ({"a": WALK_A, "b": {"kind": "walk", "x0": 2.2, "x1": 0.4}}, ("a", "b")),
}


def build(tmp_path, name, heights, t_react):
    motion, who = SCENES[name]
    root = tmp_path; ep = root / "episodes" / "e1"; ep.mkdir(parents=True); (root / "assets").mkdir()
    bible = {"id": "pj", "characters": [{"id": c, "name": c, "age": 6 if h < 1.3 else 40} for c, h in zip(pj.IDS, heights)]}
    for c, h in zip(pj.IDS, heights):
        (root / "assets" / f"{c}.spec.json").write_text(json.dumps({"height_m": h}))
    (root / "locations.json").write_text(json.dumps({"y": {"pieces": []}}))
    (root / "series-bible.json").write_text(json.dumps(bible))
    beat = {"t_start": 0, "t_end": 8, "scene_id": "S1", "shot_id": "p0", "location": "y", "characters": list(pj.IDS), "action": "", "camera": "orta",
            "choreo": {"motion": {k: dict(v) for k, v in motion.items()}, "react": {c: {"t": t_react, "kind": "surprise"} for c in who},
                       "objects": [{"prop": "bottle", "track": HAND}]}}
    sheet = {"beats": [beat]}
    (ep / "beat_sheet.json").write_text(json.dumps(sheet))
    plan = sp.plan(str(ep), bible, str(root / "assets"), 0, 8)
    return plan, pp.designs_for(bible, str(root / "assets")), sheet, bible, root, ep


def reach_at_contact(plan, des):
    b = plan["beats"][0]
    xa, xb = (sm.motion_x(b["motion"][c], 5.5, 8.0, des[c]["height"]) for c in "ab")
    return pp.handoff_reach_ratio(des["a"], xa, des["b"], xb)


def contract_rules(plan, sheet, bible):
    c = sc.from_beat_sheet(sheet, plan, project_id="pj", episode_id="e1", window=(0, 8), characters={x["id"]: x for x in bible["characters"]})
    return {x["rule"] for x in sc.gate(c)[0]}


def conflicts(plan):
    return [n for n in plan["beats"][0]["staging_notes"] if n["kind"] == "conflict"]


@pytest.mark.parametrize("t_react", [0.6, 2.5])
@pytest.mark.parametrize("heights", HEIGHTS)
@pytest.mark.parametrize("name", sorted(SCENES))
def test_contact_after_an_interrupted_walk_is_reached_or_reported(tmp_path, name, heights, t_react):
    plan, des, sheet, bible, _root, _ep = build(tmp_path, name, heights, t_react)
    ratio = reach_at_contact(plan, des)
    if ratio > 1.0:
        why = " ".join(n["why"] for n in conflicts(plan))
        assert "yarıda kesiyor" in why and "yetişmiyor" in why, (ratio, plan["beats"][0]["staging_notes"])
        assert "STAGING_CONFLICT" in contract_rules(plan, sheet, bible)
    else:
        assert not conflicts(plan) and "STAGING_CONFLICT" not in contract_rules(plan, sheet, bible), conflicts(plan)


@pytest.mark.parametrize("heights", HEIGHTS)
@pytest.mark.parametrize("name", ["alan_durdu", "veren_durdu"])
def test_the_free_actor_walks_over_without_slides_or_jumps(tmp_path, name, heights):
    """Bir taraf serbestse devir kurtarılır: serbest olan yürür, ayak kaymaz, poz ve nesne sıçramaz."""
    plan, des = build(tmp_path, name, heights, 0.6)[:2]
    assert reach_at_contact(plan, des) <= 1.0, plan["beats"][0]["staging_notes"]
    assert rd.foot_slides(plan, des) == [] and rd.object_jumps(plan, des) == []
    assert rd.pose_jump_problems(rd.pose_jumps(plan, des)) == []


def test_render_stops_with_a_plain_reason_when_both_stop_short(tmp_path):
    _p, _d, _s, bible, root, ep = build(tmp_path, "ikisi_de_durdu", (1.0, 1.75), 0.6)
    m = render_worker.run(str(ep), bible, 0, 8, str(root))
    assert m["status"] == "BLOCKED" and m["error"] == "SAHNE_SOZLESMESI_TUTARSIZ", m
    assert any("yarıda kesiyor" in p for p in m["problems"]), m["problems"]


def test_switching_off_the_final_check_makes_the_miss_silent(tmp_path, monkeypatch):
    """Bilerek bozma: son denetim kapatılınca kollar yetişmediği halde hiçbir çelişki bildirilmez."""
    monkeypatch.setattr(staging, "verify_halted", lambda *a, **k: [])
    plan, des, sheet, bible = build(tmp_path, "ikisi_de_durdu", (1.0, 1.75), 0.6)[:4]
    assert reach_at_contact(plan, des) > 1.5 and not conflicts(plan) and "STAGING_CONFLICT" not in contract_rules(plan, sheet, bible)
