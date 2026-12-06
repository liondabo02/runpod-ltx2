"""Roster işçilerinin gerçek motor + merkezi kuyruk bağlantısı (yeni framework yok)."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ahos import central_bridge as B
from ahos import studio_executor as SE
from ahos import studio_workforce as W

QA_SCRIPT = Path(W.QA_WORKER_SCRIPT)
PKG_ROOT = str(Path(W.__file__).resolve().parents[1])


def _qa(request: dict, out_dir: Path) -> dict:
    """qa_worker.py'ı **ayrı süreçte** çalıştırır ve kanıtı döndürür."""
    out_dir.mkdir(parents=True, exist_ok=True)
    req = out_dir / "qa-request.json"
    ev = out_dir / "qa-evidence.json"
    req.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = PKG_ROOT + (os.pathsep + env["PYTHONPATH"]
                                    if env.get("PYTHONPATH") else "")
    proc = subprocess.run([sys.executable, str(QA_SCRIPT), str(req), str(ev)],
                          capture_output=True, text=True, env=env, timeout=600)
    assert proc.returncode == 0, proc.stderr
    return json.loads(ev.read_text(encoding="utf-8"))


def test_activation_matrix_covers_every_roster_worker():
    roster = W.load_roster()
    ids = [worker["id"] for worker in roster["workers"]]
    matrix = W.activation_matrix(roster)
    assert [row["worker_id"] for row in matrix] == ids
    assert len(ids) == 15
    for row in matrix:
        assert row["status"] in {"ACTIVE", "ACTIVE_ENGINE_ONLY", "BLOCKED"}
        assert row["engine"]
        if row["status"] == "BLOCKED":
            assert row["reason"], row["worker_id"]
    active = {row["worker_id"] for row in matrix if row["status"] == "ACTIVE"}
    assert active == {"rig", "animation", "render", "finance", "data", "qa",
                      "distribution", "security"}
    assert not [row for row in matrix if row["status"] == "ACTIVE_ENGINE_ONLY"]
    for worker_id in active:
        binding = W.worker_binding(worker_id)
        assert binding["entry"] is not None or worker_id == "qa"
        assert binding["task_types"]


def test_unknown_worker_is_rejected():
    with pytest.raises(KeyError, match="WORKER_UNKNOWN"):
        W.worker_binding("boyle-bir-isci-yok")


def test_blocked_worker_does_not_touch_central_queue(tmp_path):
    db = tmp_path / "central.db"
    log = tmp_path / "tasks.jsonl"
    record = W.run_worker_task(db, worker_id="voice", production_id="film-blk",
                               scene_id="s1", shot_id="sh1", stage="voice",
                               objective="tts", out_dir=tmp_path / "out",
                               character_id="char-blk", tasks_log=log)
    assert record["status"] == "BLOCKED_WORKER"
    assert record["reason"]
    assert record["evidence_ok"] is False
    assert B.read_state(B.open_queue(db), "film-blk:s1:sh1:voice") == {}
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["status"] == "BLOCKED_WORKER"


