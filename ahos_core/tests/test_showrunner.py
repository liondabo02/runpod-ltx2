"""Showrunner: dizi/film/belgesel planı, süre matematiği, kanıt zorunluluğu."""
from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ahos import studio_showrunner as SR  # noqa: E402


def test_series_plan_math_and_scene_cast():
    brief = SR.ProductionBrief(production_id="dizi-x", title="Dizi X", format="series",
                               episode_count=10, episode_seconds=600, cast=("nila", "arda"))
    plan = SR.plan_production(brief, cast_types={"nila": "humanoid_2d", "arda": "humanoid_2d"},
                              capability_rows={"humanoid_2d": {"status": "ACTIVE"}})
    assert plan["plan_status"] == "PLAN_READY", plan["problems"]
    assert plan["structure"]["total_seconds"] == 6000
    assert len(plan["structure"]["episodes"]) == 10
    scenes = plan["structure"]["episodes"][0]["scenes"]
    assert len(scenes) >= 3
    assert all(scene["characters"] == ["nila", "arda"] for scene in scenes)


def test_film_plan_has_three_acts_and_full_runtime():
    brief = SR.ProductionBrief(production_id="film-y", title="Film Y", format="film",
                              target_seconds=5400, cast=("nila",))
    plan = SR.plan_production(brief, cast_types={"nila": "humanoid_2d"},
                              capability_rows={"humanoid_2d": {"status": "ACTIVE"}})
    assert plan["plan_status"] == "PLAN_READY", plan["problems"]
    scenes = plan["structure"]["episodes"][0]["scenes"]
    assert {scene["act"] for scene in scenes} == {1, 2, 3}
    assert plan["structure"]["total_seconds"] == 5400


def test_documentary_requires_evidence_for_every_claim():
    brief = SR.ProductionBrief(production_id="belgesel-z", title="Belgesel Z",
                               format="documentary", target_seconds=1800,
                               cast=("anlatici",), research_topic="1923 mübadele")
    bad = SR.plan_production(brief, claims=(SR.Claim("c1", "iddia"),))
    assert bad["plan_status"] == "PLAN_INVALID"
    assert any("CLAIM_WITHOUT_EVIDENCE" in problem for problem in bad["problems"])

    unknown = SR.plan_production(brief, claims=(SR.Claim("c1", "iddia", ("e9",)),),
                                 evidence_ids={"e1"})
    assert any("EVIDENCE_NOT_FOUND" in problem for problem in unknown["problems"])

    good = SR.plan_production(
        brief, claims=(SR.Claim("c1", "iddia", ("e1",)),), evidence_ids={"e1"},
        cast_types={"anlatici": "narrator"},
        capability_rows={"narrator": {"status": "BLOCKED_VOICE_LICENSE"}})
    assert good["plan_status"] == "PLAN_READY", good["problems"]
    assert good["structure"]["episodes"][0]["chapters"]
    assert good["production_readiness"] == "BLOCKED"  # dürüst: ses/art yok


def test_unsupported_format_and_missing_cast_are_rejected():
    broken = SR.plan_production(SR.ProductionBrief("p", "P", "clip", target_seconds=60))
    assert broken["plan_status"] == "PLAN_INVALID"
    no_cast = SR.plan_production(SR.ProductionBrief("p2", "P2", "film",
                                                    target_seconds=600, cast=()))
    assert "CAST_EMPTY" in no_cast["problems"]


def test_readiness_reports_every_blocker():
    brief = SR.ProductionBrief(production_id="p3", title="P3", format="film",
                               target_seconds=1200, cast=("nila",))
    plan = SR.plan_production(brief)
    assert plan["production_readiness"] == "BLOCKED"
    assert any(item.startswith("voice:") for item in plan["blocked"])
    assert any(item.startswith("art_provider:") for item in plan["blocked"])
    assert plan["cast"][0]["engine_status"] == "UNKNOWN"  # kanıtsız ACTIVE yok


def test_ready_only_when_all_stages_ready():
    brief = SR.ProductionBrief(production_id="p4", title="P4", format="soap",
                               target_seconds=100)
    assert SR.plan_production(brief)["production_readiness"] == "BLOCKED"
    brief = SR.ProductionBrief(production_id="p5", title="P5", format="film",
                               target_seconds=900, cast=("nila",))
    plan = SR.plan_production(brief, cast_types={"nila": "humanoid_2d"},
                              capability_rows={"humanoid_2d": {"status": "ACTIVE"}},
                              art_provider_ready=True, voice_licensed=True)
    assert plan["production_readiness"] == "READY" and plan["blocked"] == []
