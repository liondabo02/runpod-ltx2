"""Offline regression tests for Kaggle notebook and accelerator evidence."""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_notebook_is_valid_and_all_cells_syntactically_valid():
    nb = json.loads((ROOT / "tools/AHOS_KAGGLE_GPU_TPU_WORKER.ipynb").read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    code = [cell for cell in nb["cells"] if cell["cell_type"] == "code"]
    assert len(code) >= 3
    for cell in code:
        ast.parse("".join(cell["source"]))
    assert all(not cell.get("outputs") for cell in code)
    assert "RUN_AHOS_REPO_CHECK=False" in "".join(code[-1]["source"])


def test_kaggle_cpu_not_claimed_as_accelerator(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("kaggle_worker_smoke",
             ROOT / "tools/kaggle_worker_smoke.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    jax = types.ModuleType("jax")
    jax.devices = lambda: []
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "jax", jax)
    result = mod.run(tmp_path)
    assert result["accelerator"]["backend"] == "CPU_ONLY"
    assert result["pass"] is False
    assert result["studio_milestone_verified"] is False
    assert (tmp_path / "ahos_kaggle_worker_evidence.json").is_file()
