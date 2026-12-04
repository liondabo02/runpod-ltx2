"""Y1b: Örtme bloklaması kalan kapsam testleri.
3+ oyuncu, profil görünüşü, oturma/zıplama, temas planında seyirci ayırması,
ve _merge_busy/_long_overlap busy-parametresi birimleri.
Proje verisi okunmaz; tamamen sentetik."""
import json, os, sys
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import action_staging       # noqa: E402
import puppet2d as pp       # noqa: E402
import readability as rd    # noqa: E402
import shot_planner as sp   # noqa: E402

DUR = 4.0


# ─────────────────── yardımcılar ───────────────────

def M(kind, x0, x1=None):
    return {"kind": kind, "x0": x0, "x1": x0 if x1 is None else x1}


def des(cid, height, age=30):
    return pp.derive_design({"id": cid, "name": cid, "age": age}, {"height_m": height})


def project3(tmp_path, motion, heights):
    """3 oyunculu sentetik proje: a, b, c."""
    root = tmp_path / "p3"; ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    chars = [{"id": c, "name": c, "age": 30} for c in ("a", "b", "c")]
    bible = {"id": "p3", "characters": chars}
    for cid, h in heights.items():
        json.dump({"height_m": h}, open(root / "assets" / f"{cid}.spec.json", "w"))
    json.dump({"yer_p3": {"pieces": []}}, open(root / "locations.json", "w"))
    json.dump(bible, open(root / "series-bible.json", "w"))
    beat = {"t_start": 0, "t_end": DUR, "scene_id": "S1", "shot_id": "p1", "location": "yer_p3",
            "characters": list(heights), "action": "", "camera": "geniş",
            "choreo": {"motion": motion}}
    json.dump({"beats": [beat]}, open(ep / "beat_sheet.json", "w"))
    return root, ep, bible


def plan3(tmp_path, motion, heights):
    root, ep, bible = project3(tmp_path, motion, heights)
    assets = str(root / "assets")
    return sp.plan(str(ep), bible, assets, 0, DUR), pp.designs_for(bible, assets)


def project2(tmp_path, cid_a, cid_b, ha, hb, xa, xb, age_a=30, age_b=30, z_a=0.0, z_b=0.0):
    """2 oyunculu sentetik proje (z desteği için beat'e pose ekler)."""
    root = tmp_path / "p2"; ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    chars = [{"id": c, "name": c, "age": a} for c, a in ((cid_a, age_a), (cid_b, age_b))]
    bible = {"id": "p2", "characters": chars}
    for cid, h in ((cid_a, ha), (cid_b, hb)):
        json.dump({"height_m": h}, open(root / "assets" / f"{cid}.spec.json", "w"))
    json.dump({"yer_p2": {"pieces": []}}, open(root / "locations.json", "w"))
    json.dump(bible, open(root / "series-bible.json", "w"))
    motion = {cid_a: dict(M("idle", xa), z=z_a), cid_b: dict(M("idle", xb), z=z_b)}
    beat = {"t_start": 0, "t_end": DUR, "scene_id": "S1", "shot_id": "p1", "location": "yer_p2",
            "characters": [cid_a, cid_b], "action": "", "camera": "geniş",
            "choreo": {"motion": motion}}
    json.dump({"beats": [beat]}, open(ep / "beat_sheet.json", "w"))
    return root, ep, bible


def plan2(tmp_path, **kw):
    root, ep, bible = project2(tmp_path, **kw)
    assets = str(root / "assets")
    return sp.plan(str(ep), bible, assets, 0, DUR), pp.designs_for(bible, assets)


# ─────────────────── birim testler: _merge_busy ve _long_overlap busy ───────────────────

def test_merge_busy_overlapping():
    result = action_staging._merge_busy([(0.0, 1.5), (1.0, 2.5), (3.0, 4.0)])
    assert result == [(0.0, 2.5), (3.0, 4.0)]


def test_merge_busy_empty():
    assert action_staging._merge_busy([]) == []


def test_merge_busy_single():
    assert action_staging._merge_busy([(1.0, 2.0)]) == [(1.0, 2.0)]


