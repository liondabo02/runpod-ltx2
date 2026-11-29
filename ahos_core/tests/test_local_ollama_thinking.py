"""Düşünen (thinking) model yolu: think kapatma, /no_think yeniden denemesi, fail-closed."""
from __future__ import annotations

import pytest

from ahos import local_ollama
from ahos.llm_executor import ModelError, ModelSettings


def _thinking_settings(**overrides) -> ModelSettings:
    values = dict(base_url=local_ollama.BASE, api_key="local-only", model="qwen3.5:4b",
                  max_usd_per_run=0, input_usd_per_1k=0, output_usd_per_1k=0, timeout_seconds=30)
    values.update(overrides)
    return ModelSettings(**values)


def _free_lock():
    class Free:
        def __enter__(self):
            return True

        def __exit__(self, *exc):
            return False

    return Free()


def test_thinking_model_disables_thinking(monkeypatch) -> None:
    bodies: list[dict] = []

    def fake_request(endpoint, body=None, timeout=5):
        if endpoint == "tags":
            return {"models": [{"name": "qwen3.5:4b"}, {"name": local_ollama.MODEL}]}
        bodies.append(dict(body))
        return {"done": True, "done_reason": "stop", "response": '{"ok": true}', "thinking": ""}

    monkeypatch.setattr(local_ollama, "inference_lock", lambda: _free_lock())
    monkeypatch.setattr(local_ollama, "memory_available", lambda: 8 * 1024 ** 3)
    monkeypatch.setattr(local_ollama, "request", fake_request)

    assert local_ollama.transport("sys", "prompt", _thinking_settings()) == '{"ok": true}'
    assert bodies[0]["think"] is False, "düşünen modelde think kapatılmalı"
    assert bodies[0]["model"] == "qwen3.5:4b"


def test_empty_content_with_thinking_retries_with_no_think(monkeypatch) -> None:
    bodies: list[dict] = []

    def fake_request(endpoint, body=None, timeout=5):
        if endpoint == "tags":
            return {"models": [{"name": "qwen3.5:4b"}]}
        bodies.append(dict(body))
        if len(bodies) == 1:
            # bütçeyi düşünmeye harcadı: content boş, thinking dolu
            return {"done": True, "done_reason": "length", "response": "", "thinking": "uzun düşünme"}
        return {"done": True, "done_reason": "stop", "response": '{"ok": true}'}

    monkeypatch.setattr(local_ollama, "inference_lock", lambda: _free_lock())
    monkeypatch.setattr(local_ollama, "memory_available", lambda: 8 * 1024 ** 3)
    monkeypatch.setattr(local_ollama, "request", fake_request)

    assert local_ollama.transport("sys", "prompt", _thinking_settings()) == '{"ok": true}'
    assert len(bodies) == 2, "tek sınırlı yeniden deneme yapılmalı"
    assert bodies[1]["prompt"].endswith("/no_think")
    assert bodies[1]["think"] is False


def test_empty_content_twice_fails_closed(monkeypatch) -> None:
    calls = {"n": 0}

    def fake_request(endpoint, body=None, timeout=5):
        if endpoint == "tags":
            return {"models": [{"name": "qwen3.5:4b"}]}
        calls["n"] += 1
        return {"done": True, "done_reason": "length", "response": "", "thinking": "x"}

    monkeypatch.setattr(local_ollama, "inference_lock", lambda: _free_lock())
    monkeypatch.setattr(local_ollama, "memory_available", lambda: 8 * 1024 ** 3)
    monkeypatch.setattr(local_ollama, "request", fake_request)

    with pytest.raises(ModelError, match="boş içerik"):
        local_ollama.transport("sys", "prompt", _thinking_settings())
    assert calls["n"] == 2, "boş yanıt başarı sayılmamalı, iki denemeden sonra durmalı"


def test_unknown_model_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(local_ollama, "inference_lock", lambda: _free_lock())
    monkeypatch.setattr(local_ollama, "memory_available", lambda: 8 * 1024 ** 3)
    with pytest.raises(ModelError, match="katalogda yok"):
        local_ollama.transport("sys", "prompt", _thinking_settings(model="gpt-4o"))