def test_animation_worker_reaches_completed_with_independent_qa(tmp_path):
    """Gerçek görev: submit -> claim -> motor -> ayrı süreçte QA -> COMPLETED."""
    db = tmp_path / "central.db"
    log = tmp_path / "tasks.jsonl"
    out = tmp_path / "anim"
    record = W.run_worker_task(db, worker_id="animation", production_id="film-wf",
                               scene_id="s1", shot_id="sh1", stage="animation",
                               objective="yürüme çevrimi", out_dir=out,
                               character_id="char-wf", action_id="walk", frames=12,
                               fps=12, qa_worker="qa-01", tasks_log=log)
    assert record["status"] == "COMPLETED", record
    assert record["evidence_ok"] is True
    assert record["claim"]["lease_owner"] == "animation"
    assert record["files"] == 13  # 12 PNG + 1 mp4
    assert record["missing"] == []
    clip = out / "animation.mp4"
    assert clip.is_file() and clip.stat().st_size > 0

    # QA gerçekten ayrı süreçte çalıştı
    assert record["qa"]["exit_code"] == 0
    assert record["qa_pid"] and record["qa_pid"] != record["producer_pid"]

    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    assert evidence["schema"] == "qa-evidence/1"
    assert evidence["qa_worker"] == "qa-01"
    assert evidence["producer_worker"] == "animation"
    assert evidence["mission_id"] == record["mission_id"]
    assert evidence["qa_passed"] is True
    assert evidence["valid"] is True
    assert evidence["failed_checks"] == []
    # QA dosyaları kendi açtı: kanıttaki hash sayısı = artefakt sayısı
    assert len(evidence["artifact_hashes"]) == record["files"]
    assert all(Path(path).is_file() for path in evidence["artifact_hashes"])
    checks = {check["name"]: check for check in evidence["checks"]}
    assert checks["motion_ok"]["ok"] is True
    assert float(checks["motion_ok"]["value"]) >= 0.02  # gerçek motor hareketi
    assert checks["duration_ok"]["ok"] is True

    state = B.read_state(B.open_queue(db), record["mission_id"])
    assert state["status"] == "COMPLETED"
    assert state["attempts"] >= 1  # görev tamamlanınca kira bırakılır (lease_owner boşalır)
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["status"] == "COMPLETED"
    assert rows[-1]["qa_valid"] is True


def test_rig_worker_completes_with_image_qa(tmp_path):
    """PNG+JSON üreten işçiye video zorunluluğu yok: görüntü QA kapısı kullanılır."""
    db = tmp_path / "rig.db"
    log = tmp_path / "tasks.jsonl"
    out = tmp_path / "rig"
    record = W.run_worker_task(db, worker_id="rig", production_id="film-rig",
                               scene_id="s1", shot_id="sh1", stage="rig",
                               objective="iskelet kur", out_dir=out,
                               character_id="char-rig", action_id="idle", tasks_log=log)
    assert record["status"] == "COMPLETED", record
    assert record["files"] == 2 and record["missing"] == []
    assert (out / "layers.json").is_file() and (out / "rig-pose.png").is_file()

    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    assert evidence["qa_engine"].startswith("image_checks")
    checks = {check["name"]: check for check in evidence["checks"]}
    assert checks["png_readable:rig-pose.png"]["ok"] is True
    assert checks["json_valid:layers.json"]["ok"] is True
    # eşikler düşürülmedi: kontur/kontrast gerçek ölçüm
    assert checks["style_outline_ok"]["ok"] is True
    assert float(checks["style_outline_ok"]["value"]) >= 0.0015
    assert checks["style_contrast_ok"]["ok"] is True
    assert float(checks["style_contrast_ok"]["value"]) >= 25.0

    # QA yetkisi: merkezi kuyruktan claim + qa-lead ikinci imzası
    claim = record["qa_claim"]
    assert claim["claim"]["lease_owner"] == "qa-01"
    assert claim["lead_valid"] is True
    assert claim["lead_pid"] != record["producer_pid"]
    assert claim["status"] == "COMPLETED"
    # Both QA and lead must have separately leased central missions.
    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    lead = evidence["qa_claim"]["lead"]
    assert lead["claim"]["lease_owner"] == "qa-lead"
    assert lead["lead_status"] == "COMPLETED"
    lead_id = evidence["qa_claim"]["lead_mission_id"]
    assert lead_id != record["qa_mission_id"]
    assert B.read_state(B.open_queue(db), lead_id)["status"] == "COMPLETED"
    assert record["qa_mission_state"]["status"] == "COMPLETED"


