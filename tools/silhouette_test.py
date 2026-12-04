#!/usr/bin/env python3
"""Siluet testi: karakterler gölge halinde (tek renk) de birbirinden ayrılıyor mu?

Ölçü gerçek çizimden çıkar (puppet2d.draw_character, ön ve profil görünüş, aynı duruş):
  shape      : iki ön silüet aynı boya getirilip ayak ortasından üst üste konur; 1 - kesişim/birleşim (0 = aynı dış hat).
  shape_side : aynı ölçü profil görünüşü (view="side") için.
  height     : 1 - kısa boy / uzun boy (yan yana duran iki karakterin boy farkı).
Çift AYNI_SILUET sayılır: ön VE profil birden eşiğin altındaysa ve boy da ayırt etmiyorsa. Yalnız ön görünüşte
ayrılmayan ama profil tarafında ayrılan çift CEPHE_AYNI olarak işaretlenir (profil görünüşü kurtarıyor).
Boyu spec dosyasında olmayan karakterde boy farkı SAYILMAZ (varsayılan boy uydurmadır) ve rapora yazılır.
Bu bir rapordur; render kapısı değildir. Eşikler sezgiseldir, tasarım onayı insandadır.

Kullanım:
  python tools/silhouette_test.py --series series/<id> [--assets <dizin>] [--json r.json] [--sheet s.png]
  python tools/silhouette_test.py --series series/<id> --new <karakter-id>   # yeni karakteri mevcut kadroyla karşılaştır
Çıkış kodu: 0 ayırt edilemeyen çift yok, 1 var (AYNI_SILUET veya --new ile CEPHE_AYNI dahil), 2 okunamadı.
Yalnız depo kodu + Pillow; ağ ve harcama yok.
"""
import argparse, json, os, sys

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import puppet2d as pp  # noqa: E402

SHAPE_MIN = 0.08          # saç biçimi/şapka/yapı gibi gözle seçilen tek bir dış hat farkı bunun üstünde ölçülür
HEIGHT_MIN = 0.10         # yan yana boy farkı en az %10 ise boy tek başına ayırır
PX = 400                  # karşılaştırma boyu (piksel)
CANVAS = (900, 720)
FEET = (450, 640)
_KEY = (1, 254, 2)        # arka plan doldurma rengi (çizimde kullanılmayan)


def silhouette(design, px=PX):
    """Karakterin 'px' boyunda dolu ön silüeti ('L': 255 = karakter). Beyaz göz/giysi delik olmaz: dışarıdan bağlı zemin silinir."""
    cv = pp.Cv(CANVAS[0], CANVAS[1], 1)
    pose = pp._standing(0.0)
    pose.update(aL=[0.0, 0.25], aR=[0.0, -0.25], lL=0.0, lR=0.0, yaw=0.0, view="front", head=[0.0, 0.0, 0.0])
    st = {"mouth": "X", "blink": 0, "emotion": "neutral", "hide": ("shadow",)}
    pp.draw_character(cv, design, pose, st, FEET[0], FEET[1], px / design["height"], 0.0)
    img = cv.img.convert("RGB")
    ImageDraw.floodfill(img, (0, 0), _KEY, thresh=0)
    r, g, b = img.split()
    ground = ImageChops.multiply(ImageChops.multiply(r.point(lambda v: 255 if v == _KEY[0] else 0), g.point(lambda v: 255 if v == _KEY[1] else 0)),
                                 b.point(lambda v: 255 if v == _KEY[2] else 0))
    return ImageChops.invert(ground)


