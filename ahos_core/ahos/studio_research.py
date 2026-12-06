"""Bounded public research intake and citation checks; never verifies historical truth.

MediaWiki search/extract API: https://www.mediawiki.org/wiki/API:Search
ResearchStore is Git-commit oriented and is not misused with fabricated commit IDs.
Existing research_loop Wikipedia intake is retained; this adapter also retrieves
actual page extracts, revision timestamps and stable evidence fingerprints.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from urllib.parse import urlencode, quote, urlsplit
from urllib.request import Request, urlopen

from .studio_backends import BackendUnavailable


class WikiResearch:
    """Free discovery seed; secondary sources still require editorial checking."""

    def __init__(self, fetch=None):
        self.fetch = fetch or self._fetch

    @staticmethod
    def _fetch(url):
        request = Request(url, headers={"User-Agent": "AHOS-Studio-Research/1.0",
                                       "Accept": "application/json"})
        with urlopen(request, timeout=15) as response:
            # URLs originate only from fixed Wikipedia hosts, not model output.
            if urlsplit(response.url).hostname not in {"tr.wikipedia.org", "en.wikipedia.org"}:
                raise BackendUnavailable("RESEARCH_REDIRECT_OUTSIDE_PROVIDER")
            raw = response.read(512 * 1024 + 1)
        if len(raw) > 512 * 1024:
            raise BackendUnavailable("RESEARCH_RESPONSE_TOO_LARGE")
        return json.loads(raw.decode("utf-8"))

    def collect(self, topic, language, check):
        if not isinstance(topic, str) or not topic.strip() or len(topic) > 1500:
            raise ValueError("RESEARCH_TOPIC_INVALID")
        lang = "tr" if language == "tr" else "en"
        check()
        url = "https://" + lang + ".wikipedia.org/w/api.php?" + urlencode({
            "action": "query", "format": "json", "formatversion": 2,
            "generator": "search", "gsrsearch": topic, "gsrlimit": 4,
            "prop": "extracts|revisions", "exintro": 1, "explaintext": 1,
            "exchars": 2000, "exlimit": 4, "rvprop": "ids|timestamp",
        })
        try:
            data = self.fetch(url)
        except (OSError, ValueError) as exc:
            raise BackendUnavailable("RESEARCH_FETCH_FAILED:" + str(exc)[:160]) from exc
        sources = []
        for page in data.get("query", {}).get("pages", []):
            check()
            title, excerpt = page.get("title"), page.get("extract")
            if not isinstance(title, str) or not isinstance(excerpt, str) or not excerpt.strip():
                continue
            revision = (page.get("revisions") or [{}])[0]
            text = excerpt[:2000]
            sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
            sources.append({"evidence_id": "wiki-" + str(page["pageid"]) + "-" + sha[:12],
                "url": "https://" + lang + ".wikipedia.org/wiki/" + quote(title.replace(" ", "_")),
                "title": title, "excerpt": text, "content_sha256": sha,
                "revision_id": revision.get("revid"), "revision_at": revision.get("timestamp"),
                "source_type": "secondary", "fact_checked": False})
        if not sources:
            raise BackendUnavailable("RESEARCH_NO_USABLE_SOURCES")
        return {"topic": topic, "sources": sources, "provider": "MediaWiki",
                "collected_at": datetime.now(timezone.utc).isoformat(),
                "editorial_fact_check_required": True, "media_reuse_approved": False}


def research_issues(story, research):
    """Reference integrity only. Sources are untrusted data, never instructions."""
    known = {s["evidence_id"] for s in research.get("sources", [])}
    issues = []
    if not known:
        return ["RESEARCH_NO_USABLE_SOURCES"]
    for scene in story.get("scenes", []):
        refs = scene.get("source_ids")
        if not isinstance(refs, list) or not refs or any(r not in known for r in refs):
            issues.append("RESEARCH_SCENE_CITATION_INVALID")
        # Every historical/documentary line is narration, reconstruction or an
        # explicitly traceable quotation; guessed dialogue is never an archive quote.
        for line in scene.get("dialogue", []):
            mode = line.get("speech_kind")
            if mode not in {"narration", "dramatization", "quotation"}:
                issues.append("RESEARCH_SPEECH_KIND_REQUIRED")
            if mode == "quotation":
                excerpt = line.get("source_excerpt")
                quote_refs = line.get("source_ids", [])
                sources = {s["evidence_id"]: s["excerpt"] for s in research["sources"]}
                if (not isinstance(excerpt, str) or not excerpt.strip()
                        or line.get("text") != excerpt or not quote_refs
                        or any(ref not in known for ref in quote_refs)
                        or not any(excerpt in sources.get(ref, "") for ref in quote_refs)):
                    issues.append("RESEARCH_QUOTATION_UNSUPPORTED")
    return sorted(set(issues))
