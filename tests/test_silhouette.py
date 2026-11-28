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
    assert row["verdict"] == "AYNI_SILUET" and row["shape"] < 0.02, row
    why = st.problems({"rows": [row]})[0]
    assert why["rule"] == "SAME_SILHOUETTE" and "a ile b" in why["why"]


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
    """Bilerek bozma: silüet yerine boş maske dönen bir ölçü her çifti aynı sanır; ayrı olması gereken çift bunu yakalar."""
    from PIL import Image
    monkeypatch.setattr(st, "silhouette", lambda d, px=st.PX: Image.new("L", st.CANVAS, 0))
    assert verdict(design("a"), design("b", hair_style="curly"))["verdict"] == "AYNI_SILUET"