def silhouette_side(design, px=PX):
    """Karakterin 'px' boyunda dolu profil (view='side') silüeti. Aynı zemin-silme tekniği kullanılır."""
    cv = pp.Cv(CANVAS[0], CANVAS[1], 1)
    pose = pp._standing(0.0)
    pose.update(aL=[0.0, 0.0], aR=[0.0, 0.0], lL=0.0, lR=0.0, yaw=1.0, view="side", head=[0.0, 0.0, 0.0])
    st = {"mouth": "X", "blink": 0, "emotion": "neutral", "hide": ("shadow",)}
    pp.draw_character(cv, design, pose, st, FEET[0], FEET[1], px / design["height"], 0.0)
    img = cv.img.convert("RGB")
    ImageDraw.floodfill(img, (0, 0), _KEY, thresh=0)
    r, g, b = img.split()
    ground = ImageChops.multiply(ImageChops.multiply(r.point(lambda v: 255 if v == _KEY[0] else 0), g.point(lambda v: 255 if v == _KEY[1] else 0)),
                                 b.point(lambda v: 255 if v == _KEY[2] else 0))
    return ImageChops.invert(ground)


def shape_diff(a, b):
    inter = ImageChops.multiply(a, b).histogram()[255]
    union = ImageChops.lighter(a, b).histogram()[255]
    return 1.0 - inter / union if union else 0.0


def pairs(designs, height_known=None):
    """Bütün çiftlerin ön + profil ölçümü, en kötü önce. height_known: {id: bool}; None -> hepsi biliniyor.

    Karar ağacı:
      AYRI       — ön görünüş yeterince farklı (shape >= SHAPE_MIN) VEYA boy ayırıyor (gap >= HEIGHT_MIN)
      CEPHE_AYNI — ön görünüş ve boy ayırt etmiyor, ancak profil görünüşü yeterince farklı
      AYNI_SILUET— ön, profil VE boy; üçü de ayırt etmiyor → tasarımcıya bildirilmeli
    """
    ids = sorted(designs)
    masks_f = {i: silhouette(designs[i]) for i in ids}
    masks_s = {i: silhouette_side(designs[i]) for i in ids}
    rows = []
    for n, a in enumerate(ids):
        for b in ids[n + 1:]:
            ha, hb = designs[a]["height"], designs[b]["height"]
            known = height_known is None or bool(height_known.get(a) and height_known.get(b))
            shape = shape_diff(masks_f[a], masks_f[b])
            shape_s = shape_diff(masks_s[a], masks_s[b])
            gap = 1.0 - min(ha, hb) / max(ha, hb) if known else None
            front_ok = shape >= SHAPE_MIN
            height_ok = gap is not None and gap >= HEIGHT_MIN
            side_ok = shape_s >= SHAPE_MIN
            if front_ok or height_ok:
                verd = "AYRI"
            elif side_ok:
                verd = "CEPHE_AYNI"   # ön görünüş aynı; profil kurtarıyor
            else:
                verd = "AYNI_SILUET"  # ön + profil + boy; hiçbiri ayırt etmiyor
            rows.append({"a": a, "b": b,
                         "shape": round(shape, 4), "shape_side": round(shape_s, 4),
                         "height": None if gap is None else round(gap, 4),
                         "verdict": verd})
    return sorted(rows, key=lambda r: (r["verdict"] not in ("AYNI_SILUET", "CEPHE_AYNI"), r["verdict"] != "AYNI_SILUET", r["shape"], r["a"], r["b"]))


def check(bible, assets_dir):
    designs = pp.designs_for(bible, assets_dir)
    known = {}
    for cid in designs:
        path = os.path.join(assets_dir, f"{cid}.spec.json")
        known[cid] = False
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                known[cid] = "height_m" in json.load(f)
    rows = pairs(designs, known)
    same = [r for r in rows if r["verdict"] == "AYNI_SILUET"]
    cephe = [r for r in rows if r["verdict"] == "CEPHE_AYNI"]
    return {"characters": len(designs), "pairs": len(rows),
            "confusable": len(same), "confusable_front": len(cephe),
            "height_unknown": sorted(c for c, k in known.items() if not k),
            "thresholds": {"shape_min": SHAPE_MIN, "height_min": HEIGHT_MIN}, "rows": rows}


