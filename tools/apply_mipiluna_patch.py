"""Q99-017: Mipiluna undefined-icon patch uygulayıcı.

Kullanım:
    python tools/apply_mipiluna_patch.py --www-dir <runtime/www klasörü>

www/ klasörü varken çalıştır. Yoksa dosyalar üretildiğinde çalıştırılır.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PATCHES = {
    "play-games.js": [
        (
            r"(card\.querySelector\('span'\)\.innerHTML=illustratedIcon\(ART_ICONS\[card\.dataset\.game\]\))",
            r"card.querySelector('span').innerHTML=illustratedIcon(ART_ICONS[card.dataset.game]||ART_ICONS.explore)",
        ),
    ],
    "simulations.js": [
        (
            r"(card\.querySelector\('span'\)\.innerHTML=illustratedIcon\(ART_ICONS\[id\]\))",
            r"card.querySelector('span').innerHTML=illustratedIcon(ART_ICONS[id]||ART_ICONS.explore)",
        ),
    ],
}


def apply(www_dir: str | Path) -> dict:
    root = Path(www_dir)
    if not root.is_dir():
        return {"ok": False, "reason": f"www dizini bulunamadı: {root}"}

    results = []
    for filename, replacements in PATCHES.items():
        fp = root / filename
        if not fp.exists():
            results.append({"file": filename, "status": "SKIP", "reason": "dosya yok"})
            continue
        text = fp.read_text(encoding="utf-8")
        changed = False
        for pattern, replacement in replacements:
            new_text = re.sub(pattern, replacement, text)
            if new_text != text:
                text = new_text
                changed = True
        if changed:
            fp.write_text(text, encoding="utf-8")
            results.append({"file": filename, "status": "PATCHED"})
        else:
            results.append({"file": filename, "status": "ALREADY_APPLIED"})

    # SKIP kabul edilir (dosya yok = patch uygulanamaz ama başarısızlık değil)
    all_ok = all(r["status"] in ("PATCHED", "ALREADY_APPLIED", "SKIP") for r in results)
    return {"ok": all_ok, "results": results}


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--www-dir", required=True)
    args = parser.parse_args(argv)
    result = apply(args.www_dir)
    for r in result.get("results", []):
        print(f"  {r['file']}: {r['status']}")
    if not result["ok"]:
        print("HATA:", result.get("reason", "bazı dosyalar eksik"))
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
