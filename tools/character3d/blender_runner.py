"""Blender çalıştırıcı: kurulu mu, gerçek headless koşu, yoksa dürüst BLOCKED.

Blender'ı **kurma**z ve PATH'i değiştirmez; yalnız arar ve raporlar.
"""
from __future__ import annotations

import glob
import os
import shutil
import subprocess
from pathlib import Path

CANDIDATE_PATTERNS = (
    r"C:\Program Files\Blender Foundation\Blender*\blender.exe",
    r"C:\Program Files\Blender*\blender.exe",
    r"C:\Program Files (x86)\Blender Foundation\Blender*\blender.exe",
    r"C:\blender*\blender.exe",
    r"C:\tools\blender*\blender.exe",
    str(Path.home() / "scoop" / "apps" / "blender" / "current" / "blender.exe"),
    str(Path.home() / "AppData" / "Local" / "Programs" / "Blender*" / "blender.exe"),
)


class BlenderUnavailable(RuntimeError):
    """Blender executable bulunamadı."""

    def __init__(self, searched: list[str]):
        self.searched = searched
        super().__init__("BLENDER_NOT_FOUND")


def searched_paths() -> list[str]:
    rows = []
    for name in ("AHOS_BLENDER", "BLENDER"):
        value = os.environ.get(name)
        rows.append(f"env:{name}={value or '<unset>'}")
    rows.append(f"PATH:which(blender)={shutil.which('blender') or '<none>'}")
    rows.extend(f"glob:{pattern}" for pattern in CANDIDATE_PATTERNS)
    return rows


def find_blender() -> str | None:
    """Kurulu Blender'ı arar (env -> PATH -> bilinen kurulum yolları)."""
    for name in ("AHOS_BLENDER", "BLENDER"):
        value = os.environ.get(name)
        if value and Path(value).is_file():
            return str(Path(value))
    found = shutil.which("blender")
    if found:
        return found
    for pattern in CANDIDATE_PATTERNS:
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    return None


def require_blender() -> str:
    exe = find_blender()
    if not exe:
        raise BlenderUnavailable(searched_paths())
    return exe


def run_script(blender: str, script: str | Path, args=(), blend: str | Path | None = None,
               timeout: float = 1800.0) -> dict:
    """`blender -b <blend> --factory-startup --python <script> -- <args>` gerçek koşu."""
    command = [blender, "-b"]
    if blend:
        command.append(str(blend))
    command += ["--factory-startup", "--python", str(script), "--",
                *[str(item) for item in args]]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    return {"command": command, "returncode": proc.returncode,
            "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-4000:]}


def reopen_blend(blend_path: str | Path, verify_script: str | Path,
                 out_json: str | Path | None = None) -> dict:
    """Blender varsa .blend'i bağımsız süreçte açar; yoksa BLOCKED döner."""
    blend = Path(blend_path)
    if not blend.is_file():
        return {"status": "BLOCKED", "reason": "BLEND_MISSING", "blend": str(blend)}
    try:
        exe = require_blender()
    except BlenderUnavailable as exc:
        return {"status": "BLOCKED", "reason": str(exc), "searched": exc.searched,
                "blend": str(blend)}
    args = [str(out_json)] if out_json else []
    result = run_script(exe, verify_script, args, blend=blend)
    result.update({"status": "RAN", "blender": exe, "blend": str(blend)})
    return result
