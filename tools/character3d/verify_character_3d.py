"""Karakter 3D doğrulama: manifest kimliği + rig spec + GLB + (varsa) Blender reopen.

Çıktı: `PASS` / `FAIL` / `PARTIAL` / `BLOCKED`. Sahte PASS yok:
armature/weight/action kanıtı gerçek dosyadan okunur.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from . import blender_runner, glb_inspect, rig_contract

REPO_ROOT = Path(__file__).resolve().parents[2]
OPEN_SCRIPT = REPO_ROOT / "tools" / "studio_backends" / "verify_rig.py"


def sha256_file(path: str | Path) -> str | None:
    target = Path(path)
    if not target.is_file():
        return None
    return hashlib.sha256(target.read_bytes()).hexdigest()


def find_spec(character_dir: Path) -> tuple[Path | None, str]:
    for name in ("rig-spec.json", "rig-spec-source.json"):
        candidate = character_dir / name
        if candidate.is_file():
            return candidate, name
    return None, ""


def verify_character(character_dir: str | Path, *, contract: bool = True,
                     open_blend: bool = True, min_meshes: int = 5,
                     min_vertices: int = 500,
                     require_actions: list[str] | tuple[str, ...] | None = None) -> dict:
    root = Path(character_dir)
    checks: dict[str, dict] = {}
    problems: list[str] = []

    def add(name: str, ok: bool, value=None) -> None:
        checks[name] = {"ok": bool(ok), "value": value}
        if not ok and name not in problems:
            problems.append(name)

    report: dict = {"character_dir": str(root), "checks": checks, "problems": problems,
                    "armature_verified": False, "weighting_verified": False,
                    "actions_verified": False, "glb": None, "spec": None,
                    "blender": {"status": "NOT_RUN"}}
    add("dir_exists", root.is_dir(), str(root))
    if not root.is_dir():
        report["status"] = "BLOCKED"
        return report

    manifest: dict = {}
    manifest_path = root / "model-manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except ValueError:
            manifest = {}
    add("manifest_present", bool(manifest), manifest.get("schema"))
    report["manifest"] = {"schema": manifest.get("schema"),
                          "rig_status": manifest.get("rig_status"),
                          "identity_status": manifest.get("identity_status"),
                          "source_sha256": manifest.get("source_sha256")}

    files = manifest.get("model_files") or {}
    blend_rel = (files.get("blend") or {}).get("path")
    glb_rel = (files.get("glb") or {}).get("path")
    blends = sorted(root.glob("*.blend"))
    glbs = sorted(root.glob("*.glb"))
    blend = root / str(blend_rel) if blend_rel else (blends[0] if blends else root / "model.blend")
    glb = root / str(glb_rel) if glb_rel else (glbs[0] if glbs else root / "model.glb")
    add("blend_present", blend.is_file(), blend.name)
    add("glb_present", glb.is_file(), glb.name)
    if not blend.is_file() or not glb.is_file():
        report["status"] = "BLOCKED"
        return report

    blend_sha = sha256_file(blend)
    glb_sha = sha256_file(glb)
    expected_blend = (files.get("blend") or {}).get("sha256")
    expected_glb = (files.get("glb") or {}).get("sha256")
    report["hashes"] = {"blend": blend_sha, "glb": glb_sha}
    add("blend_sha256_match", bool(expected_blend) and blend_sha == expected_blend,
        {"expected": expected_blend, "actual": blend_sha})
    add("glb_sha256_match", bool(expected_glb) and glb_sha == expected_glb,
        {"expected": expected_glb, "actual": glb_sha})


    spec_path, spec_name = find_spec(root)
    if spec_path is None:
        add("spec_valid", False, "SPEC_MISSING")
        report["spec"] = {"ok": False, "problems": ["SPEC_MISSING"]}
    else:
        try:
            spec = rig_contract.load_spec(spec_path)
            result = rig_contract.validate_spec(spec)
        except rig_contract.SpecError as exc:
            result = {"ok": False, "problems": [str(exc)], "bones": 0}
        report["spec"] = dict(result, file=spec_name)
        add("spec_valid", bool(result.get("ok")) if contract else True,
            {"file": spec_name, "bones": result.get("bones"),
             "problems": result.get("problems")})

    inspection = glb_inspect.inspect_glb(
        glb, expected_sha256=expected_glb,
        contract={"schema": rig_contract.SPEC_SCHEMA} if contract else None,
        min_meshes=min_meshes, min_vertices=min_vertices,
        require_actions=require_actions)
    report["glb"] = inspection
    for name, row in (inspection.get("checks") or {}).items():
        add(f"glb.{name}", bool(row.get("ok")), row.get("value"))

    glb_checks = inspection.get("checks") or {}
    report["armature_verified"] = all(
        bool(glb_checks.get(name, {}).get("ok"))
        for name in ("skin_present", "skin_has_joints", "inverse_bind_matrices",
                     "joints_contract_match"))
    report["weighting_verified"] = all(
        bool(glb_checks.get(name, {}).get("ok"))
        for name in ("joints_attribute", "weights_attribute", "weights_nonzero",
                     "weights_normalized", "joint_indices_in_range"))
    report["actions_verified"] = all(
        bool(glb_checks.get(name, {}).get("ok"))
        for name in ("animations_present", "animation_actions",
                     "animation_channels", "animation_lengths"))
    add("armature_verified", report["armature_verified"])
    add("weighting_verified", report["weighting_verified"])
    add("actions_verified", report["actions_verified"])

    if open_blend:
        reopen_out = root / "verify-reopen.json"
        result = blender_runner.reopen_blend(blend, OPEN_SCRIPT, reopen_out)
        report["blender"] = {key: result.get(key) for key in
                             ("status", "reason", "blender", "returncode", "searched")}
        if result.get("status") == "RAN":
            payload = {}
            if reopen_out.is_file():
                try:
                    payload = json.loads(reopen_out.read_text(encoding="utf-8"))
                except ValueError:
                    payload = {}
            report["blender"]["report"] = payload
            add("blend_reopened", result.get("returncode") == 0
                and payload.get("status") == "OK", payload.get("problems"))
        else:
            add("blend_reopened", True, None)
            checks["blend_reopened"]["status"] = "BLOCKED"
    else:
        add("blend_reopened", True, None)
        checks["blend_reopened"]["status"] = "SKIPPED"

    hard_fail = [name for name, row in checks.items()
                 if row.get("ok") is not True and row.get("status") != "BLOCKED"]
    reopen_blocked = checks.get("blend_reopened", {}).get("status") == "BLOCKED"
    if inspection.get("status") != "PASS" or hard_fail:
        report["status"] = "FAIL"
    elif reopen_blocked:
        report["status"] = "PARTIAL"
    else:
        report["status"] = "PASS"
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AHOS character 3D doğrulama")
    parser.add_argument("character_dir")
    parser.add_argument("--out", default=None)
    parser.add_argument("--no-contract", action="store_true")
    parser.add_argument("--no-reopen", action="store_true")
    args = parser.parse_args(argv)
    report = verify_character(args.character_dir, contract=not args.no_contract,
                              open_blend=not args.no_reopen)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    print(json.dumps({"status": report["status"], "problems": report["problems"],
                      "armature": report["armature_verified"],
                      "weighting": report["weighting_verified"],
                      "actions": report["actions_verified"],
                      "blender": report["blender"].get("status")}, ensure_ascii=False))
    return {"PASS": 0, "PARTIAL": 0, "FAIL": 1, "BLOCKED": 2}.get(report["status"], 1)


if __name__ == "__main__":
    raise SystemExit(main())
