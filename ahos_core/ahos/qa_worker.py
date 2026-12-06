"""Bağımsız QA işçisi: ayrı süreçte çalışır, artefaktları **kendisi** okur ve doğrular.

Üretici worker bu süreci ayrı bir Python process'i olarak başlatır. QA:
1. dosyaları yeniden açar ve SHA-256'yı **kendi** hesaplar (üreticinin verdiği hash ile karşılaştırır),
2. `studio_qa.verify_production` motorunu çalıştırır,
3. `central_bridge.build_qa_evidence` ile kanıt üretir.

Sadece `independent=True` bayrağı yok; kanıt gerçek dosya okumasına dayanır.
"""
from __future__ import annotations

import hashlib
import json
import math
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



def _json_artifact(artifacts: list[str], suffix: str) -> dict | None:
    """Artefakt listesinden istenen JSON'u okur (bozuksa None)."""
    for path in artifacts:
        if str(path).lower().endswith(suffix):
            try:
                payload = json.loads(Path(path).read_text(encoding="utf-8"))
            except ValueError:
                return None
            return payload if isinstance(payload, dict) else None
    return None


def _number_ok(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)) and float(value) >= 0.0)


def _budget_checks(payload: dict | None, request: dict) -> list[dict]:
    """Bütçe raporu domain kapısı: şema, sayı geçerliliği, toplam tutarlılığı, cap."""
    checks: list[dict] = []

    def add(name: str, ok: bool, value=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "value": value})

    if payload is None:
        add("schema_ok", False, None)
        return checks
    add("schema_ok", payload.get("schema") == "budget-report/1", payload.get("schema"))
    estimate = payload.get("estimate") or {}
    lines = estimate.get("lines") or []
    add("lines_present", bool(lines), len(lines))
    numeric_ok = True
    recomputed = 0.0
    for line in lines:
        if not isinstance(line, dict):
            numeric_ok = False
            continue
        for key in ("units", "price", "cost"):
            if not _number_ok(line.get(key)):
                numeric_ok = False
        if _number_ok(line.get("cost")):
            recomputed += float(line["cost"])
        else:
            numeric_ok = False  # NaN/Inf/negatif reddi
    add("numeric_valid", numeric_ok)
    total = estimate.get("total_cost")
    add("total_valid", _number_ok(total), total)
    add("total_matches_lines",
        _number_ok(total) and abs(round(recomputed, 4) - round(float(total), 4)) <= 0.01,
        round(recomputed, 4))
    providers = estimate.get("paid_providers")
    add("paid_providers_list", isinstance(providers, list), providers)
    cap = request.get("budget_cap")
    if cap is not None:
        within = _number_ok(total) and float(total) <= float(cap) + 1e-9
        add("within_cap", within, cap)
        add("guard_consistent", bool((payload.get("guard") or {}).get("ok")) == within)
    return checks


def _analytics_checks(payload: dict | None, request: dict) -> list[dict]:
    """Analitik raporu domain kapısı: şema, sayı tutarlılığı, kaynak hash ve kayıt sayısı."""
    checks: list[dict] = []

    def add(name: str, ok: bool, value=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "value": value})

    if payload is None:
        add("schema_ok", False, None)
        return checks
    add("schema_ok", payload.get("schema") == "analytics-report/1", payload.get("schema"))
    report = payload.get("report") or {}
    required = ("missions", "delivered", "delivery_rate", "error_rate",
                "mission_failures", "error_signals", "causes")
    add("required_fields", all(key in report for key in required))
    missions = report.get("missions")
    delivered = report.get("delivered")
    counts_ok = (isinstance(missions, int) and isinstance(delivered, int)
                 and 0 <= delivered <= missions)
    add("counts_valid", counts_ok, [missions, delivered])
    causes = report.get("causes") or {}
    add("causes_integer", bool(causes) and all(isinstance(value, int) and value >= 0
                                               for value in causes.values()), len(causes))
    add("failures_consistent",
        counts_ok and report.get("mission_failures") == missions - delivered)
    add("signals_consistent",
        bool(causes) and report.get("error_signals") == sum(causes.values()))

    runtime = Path(str(payload.get("runtime_dir") or ""))
    source_hashes = payload.get("source_hashes") or {}
    source_records = payload.get("source_records") or {}
    hash_ok = bool(source_hashes)
    records_ok = bool(source_records)
    if not runtime.is_dir():
        hash_ok = records_ok = False
    else:
        for name, key in (("daemon-missions.jsonl", "missions"),
                          ("errors.jsonl", "errors")):
            target = runtime / name
            if not target.is_file():
                hash_ok = records_ok = False
                continue
            if hashlib.sha256(target.read_bytes()).hexdigest() != source_hashes.get(name):
                hash_ok = False
            lines = [line for line in target.read_text(encoding="utf-8").splitlines()
                     if line.strip()]
            if source_records.get(key) is not None and len(lines) != int(source_records[key]):
                records_ok = False
    add("source_hashes_match", hash_ok)
    add("source_record_counts_match", records_ok)
    add("mission_count_matches_source",
        counts_ok and isinstance(source_records.get("missions"), int)
        and missions == int(source_records["missions"]))
    return checks