def test_render_worker_completes_with_video_qa(tmp_path):
    """Render işçisi: mevcut kare dizini -> mp4 -> video QA -> COMPLETED."""
    frames = SE.execute_task("rig2d-test", character_id="char-rnd", action_id="walk",
                             out_dir=tmp_path / "frames", frames=12)
    assert len(frames["files"]) == 12
    db = tmp_path / "render.db"
    out = tmp_path / "render"
    record = W.run_worker_task(db, worker_id="render", production_id="film-rnd",
                               scene_id="s1", shot_id="sh1", stage="render",
                               objective="montaj", out_dir=out, character_id="char-rnd",
                               action_id="walk", frames=12, fps=12,
                               params={"frames_dir": str(tmp_path / "frames")},
                               tasks_log=tmp_path / "tasks.jsonl")
    assert record["status"] == "COMPLETED", record
    assert record["files"] == 1
    clip = out / "render.mp4"
    assert clip.is_file() and clip.stat().st_size > 0
    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    assert evidence["qa_engine"] == "studio_qa.verify_production"
    checks = {check["name"]: check for check in evidence["checks"]}
    assert checks["motion_ok"]["ok"] is True
    assert float(checks["motion_ok"]["value"]) >= 0.02
    assert checks["duration_ok"]["ok"] is True
    assert record["qa_claim"]["status"] == "COMPLETED"


def test_qa_rejects_tampered_hash_and_completion_is_blocked(tmp_path):
    """Negatif test: hash uyuşmazsa kanıt geçersiz, merkezi görev COMPLETED olmaz."""
    produced = SE.execute_task("rig2d-test", character_id="char-neg", action_id="walk",
                               out_dir=tmp_path / "frames", frames=6)
    clip = SE.make_video(produced["files"], tmp_path / "clip.mp4", fps=12)
    artifacts = list(produced["files"]) + [clip["video"]]
    expected = {path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                for path in artifacts}
    tampered = dict(expected)
    tampered[artifacts[0]] = "0" * 64

    db = tmp_path / "neg.db"
    queue = B.open_queue(db)
    submission = B.submit(queue, production_id="film-neg", scene_id="s1", shot_id="sh1",
                          stage="animation", objective="negatif")
    job = B.claim(queue, owner="animation", lease_seconds=60,
                  mission_id_filter=submission["mission_id"])
    assert job is not None

    evidence = _qa({"production_id": "film-neg", "mission_id": submission["mission_id"],
                    "artifacts": artifacts, "expected_hashes": tampered,
                    "qa_worker": "qa-01", "producer_worker": "animation",
                    "video": clip["video"], "expected_seconds": 0.5,
                    "expects_voice": False, "profile": "single-shot"},
                   tmp_path / "qa")
    assert evidence["valid"] is False
    assert any(problem.startswith("HASH_MISMATCH") for problem in evidence["problems"])

    done = B.finish(queue, job, owner="animation", artifacts=artifacts,
                    evidence=evidence, reason="QA_REJECTED")
    assert done["evidence_ok"] is False
    assert B.read_state(queue, submission["mission_id"])["status"] != "COMPLETED"


def test_image_qa_rejects_corrupt_png(tmp_path):
    """Bozuk PNG görüntü QA'dan geçmez; sahte COMPLETED üretilmez."""
    out = tmp_path / "rig"
    first = W.run_worker_task(tmp_path / "a.db", worker_id="rig", production_id="film-bad",
                              scene_id="s1", shot_id="sh1", stage="rig",
                              objective="iskelet", out_dir=out, character_id="char-bad",
                              action_id="idle")
    assert first["status"] == "COMPLETED"
    png = out / "rig-pose.png"
    png.write_bytes(b"bu bir png degil")  # artefakt bozuldu
    artifacts = [str(out / "layers.json"), str(png)]
    expected = {path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                for path in artifacts}

    queue = B.open_queue(tmp_path / "b.db")
    submission = B.submit(queue, production_id="film-bad2", scene_id="s1", shot_id="sh1",
                          stage="rig", objective="negatif")
    job = B.claim(queue, owner="rig", lease_seconds=60,
                  mission_id_filter=submission["mission_id"])
    assert job is not None
    evidence = _qa({"production_id": "film-bad2", "mission_id": submission["mission_id"],
                    "artifacts": artifacts, "expected_hashes": expected,
                    "qa_worker": "qa-01", "producer_worker": "rig", "video": None,
                    "profile": "image", "expected_seconds": 0.0, "expects_voice": False},
                   tmp_path / "qa")
    assert evidence["valid"] is False
    assert "png_readable:rig-pose.png" in evidence["failed_checks"]
    done = B.finish(queue, job, owner="rig", artifacts=artifacts, evidence=evidence,
                    reason="QA_REJECTED")
    assert done["evidence_ok"] is False
    assert B.read_state(queue, submission["mission_id"])["status"] != "COMPLETED"


