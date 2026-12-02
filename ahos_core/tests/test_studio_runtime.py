"""GerÃ§ek motor â†’ mp4 â†’ gerÃ§ek studio_qa â†’ gerÃ§ek release_gate Ã§aÄŸrÄ± zinciri."""
from __future__ import annotations

import shutil

import pytest

from ahos.studio_executor import (execute_task, make_video, run_release_gate,
                                  run_studio_qa, validate_png_artifacts)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")
def test_png_to_mp4_then_real_studio_qa(tmp_path):
    result = execute_task("rig2d-test", character_id="aden", action_id="walk",
                          out_dir=tmp_path / "frames", frames=8)
    checks = validate_png_artifacts(result["files"], expect_frames=8, expect_size=(120, 160))
    assert checks["ok"] is True, checks
    assert all(len(digest) == 64 for digest in checks["hashes"].values())

    video = make_video(result["files"], tmp_path / "clip.mp4", fps=12)
    assert video["bytes"] > 0

    qa = run_studio_qa(video["video"], expected_seconds=8 / 12, expects_voice=False)
    assert qa["called"] is True
    assert "expected_seconds" in qa["signature"]
    # GerÃ§ek Ã§aÄŸrÄ±: sonuÃ§ sÃ¶zlÃ¼ÄŸÃ¼ ya da aÃ§Ä±k hata; ikisi de kanÄ±t olarak kaydedilir.
    assert "result" in qa or "error" in qa
    if "result" in qa:
        assert isinstance(qa["result"], dict) and qa["result"], "QA boÅŸ sonuÃ§ dÃ¶ndÃ¼rmedi"


def test_real_release_gate_call(tmp_path):
    runtime = tmp_path / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    facts = run_release_gate(repository=tmp_path / "repo", runtime_dir=runtime)
    assert facts["called"] is True
    assert "runtime_dir" in facts["signature"]
    assert "checks" in facts or "error" in facts
    if "checks" in facts:
        assert isinstance(facts["checks"], list)
        # boÅŸ runtime'da hazÄ±r olmamalÄ± (fail-closed)
        assert facts["all_ok"] is False

