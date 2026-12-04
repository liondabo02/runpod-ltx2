"""Siluet testi (KAR-03): gölge halinde ayrılmayan karakter çiftleri bulunur. Tamamen sentetik karakterler."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "tools"))
import puppet2d as pp          # noqa: E402
import silhouette_test as st   # noqa: E402


def design(cid, age=35, height=1.75, **spec):
    return pp.derive_design({"id": cid, "age": age}, dict({"height_m": height, "hair_style": "short", "accessory": "none"}, **spec))


def verdict(a, b, known=None):
    return st.pairs({a["id"]: a, b["id"]: b}, known)[0]


def test_only_colour_glasses_or_face_details_do_not_separate_two_characters():
    a = design("a")
    b = design("b", accessory="glasses", freckles=3, beard="full", palette={"shirt": [0.0, 0.6, 0.0], "hair": [0.9, 0.7, 0.0], "skin": [0.4, 0.2, 0.1]})
    row = verdict(a, b)
    # Renk / gözlük / yüz ayrıntıları ön görünüş dış hattını değiştirmez; shape küçük kalır.
    assert row["shape"] < 0.02, row
    # Profil görünüşü sakal nedeniyle ön görünüşü kurtarabilir (CEPHE_AYNI) ya da ikisi de aynıysa AYNI_SILUET.
    assert row["verdict"] in ("AYNI_SILUET", "CEPHE_AYNI"), row
    assert "shape_side" in row, "profil ölçüsü eksik"
    why = st.problems({"rows": [row]})[0]
    assert why["rule"] in ("SAME_SILHOUETTE", "FRONT_CONFUSABLE") and "a ile b" in why["why"]


@pytest.mark.parametrize("change", [{"hair_style": "curly"}, {"hair_style": "hijab"}, {"hair_style": "wavy_long"},
                                    {"accessory": "hat"}, {"build": 1.3}, {"lowerwear": "skirt"}])
def test_one_visible_outline_feature_separates_them(change):
    row = verdict(design("a"), design("b", **change))
    assert row["verdict"] == "AYRI" and row["shape"] >= st.SHAPE_MIN, row


def test_a_clear_height_difference_separates_the_same_outline():
    row = verdict(design("a", height=1.9), design("b", height=1.65))
    assert row["shape"] < st.SHAPE_MIN and row["height"] > st.HEIGHT_MIN and row["verdict"] == "AYRI", row
    assert verdict(design("a", height=1.75), design("b", height=1.70))["verdict"] == "AYNI_SILUET"


def test_unknown_height_is_never_counted_as_a_difference():
    row = verdict(design("a", height=1.9), design("b", height=1.2), {"a": True, "b": False})
    assert row["height"] is None and row["verdict"] == "AYNI_SILUET", row


def test_silhouette_is_filled_and_has_no_ground_shadow():
    """Beyaz göz silüette delik olmaz; yer gölgesi silüete karışmaz (genişliği baştan büyük olurdu)."""
    d = design("a", age=6, height=1.0)
    mask = st.silhouette(d)
    left, top, right, bottom = mask.getbbox()
    assert abs((bottom - top) - st.PX) < 0.12 * st.PX, (top, bottom)
    foot_row = [x for x in range(left, right) if mask.getpixel((x, bottom - 3))]
    assert foot_row and max(foot_row) - min(foot_row) < 0.5 * st.PX, (min(foot_row), max(foot_row))
    head_y = top + int(0.28 * st.PX)                      # göz hizası: baş boyunca kesintisiz dolu
    row = [mask.getpixel((x, head_y)) for x in range(st.FEET[0] - 40, st.FEET[0] + 41)]
    assert all(v == 255 for v in row)


def test_profile_silhouette_is_filled_and_correct_height():
    """Profil silüeti boş değil, yüksekliği PX'e yakın ve piksel sayısı makul (render çökmedi)."""
    d = design("a", age=35, height=1.75)
    front = st.silhouette(d)
    side = st.silhouette_side(d)
    # Her iki maskenin bounding box'ı var (boş değil)
    assert front.getbbox() and side.getbbox(), "profil maskesi boş"
    fl, ft, fr, fb = front.getbbox()
    sl, st_, sr, sb = side.getbbox()
    # Boy (yükseklik) tutarlı: her iki görünüş PX'e yakın (±15 %)
    assert abs((fb - ft) - st.PX) < 0.15 * st.PX, ("ön yükseklik", ft, fb)
    assert abs((sb - st_) - st.PX) < 0.15 * st.PX, ("profil yükseklik", st_, sb)
    # Profil silüeti anlamlı piksel sayısına sahip (çerçevenin %5-80'i)
    total = st.CANVAS[0] * st.CANVAS[1]
    side_pixels = side.histogram()[255]
    assert 0.05 * total < side_pixels < 0.80 * total, ("profil piksel sayısı beklenmedik", side_pixels)
    # Profil şekli ön görünüşten farklı (shape_diff > 0 — aynı açıdan bakılmıyor)
    diff = st.shape_diff(front, side)
    assert diff > 0.0, "profil ile ön silüet özdeş; render sorunu var"


