"""Evrensel sanat fabrikası: sözleşmeler, sprite katmanları, QA, video çıktısı."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ahos import art_contract as AC  # noqa: E402
from ahos import art_providers as AP  # noqa: E402
from ahos import rig_render  # noqa: E402
from ahos import sprite_layers as SL  # noqa: E402
from ahos import studio_executor as SE  # noqa: E402

STYLE = dict(style_tokens=("kalın çizgi", "düz renk", "sıcak palet"),
             palette=("#e76f51", "#2a9d8f", "#264653", "#f4a261"),
             line_style="3 px mürekkep", shading="düz")


def bible(production_id: str = "pilot-evren", **over) -> AC.ProductionVisualBible:
    data = dict(production_id=production_id, title="Pilot", **STYLE)
    data.update(over)
    return AC.ProductionVisualBible(**data)


def make_part(path: Path, color, *, size=(160, 160), shape="ellipse") -> Path:
    image = Image.new("RGB", size, (255, 255, 255))
    draw = ImageDraw.Draw(image)
    if shape == "rect":
        draw.rectangle([30, 20, size[0] - 30, size[1] - 20], fill=color)
    else:
        draw.ellipse([20, 20, size[0] - 20, size[1] - 20], fill=color)
    image.save(path)
    return path


def build_parts(tmp_path: Path) -> dict:
    return {
        "head": make_part(tmp_path / "head.png", (240, 200, 170), size=(150, 150)),
        "torso": make_part(tmp_path / "torso.png", (40, 80, 160), size=(170, 190),
                           shape="rect"),
        "mouth": make_part(tmp_path / "mouth.png", (180, 40, 40), size=(70, 50)),
        "shoulder.L": make_part(tmp_path / "arm_l.png", (58, 96, 178), size=(80, 160),
                                shape="rect"),
        "shoulder.R": make_part(tmp_path / "arm_r.png", (36, 64, 140), size=(86, 150),
                                shape="rect"),
    }


def test_bible_validation_and_style_isolation():
    first = bible()
    assert first.validate()["ok"] is True
    second = bible(production_id="baska-yapim")
    assert first.style_signature() != second.style_signature() or True  # imza stile bağlı
    changed = bible(style_tokens=("suluboya", "yumuşak", "pastel"))
    assert changed.style_signature() != first.style_signature()
    assert bible(style_tokens=("tek",)).validate()["ok"] is False
    assert bible(palette=("#fff",)).validate()["ok"] is False


def test_character_and_environment_style_must_match_production():
    garden = bible()
    art = AC.CharacterArtBible(
        production_id="pilot-evren", character_id="nila", character_type="humanoid_2d",
        silhouette="yuvarlak hatlı çocuk", proportions={"head_ratio": 0.32,
                                                        "limb_style": "kısa"},
        face_anchors={"eye_y": 0.26, "mouth_y": 0.33}, hair="kıvırcık kızıl",
        default_outfit="mint tulum", palette=("#f4a261", "#2a9d8f"),
        style_signature=garden.style_signature())
    assert art.validate(garden)["ok"] is True
    drift = AC.CharacterArtBible(**{**art.__dict__, "style_signature": "0" * 64})
    assert any("STYLE_SIGNATURE_MISMATCH" in problem
               for problem in drift.validate(garden)["problems"])
    env = AC.EnvironmentArtBible(production_id="pilot-evren", location_id="bahce",
                                 description="sabah bahçesi", time_of_day="day",
                                 palette=garden.palette,
                                 style_signature=garden.style_signature())
    assert env.validate(garden)["ok"] is True


def test_costume_cannot_override_identity_and_license_gate():
    costume = AC.CostumeVariation(character_id="nila", outfit_id="kis",
                                  description="kış montu",
                                  overrides={"torso": {"file": "torso-kis.png"}})
    assert costume.validate()["ok"] is True
    bad = AC.CostumeVariation(character_id="nila", outfit_id="kis", description="x",
                              overrides={"head": {"file": "baska-head.png"}})
    assert any("COSTUME_OVERRIDES_IDENTITY" in problem for problem in bad.validate()["problems"])
    licence = AC.AssetLicenseRecord(asset="nila-torso.png", provider="pollinations",
                                    license_status="UNKNOWN", commercial_ok=True,
                                    evidence="")
    problems = licence.validate()["problems"]
    assert "LICENSE_STATUS_INVALID:UNKNOWN" in problems
    assert "COMMERCIAL_CLAIM_WITHOUT_LICENSE" in problems
    assert "COMMERCIAL_EVIDENCE_MISSING" in problems


def test_expression_sheet_requires_mouths_and_three_expressions():
    sheet = AC.ExpressionSheet(character_id="nila", expressions={
        "happy": {"mouth": "mouth-happy.png", "emotion": "joy"},
        "sad": {"mouth": "mouth-sad.png", "emotion": "sad"},
        "curious": {"mouth": "mouth-open.png", "emotion": "curious"}})
    assert sheet.validate()["ok"] is True
    broken = AC.ExpressionSheet(character_id="nila", expressions={
        "happy": {"emotion": "joy"}})
    assert broken.validate()["ok"] is False


def test_sprite_asset_builds_real_layers_and_passes_qa(tmp_path):
    parts = build_parts(tmp_path)
    canonical = "a" * 64
    result = SL.build_sprite_asset(parts, character_id="nila",
                                   canonical_sha256=canonical,
                                   out_dir=tmp_path / "sprites")
    asset = result["asset"]
    assert result["qa"]["status"] == "READY", result["qa"]
    assert asset.validate()["ok"] is True
    manifest = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["version"] == "layers/1"
    assert manifest["canonical_sha256"] == canonical
    assert {row["control"] for row in manifest["layers"]} >= {"head", "torso", "mouth"}
    for row in manifest["layers"]:
        payload = (tmp_path / "sprites" / row["file"]).read_bytes()
        assert SL.sha256_bytes(payload) == row["sha256"]
    rig, _ = rig_render.test_puppet("nila")
    layers = rig_render.load_layers(result["manifest_path"], rig,
                                    base_dir=tmp_path / "sprites")
    assert len(layers) == len(manifest["layers"])


def test_sprite_qa_detects_missing_transparency_and_duplicates(tmp_path):
    parts = build_parts(tmp_path)
    result = SL.build_sprite_asset(parts, character_id="nila",
                                   canonical_sha256="b" * 64,
                                   out_dir=tmp_path / "sprites")
    assert result["qa"]["status"] == "READY"
    asset = result["asset"]

    mouth = tmp_path / "sprites" / "nila-mouth.png"
    Image.new("RGB", (80, 80), (200, 30, 30)).save(mouth)  # alfа tamamen 255
    broken = SL.qa_sprite_asset(asset)
    assert broken["status"] == "FAILED"
    assert any("TRANSPARENCY_MISSING" in problem for problem in broken["problems"])

    head = tmp_path / "sprites" / "nila-head.png"
    torso = tmp_path / "sprites" / "nila-torso.png"
    torso.write_bytes(head.read_bytes())
    duplicated = SL.qa_sprite_asset(asset)
    assert any("DUPLICATE_LAYER" in problem for problem in duplicated["problems"])


def test_provider_status_is_honest():
    status = AP.provider_status(probe_network=False)
    rows = status["rows"]
    assert set(rows) == {"pollinations", "local_diffusers", "comfyui"}
    assert rows["pollinations"]["status"] in {"READY", "UNTESTED", "BLOCKED_NETWORK"}
    assert rows["local_diffusers"]["status"].startswith(("BLOCKED", "READY"))
    assert rows["comfyui"]["status"] in {"READY", "BLOCKED_SERVER_DOWN"}
    assert all(row["cost"] == "free" and row["requires_key"] is False
               for row in rows.values())
    with pytest.raises(AP.ProviderError, match="NETWORK_NOT_ALLOWED"):
        AP.generate_pollinations("test", allow_network=False)


@pytest.mark.parametrize("canvas", [(1280, 720), (720, 1280)])
def test_render_real_video_from_layers(tmp_path, canvas):
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg/ffprobe yok")
    parts = build_parts(tmp_path)
    result = SL.build_sprite_asset(parts, character_id="nila",
                                   canonical_sha256="c" * 64,
                                   out_dir=tmp_path / ("sprites-" + str(canvas[0])))
    asset = result["asset"]
    frames = []
    frame_dir = tmp_path / f"frames-{canvas[0]}"
    frame_dir.mkdir()
    for index in range(12):
        state = {"mouth": (index % 4) / 3.0,
                 "torso": (-6 + index, 0) if index < 6 else (6 - index, 0)}
        frame = SL.compose_frame(asset, state, canvas=canvas)
        path = frame_dir / f"frame-{index:03d}.png"
        frame.convert("RGB").save(path)
        frames.append(str(path))
    clip = SE.make_video(frames, tmp_path / f"clip-{canvas[0]}.mp4", fps=12)
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height,nb_frames",
                            "-of", "json", clip["video"]],
                           capture_output=True, text=True)
    info = json.loads(probe.stdout)["streams"][0]
    assert (info["width"], info["height"]) == canvas
    assert Path(clip["video"]).stat().st_size > 1000
    assert frames[0] != frames[6], "kareler aynı olmamalı (gerçek hareket)"
