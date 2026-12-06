"""Offline regression evidence for flexible formats and documentary research."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TESTS = [
    "test_flexible_production.py", "test_studio_long_audio.py",
    "test_series_direction.py", "test_character_memory.py", "test_character_canon.py",
    "test_studio_rights_worker.py", "test_studio_timeline.py",
    "test_studio_voice_binding.py", "test_studio_eight_minute_contract.py",
    "test_studio_executor.py", "test_holding_studio_bridge.py", "test_studio_av.py",
    "test_studio_delivery_worker.py", "test_studio_offline_story_fixture.py",
    "test_studio_pipeline.py", "test_studio_acceptance.py", "test_animation_studio.py",
]
command = [sys.executable, "-m", "pytest", "-q", "-rs", "--no-header"]
command += ["tests/" + name for name in TESTS]
result = subprocess.run(command, cwd=ROOT / "ahos_core", capture_output=True,
                        text=True, encoding="utf-8", errors="replace")
report = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "cwd": str(ROOT / "ahos_core"), "command": command,
    "exit_code": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
}
target = ROOT / "docs" / "flexible-production-evidence.json"
target.write_text(json.dumps(report, indent=2), encoding="utf-8")
print(result.stdout, flush=True)
print(result.stderr, flush=True)
print("EXIT_CODE=" + str(result.returncode), flush=True)
print("generated_at=" + report["generated_at"], flush=True)
raise SystemExit(result.returncode)