def _delivery_checks(artifacts: list[str]) -> list[dict]:
    """Independent archive, manifest, media, rights and hash verification."""
    import shutil
    import tempfile
    import zipfile
    checks = []

    def add(name: str, ok: bool, value=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "value": value})

    manifests = [Path(p) for p in artifacts if Path(p).name == "delivery-manifest.json"]
    packages = [Path(p) for p in artifacts if Path(p).name == "delivery-staging.zip"]
    add("exact_artifact_pair", len(artifacts) == 2 and len(manifests) == 1
        and len(packages) == 1)
    if not checks[-1]["ok"]:
        return checks
    try:
        manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
        with zipfile.ZipFile(packages[0], "r") as archive:
            members = archive.infolist()
            names = [entry.filename for entry in members]
            add("safe_members", sorted(names) ==
                ["delivery-manifest.json", "episode.mp4"] and
                all(entry.file_size <= 256 * 1024 * 1024 and
                    not entry.is_dir() for entry in members))
            if not checks[-1]["ok"]:
                return checks
            embedded = archive.read("delivery-manifest.json")
            media = archive.read("episode.mp4")
        add("manifest_identical", embedded == manifests[0].read_bytes())
        add("schema_ok", manifest.get("schema") == "delivery-manifest/1")
        add("media_sha256_matches", hashlib.sha256(media).hexdigest() ==
            manifest.get("source_sha256"))
        add("media_size_matches", len(media) == manifest.get("source_bytes"))
        add("staging_only", manifest.get("staging_only") is True
            and manifest.get("publication_performed") is False
            and manifest.get("commercial_release_approved") is False
            and manifest.get("rights_status") == "UNVERIFIED")
        ffprobe = shutil.which("ffprobe")
        if ffprobe is None:
            add("video_decodable", False, "FFPROBE_MISSING")
        else:
            with tempfile.TemporaryDirectory(prefix="ahos-delivery-qa-") as temp:
                video = Path(temp) / "episode.mp4"
                video.write_bytes(media)
                probe = subprocess.run(
                    [ffprobe, "-v", "error", "-show_entries",
                     "stream=codec_type:format=duration", "-of", "json", str(video)],
                    capture_output=True, text=True, timeout=30)
                decoded = json.loads(probe.stdout) if probe.returncode == 0 else {}
                valid = any(s.get("codec_type") == "video"
                            for s in decoded.get("streams", []))
                duration = float(decoded.get("format", {}).get("duration") or 0)
                add("video_decodable", valid and duration > 0, duration)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as exc:
        add("archive_readable", False, type(exc).__name__)
    return checks


