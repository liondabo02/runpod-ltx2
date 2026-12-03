"""URE-05: İki proje E2E izolasyon testleri."""
import pytest
from ahos.costs import episode_cost_report


CATALOG = {
    "currency": "USD",
    "providers": {
        "local-edge": {"unit": "1k_chars", "price": 0.0},
        "runpod-voice": {"unit": "1k_chars", "price": 0.03},
        "runpod-video": {"unit": "second", "price": 0.012},
    },
}

PLAN_A = [
    {"stage": "script", "provider": "local-edge", "units": 500.0},
    {"stage": "voice", "provider": "runpod-voice", "units": 8.0},
]

PLAN_B = [
    {"stage": "script", "provider": "local-edge", "units": 300.0},
    {"stage": "voice", "provider": "runpod-voice", "units": 6.0},
]


def test_two_plans_produce_independent_reports():
    ra = episode_cost_report(PLAN_A, catalog=CATALOG)
    rb = episode_cost_report(PLAN_B, catalog=CATALOG)
    assert ra["total_usd"] != rb["total_usd"]


def test_project_a_within_budget():
    r = episode_cost_report(PLAN_A, catalog=CATALOG)
    assert r["within_target"] is True
    assert r["status"] == "PASSED"


def test_project_b_within_budget():
    r = episode_cost_report(PLAN_B, catalog=CATALOG)
    assert r["within_target"] is True
    assert r["status"] == "PASSED"


def test_reports_do_not_accumulate_across_calls():
    # Calling A twice must not double the cost
    r1 = episode_cost_report(PLAN_A, catalog=CATALOG)
    r2 = episode_cost_report(PLAN_A, catalog=CATALOG)
    assert r1["total_usd"] == r2["total_usd"]


def test_schema_consistent_across_projects():
    ra = episode_cost_report(PLAN_A, catalog=CATALOG)
    rb = episode_cost_report(PLAN_B, catalog=CATALOG)
    assert ra["schema"] == "ahos.episode_cost.v1"
    assert rb["schema"] == "ahos.episode_cost.v1"
