"""Bağımsız QA işçisi: ayrı süreçte çalışır, artefaktları **kendisi** okur ve doğrular.

Üretici worker bu süreci ayrı bir Python process'i olarak başlatır. QA:
1. dosyaları yeniden açar ve SHA-256'yı **kendi** hesaplar (üreticinin verdiği hash ile karşılaştırır),
2. `studio_qa.verify_production` motorunu çalıştırır,
3. `central_bridge.build_qa_evidence` ile kanıt üretir.

Sadece `independent=True` bayrağı yok; kanıt gerçek dosya okumasına dayanır.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ""):  # dosya olarak çalıştırıldığında paket kökünü ekle
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ahos import central_bridge as B  # noqa: E402
from ahos import studio_qa  # noqa: E402

LEAD_SCRIPT = Path(__file__).resolve().with_name("qa_lead.py")


def _video_checks(raw: dict) -> list[dict]:
    """QA motorunun `checks` sözlüğünü ölçüm değerleriyle birlikte listeye çevirir."""
    checks = []
    measurements = raw.get("measurements") or {}
    for name, ok in (raw.get("checks") or {}).items():
        source, nested = B.QA_CHECK_VALUE.get(name, (None, None))
        value = measurements.get(source) if source else None
        if nested and isinstance(value, dict):
            value = value.get(nested)
        checks.append({"name": name, "ok": bool(ok), "value": value})
    return checks


def _measure_style(png_paths: list[Path]) -> dict:
    """Kontur oranı + kontrast; `studio_qa` ile **aynı** eşikler (0.0015 / 25.0), düşürülmüş değil."""
    from PIL import Image

    outline = (26, 26, 31)
    tolerance = 8
    ratios: list[float] = []
    contrasts: list[float] = []
    for path in png_paths:
        try:
            with Image.open(path) as image:
                frame = image.convert("RGB")
        except Exception:  # noqa: BLE001 - bozuk dosya ölçülemez
            continue
        width, height = frame.size
        pixels = frame.load()
        total = hits = 0
        lumas: list[float] = []
        for y in range(0, height, 4):
            for x in range(0, width, 4):
                pixel = pixels[x, y]
                total += 1
                lumas.append(0.2126 * pixel[0] + 0.7152 * pixel[1] + 0.0722 * pixel[2])
                if all(abs(pixel[i] - outline[i]) <= tolerance for i in range(3)):
                    hits += 1
        if total:
            ratios.append(hits / total)
        if lumas:
            lumas.sort()
            cut = max(1, len(lumas) // 20)
            contrasts.append(sum(lumas[-cut:]) / cut - sum(lumas[:cut]) / cut)
    ratio = round(sum(ratios) / len(ratios), 5) if ratios else 0.0
    contrast = round(sum(contrasts) / len(contrasts), 2) if contrasts else 0.0
    return {"style_outline_ok": {"ok": ratio >= 0.0015, "value": ratio},
            "style_contrast_ok": {"ok": contrast >= 25.0, "value": contrast}}


def _image_checks(artifacts: list[str]) -> list[dict]:
    """PNG/JSON artefaktları için gerçek ölçüm: açılabilirlik, JSON geçerliliği, stil kapısı."""
    from PIL import Image

    checks: list[dict] = []
    png_paths: list[Path] = []
    for path in artifacts:
        target = Path(path)
        suffix = target.suffix.lower()
        if suffix == ".png":
            try:
                with Image.open(target) as image:
                    image.verify()
                with Image.open(target) as image:
                    size = list(image.size)
                    image.load()
            except Exception:  # noqa: BLE001 - bozuk PNG okunamaz
                checks.append({"name": f"png_readable:{target.name}", "ok": False,
                               "value": None})
                continue
            png_paths.append(target)
            checks.append({"name": f"png_readable:{target.name}", "ok": True, "value": size})
        elif suffix == ".json":
            try:
                payload = json.loads(target.read_text(encoding="utf-8"))
            except ValueError:
                checks.append({"name": f"json_valid:{target.name}", "ok": False, "value": None})
                continue
            checks.append({"name": f"json_valid:{target.name}",
                           "ok": isinstance(payload, dict),
                           "value": len(payload) if isinstance(payload, dict) else 0})
    if png_paths:
        for name, payload in _measure_style(png_paths).items():
            checks.append({"name": name, "ok": bool(payload["ok"]), "value": payload["value"]})
    return checks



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
    if profile == "image":
        checks = _image_checks(artifacts)
        measurements = {check["name"]: check["value"] for check in checks}
        raw = {"passed": all(check["ok"] for check in checks), "checks": {},
               "measurements": measurements}
        engine_error = None
        engine_name = "image_checks (PIL + studio_qa._style_checks)"
    elif video and Path(video).is_file():
        raw = studio_qa.verify_production(video, **kwargs)
        measurements = raw.get("measurements") or {}
        checks = _video_checks(raw)
        engine_error = None
        engine_name = "studio_qa.verify_production"
    else:
        raw = {"passed": False, "checks": {}, "measurements": {}}
        measurements = {}
        checks = []
        engine_error = f"VIDEO_MISSING:{video}"
        engine_name = "studio_qa.verify_production"

    evidence = B.build_qa_evidence(
        production_id=production_id, mission_id_value=mission_id_value,
        artifacts=artifacts, expected_hashes=expected, qa_worker=qa_worker,
        producer_worker=producer, checks=checks)
    evidence["qa_passed"] = bool(raw.get("passed"))
    evidence["qa_engine"] = engine_name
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
    _record_qa_mission(request, evidence, qa_worker)
    return evidence


def _record_qa_mission(request: dict, evidence: dict, qa_worker: str) -> None:
    """QA görevini merkezi kuyruktan **claim** eder ve bağımsız ikinci imzayla kapatır.

    Yetki PID'e değil, kuyruğun verdiği lease'e dayanır: yalnız `qa_mission_id`
    için claim alan süreç bu kanıtı yazabilir. Kapanış imzası `qa-lead` sürecidir.
    """
    queue_db = str(request.get("queue_db") or "")
    qa_mission = str(request.get("qa_mission_id") or "")
    candidate = str(request.get("candidate_path") or "")
    if not (queue_db and qa_mission and Path(queue_db).is_file()):
        evidence["qa_claim"] = None
        return
    state: dict = {"mission_id": qa_mission}
    try:
        queue = B.open_queue(queue_db)
        claim = B.claim(queue, owner=qa_worker, lease_seconds=600,
                        mission_id_filter=qa_mission)
        if claim is None:
            state["claim"] = None
            state["status"] = "NOT_CLAIMED"
            evidence["qa_claim"] = state
            evidence["valid"] = False
            evidence["problems"].append("QA_CLAIM_NOT_GRANTED")
            return
        state["claim"] = {key: claim[key] for key in ("lease_owner", "lease_until", "attempts")}
        lead = None
        if candidate:
            candidate_path = Path(candidate)
            candidate_path.write_text(json.dumps(evidence, ensure_ascii=False),
                                      encoding="utf-8")
            vote_path = candidate_path.with_name("qa-lead-vote.json")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
            proc = subprocess.run([sys.executable, str(LEAD_SCRIPT), str(candidate_path),
                                   str(vote_path)], capture_output=True, text=True, env=env)
            state["lead_exit_code"] = proc.returncode
            if vote_path.is_file():
                lead = json.loads(vote_path.read_text(encoding="utf-8"))
        state["lead"] = lead
        if lead and lead.get("valid") and evidence.get("valid"):
            step = B.MissionStepResult(
                step=B.MissionStepSpec(step_id="qa", title="QA inspection",
                                       department="studio",
                                       required_capabilities=frozenset()),
                stage=B.WorkStage.COMPLETED, worker_id=qa_worker,
                worker_summary="medya/artefakt denetlendi",
                qa_summary="qa-lead kanıtı doğruladı", reason="qa-lead valid",
                qa_worker_id="qa-lead")
            result = B.MissionResult(mission_id=qa_mission, objective="QA inspection",
                                     manager_id=qa_worker,
                                     status=B.MissionStatus.COMPLETED, steps=[step],
                                     reason="qa-lead valid", qa_worker_id="qa-lead")
            queue.complete(qa_mission, owner=qa_worker, result=result)
            state["status"] = "COMPLETED"
        else:
            queue.fail(qa_mission, owner=qa_worker, error="QA_INSPECTION_REJECTED",
                       retry_delay_seconds=0)
            state["status"] = "FAILED"
    except Exception as exc:  # noqa: BLE001 - kuyruk hatası kanıtı geçersiz kılar
        state["error"] = f"{type(exc).__name__}: {exc}"
        evidence["valid"] = False
        if "QA_CLAIM_FAILED" not in evidence["problems"]:
            evidence["problems"].append("QA_CLAIM_FAILED")
    evidence["qa_claim"] = state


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