def test_worker_reads_its_own_history(tmp_path):
    """İşçi önceki görev kayıtlarını salt okunur okuyabilir (tasks.jsonl)."""
    log = tmp_path / "tasks.jsonl"
    db = tmp_path / "h.db"
    first = W.run_worker_task(db, worker_id="animation", production_id="film-h1",
                              scene_id="s1", shot_id="sh1", stage="animation",
                              objective="ilk", out_dir=tmp_path / "a1",
                              character_id="char-h", action_id="walk", frames=8,
                              fps=12, tasks_log=log)
    assert first["status"] == "COMPLETED"
    assert first["history_count"] == 0
    second = W.run_worker_task(db, worker_id="animation", production_id="film-h2",
                               scene_id="s1", shot_id="sh1", stage="animation",
                               objective="ikinci", out_dir=tmp_path / "a2",
                               character_id="char-h", action_id="walk", frames=8,
                               fps=12, tasks_log=log)
    assert second["status"] == "COMPLETED"
    assert second["history_count"] == 1
    assert second["history_last_status"] == "COMPLETED"
    assert len(W.worker_history(log, "animation")) == 2
    assert W.worker_history(log, "render") == []


def test_finance_worker_completes_with_budget_qa(tmp_path):
    """Finance: costs.estimate + guard → bütçe raporu → domain QA → COMPLETED."""
    out = tmp_path / "fin"
    record = W.run_worker_task(tmp_path / "fin.db", worker_id="finance",
                               production_id="film-fin", scene_id="s1", shot_id="sh1",
                               stage="budget", objective="bölüm bütçesi", out_dir=out,
                               character_id="char-fin", tasks_log=tmp_path / "tasks.jsonl")
    assert record["status"] == "COMPLETED", record
    report = json.loads((out / "budget-report.json").read_text(encoding="utf-8"))
    assert report["schema"] == "budget-report/1"
    assert report["estimate_only"] is True and report["spent_eur"] == 0.0
    assert report["estimate"]["total_cost"] == 0.735
    assert report["guard"]["ok"] is True

    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    assert evidence["qa_engine"] == "budget_checks (domain)"
    checks = {check["name"]: check for check in evidence["checks"]}
    for name in ("schema_ok", "lines_present", "numeric_valid", "total_valid",
                 "total_matches_lines", "paid_providers_list", "within_cap",
                 "guard_consistent"):
        assert checks[name]["ok"] is True, name
    assert checks["within_cap"]["value"] == 1.0
    assert record["qa_claim"]["claim"]["lease_owner"] == "qa-01"
    assert record["qa_claim"]["lead_valid"] is True


def test_finance_worker_over_budget_does_not_complete(tmp_path):
    """Cap aşılırsa costs.guard reddeder; görev COMPLETED olmaz."""
    record = W.run_worker_task(tmp_path / "fin2.db", worker_id="finance",
                               production_id="film-fin2", scene_id="s1", shot_id="sh1",
                               stage="budget", objective="düşük bütçe",
                               out_dir=tmp_path / "fin2", character_id="char-fin",
                               params={"episode_cap": 0.1})
    assert record["status"] != "COMPLETED"
    assert "BudgetRefusal" in str(record.get("reason")), record.get("reason")
    assert not (tmp_path / "fin2" / "qa-evidence.json").exists()


