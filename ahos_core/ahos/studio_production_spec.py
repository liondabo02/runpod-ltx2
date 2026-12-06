"""Production format and requested duration, independent of series identity."""
from __future__ import annotations

import re
from .studio_department import fold

DEFAULT_SECONDS = 480
MAX_SECONDS = 7200
KINDS = {"animation", "short", "film", "series", "documentary", "historical_drama"}


def validate_duration(value):
    if type(value) is not int or not 1 <= value <= MAX_SECONDS:
        raise ValueError("EPISODE_TARGET_DURATION_INVALID")
    return value


def production_spec(text, settings=None):
    settings = settings or {}
    text = fold(text)
    pattern = r"(?<![\w.,])(\d+)\s*(saat(?:lik)?|hours?|dakika(?:lik)?|dk|minutes?|min|saniye(?:lik)?|sn|seconds?|sec)\b"
    matches = list(re.finditer(pattern, text))
    if matches:
        # Compound '1 saat 30 dakika' is one duration; alternatives are ambiguous.
        if any(text[a.end():b.start()].strip() for a, b in zip(matches, matches[1:])):
            raise ValueError("PRODUCTION_DURATION_AMBIGUOUS")
        seconds = sum(int(m[1]) * (3600 if m[2].startswith(("saat", "hour"))
                      else 60 if m[2].startswith(("dakika", "dk", "min")) else 1)
                      for m in matches)
    else:
        seconds = settings.get("target_duration_seconds", DEFAULT_SECONDS)
    validate_duration(seconds)
    kind = settings.get("production_type")
    if kind is None:
        kind = ("documentary" if "belgesel" in text or "documentary" in text else
                "historical_drama" if re.search(r"\btarih\w*|\bhistorical\b", text) else
                "short" if re.search(r"\b(shorts?|kisa)\b", text) else
                "series" if "dizi" in text or "series" in text else
                "film" if re.search(r"\b(film|movie)\b", text) else "animation")
    if kind not in KINDS:
        raise ValueError("PRODUCTION_TYPE_INVALID")
    factual = (kind in {"documentary", "historical_drama"}
               or bool(re.search(r"\btarih\w*|\bhistorical\b", text))
               or settings.get("research_required") is True)
    topic = re.sub(pattern, " ", text)
    topic = re.sub(r"\b(belgesel|documentary|film|movie|hazirla|uret|yap|hakkinda|dakikalik|saatlik)\b", " ", topic)
    topic = " ".join(topic.split())
    # Reuse the same universe identity across its episodes, NEVER across
    # unrelated films. Missing universe_id stays unbound rather than guessed.
    universe_id = settings.get("universe_id")
    if universe_id is not None and (
        not isinstance(universe_id, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}", universe_id)
    ):
        raise ValueError("PRODUCTION_UNIVERSE_ID_INVALID")
    # A bounded work plan, not evidence that a long film has rendered.
    chunks = [{"start_seconds": start, "duration_seconds": min(300, seconds-start)}
              for start in range(0, seconds, 300)]
    result = {"production_type": kind, "target_duration_seconds": seconds,
            "research_required": factual,
            "research_topic": settings.get("research_topic") or topic or text,
            "execution_chunks": chunks, "long_render_verified": False}
    if universe_id is not None:
        result["universe_id"] = universe_id
    return result
