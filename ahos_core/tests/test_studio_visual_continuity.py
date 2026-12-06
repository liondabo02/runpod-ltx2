"""Independent visual QA for any universe, never professional art approval."""
import hashlib
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from ahos.rig2d import RigError
from ahos.rig_render import Layer, save_layers
from ahos.studio_visual_continuity import (
    analyze_frame_deformation, compare_background_continuity,
    verify_character_visual_continuity,
)


def _art(tmp_path, name, *, head_color=(230, 160, 80),
         costume_color=(30, 95, 190), canonical=None, radius=70):
    root = tmp_path / name
    root.mkdir()
    specs = (
        ("torso", "body.png", costume_color),
        ("head", "head.png", head_color),
        ("mouth", "mouth.png", (95, 35, 40)),
    )
    layers = []
    for z, (control, filename, tint) in enumerate(specs):
        image = Image.new("RGBA", (192, 192), (0, 0, 0, 0))
        artist = ImageDraw.Draw(image)
        extent = radius if control == "head" else 65
        artist.ellipse((96 - extent, 96 - extent, 96 + extent, 96 + extent),
                       fill=(*tint, 255), outline=(0, 0, 0, 255), width=4)
        file = root / filename
        image.save(file)
        layers.append(Layer(id=control, control=control, shape="ellipse",
                            file=filename,
                            sha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                            size=(192, 192), offset=(0, 0), z=z))
    manifest = save_layers(layers, root / "layers.json", character_id="series-a/actor")
    payload = json.loads(manifest.read_text())
    payload["canonical_sha256"] = canonical or hashlib.sha256(
        b"authoritative-character-reference").hexdigest()
    manifest.write_text(json.dumps(payload))
    return manifest


def test_same_face_different_clothes_retains_identity(tmp_path):
    old = _art(tmp_path, "episode01")
    later = _art(tmp_path, "episode10", costume_color=(200, 80, 35))
    report = verify_character_visual_continuity(
        old, later, character_id="series-a/actor")
    assert report["status"] == "VERIFIED_SAME_ART"
    assert report["comparisons"][0]["exact_source_sha256"] is True
    assert report["professional_quality_approved"] is False


def test_swapped_face_same_fake_canonical_is_still_rejected(tmp_path):
    original = _art(tmp_path, "first")
    replacement = _art(tmp_path, "swapped", head_color=(15, 20, 220), radius=27)
    report = verify_character_visual_continuity(
        original, replacement, character_id="series-a/actor")
    assert report["status"] == "FAILED"
    assert "VISUAL_LAYER_MAJOR_DRIFT:head" in report["failures"]


def test_minor_face_redraw_is_not_automatically_certified(tmp_path):
    original = _art(tmp_path, "original")
    redrawn = _art(tmp_path, "redrawn", head_color=(235, 165, 85))
    report = verify_character_visual_continuity(
        original, redrawn, character_id="series-a/actor")
    assert report["status"] == "NEEDS_REVIEW"
    assert "VISUAL_REDRAW_REQUIRES_REVIEW:head" in report["review_items"]


def test_cross_universe_or_false_canon_fails_closed(tmp_path):
    old = _art(tmp_path, "old")
    fake = _art(tmp_path, "fake", canonical="a" * 64)
    with pytest.raises(RigError, match="VISUAL_CANONICAL_IDENTITY_CHANGED"):
        verify_character_visual_continuity(old, fake, character_id="series-a/actor")
    with pytest.raises(RigError, match="SPRITE_CHARACTER_ID_MISMATCH"):
        verify_character_visual_continuity(old, old, character_id="series-b/actor")


def _subject(size=(160, 160), extent=30):
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    mid = size[0] // 2
    ImageDraw.Draw(image).ellipse(
        (mid - extent, mid - extent, mid + extent, mid + extent),
        fill=(200, 60, 10, 255))
    return image


def test_deformation_catches_jump_and_disappearing_character():
    small = _subject()
    near = _subject(extent=32)
    giant = _subject(extent=65)
    fine = analyze_frame_deformation([small, near, small])
    assert fine["status"] == "TECHNICAL_PASS"
    bad = analyze_frame_deformation([small, giant])
    assert bad["status"] == "NEEDS_REVIEW"
    assert "DEFORMATION_SUDDEN_SCALE_JUMP" in bad["issues"]
    disappeared = analyze_frame_deformation([small, Image.new("RGBA", small.size)])
    assert "DEFORMATION_SUBJECT_DISAPPEARED" in disappeared["issues"]


def test_deformation_requires_subject_only_rgba():
    with pytest.raises(ValueError, match="DEFORMATION_REQUIRES_RGBA_SUBJECT"):
        analyze_frame_deformation([Image.new("RGB", (160, 160))] * 2)


