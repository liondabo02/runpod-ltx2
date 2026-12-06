"""16 karakter kanon matrisi: READY / PARTIAL / BLOCKED — gerçek dosyalardan.

Kanonik referans PNG'leri tek tek hash'lenir; her karakterin v1 klasörü kendi
GLB/spec'i ile denetlenir. Aden'in özellikleri başka karaktere **kopyalanmaz**.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from . import verify_character_3d

REPO_ROOT = Path(__file__).resolve().parents[2]
REFERENCE_DIR = REPO_ROOT / "studio" / "reference" / "owner_accepted_roster_v1" / "characters"
LIBRARY_DIR = REPO_ROOT / "studio" / "assets" / "character-library"


def canon_references(reference_dir: str | Path | None = None) -> list[dict]:
    folder = Path(reference_dir or REFERENCE_DIR)
    rows = []
    if not folder.is_dir():
        return rows
    for png in sorted(folder.glob("*.png")):
        match = re.match(r"^(\d+)_(.+)$", png.stem)
        if not match:
            continue
        rows.append({"index": int(match.group(1)),
                     "character_id": match.group(2).lower(),
                     "reference": str(png),
                     "reference_sha256": verify_character_3d.sha256_file(png)})
    return rows


def build_matrix(root: str | Path | None = None,
                 reference_dir: str | Path | None = None,
                 open_blend: bool = False) -> list[dict]:
    base = Path(root or REPO_ROOT)
    library = base / "studio" / "assets" / "character-library"
    rows: list[dict] = []
    for ref in canon_references(reference_dir):
        asset_dir = library / ref["character_id"] / "v1"
        row = dict(ref, asset_dir=str(asset_dir), status="BLOCKED",
                   reasons=[], armature=False, weighting=False, actions=False,
                   spec_bones=None, glb_sha256_match=False)
        if not asset_dir.is_dir():
            row["reasons"].append("ASSET_DIR_MISSING")
            rows.append(row)
            continue
        report = verify_character_3d.verify_character(asset_dir, open_blend=open_blend)
        row.update({
            "verify_status": report["status"],
            "armature": report["armature_verified"],
            "weighting": report["weighting_verified"],
            "actions": report["actions_verified"],
            "spec_bones": (report.get("spec") or {}).get("bones"),
            "glb_sha256_match": bool(
                (report["checks"].get("glb_sha256_match") or {}).get("ok")),
            "reasons": report["problems"][:8],
        })
        if report["status"] == "PASS":
            row["status"] = "READY"
        elif report["status"] in {"FAIL", "PARTIAL"}:
            row["status"] = "PARTIAL"
        else:
            row["status"] = "BLOCKED"
        rows.append(row)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="16 karakter 3D kanon matrisi")
    parser.add_argument("--out", default=None)
    parser.add_argument("--open-blend", action="store_true")
    args = parser.parse_args(argv)
    rows = build_matrix(open_blend=args.open_blend)
    for row in rows:
        print(f"{row['index']:02d} {row['character_id']:<10} {row['status']:<8} "
              f"armature={row['armature']} weighting={row['weighting']} "
              f"actions={row['actions']} bones={row['spec_bones']} "
              f"sha_ok={row['glb_sha256_match']}")
    summary = {status: sum(1 for row in rows if row["status"] == status)
               for status in ("READY", "PARTIAL", "BLOCKED")}
    print(json.dumps({"total": len(rows), "summary": summary}, ensure_ascii=False))
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"rows": rows, "summary": summary},
                                     ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
