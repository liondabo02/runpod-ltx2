"""Senaryonun oyunculuk notu animasyona yansır (ANI-14). İki sentetik proje (farklı ad, boy, dil); ölçü çizime giden poz ve yüz
durumundan ve çizilen pikselden. Model çağrısı yok."""
import json

import pytest

import test_pose_jumps as pj          # noqa: F401  (sys.path ayarı)
import acting_notes as an
import puppet2d as pp
import readability as rd
import render2d as r2
import shot_planner as sp

TRIO = (["su", "ata", "nil"], {"su": "Su", "ata": "Ata", "nil": "Nil"})
PROJECTS = {"yetiskin_cocuk": (("mira", "tan"), (1.05, 1.85)), "iki_kucuk": (("bo", "ivy"), (0.8, 1.1))}


def build(root, note, ids=("mira", "tan"), heights=(1.05, 1.85), line=False, camera="orta"):
    ep = root / "episodes" / "e1"; ep.mkdir(parents=True, exist_ok=True); (root / "assets").mkdir(exist_ok=True)
    bible = {"id": "an", "characters": [{"id": c, "name": c.title(), "age": 6 if h < 1.3 else 40} for c, h in zip(ids, heights)]}
    for c, h in zip(ids, heights):
        (root / "assets" / f"{c}.spec.json").write_text(json.dumps({"height_m": h}))
    (root / "locations.json").write_text(json.dumps({"y": {"pieces": []}}))
    beat = {"t_start": 0, "t_end": 8, "scene_id": "S1", "shot_id": "a0", "location": "y", "characters": list(ids), "action": "", "camera": camera,
            "choreo": {"motion": {ids[0]: {"kind": "idle", "x0": -0.8}, ids[1]: {"kind": "idle", "x0": 0.8}}}}
    if note is not None:
        beat["acting"] = note
    (ep / "beat_sheet.json").write_text(json.dumps({"beats": [beat]}))
    plan = sp.plan(str(ep), bible, str(root / "assets"), 0, 8)
    if line:
        plan["beats"][0]["lines"] = [{"char": ids[0], "text": "bir iki üç dört", "start": 0.5, "end": 7.5, "cues": [], "mood": "neutral"}]
    return plan, pp.designs_for(bible, str(root / "assets"))


def pose_of(plan, des, cid, t):
    return next(i for i in r2.poses_at(plan, des, t) if i[0] == cid)[2]


def states_of(plan, des, t):
    tr = {}
    r2.frame(plan, des, t, trace=tr)
    return tr["states"]


# ---- not okuma ----

def test_each_character_gets_only_their_own_cues_and_phases():
    got = an.parse("Su gülümser ve öne eğilir; Ata şaşkın şaşkın Su'ya bakar, sonra başını eğer.", *TRIO)
    assert got["actors"]["su"]["phases"] == [{"face": "happy", "lean": 0.34, "nod": 0.7, "sq": 0.97, "bow": 1.0}]
    assert got["actors"]["ata"]["phases"] == [{"face": "surprise", "gaze": "su"}, {"nod": 1.7}]
    assert "nil" not in got["actors"] and not got["unmatched"]


@pytest.mark.parametrize("note,face", [("Nil çok üzgün görünür.", "sad"), ("Nil merakla yaklaşır.", "curious"),
                                       ("Nil korkuyla irkilir.", "scared"), ("Nil kaşlarını çatar.", "angry"),
                                       ("Nil sinsi bir ifadeyle bekler.", "sly"), ("Nil kahkaha atar.", "laugh"),
                                       ("Nil looks worried.", "scared"), ("nil: sevinçli.", "happy")])
def test_faces_are_read_and_every_face_is_one_the_puppet_draws(note, face):
    assert an.parse(note, *TRIO)["actors"]["nil"]["phases"][0]["face"] == face


@pytest.mark.parametrize("note", ["Su gülümsemez.", "Su üzgün değil.", "Su şaşırmadan bekler.", "Su başını kaldırmaz."])
def test_a_negated_cue_is_reported_not_applied(note):
    got = an.parse(note, *TRIO)
    assert not got["actors"].get("su", {}).get("phases", [{}])[0]
    assert any("olumsuz" in u["why"] for u in got["unmatched"]), got


