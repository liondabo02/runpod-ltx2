"""Bağımsız QA işçisi: ayrı süreçte çalışır, artefaktları **kendisi** okur ve doğrular.

Üretici worker bu süreci ayrı bir Python process'i olarak başlatır. QA:
1. dosyaları yeniden açar ve SHA-256'yı **kendi** hesaplar (üreticinin verdiği hash ile karşılaştırır),
2. `studio_qa.verify_production` motorunu çalıştırır,
3. `central_bridge.build_qa_evidence` ile kanıt üretir.

Sadece `independent=True` bayrağı yok; kanıt gerçek dosya okumasına dayanır.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):  # dosya olarak çalıştırıldığında paket kökünü ekle
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ahos import central_bridge as B  # noqa: E402
from ahos import studio_qa  # noqa: E402


def inspect(request: dict) -> dict:
    """QA isteğini gerçek dosya okumasıyla değerlendirir; kanıt sözlüğü döndürür."""
    started = datetime.now(timezone.utc)
    artifacts = [str(item) for item in (request.get("artifacts") or [])]
    expected = dict(request.get("expected_hashes") or {})
    video = str(request.get("video") or "")
    profile = str(request.get("profile") or "single-shot")
    production_id = str(request.get("production_id") or "")
    mission_id_value = str(request.get("mission_id") or "")
    qa_worker = str(request.get("qa_worker") or "qa-01")
    producer = str(request.get("producer_worker") or "")

    kwargs: dict = {"expected_seconds": float(request.get("expected_seconds") or 0.0),
                    "expects_voice": bool(request.get("expects_voice", False))}
    if profile == "single-shot":
        kwargs["min_cuts"] = 0
    if video and Path(video).is_file():
        raw = studio_qa.verify_production(video, **kwargs)
        engine_error = None
    else:
        raw = {"passed": False, "checks": {}, "measurements": {}}
        engine_error = f"VIDEO_MISSING:{video}"

    checks = []
    measurements = raw.get("measurements") or {}
    for name, ok in (raw.get("checks") or {}).items():
        source, nested = B.QA_CHECK_VALUE.get(name, (None, None))
        value = measurements.get(source) if source else None
        if nested and isinstance(value, dict):
            value = value.get(nested)
        checks.append({"name": name, "ok": bool(ok), "value": value})

    evidence = B.build_qa_evidence(
        production_id=production_id, mission_id_value=mission_id_value,
        artifacts=artifacts, expected_hashes=expected, qa_worker=qa_worker,
        producer_worker=producer, checks=checks)
    evidence["qa_passed"] = bool(raw.get("passed"))
    evidence["qa_engine"] = "studio_qa.verify_production"
    evidence["measurements"] = measurements
    if engine_error:
        evidence["problems"].append(engine_error)
        evidence["valid"] = False
    if not evidence["qa_passed"]:
        evidence["valid"] = False
        if "QA_ENGINE_FAILED" not in evidence["problems"]:
            evidence["problems"].append("QA_ENGINE_FAILED")
    finished = datetime.now(timezone.utc)
    evidence["qa_process"] = {
        "pid": __import__("os").getpid(),
        "python": sys.executable,
        "script": str(Path(__file__).resolve()),
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "artifacts_read": len(evidence.get("artifact_hashes") or {}),
        "profile": profile,
    }
    return evidence


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 2:
        print("kullanım: qa_worker.py <request.json> <evidence.json>", file=sys.stderr)
        return 2
    request = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    evidence = inspect(request)
    Path(args[1]).write_text(json.dumps(evidence, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    print(json.dumps({"pid": evidence["qa_process"]["pid"],
                      "qa_passed": evidence["qa_passed"],
                      "valid": evidence["valid"],
                      "failed_checks": evidence["failed_checks"],
                      "problems": evidence["problems"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
