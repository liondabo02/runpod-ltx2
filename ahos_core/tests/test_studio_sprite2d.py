"""2D cutout pipeline uses real PNG layers; not the placeholder geometry."""
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from ahos.rig2d import RigError
from ahos.rig_render import Layer, save_layers
from ahos.studio_sprite2d import (
    load_sprite_character, render_sprite_frame, inspect_sprite_motion,
)


def make_cutouts(tmp_path, character="new-world/hero"):
    base = tmp_path / "sprite-character"
    base.mkdir()
    specs = [
        ("body.png", "torso", (175, 205, 235), (180, 230), (0, 100), 0),
        ("face.png", "head", (247, 185, 140), (150, 150), (0, -85), 1),
        ("mouth.png", "mouth", (135, 35, 50), (50, 25), (0, -50), 2),
    ]
    layers = []
    for index, (filename, control, color, size, offset, z) in enumerate(specs):
        drawing = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        artist = ImageDraw.Draw(drawing)
        artist.rounded_rectangle((24, 24, 232, 232), radius=65,
                                 fill=(*color, 255), outline=(22, 38, 55, 255),
                                 width=6)
        image = base / filename
        drawing.save(image)
        layers.append(Layer(
            id=control, control=control, shape="rect",
            file=filename, sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
            size=size, offset=offset, z=z,
        ))
    manifest = save_layers(layers, base / "layers.json",
                           character_id=character)
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["canonical_sha256"] = hashlib.sha256(
        b"user-supplied-canonical-reference-fixture").hexdigest()
    manifest.write_text(json.dumps(data), encoding="utf-8")
    return manifest


def test_art_backed_frames_move_without_changing_asset_identity(tmp_path):
    path = make_cutouts(tmp_path)
    character = load_sprite_character(path, character_id="new-world/hero")
    original_hash = character.art_sha256
    frames = []
    for index in range(12):
        character.rig.set("torso", index * 2)
        character.rig.set("head", index * 1.5)
        character.rig.set("mouth", (index % 4) / 3)
        frames.append(render_sprite_frame(character, size=(640, 720)))
    qa = inspect_sprite_motion(frames)
    assert qa["technical_motion"] is True
    assert qa["distinct_frames"] >= 3
    assert qa["professional_visual_quality_approved"] is False
    assert original_hash == character.art_sha256
    assert frames[0].size == (640, 720)
    assert frames[0].getpixel((320, 260)) != (255, 255, 255)
    assert frames[0].tobytes() != frames[-1].tobytes()


@pytest.mark.parametrize("damage,error", [
    ("missing_file", "LAYERS_ASSET_MISSING"),
    ("traversal", "SPRITE_ASSET_PATH_UNSAFE"),
    ("hash", "LAYERS_ASSET_HASH_MISMATCH"),
    ("missing_sha", "SPRITE_SHA_REQUIRED"),
    ("primitive", "SPRITE_REQUIRES_REAL_PNG_LAYERS"),
    ("duplicate", "SPRITE_DUPLICATE_LAYER_ID"),
    ("missing_reference", "SPRITE_CANONICAL_SHA_MISSING"),
    ("wrong_character", "SPRITE_CHARACTER_ID_MISMATCH"),
])
def test_bad_character_art_never_passes(tmp_path, damage, error):
    path = make_cutouts(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if damage == "missing_file":
        data["layers"][0]["file"] = "missing.png"
    elif damage == "traversal":
        data["layers"][0]["file"] = "../private.png"
    elif damage == "hash":
        data["layers"][0]["sha256"] = "a" * 64
    elif damage == "missing_sha":
        data["layers"][0]["sha256"] = None
    elif damage == "primitive":
        data["layers"][0]["file"] = None
    elif damage == "duplicate":
        data["layers"][1]["id"] = data["layers"][0]["id"]
    elif damage == "missing_reference":
        data["canonical_sha256"] = None
    elif damage == "wrong_character":
        data["character_id"] = "other-world/other"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(RigError, match=error):
        load_sprite_character(path, character_id="new-world/hero")


def test_render_does_not_forge_professional_approval_for_static_frames(tmp_path):
    path = make_cutouts(tmp_path)
    subject = load_sprite_character(path, character_id="new-world/hero")
    same = render_sprite_frame(subject)
    result = inspect_sprite_motion([same, same.copy(), same.copy()])
    assert result["technical_motion"] is False
    assert result["distinct_frames"] == 1



def test_native_production_mode_refuses_placeholder_character(tmp_path):
    import json
    from ahos.studio_executor import TalkingSceneBackend
    from ahos.production_registry import ProductionError

    # No commercial character art was provided. Never invent TEST-PUPPET
    # geometry or even start the WAV renderer.
    shot = [{"character_id": "original-hero", "voice_wav": "nonexistent.wav",
             "start_seconds": 0, "voice_duration_seconds": 1,
             "episode_duration_seconds": 2}]
    with pytest.raises(ProductionError, match="PRODUCTION_CHARACTER_SPRITE_ASSETS_MISSING"):
        TalkingSceneBackend({"production_assets_required": True}).produce(
            "video", json.dumps(shot), tmp_path / "output", lambda: None)
    assert not (tmp_path / "output" / "animation-silent.mp4").exists()


@pytest.mark.parametrize("canvas", [(1280, 720), (720, 1280)])
@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None,
                    reason="ffmpeg unavailable")