def test_same_location_background_drift_detected():
    original = Image.new("RGB", (128, 128), (60, 120, 170))
    same = Image.new("RGB", (128, 128), (60, 120, 170))
    wrong = Image.new("RGB", (128, 128), (240, 30, 25))
    assert compare_background_continuity(original, same)["status"] == "TECHNICAL_PASS"
    flagged = compare_background_continuity(original, wrong)
    assert flagged["status"] == "NEEDS_REVIEW"
    assert flagged["creative_approved"] is False


def test_unrelated_frame_sizes_rejected():
    with pytest.raises(ValueError, match="BACKGROUND_INPUT_FORMAT_MISMATCH"):
        compare_background_continuity(Image.new("RGB", (128, 128)),
                                      Image.new("RGB", (256, 128)))



def _shot(voice="missing.wav"):
    return [{
        "character_id": "series-a/actor", "voice_wav": str(voice),
        "start_seconds": 0, "voice_duration_seconds": 1,
        "episode_duration_seconds": 2,
    }]


def test_visual_identity_swap_blocks_native_backend_before_render(tmp_path):
    from ahos.studio_executor import TalkingSceneBackend
    from ahos.production_registry import ProductionError

    original = _art(tmp_path, "series_ep1")
    changed = _art(tmp_path, "series_ep2", head_color=(0, 0, 255), radius=25)
    backend = TalkingSceneBackend({
        "production_assets_required": True,
        "sprite_manifest_by_character": {"series-a/actor": str(changed)},
        "reference_sprite_manifest_by_character": {"series-a/actor": str(original)},
    })
    with pytest.raises(ProductionError, match="VISUAL_CHARACTER_ART_NOT_APPROVED"):
        backend.produce("video", json.dumps(_shot()), tmp_path / "blocked", lambda: None)
    assert not (tmp_path / "blocked" / "character-render-receipt.json").exists()
    assert not (tmp_path / "blocked" / "animation-silent.mp4").exists()


def test_existing_series_requires_reference_art_when_requested(tmp_path):
    from ahos.studio_executor import TalkingSceneBackend
    from ahos.production_registry import ProductionError

    candidate = _art(tmp_path, "unreviewed")
    backend = TalkingSceneBackend({
        "production_assets_required": True,
        "require_known_character_identity": True,
        "sprite_manifest_by_character": {"series-a/actor": str(candidate)},
    })
    with pytest.raises(ProductionError, match="VISUAL_BASELINE_MISSING"):
        backend.produce("video", json.dumps(_shot()), tmp_path / "blocked", lambda: None)


@pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None,
                    reason="ffmpeg unavailable")
def test_existing_series_same_face_changed_costume_real_movie(tmp_path, monkeypatch):
    import wave
    from ahos import lipsync
    from ahos.studio_executor import TalkingSceneBackend

    original = _art(tmp_path, "ep1")
    new_outfit = _art(tmp_path, "ep2", costume_color=(180, 90, 50))
    voice = tmp_path / "speech.wav"
    with wave.open(str(voice), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(22050)
        writer.writeframes(b"\x00\x00" * 22050)

    def fake_cues(source, output):
        Path(output).write_text(json.dumps({"mouthCues": [
            {"start": 0.0, "end": .5, "value": "X"},
            {"start": .5, "end": 1.0, "value": "A"}
        ]}), encoding="utf-8")

    monkeypatch.setattr(lipsync, "generate_visemes", fake_cues)
    backend = TalkingSceneBackend({
        "fps": 6, "production_assets_required": True,
        "require_known_character_identity": True,
        "sprite_manifest_by_character": {"series-a/actor": str(new_outfit)},
        "reference_sprite_manifest_by_character": {"series-a/actor": str(original)},
    })
    result = backend.produce("video", json.dumps(_shot(voice)),
                             tmp_path / "produced", lambda: None)
    assert Path(result).stat().st_size > 1000
    receipt = json.loads((tmp_path / "produced" /
                          "character-render-receipt.json").read_text())
    assert receipt["visual_continuity"][0]["status"] == "VERIFIED_SAME_ART"
    assert receipt["professional_visual_quality_approved"] is False



@pytest.mark.parametrize("damage", ["size", "position"])
def test_same_face_png_with_wrong_rig_placement_is_rejected(tmp_path, damage):
    baseline = _art(tmp_path, "same-art-old")
    changed = _art(tmp_path, "same-art-new")
    payload = json.loads(changed.read_text(encoding="utf-8"))
    row = next(item for item in payload["layers"] if item["control"] == "head")
    if damage == "size":
        row["size"] = [280, 280]
    else:
        row["offset"] = [120, 0]
    changed.write_text(json.dumps(payload), encoding="utf-8")
    report = verify_character_visual_continuity(
        baseline, changed, character_id="series-a/actor")
    assert report["status"] == "FAILED"
    assert "VISUAL_LAYER_LAYOUT_DRIFT:head" in report["failures"]
