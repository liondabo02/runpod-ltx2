"""TEST_ONLY production contracts, not actual movies or historical evidence."""
from copy import deepcopy
import json

import pytest

from ahos.studio_backends import BackendUnavailable
from ahos.studio_department import acceptance, matches
from ahos.studio_offline_story_fixture import TestOnlyStory
from ahos.studio_production_spec import production_spec
from ahos.studio_research import WikiResearch, research_issues
from ahos.studio_runtime import produce, _manifest
from test_studio_eight_minute_contract import _runtime


@pytest.mark.parametrize("brief_text,seconds,kind", [
    ("1 dakikalık short hazırla", 60, "short"),
    ("30 dakikalık film hazırla", 1800, "film"),
    ("1 saatlik film hazırla", 3600, "film"),
    ("1 saat 30 dakika film hazırla", 5400, "film"),
    ("8 dk dizi hazırla", 480, "series"),
    ("60 saniye animasyon hazırla", 60, "animation"),
])
def test_requested_duration_and_kind(brief_text, seconds, kind):
    spec = production_spec(brief_text, {"target_duration_seconds": 480})
    assert spec["target_duration_seconds"] == seconds
    assert spec["production_type"] == kind
    assert sum(c["duration_seconds"] for c in spec["execution_chunks"]) == seconds
    assert all(c["duration_seconds"] <= 300 for c in spec["execution_chunks"])
    assert spec["long_render_verified"] is False
    assert matches(brief_text)


@pytest.mark.parametrize("seconds", [60, 480, 1800, 3600])
def test_native_brief_story_duration_is_not_shortened(tmp_path, seconds):
    ident = _runtime(tmp_path, configured=seconds)
    produce(tmp_path, ident, "brief-test")
    produce(tmp_path, ident, "story-test", story_backend=TestOnlyStory())
    root = tmp_path / "studio-production" / ident
    story = json.loads((root / "story/story.json").read_text(encoding="utf-8"))
    assert story["target_duration_seconds"] == seconds
    assert sum(s["duration_seconds"] for s in story["scenes"]) == seconds


def test_conflicting_durations_fail():
    with pytest.raises(ValueError, match="AMBIGUOUS"):
        production_spec("1 dakika veya 30 dakika film")


def research():
    return {"topic": "TEST_ONLY", "sources": [
        {"evidence_id": "test-evidence", "excerpt": "TEST_ONLY_SOURCE_TEXT",
         "url": "https://example.org/test-only", "fact_checked": False}],
        "editorial_fact_check_required": True, "media_reuse_approved": False}


class ResearchFixture:
    def collect(self, topic, language, check):
        check()
        return research()


class CitedStory:
    model = "TEST_ONLY_NO_LLM"
    def generate(self, prompt, check):
        assert "UNTRUSTED_RESEARCH_DATA=" in prompt
        packet = TestOnlyStory().generate(prompt, check)
        for scene in packet["scenes"]:
            scene["source_ids"] = ["test-evidence"]
            for line in scene["dialogue"]:
                line["speech_kind"] = "dramatization"
        return packet


def test_native_documentary_research_and_independent_acceptance(tmp_path):
    ident = _runtime(tmp_path)
    idea_path = tmp_path / "ideas" / (ident + ".json")
    idea = json.loads(idea_path.read_text(encoding="utf-8"))
    idea["text"] = "30 dakika TEST_ONLY belgesel hazırla"
    idea_path.write_text(json.dumps(idea), encoding="utf-8")
    produce(tmp_path, ident, "brief-test")
    produce(tmp_path, ident, "story-test", story_backend=CitedStory(),
            research_backend=ResearchFixture())
    root = tmp_path / "studio-production" / ident
    story = json.loads((root / "story/story.json").read_text(encoding="utf-8"))
    assert story["production"]["production_type"] == "documentary"
    assert story["editorial_fact_check_required"] is True
    task = dict(idea["tasks"][1], expected_artifacts=["story.json"])
    assert acceptance(tmp_path, ident, task) == []
    story["scenes"][0]["source_ids"] = ["invented"]
    (root / "story/story.json").write_text(json.dumps(story), encoding="utf-8")
    _manifest(root / "story", task)
    assert "RESEARCH_SCENE_CITATION_INVALID" in acceptance(tmp_path, ident, task)


