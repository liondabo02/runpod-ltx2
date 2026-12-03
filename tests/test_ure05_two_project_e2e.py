"""URE-05: 2 farklı proje ile uçtan uca üretim testi.

İki bağımsız proje bölümü üretilir; biri diğerini etkilememelidir.
Gerçek GPU/cloud çağrısı yok — tüm backengler stub edilmiş.
"""
import sys
import os
import json
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))

from episode_cost_meter import EpisodeCostMeter, EPISODE_BUDGET_EUR


def _make_project(name: str, base: Path) -> Path:
    p = base / name
    p.mkdir(parents=True)
    return p


def _stub_pipeline(project_dir: Path, episode_id: str, lang: str = "tr") -> dict:
    """Minimal stub: ses + dudak senkronu + maliyet kaydı."""
    meter = EpisodeCostMeter(project_dir / episode_id)
    meter.record("script", provider="local", units=1, cost_eur=0.0)
    meter.record("voice", provider="edge-tts", units=10, cost_eur=0.0)
    meter.record("lipsync", provider="rhubarb-stub", units=1, cost_eur=0.0)
    meter.record("render", provider="local-blender-stub", units=24, cost_eur=0.0)
    report = meter.finalize()
    report["project"] = project_dir.name
    report["episode"] = episode_id
    report["lang"] = lang
    return report


def test_two_projects_independent():
    """İki proje aynı anda çalışsa da birbirini etkilemez."""
    with tempfile.TemporaryDirectory() as base_str:
        base = Path(base_str)
        proj_a = _make_project("project_alpha", base)
        proj_b = _make_project("project_beta", base)

        rep_a = _stub_pipeline(proj_a, "e01", lang="tr")
        rep_b = _stub_pipeline(proj_b, "e01", lang="de")

        # Her ikisi de bütçe içinde
        assert rep_a["within_budget"] is True
        assert rep_b["within_budget"] is True

        # Farklı dil
        assert rep_a["lang"] != rep_b["lang"]

        # Defterleri birbirinden izole: her biri kendi dizininde
        ledger_a = proj_a / "e01" / "cost_ledger.jsonl"
        ledger_b = proj_b / "e01" / "cost_ledger.jsonl"
        assert ledger_a.exists() and ledger_b.exists()
        # Aynı aşamalar kaydedilmiş (stage listesi eşit)
        import json as _json
        stages_a = [_json.loads(l)["stage"] for l in ledger_a.read_text().splitlines() if l.strip()]
        stages_b = [_json.loads(l)["stage"] for l in ledger_b.read_text().splitlines() if l.strip()]
        assert stages_a == stages_b


def test_two_episodes_same_project():
    """Aynı projenin 2 bölümü bağımsız defterlere sahip olmalı."""
    with tempfile.TemporaryDirectory() as base_str:
        proj = Path(base_str) / "my_series"
        proj.mkdir()

        rep1 = _stub_pipeline(proj, "e01")
        rep2 = _stub_pipeline(proj, "e02")

        assert rep1["episode"] != rep2["episode"]
        assert (proj / "e01" / "cost_report.json").exists()
        assert (proj / "e02" / "cost_report.json").exists()

        # e01 ve e02 maliyet toplamları bağımsız
        assert abs(rep1["total_cost_eur"] - rep2["total_cost_eur"]) < 1e-9


def test_cost_accumulates_within_episode():
    """Aynı bölüm birden fazla kayıt aldığında toplam doğru birikir."""
    with tempfile.TemporaryDirectory() as base_str:
        proj = Path(base_str) / "series_x"
        proj.mkdir()

        meter = EpisodeCostMeter(proj / "e01")
        meter.record("cloud_tts", cost_eur=0.10)
        meter.record("cloud_render", cost_eur=0.25)
        report = meter.finalize()

        assert abs(report["total_cost_eur"] - 0.35) < 1e-9
        assert report["within_budget"] is True


def test_verdict_in_report_file():
    """cost_report.json diske yazılıyor ve şema doğru."""
    with tempfile.TemporaryDirectory() as base_str:
        proj = Path(base_str) / "series_y"
        proj.mkdir()

        meter = EpisodeCostMeter(proj / "e01")
        meter.record("voice", cost_eur=0.05)
        meter.finalize()

        report_path = proj / "e01" / "cost_report.json"
        assert report_path.exists()
        data = json.loads(report_path.read_text())
        assert data["schema"] == "ahos.episode_cost.v1"
        assert data["verdict"] == "GECTI"