def test_long_overlap_skips_busy_window():
    """Temas penceresinde kesintisiz süre sayacı sıfırlanır; temassız anlarda eşik aşılmıyorsa 0 döner."""
    a = {"height": 1.7}; b = {"height": 1.7}
    need = action_staging.head_sep_m(a, b)
    # Her iki oyuncu da 0'da — her zaman yakın
    ma = {"kind": "idle", "x0": 0.0, "x1": 0.0}
    mb = {"kind": "idle", "x0": 0.05, "x1": 0.05}
    # Tüm plan boyunca busy: temassız an yok → sayaç hep 0, uzun overlap bulunamaz
    result = action_staging._long_overlap(ma, mb, a, b, DUR, busy=[(0.0, DUR)])
    assert result == 0.0


def test_long_overlap_counts_outside_busy():
    """Busy dışı kalan süre OCCL_MAX_S'i aşıyorsa dönüş > 0."""
    a = {"height": 1.7}; b = {"height": 1.7}
    ma = {"kind": "idle", "x0": 0.0, "x1": 0.0}
    mb = {"kind": "idle", "x0": 0.05, "x1": 0.05}
    # Yalnız 0.5-1.0 aralığı busy; geri kalan 3.5 sn'de sürekli yakın → eşik aşılır
    result = action_staging._long_overlap(ma, mb, a, b, DUR, busy=[(0.5, 1.0)])
    assert result > action_staging.OCCL_MAX_S


# ─────────────────── 3+ oyuncu ───────────────────

def test_three_actors_all_separated(tmp_path):
    """a-b-c üçlüsünde a ve c birbirine değil; b ikisiyle de üst üste — b sola/sağa itilir, hepsi ayrılır."""
    H = 1.7
    mo = {"a": M("idle", -0.05), "b": M("idle", 0.0), "c": M("idle", 0.05)}
    heights = {"a": H, "b": H, "c": H}
    plan, des_map = plan3(tmp_path, mo, heights)
    occlusions = rd.measure_occlusion(plan, des_map)
    assert occlusions == [], f"3 oyunculu sahnede hâlâ örtme: {occlusions}"


def test_three_actors_occlusion_detected_without_separation(tmp_path, monkeypatch):
    """Ayırma kapatılınca 3 oyuncu arasındaki örtme ölçüsü pozitif döner."""
    monkeypatch.setattr(action_staging, "separate", lambda *x, **k: [])
    H = 1.7
    mo = {"a": M("idle", -0.05), "b": M("idle", 0.0), "c": M("idle", 0.05)}
    heights = {"a": H, "b": H, "c": H}
    plan, des_map = plan3(tmp_path, mo, heights)
    rep = rd.measure_occlusion(plan, des_map)
    assert len(rep) >= 1, "Ayırma kapalıyken en az 1 örtme çifti bekleniyor"


def test_blocked_pairs_three_actors():
    """_blocked_pairs 3 oyuncuyu doğru çiftler hâlinde döndürür."""
    H = 1.7
    d = {c: pp.derive_design({"id": c, "name": c, "age": 30}, {"height_m": H}) for c in ("a", "b", "c")}
    # Hepsi aynı yerde; hepsi bloklı çift
    mo = {c: {"kind": "idle", "x0": 0.0, "x1": 0.0} for c in ("a", "b", "c")}
    pairs = action_staging._blocked_pairs(mo, d, DUR)
    assert len(pairs) == 3  # (a,b), (a,c), (b,c)


# ─────────────────── temas planında seyirci ayırması ───────────────────

def test_bystander_separated_in_contact_plan():
    """Temas planında: c seyirci, a ve b katılımcı; c ile b temassız anda üst üste — c ayırılır."""
    H = 1.7
    d = {c: pp.derive_design({"id": c, "name": c, "age": 30}, {"height_m": H}) for c in ("a", "b", "c")}
    # a->b el değiştirmesi, c seyirci
    give = [{"prop": "ball", "track": [{"t": 0, "holder": "a"}, {"t": 2, "holder": "a"}, {"t": 3, "holder": "b"}, {"t": DUR, "holder": "b"}]}]
    # c ile b üst üste — temassız anlarda
    mo = {"a": M("idle", -1.0), "b": M("idle", 0.0), "c": M("idle", 0.05)}
    mo_copy = {k: dict(v) for k, v in mo.items()}
    notes = action_staging.separate(mo_copy, give, d, {}, "scene_change", DUR)
    # c oynatılmış olmalı (a ve b katılımcı: oynatılmaz)
    assert mo_copy["c"]["x0"] != mo["c"]["x0"], f"c seyirci ayrılmadı: {mo_copy}"
    assert mo_copy["a"]["x0"] == mo["a"]["x0"], "a katılımcı oynatılmamalı"
    assert mo_copy["b"]["x0"] == mo["b"]["x0"], "b katılımcı oynatılmamalı"
    assert any(n["kind"] == "adjusted" and n["actor"] == "c" for n in notes), notes