def problems(report):
    """Sade dille sorun listesi (kapı biçimi; şu an yalnız rapor).

    SAME_SILHOUETTE : ön + profil görünüşte ve boy farkında da ayrılmıyor → ciddi sorun.
    FRONT_CONFUSABLE: ön görünüşte ayrılmıyor; profil kurtarıyor → uyarı.
    """
    out = []
    for r in report["rows"]:
        v = r.get("verdict", "")
        shape_s = r.get("shape_side")
        side_str = "" if shape_s is None else f", profil farkı %{100 * shape_s:.1f}"
        if v == "AYNI_SILUET":
            out.append({"engine": "character", "rule": "SAME_SILHOUETTE", "why":
                        f"{r['a']} ile {r['b']} ön ve profil görünüşte gölge halinde ayrılmıyor "
                        f"(ön farkı %{100 * r['shape']:.1f}{side_str}"
                        + (", boy bilinmiyor" if r["height"] is None else f", boy farkı %{100 * r['height']:.1f}")
                        + "): saç biçimi, şapka, yapı ya da boy ile ayrıştırılmalı"})
        elif v == "CEPHE_AYNI":
            out.append({"engine": "character", "rule": "FRONT_CONFUSABLE", "why":
                        f"{r['a']} ile {r['b']} ön görünüşte gölge halinde ayrılmıyor "
                        f"(ön farkı %{100 * r['shape']:.1f}{side_str}"
                        + (", boy bilinmiyor" if r["height"] is None else f", boy farkı %{100 * r['height']:.1f}")
                        + "): profil görünüşü yeterli; ön planda da ayrışması isteniyorsa dış hatta fark ekle"})
    return out


def sheet(designs, path, cols=6):
    """İnsan bakışı için siyah silüet sayfası (gerçek boy oranıyla)."""
    ids = sorted(designs)
    tallest = max(designs[i]["height"] for i in ids)
    cell_w, cell_h = 340, 460
    out = Image.new("L", (cell_w * min(cols, len(ids)), cell_h * ((len(ids) + cols - 1) // cols)), 255)
    for n, cid in enumerate(ids):
        px = 380 * designs[cid]["height"] / tallest
        mask = silhouette(designs[cid], px)
        crop = mask.crop((FEET[0] - cell_w // 2, FEET[1] - 420, FEET[0] + cell_w // 2, FEET[1] + 20))
        x, y = (n % cols) * cell_w, (n // cols) * cell_h
        out.paste(ImageChops.invert(crop), (x, y))
        ImageDraw.Draw(out).text((x + 8, y + 444), cid, fill=0)
    out.save(path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--series", required=True)
    ap.add_argument("--assets")
    ap.add_argument("--json")
    ap.add_argument("--sheet")
    ap.add_argument("--new", metavar="ID",
                    help="Yeni karakter ID'si: yalnızca bu karakteri içeren çiftleri filtreler. "
                         "AYNI_SILUET veya CEPHE_AYNI varsa çıkış kodu 1.")
    a = ap.parse_args(argv)
    assets = a.assets or os.path.join(a.series, "assets")
    try:
        with open(os.path.join(a.series, "series-bible.json"), encoding="utf-8") as f:
            bible = json.load(f)
        report = check(bible, assets)
    except (OSError, ValueError, KeyError) as e:
        print("okunamadı: %s" % e)
        return 2
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
    if a.sheet:
        sheet(pp.designs_for(bible, assets), a.sheet)

    if a.new:
        # Yeni karakter kabulü: yalnız bu ID'yi içeren çiftleri göster
        rows = [r for r in report["rows"] if r["a"] == a.new or r["b"] == a.new]
        bad = [r for r in rows if r["verdict"] in ("AYNI_SILUET", "CEPHE_AYNI")]
        print("YENİ KARAKTER [%s] | %d çift incelendi | %d sorunlu" % (a.new, len(rows), len(bad)))
        for p in problems({"rows": rows})[:30]:
            print(" -", p["why"].encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace"))
        return 1 if bad else 0

    print("karakter %d | çift %d | ayırt edilemeyen %d (ön+profil) | ön-only %d | boyu bilinmeyen %d"
          % (report["characters"], report["pairs"], report["confusable"],
             report["confusable_front"], len(report["height_unknown"])))
    for p in problems(report)[:30]:
        print(" -", p["why"].encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8", "replace"))
    return 1 if report["confusable"] else 0


if __name__ == "__main__":
    sys.exit(main())