def _rights_checks(artifacts: list[str]) -> list[dict]:
    """Independently reopen sources and proofs. A passing audit never clears rights."""
    checks = []

    def add(name: str, ok: bool, value=None) -> None:
        checks.append({"name": name, "ok": bool(ok), "value": value})

    matches = [Path(p) for p in artifacts if Path(p).name == "rights-report.json"]
    add("exact_report", len(artifacts) == 1 and len(matches) == 1)
    if not checks[-1]["ok"]:
        return checks
    try:
        report = json.loads(matches[0].read_text(encoding="utf-8"))
        entries = report.get("assets")
        add("schema_ok", report.get("schema") == "rights-report/1")
        add("audited_assets", isinstance(entries, list) and 0 < len(entries) <= 250)
        add("no_automatic_clearance",
            report.get("release_permitted") is False
            and report.get("legal_review_required") is True
            and report.get("owner_approval") is False)
        if not isinstance(entries, list):
            return checks
        paths = []
        matches_sources = True
        matches_proofs = True
        statuses = True
        for asset in entries:
            if not isinstance(asset, dict):
                matches_sources = statuses = False
                continue
            path_value = asset.get("path")
            if not isinstance(path_value, str):
                matches_sources = False
                continue
            path = Path(path_value)
            paths.append(str(path))
            try:
                valid = (path.is_file()
                         and hashlib.sha256(path.read_bytes()).hexdigest() == asset.get("sha256")
                         and path.stat().st_size == asset.get("bytes"))
            except OSError:
                valid = False
            matches_sources = matches_sources and valid
            proof = asset.get("license_evidence")
            status = asset.get("status")
            statuses = statuses and asset.get("commercial_release_approved") is False
            if proof is not None:
                if not isinstance(proof, dict):
                    matches_proofs = False
                    continue
                try:
                    proof_path = Path(proof["path"])
                    proof_valid = (proof_path.is_file()
                                  and hashlib.sha256(proof_path.read_bytes()).hexdigest()
                                  == proof.get("sha256"))
                except (OSError, KeyError, TypeError):
                    proof_valid = False
                matches_proofs = matches_proofs and proof_valid
                statuses = statuses and status == "EVIDENCE_PRESENT_REQUIRES_HUMAN_REVIEW"
            else:
                statuses = statuses and status == "UNVERIFIED"
        add("source_hashes_match", matches_sources)
        add("proof_hashes_match", matches_proofs)
        add("status_consistent", statuses)
        add("unique_assets", len(paths) == len(set(paths)) == len(entries))
    except (OSError, TypeError, ValueError) as exc:
        add("rights_report_readable", False, type(exc).__name__)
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
    elif profile == "rights":
        checks = _rights_checks(artifacts)
        measurements = {check["name"]: check["value"] for check in checks}
        raw = {"passed": bool(checks) and all(check["ok"] for check in checks),
               "checks": {}, "measurements": measurements}
        engine_error = None
        engine_name = "rights_checks (independent SHA-256 + no automatic legal clearance)"
    elif profile == "delivery":
        checks = _delivery_checks(artifacts)
        measurements = {check["name"]: check["value"] for check in checks}
        raw = {"passed": bool(checks) and all(check["ok"] for check in checks),
               "checks": {}, "measurements": measurements}
        engine_error = None
        engine_name = "delivery_checks (zipfile + SHA-256 + ffprobe)"
    elif profile in {"budget", "analytics"}:
        suffix = "budget-report.json" if profile == "budget" else "analytics-report.json"
        payload = _json_artifact(artifacts, suffix)
        checks = (_budget_checks(payload, request) if profile == "budget"
                  else _analytics_checks(payload, request))
        measurements = {check["name"]: check["value"] for check in checks}
        raw = {"passed": all(check["ok"] for check in checks), "checks": {},
               "measurements": measurements}
        engine_error = None
        engine_name = f"{profile}_checks (domain)"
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
            # Lead has an independent mission/lease; never accept a process-only
            # vote. The stage differs from QA, so no recursive review is created.
            parsed = B.parse_mission_id(qa_mission)
            lead_submit = B.submit(
                queue, production_id=parsed["production_id"],
                scene_id=parsed["scene_id"], shot_id=parsed["shot_id"],
                stage="qa-lead", objective=f"QA lead: {qa_mission}",
            )
            state["lead_mission_id"] = lead_submit.get("mission_id")
            if lead_submit.get("submitted"):
                proc = subprocess.run(
                    [sys.executable, str(LEAD_SCRIPT), str(candidate_path),
                     str(vote_path), queue_db, state["lead_mission_id"]],
                    capture_output=True, text=True, env=env, timeout=600,
                )
                state["lead_exit_code"] = proc.returncode
                if vote_path.is_file():
                    lead = json.loads(vote_path.read_text(encoding="utf-8"))
                state["lead_state"] = B.read_state(queue, state["lead_mission_id"])
            else:
                state["lead_submit_error"] = lead_submit.get("reason")
        state["lead"] = lead
        lead_authorized = bool(
            lead and lead.get("valid") is True
            and lead.get("claim", {}).get("lease_owner") == "qa-lead"
            and lead.get("lead_mission_id") == state.get("lead_mission_id")
            and (state.get("lead_state") or {}).get("status") == "COMPLETED"
        )
        if lead_authorized and evidence.get("valid"):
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
