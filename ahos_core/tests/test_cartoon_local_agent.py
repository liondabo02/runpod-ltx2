from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
SPEC = importlib.util.spec_from_file_location("cartoon_local_agent",
        ROOT / "tools" / "cartoon_local_agent.py")
MOD = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MOD)


def test_refuses_low_memory_without_reading_files_or_network():
    assert MOD.make_proposal("director", free_bytes=256*1024**2)["reason"] == "INSUFFICIENT_AVAILABLE_RAM"


def test_rejects_external_endpoint_before_network():
    with pytest.raises(ValueError, match="NONLOCAL_MODEL_ENDPOINT_REJECTED"):
        MOD.make_proposal("rig", free_bytes=4*1024**3, url="https://example.com/api")


def test_rejects_unknown_worker():
    with pytest.raises(ValueError, match="UNKNOWN_SPECIALIST"):
        MOD.make_proposal("unknown", free_bytes=4*1024**3)


def test_success_does_not_claim_qa_or_git(monkeypatch, tmp_path):
    source = tmp_path / "module.py"
    source.write_text("x = 1", encoding="utf-8")
    monkeypatch.setattr(MOD, "inspect_worker", lambda name: {
        "source": str(source), "branch": "test-branch", "source_sha256": "abc",
        "task_ids": ["C09"]})
    class FakeResponse:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def read(self): return json.dumps({"response": "Add a test for x."}).encode("utf-8")
    result = MOD.make_proposal("qa", free_bytes=4*1024**3,
                               opener=lambda *args, **kwargs: FakeResponse())
    assert result["status"] == "PROPOSAL_ONLY"
    assert result["qa"] == "UNVERIFIED"
    assert result["code_applied"] is False
    assert result["committed"] is False