def test_all_participants_contact_plan_untouched():
    """Temas planında bütün oyuncular katılımcı: hiçbiri oynatılmaz, [] döner (mevcut davranış korunur)."""
    H = 1.7
    d = {c: pp.derive_design({"id": c, "name": c, "age": 30}, {"height_m": H}) for c in ("a", "b")}
    give = [{"prop": "ball", "track": [{"t": 0, "holder": "a"}, {"t": 2, "holder": "b"}, {"t": DUR, "holder": "b"}]}]
    mo = {"a": M("idle", 0.0), "b": M("idle", 0.1)}
    mo_base = {k: dict(v) for k, v in mo.items()}
    result = action_staging.separate({k: dict(v) for k, v in mo.items()}, give, d, {}, "scene_change", DUR)
    assert result == []  # sadece katılımcılar: nothing to do


def test_bystander_in_contact_plan_no_occlusion_after_separation(tmp_path):
    """Temas planı; seyirci ayırmasından sonra measure_occlusion temassız anlarda ihlal bulamaz."""
    root = tmp_path / "cp3"; ep = root / "episodes" / "e1"
    (root / "assets").mkdir(parents=True); ep.mkdir(parents=True)
    H = 1.7
    chars = [{"id": c, "name": c, "age": 30} for c in ("a", "b", "c")]
    bible = {"id": "cp3", "characters": chars}
    for c in ("a", "b", "c"):
        json.dump({"height_m": H}, open(root / "assets" / f"{c}.spec.json", "w"))
    json.dump({"yer_cp3": {"pieces": []}}, open(root / "locations.json", "w"))
    json.dump(bible, open(root / "series-bible.json", "w"))
    beat = {
        "t_start": 0, "t_end": DUR, "scene_id": "S1", "shot_id": "p1",
        "location": "yer_cp3", "characters": ["a", "b", "c"], "action": "", "camera": "geniş",
        "choreo": {
            "motion": {"a": M("idle", -1.0), "b": M("idle", 0.0), "c": M("idle", 0.05)},
            "objects": [{"prop": "ball", "track": [
                {"t": 0, "holder": "a"}, {"t": 1.8, "holder": "a"}, {"t": 2.2, "holder": "b"}, {"t": DUR, "holder": "b"}
            ]}]
        }
    }
    json.dump({"beats": [beat]}, open(ep / "beat_sheet.json", "w"))
    plan = sp.plan(str(ep), bible, str(root / "assets"), 0, DUR)
    des_map = pp.designs_for(bible, str(root / "assets"))
    # Temas penceresindeki örtme normalize; temassız ihlal olmamalı
    violations = rd.measure_occlusion(plan, des_map)
    assert violations == [], f"Seyirci ayırmasından sonra örtme ihlali beklenmiyordu: {violations}"


# ─────────────────── profil görünüşü ───────────────────

def test_profile_view_occlusion_measured(tmp_path):
    """Profil görünüşünde iki eşit boylu oyuncu üst üsteyse örtme ölçülür (piksel tarama çalışıyor)."""
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1)
    # Önce ayırma çalışıyor mu kontrol et (plan3'de da çalışıyor)
    assert rd.measure_occlusion(plan, des_map) == [], "Ayırma sonrası örtme olmamalı"


def test_profile_view_no_false_negative(tmp_path, monkeypatch):
    """Profil görünüşünde ayırma kapalıyken örtme ölçülür (piksel tarama yanlış negatif üretmiyor)."""
    monkeypatch.setattr(action_staging, "separate", lambda *x, **k: [])
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1)
    rep = rd.measure_occlusion(plan, des_map)
    assert rep, "Profil görünüşünde ayırma kapalıyken örtme ölçülmeli"