def test_data_worker_completes_with_analytics_qa(tmp_path):
    """Data: failure_analytics.analyse → rapor → domain QA (hash + sayı) → COMPLETED."""
    out = tmp_path / "dat"
    record = W.run_worker_task(tmp_path / "dat.db", worker_id="data",
                               production_id="film-dat", scene_id="s1", shot_id="sh1",
                               stage="analytics", objective="hata analizi", out_dir=out,
                               character_id="char-dat", tasks_log=tmp_path / "tasks.jsonl")
    assert record["status"] == "COMPLETED", record
    payload = json.loads((out / "analytics-report.json").read_text(encoding="utf-8"))
    assert payload["schema"] == "analytics-report/1" and payload["synthetic"] is True
    assert payload["report"]["missions"] == 4
    assert payload["report"]["delivered"] == 2
    assert payload["report"]["mission_failures"] == 2
    assert payload["report"]["error_signals"] == sum(payload["report"]["causes"].values())

    evidence = json.loads((out / "qa-evidence.json").read_text(encoding="utf-8"))
    assert evidence["qa_engine"] == "analytics_checks (domain)"
    checks = {check["name"]: check for check in evidence["checks"]}
    for name in ("schema_ok", "required_fields", "counts_valid", "causes_integer",
                 "failures_consistent", "signals_consistent", "source_hashes_match",
                 "source_record_counts_match", "mission_count_matches_source"):
        assert checks[name]["ok"] is True, name
    assert record["qa_claim"]["status"] == "COMPLETED"



def test_analytics_qa_rejects_tampered_source(tmp_path):
    """Kaynak jsonl değişirse hash ve kayıt sayısı tutmaz → QA reddeder."""
    out = tmp_path / "dat"
    first = W.run_worker_task(tmp_path / "dat.db", worker_id="data",
                              production_id="film-dat", scene_id="s1", shot_id="sh1",
                              stage="analytics", objective="analiz", out_dir=out,
                              character_id="char-dat")
    assert first["status"] == "COMPLETED"
    runtime = out / "runtime"
    with (runtime / "errors.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({"error": "enjekte edilmiş hata"}) + "\n")

    artifacts = [str(out / "analytics-report.json")]
    expected = {path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                for path in artifacts}
    queue = B.open_queue(tmp_path / "neg2.db")
    submission = B.submit(queue, production_id="film-dat2", scene_id="s1", shot_id="sh1",
                          stage="analytics", objective="negatif")
    job = B.claim(queue, owner="data", lease_seconds=60,
                  mission_id_filter=submission["mission_id"])
    assert job is not None
    evidence = _qa({"production_id": "film-dat2", "mission_id": submission["mission_id"],
                    "artifacts": artifacts, "expected_hashes": expected,
                    "qa_worker": "qa-01", "producer_worker": "data", "video": None,
                    "profile": "analytics"}, tmp_path / "qa2")
    assert evidence["valid"] is False
    assert "source_hashes_match" in evidence["failed_checks"]
    assert "source_record_counts_match" in evidence["failed_checks"]
    done = B.finish(queue, job, owner="data", artifacts=artifacts, evidence=evidence,
                    reason="QA_REJECTED")
    assert done["evidence_ok"] is False
    assert B.read_state(queue, submission["mission_id"])["status"] != "COMPLETED"


def test_budget_qa_rejects_negative_and_nan(tmp_path):
    """Negatif/NaN maliyet reddedilir; bozuk bütçe raporu onaylanmaz."""
    out = tmp_path / "fin"
    assert W.run_worker_task(tmp_path / "fin.db", worker_id="finance",
                             production_id="film-fin", scene_id="s1", shot_id="sh1",
                             stage="budget", objective="bütçe", out_dir=out,
                             character_id="char-fin")["status"] == "COMPLETED"
    target = out / "budget-report.json"
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["estimate"]["lines"][0]["cost"] = -5.0
    payload["estimate"]["total_cost"] = float("nan")
    target.write_text(json.dumps(payload), encoding="utf-8")

    artifacts = [str(target)]
    expected = {path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                for path in artifacts}
    evidence = _qa({"production_id": "film-fin3",
                    "mission_id": "film-fin3:s1:sh1:budget",
                    "artifacts": artifacts, "expected_hashes": expected,
                    "qa_worker": "qa-01", "producer_worker": "finance", "video": None,
                    "profile": "budget", "budget_cap": 1.0}, tmp_path / "qa3")
    assert evidence["valid"] is False
    failed = set(evidence["failed_checks"])
    assert {"numeric_valid", "total_valid", "total_matches_lines"} <= failed

