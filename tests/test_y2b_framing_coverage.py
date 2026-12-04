"""Y2b: Kadraj kapısı yan kenar kapsamı.
Gövde ve tutulan nesne yan kenardan ekran dışına taşıyorsa YANDAN_KAZARA_KESIK /
KONU_NESNE_YANDAN_KESIK ihlali oluşur; profil, hayvan ve 3+ oyunculu yakın plan
yanlış alarm vermez.
"""
import json, os, sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import readability as rd          # noqa: E402
import render2d as r2             # noqa: E402
import render_worker              # noqa: E402
import scenes2d as sc             # noqa: E402
import puppet2d as pp             # noqa: E402
import shot_planner as sp         # noqa: E402

DUR = 4.0

# --- yardımcı: sahte r2.frame enjeksiyonu -----------------------------------

def _fake_frame(cam, preset="medium", items=None, drawn=None, beat_choreo=None):
    """crop_frame'in beklediği tr sözlüğünü dolduran monkeypatch fabrikası."""
    items = items or []
    drawn = set(drawn) if drawn else {cid for cid, *_ in items}
    beat = {"choreo": beat_choreo or {}}

    def _inject(_plan, _designs, _t, trace=None, camera_only=False):
        if trace is None:
            return
        trace.update({
            "cam": cam,
            "beat": beat,
            "lt": 0.0,
            "preset": preset,
            "crop": None,
            "soft": None,
            "drawn": drawn,
            "items": items,
            "items_at": {},
            "focus": items[0][0] if items else None,
        })
    return _inject


# --- 1. Sağ kenardan çıkan gövde tespit edilir --------------------------------

def test_yandan_kazara_kesik_sag_kenar_tespit(monkeypatch):
    """Yetişkin (h=1.75) x=0.8'de, cam zoom=3 → sağ kenar çerçeve dışı → YANDAN."""
    cam = sc.Cam(0.0, 1.5, 3.0)   # s=750; x_px=1240; half_w_px≈150; sağ_kenar=1390 > 1290
    adult = {"height": 1.75, "class": "adult"}
    items = [("solo", adult, {"x": 0.8})]
    monkeypatch.setattr(r2, "frame", _fake_frame(cam, "medium", items))

    plan = {"beats": [{"t_start": 0, "t_end": 1, "shot_id": "p1",
                       "characters": ["solo"], "choreo": {"motion": {"solo": {"x0": 0.8}}}}]}
    designs = {"solo": adult}
    result = rd.crop_frame(plan, designs, 0.0)
    assert result is not None
    rules = [v["rule"] for v in result[0]]
    assert "YANDAN_KAZARA_KESIK" in rules, f"YANDAN beklendi: {result[0]}"
    assert "ALTTAN_KAZARA_KESIK" not in rules, f"ALTTAN yanlış alarm: {result[0]}"


# --- 2. Sol kenardan çıkan gövde tespit edilir --------------------------------

def test_yandan_kazara_kesik_sol_kenar_tespit(monkeypatch):
    """Yetişkin x=-0.8'de, cam zoom=3 → sol kenar çerçeve dışı → YANDAN."""
    cam = sc.Cam(0.0, 1.5, 3.0)
    adult = {"height": 1.75, "class": "adult"}
    items = [("solo", adult, {"x": -0.8})]
    monkeypatch.setattr(r2, "frame", _fake_frame(cam, "medium", items))

    plan = {"beats": [{"t_start": 0, "t_end": 1, "shot_id": "p1",
                       "characters": ["solo"], "choreo": {"motion": {"solo": {"x0": -0.8}}}}]}
    designs = {"solo": adult}
    result = rd.crop_frame(plan, designs, 0.0)
    assert result is not None
    rules = [v["rule"] for v in result[0]]
    assert "YANDAN_KAZARA_KESIK" in rules, f"YANDAN (sol) beklendi: {result[0]}"


# --- 3. Normal iki-oyunculu yakın plan yanlış alarm vermez -------------------

