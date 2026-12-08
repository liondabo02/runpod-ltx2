"""Two-character scene adapter contract regression tests (no Blender subprocess)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "tools" / "scene3d" / "pipeline_p4.py"


def _load_pipeline(monkeypatch):
    monkeypatch.setattr(sys, "argv", [str(SCRIPT)])
    spec = importlib.util.spec_from_file_location("ahos_scene_contract_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_arbitrary_character_ids_and_dialogue(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    first, second = tmp_path / "hero.blend", tmp_path / "friend.blend"
    first.write_bytes(b"fixture")
    second.write_bytes(b"fixture")
    monkeypatch.setenv("AHOS_CHARACTER_BLENDS",
                       f"brand-new-hero={first},friend-77={second}")
    blends = module.character_blends()
    assert list(blends) == ["brand-new-hero", "friend-77"]
    custom = {
        "brand-new-hero": {"text": "Merhaba, burada ne yapıyorsun?", "voice": "tr-TR-EmelNeural", "start": 9.0},
        "friend-77": {"text": "Burada bir şey keşfettim.", "voice": "tr-TR-AhmetNeural", "start": 1.0},
    }
    dialogue_path = tmp_path / "dialogue.json"
    dialogue_path.write_text(json.dumps(custom), encoding="utf-8")
    monkeypatch.setenv("AHOS_DIALOGUE_JSON", str(dialogue_path))
    assert module.dialogue_lines(blends) == custom


def test_encoder_preserves_exact_frame_count_and_fps(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    monkeypatch.setattr(module, "OUT", tmp_path)
    seen = []

    def fake_ffmpeg(cmd, **kwargs):
        seen.extend(cmd)
        Path(cmd[-1]).write_bytes(b"video" * 3000)

    monkeypatch.setattr(module, "run", fake_ffmpeg)
    frames = [tmp_path / "0001.png", tmp_path / "0002.png"]
    result = module.encode(frames, tmp_path / "mix.wav")
    assert result.is_file()
    assert seen[seen.index("-r") + 1] == str(module.FPS)
    assert seen[seen.index("-frames:v") + 1] == "2"


def test_invalid_asset_does_not_fall_back_to_pilot(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    monkeypatch.setenv("AHOS_CHARACTER_BLENDS",
                       f"brand-new-hero={tmp_path / 'not-found.blend'},friend-77=x.blend")
    with pytest.raises(ValueError, match="CHARACTER_ASSET_INVALID"):
        module.character_blends()


def test_dialogue_cast_mismatch_rejected(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    path = tmp_path / "dialogue.json"
    path.write_text(json.dumps({"other-id": {"text": "Merhaba dünya", "voice": "voice", "start": 1}}),
                    encoding="utf-8")
    monkeypatch.setenv("AHOS_DIALOGUE_JSON", str(path))
    with pytest.raises(ValueError, match="DIALOGUE_CAST_MISMATCH"):
        module.dialogue_lines({"hero": tmp_path / "hero.blend", "friend": tmp_path / "friend.blend"})


def test_dialogue_start_outside_clip_rejected(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    path = tmp_path / "dialogue.json"
    path.write_text(json.dumps({
        "hero": {"text": "Merhaba dünya", "voice": "voice", "start": 99},
        "friend": {"text": "Merhaba dünya", "voice": "voice", "start": 1},
    }), encoding="utf-8")
    monkeypatch.setenv("AHOS_DIALOGUE_JSON", str(path))
    with pytest.raises(ValueError, match="DIALOGUE_START_INVALID"):
        module.dialogue_lines({"hero": tmp_path / "hero.blend", "friend": tmp_path / "friend.blend"})


def test_local_audio_rejects_mismatched_cast_before_decoding(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    manifest = tmp_path / "audio.json"
    manifest.write_text(json.dumps({"other-id": "test.wav"}), encoding="utf-8")
    monkeypatch.setattr(module, "run", lambda *args, **kwargs: pytest.fail("unexpected process"))
    with pytest.raises(SystemExit, match="LOCAL_AUDIO_CAST_MISMATCH"):
        module.local_audio_lines({"hero": {"start": 2}}, manifest)


def test_local_audio_manifest_never_falls_back_to_tts(monkeypatch, tmp_path):
    module = _load_pipeline(monkeypatch)
    monkeypatch.setattr(module, "OUT", tmp_path)
    monkeypatch.setattr(module, "character_blends", lambda: {})
    monkeypatch.setattr(module, "dialogue_lines", lambda *args: {"hero": {"start": 2}})
    monkeypatch.setenv("AHOS_PRERECORDED_AUDIO_JSON", str(tmp_path / "missing.json"))
    monkeypatch.setattr(module, "tts_lines", lambda *args: pytest.fail("unexpected speech provider"))
    with pytest.raises(SystemExit, match="LOCAL_AUDIO_MANIFEST_INVALID"):
        module.main()