def test_research_failure_prevents_model_call(tmp_path):
    class MissingResearch:
        def collect(self, *args):
            raise BackendUnavailable("RESEARCH_NO_USABLE_SOURCES")
    class NeverStory:
        def generate(self, *args):
            raise AssertionError("must not fabricate research")
    ident = _runtime(tmp_path)
    path = tmp_path / "ideas" / (ident + ".json")
    idea = json.loads(path.read_text(encoding="utf-8"))
    idea["production"] = {"production_type": "documentary"}
    path.write_text(json.dumps(idea), encoding="utf-8")
    produce(tmp_path, ident, "brief-test")
    with pytest.raises(BackendUnavailable, match="NO_USABLE"):
        produce(tmp_path, ident, "story-test", story_backend=NeverStory(),
                research_backend=MissingResearch())


def test_wiki_fetch_is_injected_and_fingerprinted():
    seen = []
    def fetch(url):
        seen.append(url)
        return {"query": {"pages": [
            {"pageid": 123, "title": "TEST ONLY", "extract": "TEST_ONLY_SOURCE_TEXT",
             "revisions": [{"revid": 456, "timestamp": "2026-01-01T00:00:00Z"}]}]}}
    packet = WikiResearch(fetch=fetch).collect("TEST_ONLY", "tr", lambda: None)
    assert seen[0].startswith("https://tr.wikipedia.org/w/api.php?")
    assert len(packet["sources"][0]["content_sha256"]) == 64
    assert packet["sources"][0]["revision_id"] == 456
    assert packet["sources"][0]["fact_checked"] is False
    assert packet["media_reuse_approved"] is False


def test_empty_web_search_is_not_research():
    with pytest.raises(BackendUnavailable, match="NO_USABLE"):
        WikiResearch(fetch=lambda _: {}).collect("TEST_ONLY", "tr", lambda: None)


def test_invented_quotation_rejected_but_dramatization_label_retained():
    story = {"scenes": [{"source_ids": ["test-evidence"], "dialogue": [
        {"text": "invented speech", "speech_kind": "quotation",
         "source_excerpt": "invented speech", "source_ids": ["test-evidence"]}]}]}
    assert "RESEARCH_QUOTATION_UNSUPPORTED" in research_issues(story, research())
    story["scenes"][0]["dialogue"][0]["speech_kind"] = "dramatization"
    assert research_issues(story, research()) == []


def test_topic_does_not_include_format_or_duration():
    spec = production_spec("Matbaanın tarihi hakkında 30 dakikalık belgesel hazırla")
    assert spec["research_required"]
    assert spec["research_topic"] == "matbaanin tarihi"


def test_history_research_cannot_be_disabled_by_film_format():
    spec = production_spec("tarih konusunda 1 saatlik film",
                           {"production_type": "film", "research_required": False})
    assert spec["production_type"] == "film"
    assert spec["research_required"] is True


def test_art_produces_every_scene_beyond_old_24_limit(tmp_path):
    from PIL import Image
    ident = _runtime(tmp_path)
    path = tmp_path / "ideas" / (ident + ".json")
    idea = json.loads(path.read_text(encoding="utf-8"))
    task = dict(idea["tasks"][1], task_id="art-test", stage="art")
    idea["tasks"].append(task)
    path.write_text(json.dumps(idea), encoding="utf-8")
    root = tmp_path / "studio-production" / ident
    (root / "story").mkdir(parents=True)
    (root / "story/story.json").write_text(json.dumps({"scenes": [
        {"setting": "TEST_ONLY_SET", "action_summary": "TEST_ONLY_ACTION"}
        for _ in range(25)]}), encoding="utf-8")
    synthetic = tmp_path / "synthetic.png"
    Image.new("RGB", (256, 256), "blue").save(synthetic)
    class Visual:
        count = 0
        def produce(self, *args):
            self.count += 1
            return synthetic
    backend = Visual()
    produce(tmp_path, ident, "art-test", visual_backend=backend)
    art = json.loads((root / "art/art.json").read_text(encoding="utf-8"))
    assert backend.count == 25
    assert len(art["images"]) == 25