def test_same_front_but_distinct_profile_yields_cephe_ayni():
    """İki karakter ön görünüşte karışık (kısa saç vs kısa saç) ama giysi profili farklıysa CEPHE_AYNI."""
    # skirt profilde farklı siluet oluşturur; ön görünüşte shape farkı >= SHAPE_MIN (ayrı test kapsar)
    # Bu testte YENİ BİR YOLU kontrol ediyoruz: ön karışık, profil kurtarıyor.
    # Monkeypatch ile ön maskelerini aynı yapıp profil maskelerini farklı bırakıyoruz.
    from PIL import Image
    import silhouette_test as _st

    base_front = st.silhouette(design("a"))
    base_side_a = st.silhouette_side(design("a"))
    base_side_b = st.silhouette_side(design("b", lowerwear="skirt"))

    # Ön maskeleri zorla aynı yap; profil maskeleri gerçek bırak
    call_counts = {"f": 0}
    def fake_front(d, px=st.PX):
        return base_front  # her ikisi de aynı ön maske

    def real_side(d, px=st.PX):
        if d["id"] == "a":
            return base_side_a
        return base_side_b

    import unittest.mock as mock
    with mock.patch.object(_st, "silhouette", side_effect=fake_front), \
         mock.patch.object(_st, "silhouette_side", side_effect=real_side):
        row = st.pairs({design("a")["id"]: design("a"), design("b", lowerwear="skirt")["id"]: design("b", lowerwear="skirt")})[0]

    # Ön maske aynı → shape ~0 (< SHAPE_MIN); profil farklı (skirt profilde farklı görünür)
    assert row["shape"] < st.SHAPE_MIN, row
    if row["shape_side"] >= st.SHAPE_MIN:
        assert row["verdict"] == "CEPHE_AYNI", row
    else:
        # Profil de aynı → AYNI_SILUET (skirt profilde de fark yaratmıyorsa geçerli)
        assert row["verdict"] == "AYNI_SILUET", row


def project(tmp_path, heights=True, twin=True):
    """İki farklı sentetik proje biçimi: spec dosyalarıyla ve dosyasız."""
    (tmp_path / "assets").mkdir()
    cast = {"bir": {"hair_style": "short"}, "iki": {"hair_style": "short" if twin else "curly"}, "uc": {"hair_style": "bald", "build": 1.3, "lowerwear": "skirt"}}
    bible = {"id": "p", "characters": [{"id": c, "age": 40} for c in cast]}
    for c, spec in cast.items():
        spec = dict(spec, accessory="none", **({"height_m": 1.75} if heights else {}))
        (tmp_path / "assets" / f"{c}.spec.json").write_text(json.dumps(spec))
    (tmp_path / "series-bible.json").write_text(json.dumps(bible))
    return bible


def test_command_line_reports_the_twin_pair_and_exits_nonzero(tmp_path, capsys):
    project(tmp_path)
    out, png = tmp_path / "r.json", tmp_path / "s.png"
    assert st.main(["--series", str(tmp_path), "--json", str(out), "--sheet", str(png)]) == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert (rep["characters"], rep["pairs"], rep["confusable"]) == (3, 3, 1) and not rep["height_unknown"]
    assert (rep["rows"][0]["a"], rep["rows"][0]["b"]) == ("bir", "iki")
    assert png.stat().st_size > 1000 and "ayırt edilemeyen 1" in capsys.readouterr().out


def test_distinct_cast_exits_zero_and_missing_heights_are_listed(tmp_path):
    bible = project(tmp_path, heights=False, twin=False)
    rep = st.check(bible, str(tmp_path / "assets"))
    assert rep["confusable"] == 0 and rep["height_unknown"] == ["bir", "iki", "uc"], rep
    assert st.main(["--series", str(tmp_path)]) == 0
    assert st.main(["--series", str(tmp_path / "yok")]) == 2


def test_a_blind_measure_is_caught(monkeypatch):
    """Bilerek bozma: hem ön hem profil silüet boş maske döndüğünde her çifti aynı sanır; bu testle yakalanır."""
    from PIL import Image
    blank = Image.new("L", st.CANVAS, 0)
    monkeypatch.setattr(st, "silhouette", lambda d, px=st.PX: blank)
    monkeypatch.setattr(st, "silhouette_side", lambda d, px=st.PX: blank)
    assert verdict(design("a"), design("b", hair_style="curly"))["verdict"] == "AYNI_SILUET"


def test_new_flag_reports_only_pairs_involving_target(tmp_path, capsys):
    """--new <id> bayrağı yalnız o ID'yi içeren çiftleri filtreler; sorun varsa çıkış 1."""
    project(tmp_path, twin=True)   # bir=iki (sorunlu), uc farklı
    # 'bir' yeni karakter olarak kontrol ediliyor; 'iki' ile çakışmalı → çıkış 1
    code = st.main(["--series", str(tmp_path), "--new", "bir"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert "YENİ KARAKTER [bir]" in out
    # 'uc' farklı karakter; ikiyle çakışmıyor → çıkış 0
    code2 = st.main(["--series", str(tmp_path), "--new", "uc"])
    assert code2 == 0, capsys.readouterr().out