def test_normal_yakin_plan_yandan_yanlish_alarm_yok(tmp_path):
    """Planlayıcının normal yakın planında (2 oyuncu, -0.9 / +0.9) YANDAN yoktur."""
    root = tmp_path / "pr"; ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    bible = {"id": "pr", "characters": [
        {"id": "dede", "name": "dede", "age": 40},
        {"id": "torun", "name": "torun", "age": 6},
    ]}
    for cid, h in (("dede", 1.9), ("torun", 0.98)):
        json.dump({"height_m": h}, open(root / "assets" / f"{cid}.spec.json", "w"))
    json.dump({}, open(root / "locations.json", "w"))
    json.dump(bible, open(root / "series-bible.json", "w"))
    beat = {"t_start": 0, "t_end": DUR, "scene_id": "S1", "shot_id": "p1",
            "location": "", "characters": ["dede", "torun"], "action": "", "camera": "yakın plan",
            "choreo": {"motion": {
                "dede": {"kind": "idle", "x0": -0.9},
                "torun": {"kind": "idle", "x0": 0.9},
            }}}
    json.dump({"beats": [beat]}, open(ep / "beat_sheet.json", "w"))
    plan = sp.plan(str(ep), bible, str(root / "assets"), 0, DUR)
    des = pp.designs_for(bible, str(root / "assets"))
    rep = rd.measure_crop(plan, des)
    yandan = [v for v in rep["violations"] if v["rule"] == "YANDAN_KAZARA_KESIK"]
    assert yandan == [], f"Yanlış alarm (YANDAN): {yandan}"


# --- 4. Profil görünüşünde oyuncu yanlış alarm vermez -----------------------

def test_profil_oyuncu_yandan_yanlish_alarm_yok(monkeypatch):
    """Profil ('side') görünüşünde kamera merkezde ve yakın → YANDAN yoktur."""
    cam = sc.Cam(0.0, 1.5, 2.0)   # s=500; x_px=640; merkez → kenarlardan uzak
    adult = {"height": 1.75, "class": "adult"}
    items = [("solo", adult, {"x": 0.0})]
    monkeypatch.setattr(r2, "frame", _fake_frame(cam, "close", items))

    plan = {"beats": [{"t_start": 0, "t_end": 1, "shot_id": "p1",
                       "characters": ["solo"], "choreo": {"motion": {"solo": {"x0": 0.0}}}}]}
    designs = {"solo": adult}
    result = rd.crop_frame(plan, designs, 0.0)
    assert result is not None
    rules = [v["rule"] for v in result[0]]
    assert "YANDAN_KAZARA_KESIK" not in rules, f"Yanlış alarm (profil): {result[0]}"


# --- 5. Küçük oyuncular merkezdeyse yanlış alarm vermez ----------------------

@pytest.mark.parametrize("h,cls", [(0.50, "toddler"), (0.35, "infant"), (0.98, "child")])
def test_kucuk_oyuncu_merkez_yandan_yanlish_alarm_yok(monkeypatch, h, cls):
    """Küçük oyuncular kamera merkezindeyse asla YANDAN vermez."""
    cam = sc.Cam(0.0, 1.0, 3.0)   # s=750; küçük gövde → kenarlardan çok uzak
    des = {"height": h, "class": cls}
    items = [("kucuk", des, {"x": 0.0})]
    monkeypatch.setattr(r2, "frame", _fake_frame(cam, "close", items))

    plan = {"beats": [{"t_start": 0, "t_end": 1, "shot_id": "p1",
                       "characters": ["kucuk"], "choreo": {"motion": {"kucuk": {"x0": 0.0}}}}]}
    result = rd.crop_frame(plan, {"kucuk": des}, 0.0)
    assert result is not None
    rules = [v["rule"] for v in result[0]]
    assert "YANDAN_KAZARA_KESIK" not in rules, f"Yanlış alarm ({cls},{h}): {result[0]}"


# --- 6. 3+ oyunculu yakın plan merkez oyuncularda yanlış alarm vermez --------

