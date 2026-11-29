"""Yerel model kataloğu ve yetenek tabanlı seçim testleri (offline, deterministik)."""
from __future__ import annotations

import json

from ahos import model_registry as registry


def test_catalog_reads_repo_config() -> None:
    models = registry.local_models()
    ids = {model.id for model in models}
    assert models, "katalog okunmalı"
    assert "qwen3.5:4b" in ids
    assert "qwen2.5-coder:1.5b" in ids
    # öncelik sırası korunmalı
    priorities = [model.priority for model in models]
    assert priorities == sorted(priorities)


def test_choose_local_respects_task_and_language() -> None:
    code = registry.choose_local("code", language="tr", free_ram_mb=8000)
    assert code is not None and code.id == "qwen2.5-coder:7b"
    small = registry.choose_local("code", language="tr", free_ram_mb=2000)
    assert small is not None and small.id == "qwen2.5-coder:1.5b"


def test_choose_local_blocks_when_ram_insufficient() -> None:
    # genel görev yalnız 4B düşünen modelde; 2 GiB boş RAM ile yüklenmemeli
    assert registry.choose_local("general", language="tr", free_ram_mb=2000) is None
    heavy = registry.choose_local("general", language="tr", free_ram_mb=6000)
    assert heavy is not None and heavy.id == "qwen3.5:4b"


def test_embedding_model_is_not_used_for_text_tasks() -> None:
    assert registry.choose_local("embedding", free_ram_mb=8000).id == "nomic-embed-text:latest"
    for task in ("general", "code", "script"):
        chosen = registry.choose_local(task, language="tr", free_ram_mb=8000)
        assert chosen is None or chosen.id != "nomic-embed-text:latest"


def test_restricted_license_is_excluded(tmp_path, monkeypatch) -> None:
    config = {
        "models": [
            {"id": "nc-tts", "tasks": ["tts"], "languages": ["ku"], "ram_mb": 500,
             "license": "CC-BY-NC", "license_status": "restricted"},
            {"id": "ok-tts", "tasks": ["tts"], "languages": ["ku"], "ram_mb": 500,
             "license": "MIT", "license_status": "verified"},
        ]
    }
    path = tmp_path / "models.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("AHOS_LOCAL_MODELS_JSON", str(path))
    chosen = registry.local_candidates("tts", language="ku", free_ram_mb=2000)
    assert [model.id for model in chosen] == ["ok-tts"], "kısıtlı lisanslı model seçilmemeli"
    assert registry.choose_local("tts", language="ku", free_ram_mb=2000).id == "ok-tts"


def test_missing_catalog_is_not_fabricated(monkeypatch, tmp_path) -> None:
    monkeypatch.setenv("AHOS_LOCAL_MODELS_JSON", str(tmp_path / "yok.json"))
    assert registry.local_models() == []
    assert registry.choose_local("general", free_ram_mb=8000) is None
