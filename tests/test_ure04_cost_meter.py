"""URE-04: Bölüm maliyet ölçümü testleri."""
import sys, os, json, tempfile
from pathlib import Path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'tools'))
from episode_cost_meter import EpisodeCostMeter, EPISODE_BUDGET_EUR

def _meter():
    d = Path(tempfile.mkdtemp())
    return EpisodeCostMeter(d), d

def test_empty_zero_cost():
    m, _ = _meter()
    assert m.total_cost_eur() == 0.0

def test_record_adds_to_total():
    m, _ = _meter()
    m.record("voice", provider="local-edge", units=10, cost_eur=0.0)
    m.record("lipsync", provider="rhubarb", units=1, cost_eur=0.05)
    assert abs(m.total_cost_eur() - 0.05) < 1e-9

def test_within_budget_zero_cost():
    m, _ = _meter()
    assert m.within_budget() is True

def test_within_budget_at_ceiling():
    m, _ = _meter()
    m.record("render", cost_eur=EPISODE_BUDGET_EUR)
    assert m.within_budget() is True

def test_over_budget():
    m, _ = _meter()
    m.record("render", cost_eur=EPISODE_BUDGET_EUR + 0.01)
    assert m.within_budget() is False

def test_by_stage_aggregation():
    m, _ = _meter()
    m.record("voice", cost_eur=0.1)
    m.record("voice", cost_eur=0.2)
    m.record("render", cost_eur=0.3)
    stages = m.by_stage()
    assert abs(stages["voice"] - 0.3) < 1e-9
    assert abs(stages["render"] - 0.3) < 1e-9

def test_finalize_report_schema():
    m, d = _meter()
    m.record("voice", cost_eur=0.05)
    report = m.finalize()
    assert report["schema"] == "ahos.episode_cost.v1"
    assert report["within_budget"] is True
    assert report["verdict"] == "GECTI"
    assert (d / "cost_report.json").exists()

def test_finalize_over_budget_verdict():
    m, _ = _meter()
    m.record("cloud_render", cost_eur=EPISODE_BUDGET_EUR + 1.0)
    report = m.finalize()
    assert report["verdict"] == "BUTCE_ASIMI"
    assert report["within_budget"] is False

def test_ledger_persists():
    d = Path(tempfile.mkdtemp())
    m1 = EpisodeCostMeter(d)
    m1.record("voice", cost_eur=0.1)
    m1.record("lipsync", cost_eur=0.05)
    # yeni meter aynı dizini okur
    m2 = EpisodeCostMeter(d)
    assert abs(m2.total_cost_eur() - 0.15) < 1e-9

def test_negative_cost_error():
    m, _ = _meter()
    try:
        m.record("voice", cost_eur=-0.1)
        assert False, "ValueError bekleniyor"
    except ValueError:
        pass

def test_reset_clears():
    m, _ = _meter()
    m.record("voice", cost_eur=0.5)
    m.reset()
    assert m.total_cost_eur() == 0.0