def test_real_sprite_art_voice_and_idle_render_as_one_movie(tmp_path, monkeypatch, canvas):
    import wave
    import shutil
    import subprocess
    from ahos import lipsync
    from ahos.studio_executor import TalkingSceneBackend

    manifest = make_cutouts(tmp_path, character="new-world/hero")
    wav = tmp_path / "voice.wav"
    with wave.open(str(wav), "wb") as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(22050)
        target.writeframes(b"\x00\x00" * 22050)

    def fake_visemes(_wav, output):
        Path(output).write_text(json.dumps({"mouthCues": [
            {"start": 0, "end": 0.3, "value": "X"},
            {"start": 0.3, "end": 0.7, "value": "A"},
            {"start": 0.7, "end": 1, "value": "B"},
        ]}), encoding="utf-8")

    monkeypatch.setattr(lipsync, "generate_visemes", fake_visemes)
    shot = [{"character_id": "new-world/hero", "voice_wav": str(wav),
             "voice_wav_sha256": hashlib.sha256(wav.read_bytes()).hexdigest(),
             "start_seconds": 0, "voice_duration_seconds": 1,
             "episode_duration_seconds": 2}]
    backend = TalkingSceneBackend({
        "fps": 6, "production_assets_required": True,
        "sprite_manifest_by_character": {"new-world/hero": str(manifest)},
        "sprite_canvas": list(canvas),
    })
    result = backend.produce("video", json.dumps(shot),
                             tmp_path / "real-cutout", lambda: None)
    assert Path(result).is_file()
    receipt = json.loads((tmp_path / "real-cutout" /
                          "character-render-receipt.json").read_text(
                              encoding="utf-8"))
    assert receipt["verified_cutout_assets"] is True
    assert receipt["professional_visual_quality_approved"] is False
    assert receipt["characters"][0]["art_sha256"] == hashlib.sha256(
        manifest.read_bytes()).hexdigest()
    report = json.loads((tmp_path / "real-cutout" / "timed" /
                         "timeline-report.json").read_text(encoding="utf-8"))
    assert report["sprite_asset_backed"] is True
    assert report["test_only_character_puppet"] is False
    assert report["commercial_release_approved"] is False
    assert report["frames"] == 12
    first = Image.open(tmp_path / "real-cutout" / "shot0" /
                       "frames" / "mouth-000.png")
    idle = Image.open(tmp_path / "real-cutout" / "timed" /
                      "timeline-frames" / "frame-006.png")
    assert first.size == idle.size == canvas
    center_of_face = (canvas[0] // 2, canvas[1] // 2 - 85)
    assert first.getpixel(center_of_face) != (255, 255, 255)
    assert idle.getpixel(center_of_face) != (255, 255, 255)
    proc = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                           "format=duration:stream=codec_type,width,height",
                           "-of", "json", str(result)],
                          capture_output=True, text=True, timeout=30, check=True)
    probed = json.loads(proc.stdout)
    assert abs(float(probed["format"]["duration"]) - 2) <= .2
    video = next(row for row in probed["streams"]
                 if row["codec_type"] == "video")
    assert (video["width"], video["height"]) == canvas



def test_new_episode_reuses_exact_art_and_rejects_character_swap(tmp_path):
    art = make_cutouts(tmp_path, character="world-one/lead")
    episode_one = load_sprite_character(art, character_id="world-one/lead")
    episode_ten = load_sprite_character(art, character_id="world-one/lead")
    assert episode_one.art_sha256 == episode_ten.art_sha256
    assert episode_one.canonical_sha256 == episode_ten.canonical_sha256
    first = render_sprite_frame(episode_one)
    later = render_sprite_frame(episode_ten)
    assert first.tobytes() == later.tobytes()
    with pytest.raises(RigError, match="SPRITE_CHARACTER_ID_MISMATCH"):
        load_sprite_character(art, character_id="world-two/lead")
    assert episode_one.rig.character_id == "world-one/lead"



@pytest.mark.parametrize("bad_canvas", [
    [0, 720], [721, 1280], [100, 100], [1920, "1080"], [True, 720],
    [3842, 720], [320, 3200],
])
def test_bad_production_canvas_rejected(bad_canvas):
    from ahos.studio_sprite2d import validate_sprite_canvas
    with pytest.raises(RigError, match="SPRITE_CANVAS_INVALID"):
        validate_sprite_canvas(bad_canvas)
