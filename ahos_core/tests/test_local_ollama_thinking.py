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


# ------------------------------------------------------- çıktı doğrulama katmanı
def test_sanitize_strips_markdown_fence() -> None:
    assert local_ollama.sanitize_output('```json\n{"a": 1}\n```') == '{"a": 1}'
    assert local_ollama.sanitize_output("```python\ndef add(a,b):\n    return a+b\n```") == (
        "def add(a,b):\n    return a+b")
    assert local_ollama.sanitize_output("  düz metin  ") == "düz metin"


def test_parse_json_output_handles_prose_and_fence() -> None:
    assert local_ollama.parse_json_output('```json\n{"scenes": []}\n```') == {"scenes": []}
    assert local_ollama.parse_json_output('İşte: {"a": {"b": 2}} umarım olur') == {"a": {"b": 2}}
    assert local_ollama.parse_json_output("json yok") is None


def test_complete_json_retries_once_then_fails(monkeypatch) -> None:
    replies = iter(['{"scenes": [{"no": 1, "text": "tek sahne"}]}',
                    '{"scenes": [{"no": 1, "text": "a"}, {"no": 2, "text": "b"}]}'])
    monkeypatch.setattr(local_ollama, "transport", lambda s, p, c: next(replies))

    def need_three(data):
        scenes = data.get("scenes") or []
        return len(scenes) >= 3, f"{len(scenes)} sahne"

    with pytest.raises(ModelError, match="SCHEMA_MISMATCH"):
        local_ollama.complete_json("s", "p", None, need_three, retries=1)


def test_complete_json_returns_valid_first_try(monkeypatch) -> None:
    monkeypatch.setattr(local_ollama, "transport",
                        lambda s, p, c: '```json\n{"scenes": [1, 2, 3]}\n```')
    data = local_ollama.complete_json("s", "p", None, lambda d: (len(d["scenes"]) >= 3, "ok"))
    assert data == {"scenes": [1, 2, 3]}


def test_validate_code_rejects_missing_entry() -> None:
    with pytest.raises(ModelError, match="CODE_MISSING_ENTRY"):
        local_ollama.validate_code("def topla(a, b):\n    return a + b", entry="add")


def test_validate_code_requires_some_function_when_entry_unspecified() -> None:
    with pytest.raises(ModelError, match="CODE_NO_FUNCTION"):
        local_ollama.validate_code("print('merhaba')")


def test_validate_code_accepts_fenced_function() -> None:
    code = local_ollama.validate_code("```python\ndef add(a, b):\n    return a + b\n```")
    assert code.startswith("def add")


def test_complete_code_retries_then_succeeds(monkeypatch) -> None:
    replies = iter(["bu kod değil", "def add(a, b):\n    return a + b"])
    monkeypatch.setattr(local_ollama, "transport", lambda s, p, c: next(replies))
    assert local_ollama.complete_code("s", "p", None).startswith("def add")


def test_word_count_tolerance() -> None:
    ok, detail = local_ollama.validate_word_count("bir iki üç dört beş", 5)
    assert ok and "5 kelime" in detail
    ok, detail = local_ollama.validate_word_count("bir iki", 20)
    assert not ok and "2 kelime" in detail


# --------------------------------------------------- onarım + yedek model zinciri
def _settings_for(model: str) -> ModelSettings:
    return ModelSettings(base_url=local_ollama.BASE, api_key="local-only", model=model,
                         max_usd_per_run=0, input_usd_per_1k=0, output_usd_per_1k=0,
                         timeout_seconds=30)


def test_complete_text_repairs_once(monkeypatch) -> None:
    seen: list[str] = []

    def fake_transport(system, prompt, settings):
        seen.append(prompt)
        return "kısa" if len(seen) == 1 else "bir iki üç dört beş altı yedi sekiz dokuz on"

    monkeypatch.setattr(local_ollama, "transport", fake_transport)
    text = local_ollama.complete_text("s", "20 kelime yaz", _settings_for("qwen2.5-coder:1.5b"),
                                      lambda t: local_ollama.validate_word_count(t, 10))
    assert text.startswith("bir iki")
    assert len(seen) == 2 and "kurala uymadı" in seen[1].lower()


def test_complete_text_falls_back_to_second_model(monkeypatch) -> None:
    models: list[str] = []

    def fake_transport(system, prompt, settings):
        models.append(settings.model)
        if settings.model == "qwen2.5-coder:1.5b":
            return "kısa"
        return "bir iki üç dört beş"

    monkeypatch.setattr(local_ollama, "transport", fake_transport)
    text = local_ollama.complete_text(
        "s", "5 kelime", _settings_for("qwen2.5-coder:1.5b"),
        lambda t: local_ollama.validate_word_count(t, 5),
        fallbacks=(_settings_for("qwen3.5:4b"),))
    assert text == "bir iki üç dört beş"
    assert models[-1] == "qwen3.5:4b"


def test_complete_text_raises_when_all_fail(monkeypatch) -> None:
    monkeypatch.setattr(local_ollama, "transport", lambda s, p, c: "yine kısa")
    with pytest.raises(ModelError, match="VALIDATION_FAILED|Metin"):
        local_ollama.complete_text("s", "5 kelime", _settings_for("qwen2.5-coder:1.5b"),
                                   lambda t: local_ollama.validate_word_count(t, 5))


def test_complete_text_without_validator_returns_text(monkeypatch) -> None:
    monkeypatch.setattr(local_ollama, "transport", lambda s, p, c: "```\nserbest metin\n```")
    assert local_ollama.complete_text("s", "p", _settings_for("qwen2.5-coder:1.5b")) == "serbest metin"

