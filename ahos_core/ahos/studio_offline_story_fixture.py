"""Deterministic, explicitly TEST_ONLY story backend for offline runtime tests.

Not a commercial story model, not an automatic production fallback.
Production must explicitly inject this fixture via story_backend=...
"""
from __future__ import annotations

import json


class TestOnlyStory:
    model = "TEST_ONLY_NO_LLM"
    metrics = {"network_calls": 0, "paid_usd": 0.0}

    def generate(self, prompt: str, check) -> dict:
        check()
        begin = prompt.find("{")
        if begin < 0:
            raise ValueError("OFFLINE_STORY_BRIEF_MISSING")
        context, _ = json.JSONDecoder().raw_decode(prompt[begin:])
        brief = context["brief"]
        cast = brief.get("cast_ids") or []
        if not cast:
            raise ValueError("OFFLINE_STORY_CAST_MISSING")
        language = brief["language"]
        if language != "tr":
            raise ValueError("OFFLINE_STORY_TEST_ONLY_TR")
        target = brief["target_duration_seconds"]
        if not isinstance(target, int) or target < 3:
            raise ValueError("OFFLINE_STORY_DURATION_INVALID")
        scene_seconds = [target // 3, target // 3, target - 2 * (target // 3)]
        scenes = []
        for i, seconds in enumerate(scene_seconds):
            speaker = cast[i % len(cast)]
            scenes.append({
                "scene_id": f"test-scene-{i + 1}",
                "title": f"Teknik sahne {i + 1}",
                "setting": "Teknik test ortamı",
                "objective": "Senaryo sözleşmesini doğrulamak",
                "action_summary": "Karakter kameraya dönerek konuşur",
                "duration_seconds": seconds,
                "dialogue": [{
                    "speaker_character_id": speaker,
                    "text": "Bu yalnızca teknik test sahnesidir.",
                }],
            })
        return {
            "primary_language": language, "title": "Teknik test yapımı",
            "logline": "Üretim veri sözleşmesinin çevrimdışı doğrulaması.",
            "cast_ids": list(cast),
            "target_duration_seconds": target,
            "scenes": scenes,
            "test_only": True, "owner_approved": False,
        }