def test_what_is_not_understood_or_has_no_owner_is_reported_never_guessed():
    got = an.parse("Parmak uçlarında bale yapar gibi süzülür.", *TRIO)
    assert not got["actors"] and got["unmatched"]
    got = an.parse("Gülümseyerek öne eğilir.", *TRIO)
    assert not got["actors"] and "özne belirsiz" in got["unmatched"][0]["why"]
    assert an.parse("Gülümseyerek öne eğilir.", ["su"])["actors"]["su"]["phases"][0]["face"] == "happy"      # tek oyuncu
    assert an.parse("", *TRIO) == {"actors": {}, "applied": [], "unmatched": []}


def test_a_cue_the_puppet_cannot_show_is_not_counted_as_applied():
    got = an.parse("Su başını yana eğer.", *TRIO)
    assert not got["actors"] and len(got["unmatched"]) == 1 and "ANI-14b" in got["unmatched"][0]["why"], got


def test_shared_subjects_everyone_each_other_and_ordinary_words_that_look_like_names():
    got = an.parse("Su ve Ata gülümser.", *TRIO)
    assert sorted(got["actors"]) == ["ata", "su"]
    assert sorted(an.parse("Herkes şaşırır.", *TRIO)["actors"]) == ["ata", "nil", "su"]
    duo = an.parse("Su ile Ata birbirine bakar.", ["su", "ata"], TRIO[1])["actors"]
    assert duo["su"]["phases"][0]["gaze"] == "ata" and duo["ata"]["phases"][0]["gaze"] == "su"
    got = an.parse("Ata üzgün, kıyıdaki su birikintisine bakar ve yavaşça başını eğer.", *TRIO)           # 'su' burada sudur
    assert list(got["actors"]) == ["ata"], got


# ---- filme yansıma ----

@pytest.mark.parametrize("project", sorted(PROJECTS))
def test_the_note_changes_the_drawn_pose_and_face_of_that_actor_only(tmp_path, project):
    ids, hs = PROJECTS[project]
    a, b = ids[0].title(), ids[1].title()
    plain, des = build(tmp_path / "duz", None, ids, hs)
    noted, _ = build(tmp_path / "notlu", f"{a} üzgün, omuzları düşer. {b} merakla öne eğilir ve {a}'ya bakar.", ids, hs)
    assert "acting" not in plain["beats"][0]                     # notsuz eski plan değişmez
    for t in (2.0, 5.0):
        p0, p1 = pose_of(plain, des, ids[0], t), pose_of(noted, des, ids[0], t)
        assert p1["head"][0] - p0["head"][0] == pytest.approx(1.4) and p1["sq"] == pytest.approx(p0["sq"] * 0.92)
        q0, q1 = pose_of(plain, des, ids[1], t), pose_of(noted, des, ids[1], t)
        assert q1["lean"] - q0["lean"] == pytest.approx(0.34)
        for before, after in ((p0, p1), (q0, q1)):               # duruş notu ayakları ve konumu oynatmaz
            assert after["x"] == before["x"] and all(after.get(k) == before.get(k) for k in ("fL", "fR", "hL", "hR", "z"))
        st = states_of(noted, des, t)
        assert st[ids[0]]["emotion"] == "sad" and st[ids[1]]["emotion"] == "curious"
        assert st[ids[1]]["gaze"] < 0                            # soldaki oyuncuya bakar


def silhouette(design, pose, face="neutral"):
    cv = pp.Cv(700, 760, ss=1)
    st = {"mouth": "X", "blink": 0, "emotion": face, "gaze": 0.0, "brow": 0.0, "hide": ("shadow",)}
    pp.draw_character(cv, design, pose, st, 350, 650.0, 500.0 / design["height"], 0.0)
    return cv.done().convert("RGB")


def changed_share(a, b):
    from PIL import ImageChops
    diff = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 40 else 0)
    ink = ImageChops.difference(a, silhouette_bg(a)).convert("L").point(lambda v: 255 if v > 8 else 0)
    return diff.histogram()[255] / max(1, ink.histogram()[255])


def silhouette_bg(img):
    from PIL import Image
    return Image.new("RGB", img.size, img.getpixel((0, 0)))


@pytest.mark.parametrize("cue", ["öne eğilir", "geri çekilir", "omuzları düşer", "dikleşir", "başını eğer",
                                 "başını kaldırır"])
