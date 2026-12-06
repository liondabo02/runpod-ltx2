# AHOS Studio 2D asset-backed cutout rendering v1

## Why this matters

The previous rig2d/rig_render/scene_builder technical pipeline rendered its
`test_puppet` as rectangles and ellipses, even if a character name was passed.
Successful FFmpeg and lipsync tests **did not prove character visual quality**.
The new code extends these SAME engines to render independently authored
transparent PNG artwork, instead of treating a technical puppet as final art.

**Format is a choice, not a goal. 2D is as acceptable as 3D if quality works.**
This is general-purpose for any universe, production and character ID. No
sample-specific names, no universal claim from the old 16 cast members.

## Source and controls

For each real character (including a newly created one), artists / a separate
image producer must supply a `layers.json` + PNG parts in the SAME directory,
with exact SHA256 of each PNG, `character_id` and 64-hex
`canonical_sha256`. The current `rig2d/1` vocabulary includes torso,
head, mouth, shoulders, eyes, etc.; the actual artwork is user-supplied.

```json
{
  "version": "layers/1",
  "character_id": "world-one/lead",
  "rig_id": "puppet2d.basic",
  "canonical_sha256": "64 lowercase SHA256 hex digits",
  "layers": [
    {
      "id": "face",
      "control": "head",
      "shape": "ellipse",
      "file": "face.png",
      "sha256": "64 lowercase SHA256 hex digits",
      "size": [150, 150],
      "offset": [0, -85],
      "anchor": [0, 0],
      "z": 1,
      "visible": true
    }
  ]
}
```

At least three **real** transparent, valid, hashed image layers with
`torso`, `head` and `mouth` are mandatory. The JSON is illustrative
and MUST be completed with all layers and actual hashes. Relative path
traversal, unsupported controls, missing/duplicated parts, opaque or
invalid images, wrong universe/character identity or swapped SHA are
rejected before accepting a source render.

The audio-visual backend accepts:
`talking.sprite_manifest_by_character` as a map from exact character ID
to a validated local `layers.json` path. Native `studio.engine=universal`
enforces `production_assets_required=true` when using its built-in
TalkingSceneBackend. **No real sprite art => BLOCKED, never invisible
fallback to the technical test puppet.**

Visemes from the existing voice WAV drive the actual PNG mouth artwork;
rig rotation drives real head/torso sprites. Silence uses idle animation
with the same exact art identity and the selected output canvas.
The `talking.sprite_canvas` configuration supports `[1280,720]` (16:9
landscape film) and `[720,1280]` (9:16 vertical Shorts). Actual MP4
video dimensions are checked by ffprobe in integration tests. 2D
sprite mode reuses original scene_builder, studio_timeline, FFmpeg and
segment assembly code; it introduces NO additional generative model.

## Verified technical evidence vs unfinished creative quality

Offline tests produce 1280x720 and 720x1280 PNG frames and 2-second
MP4 clips from transparent fixture cutouts; validate speaking frames,
idle frames, cross-episode hash continuity, wrong-character rejection,
actual video duration and video stream dimensions.

Important limitation: the fixture artworks are deliberately minimal and
NOT examples of professional artwork. Hashes prove file identity only,
not similarity to a user's reference or commercial licensing. The engine
still lacks advanced IK, proper bone pivot anchoring, inverse kinematics,
camera choreography, clean lip variants, compositing effects, rendering
benchmarks for 60 minutes and subjective art/animation review.
A human or independently validated model must produce high-quality
layered images. No true quality approval or publishing is granted.

This work stays in separate branch `feature/ahos-2d-visual-quality-v1`
so the ongoing Cline character factory and dirty AHOS integration working
copy remain untouched. Merge should only follow independent review.