def test_uc_plus_oyuncu_yakin_plan_yandan_yanlish_alarm_yok(monkeypatch):
    """3 oyuncu -0.5 / 0 / +0.5 pozisyonunda, zoom=2 → hiçbirinde YANDAN yoktur."""
    cam = sc.Cam(0.0, 1.5, 2.0)   # s=500
    adult = {"height": 1.75, "class": "adult"}
    child = {"height": 0.98, "class": "child"}
    items = [
        ("a1", adult, {"x": -0.5}),
        ("a2", child, {"x": 0.0}),
        ("a3", adult, {"x": 0.5}),
    ]
    monkeypatch.setattr(r2, "frame", _fake_frame(cam, "medium", items))

    plan = {"beats": [{"t_start": 0, "t_end": 1, "shot_id": "p1",
                       "characters": ["a1", "a2", "a3"],
                       "choreo": {"motion": {"a1": {"x0": -0.5}, "a2": {"x0": 0.0}, "a3": {"x0": 0.5}}}}]}
    designs = {"a1": adult, "a2": child, "a3": adult}
    result = rd.crop_frame(plan, designs, 0.0)
    assert result is not None
    rules = [v["rule"] for v in result[0]]
    assert "YANDAN_KAZARA_KESIK" not in rules, f"Yanlış alarm (3 oyuncu): {result[0]}"


# --- 7. Render kapısı YANDAN ihlalinde BLOCKED döner -------------------------

def test_render_kapisi_yandan_ihlalinde_blocked(tmp_path, monkeypatch):
    """Render kapısı: measure_crop YANDAN ihlali döndürürse BLOCKED + 'KADRAJ' in error."""
    root = tmp_path / "pr"; ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    bible = {"id": "pr", "characters": [{"id": "k", "name": "k", "age": 30}]}
    json.dump({"height_m": 1.75}, open(root / "assets" / "k.spec.json", "w"))
    json.dump({}, open(root / "locations.json", "w"))
    json.dump(bible, open(root / "series-bible.json", "w"))
    beat = {"t_start": 0, "t_end": DUR, "scene_id": "S1", "shot_id": "p1",
            "location": "", "characters": ["k"], "action": "", "camera": "yakın plan",
            "choreo": {"motion": {"k": {"kind": "idle", "x0": 0.0}}}}
    json.dump({"beats": [beat]}, open(ep / "beat_sheet.json", "w"))

    fake_violation = {"rule": "YANDAN_KAZARA_KESIK", "who": "k", "shot": "p1",
                      "t0": 0.0, "t1": 1.0, "x_px": 1200.0, "half_w_px": 150.0}

    import readability as rd_mod
    monkeypatch.setattr(rd_mod, "measure_crop",
                        lambda *a, **k: {"violations": [fake_violation], "intentional": []})
    out = render_worker.run(str(ep), bible, 0, DUR, str(root))
    assert out["status"] == "BLOCKED", out
    assert "KADRAJ" in out.get("error", ""), out


# --- 8. crop_problems YANDAN kuralını Türkçe "yan" sözcüğüyle açıklar -------

def test_crop_problems_yandan_aciklama_yan_iceriyor():
    """crop_problems: YANDAN_KAZARA_KESIK ihlalinde 'why' içinde 'yan' geçer."""
    report = {"violations": [{
        "rule": "YANDAN_KAZARA_KESIK",
        "who": "k", "shot": "p1",
        "t0": 0.0, "t1": 1.0,
        "x_px": 1200.0, "half_w_px": 150.0,
    }]}
    problems = rd.crop_problems(report)
    assert len(problems) == 1
    assert "yan" in problems[0]["why"].lower(), problems[0]


# --- 9. crop_problems KONU_NESNE_YANDAN ihlalini açıklar ---------------------

def test_crop_problems_nesne_yandan_aciklama():
    """crop_problems: KONU_NESNE_YANDAN_KESIK ihlalinde 'why' içinde 'yan' geçer."""
    report = {"violations": [{
        "rule": "KONU_NESNE_YANDAN_KESIK",
        "who": "k", "prop": "balon", "shot": "p1",
        "t0": 0.0, "t1": 1.0,
        "x_px": 100.0,
    }]}
    problems = rd.crop_problems(report)
    assert len(problems) == 1
    assert "yan" in problems[0]["why"].lower(), problems[0]
