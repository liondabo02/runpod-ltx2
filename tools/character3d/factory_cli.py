"""Universal Character Factory CLI — kanıt üretir, sahte PASS üretmez.

    python -m tools.character3d.factory_cli capabilities --out caps.json
    python -m tools.character3d.factory_cli demo --out demo.json
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO / "ahos_core") not in sys.path:
    sys.path.insert(0, str(REPO / "ahos_core"))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ahos import character_contract as CC  # noqa: E402
from ahos import character_library as CL  # noqa: E402
from ahos import rig2d  # noqa: E402
from tools.character3d import capabilities, design_flow, rig_contract  # noqa: E402

DEMO_STYLE = {"line": "kalın mürekkep", "shading": "düz renk", "palette_mode": "sıcak"}


def demo_bible() -> CC.UniverseBible:
    return CC.UniverseBible(universe_id="demo-evren", title="Demo Evren",
                            visual_style=DEMO_STYLE, palette=("#f4a261", "#264653"),
                            character_types=("humanoid_2d", "humanoid_3d"))


def rig2d_template() -> CC.CharacterRig:
    rig = rig2d.Rig2D.standard("template")
    return CC.CharacterRig(rig_id=rig.rig_id, spec_version="rig2d.v1",
                           bones=tuple(sorted(rig.controls)),
                           shape_keys=("blink.L", "blink.R", "smile", "mouth_open",
                                       "brow_up"),
                           actions=tuple(sorted(rig2d.builtin_actions())), engine="rig2d")


def rig3d_template() -> CC.CharacterRig:
    return CC.CharacterRig(rig_id="rig_factory.v1", spec_version=rig_contract.SPEC_SCHEMA,
                           bones=rig_contract.REQUIRED_BONES,
                           shape_keys=rig_contract.SHAPE_KEYS,
                           actions=tuple(rig_contract.ACTIONS), engine="blender")


def run_demo(root: str | Path) -> dict:
    """Uçtan uca: sözleşme → kaydet → bölüm 1/2/10 → süreklilik → senaryo analizi."""
    bible = demo_bible()
    library = CL.CharacterLibrary(root)
    payload = b"demo-humanoid-2d-model"
    record = CC.build_character_record(
        bible, character_id="lina", display_name="Lina", character_type="humanoid_2d",
        rig=rig2d_template(), files={"lina-model.json": CC.sha256_bytes(payload)},
        canonical_record_sha256=CC.sha256_bytes(payload),
        face_anchors={"eye_y": 0.61}, created_at="2026-01-01T00:00:00+00:00")
    saved = library.save(record, bible=bible)
    for episode, outfit, emotion in (("ep1", "canonical", "curious"),
                                     ("ep2", "winter", "joy"),
                                     ("ep10", "summer", "sad")):
        library.add_state(bible.universe_id, "lina",
                          CC.CharacterState(episode=episode, outfit_override=outfit,
                                            emotion=emotion))
    continuity = library.continuity(bible.universe_id, "lina")
    analysis = design_flow.analyze_script(
        "Sahne 1: @lina parkta yürür. Sahne 2: @dodo gelir. Sahne 3: @robo konuşur.",
        hints={"lina": {"type": "humanoid_2d"}, "dodo": {"type": "quadruped"},
               "robo": {"type": "humanoid_2d"}},
        library=library, production_id=bible.universe_id)
    return {"saved": saved, "continuity": continuity, "design": analysis,
            "identity_verified": library.verify_appearance(
                bible.universe_id, "lina", payload)["status"]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AHOS universal character factory")
    sub = parser.add_subparsers(dest="command", required=True)
    caps = sub.add_parser("capabilities")
    caps.add_argument("--out", default=None)
    demo = sub.add_parser("demo")
    demo.add_argument("--root", default=None)
    demo.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    if args.command == "capabilities":
        payload = capabilities.matrix()
    else:
        with tempfile.TemporaryDirectory(prefix="ahos-demo-") as folder:
            payload = run_demo(args.root or folder)
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if getattr(args, "out", None):
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    print(json.dumps({"command": args.command,
                      "status": payload.get("continuity", {}).get("verdict")
                      or payload.get("summary")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
