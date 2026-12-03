"""URE-04: Bölüm başı maliyet raporu testleri."""
import pytest
from ahos.costs import episode_cost_report


STUB_CATALOG = {
    "currency": "USD",
    "providers": {
        "local-edge": {"unit": "1k_chars", "price": 0.0},
        "runpod-voice": {"unit": "1k_chars", "price": 0.03},
        "runpod-video": {"unit": "second", "price": 0.012},
        "fish-speech-s2": {"unit": "1k_chars", "price": 0.04},
    },
}


def test_empty_plan_returns_passed():
    r = episode_cost_report([], catalog=STUB_CATALOG)
    assert r["status"] == "PASSED"
    assert r["total_usd"] == 0.0
    assert r["total_eur"] == 0.0
    assert r["within_target"] is True


def test_schema_field():
    r = episode_cost_report([], catalog=STUB_CATALOG)
    assert r["schema"] == "ahos.episode_cost.v1"


def test_local_only_always_passes():
    plan = [
        {"stage": "script", "provider": "local-edge", "units": 1000},
    ]
    r = episode_cost_report(plan, catalog=STUB_CATALOG)
    assert r["total_usd"] == 0.0
    assert r["status"] == "PASSED"
    assert r["within_target"] is True


def test_within_budget_passes():
    # 10k chars × 0.03 USD/1k = 0.30 USD → 0.276 EUR < 1 EUR
    plan = [
        {"stage": "voice", "provider": "runpod-voice", "units": 10.0},
    ]
    r = episode_cost_report(plan, catalog=STUB_CATALOG)
    assert r["status"] == "PASSED"
    assert r["within_target"] is True
    assert r["total_eur"] < 1.0


def test_over_budget_gives_butce_asimi():
    # 100 seconds × 0.012 + 100k chars × 0.04 = 1.20 + 4.00 = 5.20 USD → >> 1 EUR
    plan = [
        {"stage": "video", "provider": "runpod-video", "units": 100.0},
        {"stage": "voice", "provider": "fish-speech-s2", "units": 100.0},
    ]
    r = episode_cost_report(plan, catalog=STUB_CATALOG)
    assert r["status"] == "BUTCE_ASIMI"
    assert r["within_target"] is False
    assert r["total_eur"] > 1.0


def test_dict_format_with_stages_key():
    plan_dict = {
        "stages": [
            {"stage": "voice", "provider": "runpod-voice", "units": 5.0},
        ]
    }
    r = episode_cost_report(plan_dict, catalog=STUB_CATALOG)
    assert r["schema"] == "ahos.episode_cost.v1"
    assert r["total_usd"] > 0.0
    assert r["status"] == "PASSED"