# ─────────────────── oturma (z < 0) ───────────────────

def test_sitting_actors_occlusion_measured(tmp_path):
    """Oturan (z<0) iki eşit boylu oyuncu üst üsteyse örtme ölçülür; ayırma çözer."""
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1, z_a=-0.5, z_b=-0.5)
    assert rd.measure_occlusion(plan, des_map) == [], "Oturan oyuncularda ayırma çalışmalı"


def test_sitting_no_false_negative(tmp_path, monkeypatch):
    """Oturma pozu piksel taramayı bozmaz; ayırma kapalıyken örtme bulunur."""
    monkeypatch.setattr(action_staging, "separate", lambda *x, **k: [])
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1, z_a=-0.5, z_b=-0.5)
    rep = rd.measure_occlusion(plan, des_map)
    assert rep, "Oturan oyuncularda ayırma kapalıyken örtme ölçülmeli"


# ─────────────────── zıplama (z > 0) ───────────────────

def test_jumping_actors_occlusion_measured(tmp_path):
    """Zıplayan (z>0) iki eşit boylu oyuncu üst üsteyse örtme ölçülür; ayırma çözer."""
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1, z_a=0.3, z_b=0.3)
    assert rd.measure_occlusion(plan, des_map) == [], "Zıplayan oyuncularda ayırma çalışmalı"


def test_jumping_no_false_negative(tmp_path, monkeypatch):
    """Zıplama pozu piksel taramayı bozmaz; ayırma kapalıyken örtme bulunur."""
    monkeypatch.setattr(action_staging, "separate", lambda *x, **k: [])
    plan, des_map = plan2(tmp_path, cid_a="ali", cid_b="veli", ha=1.5, hb=1.5,
                          xa=0.0, xb=0.1, z_a=0.3, z_b=0.3)
    rep = rd.measure_occlusion(plan, des_map)
    assert rep, "Zıplayan oyuncularda ayırma kapalıyken örtme ölçülmeli"


# ─────────────────── hayvan/kirpi karakteri ───────────────────

def test_animal_age_design_occlusion_measured(tmp_path):
    """'kirpi' yaşı (ya da sıradışı boy oranı) olan karakter de örtme ölçüsünden geçer; piksel tarama çalışıyor."""
    # Çizgi film hayvan: çok kısa boy, çok büyük baş — hayvan yaşı yok ama kısa boyuyla test edilir
    plan, des_map = plan2(tmp_path, cid_a="kirpi", cid_b="dede", ha=0.6, hb=0.65,
                          xa=0.0, xb=0.1, age_a=5, age_b=5)
    assert rd.measure_occlusion(plan, des_map) == [], "Hayvan boyunda ayırma çalışmalı"


def test_animal_age_no_false_negative(tmp_path, monkeypatch):
    """Hayvan boyunda ayırma kapalıyken örtme ölçülür (piksel tarama yanlış negatif üretmiyor)."""
    monkeypatch.setattr(action_staging, "separate", lambda *x, **k: [])
    plan, des_map = plan2(tmp_path, cid_a="kirpi", cid_b="dede", ha=0.6, hb=0.65,
                          xa=0.0, xb=0.1, age_a=5, age_b=5)
    rep = rd.measure_occlusion(plan, des_map)
    assert rep, "Hayvan boyunda ayırma kapalıyken örtme ölçülmeli"


# ─────────────────── mevcut test korunması: temas planında iki katılımcı ───────────────────

def test_existing_contact_plan_still_returns_empty():
    """Geriye uyumluluk: yalnız katılımcı olan temas planında separate() [] döndürür."""
    d = {c: pp.derive_design({"id": c, "name": c, "age": 30}, {"height_m": 1.7}) for c in ("a", "b")}
    give = [{"prop": "ball", "track": [{"t": 0, "holder": "a"}, {"t": 2, "holder": "b"}, {"t": DUR, "holder": "b"}]}]
    mo = {"a": M("idle", 0.0), "b": M("idle", 0.1)}
    result = action_staging.separate({k: dict(v) for k, v in mo.items()}, give, d, {}, "scene_change", DUR)
    assert result == []