@pytest.mark.parametrize("age,height", [(6, 1.0), (40, 1.85)])
def test_every_body_cue_is_visible_in_front_view_pixels(cue, age, height):
    des = pp.derive_design({"id": "x", "age": age}, {"height_m": height})
    base = pp._standing(0.0)
    base.update(z=0.0, head=[0.0, 0.0, 0.0], aL=[0.0, 0.25], aR=[0.0, -0.25], lL=0.0, lR=0.0, view="front", yaw=0.0)
    row = an.parse("Su " + cue + ".", ["su"], {"su": "Su"})["actors"]["su"]
    beat = {"t_start": 0, "t_end": 8, "acting": {"su": row}}
    moved = an.apply_body(dict(base, head=list(base["head"])), an.state(beat, "su", 3.0))
    assert changed_share(silhouette(des, base), silhouette(des, moved)) > 0.04, cue


def test_a_phase_change_glides_and_passes_the_pose_jump_gate(tmp_path):
    plan, des = build(tmp_path, "Mira omuzları düşer, sonra dikleşir, ardından öne eğilir.")
    assert len(plan["beats"][0]["acting"]["mira"]["phases"]) == 3
    assert not rd.pose_jump_problems(rd.pose_jumps(plan, des))
    sq = [an.state(plan["beats"][0], "mira", k / 12.0)["sq"] for k in range(96)]
    assert min(sq) == pytest.approx(0.92) and max(sq) == pytest.approx(1.05)
    assert max(abs(b - a) for a, b in zip(sq, sq[1:])) < 0.05


def hand_travel(plan, des):
    pts = []
    for k in range(12, 84):
        p = pose_of(plan, des, "mira", k / 12.0)
        pts.append((p["aR"][0], p["aR"][1], p["aL"][0], p["aL"][1]))
    return sum(sum(abs(x - y) for x, y in zip(a, b)) for a, b in zip(pts, pts[1:]))


def test_tempo_words_scale_the_gesture_amplitude(tmp_path):
    travel = {k: hand_travel(*build(tmp_path / k, note, line=True)) for k, note in
              (("hareketsiz", "Mira kıpırdamadan konuşur."), ("sakin", "Mira sakin konuşur."), ("duz", None), ("coskulu", "Mira heyecanla konuşur."))}
    assert travel["hareketsiz"] < travel["sakin"] < travel["duz"] < travel["coskulu"], travel


def test_closed_eyes_and_looking_away(tmp_path):
    plan, des = build(tmp_path, "Mira gözlerini kapatır. Tan bakışlarını kaçırır.")
    st = states_of(plan, des, 3.0)
    assert st["mira"]["blink"] == 1
    assert st["tan"]["gaze"] > 0                                  # sağdaki oyuncu soldakinden gözünü kaçırır


def test_the_directors_explicit_gaze_wins_over_the_note(tmp_path):
    plan, des = build(tmp_path, "Mira yere bakar. Tan Mira'ya bakar.")
    plan["beats"][0]["choreo"]["gaze"] = {"mira": "tan"}
    assert states_of(plan, des, 3.0)["mira"]["gaze"] > 0


def test_report_lists_applied_beats_and_unmatched_text(tmp_path):
    plan, _ = build(tmp_path, "Mira gülümser. Tan perende atar gibi yapar.")
    rep = an.report(plan)
    assert rep["with_note"] == 1 and rep["applied_beats"] == 1 and rep["unmatched"] == 1
    assert "perende" in rep["beats"][0]["unmatched"][0]["text"]


def test_ignoring_the_note_is_caught(tmp_path, monkeypatch):
    """Bilerek bozma: motor notu okumazsa (eski davranış) poz ve yüz notsuz planla aynı kalır."""
    plain, des = build(tmp_path / "duz", None)
    noted, _ = build(tmp_path / "notlu", "Mira üzgün, omuzları düşer.")
    monkeypatch.setattr(an, "state", lambda *a, **k: None)
    assert pose_of(noted, des, "mira", 3.0)["sq"] == pytest.approx(pose_of(plain, des, "mira", 3.0)["sq"])
    assert states_of(noted, des, 3.0)["mira"]["emotion"] != "sad"
