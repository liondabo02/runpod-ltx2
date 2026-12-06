# AHOS Studio — independent visual continuity QA v2

The existing visual-character animation is asset-backed and film/Shorts capable,
but SHA alone cannot establish that the generated portrait is the *same*
character across scenes, nor that movement looks natural. This module adds
conservative image-content measurements and **fail-closed production integration**.

## Exact production behaviour

In the existing `TalkingSceneBackend` config:

```json
{
  "production_assets_required": true,
  "sprite_manifest_by_character": {
    "universe-a/character": "D:/art/episode-10/layers.json"
  },
  "reference_sprite_manifest_by_character": {
    "universe-a/character": "D:/art/approved-episode-1/layers.json"
  },
  "require_known_character_identity": true
}
```

This example shows explicit, user-owned paths; it is not evidence that
these files exist. The production IDs and character names are arbitrary.

Before **any voice/image work**, each existing character's canonical
source hash and its HEAD/EYE identity layers are checked. The comparison
uses normalized alpha-silhouette overlap (IoU), grayscale appearance,
source PNG hashes and rig layout/anchor scale/offset checks.

- Same head art, same placement, different costume: `VERIFIED_SAME_ART`;
  still no license or creative approval.
- Clearly changed head, drastic pose/scale, identity hash mismatch:
  `FAILED` and native render blocks.
- Visually similar but independently repainted head: `NEEDS_REVIEW`,
  native render blocks for existing known characters until reviewed.
- A brand-new character with no baseline: `FIRST_APPEARANCE_NEEDS_REVIEW`
  unless production explicitly requires a known-character baseline.

The original pipeline's `character-render-receipt.json` includes the
visual continuity QA result and `professional_visual_quality_approved=false`.
All comparisons are used **only for continuity technical checks**; human
review or separately evaluated visual reasoning is necessary for subjective
professional quality. If a studio needs a deliberate change in character
design or camera framing, it must version/reference that change with
new approved visual assets; do not silently relax the threshold.

## Scene and motion checks

`analyze_frame_deformation` consumes **RGBA subject-only frames** (not
opaque composites). It checks sudden bounding-box scale jumps and lost
subjects. It can flag intended cuts/zoom for manual review: these are
technical anomalies, not blanket claims of poor animation.

`compare_background_continuity` compares two **RGB background-only**
images for the same specified scene location. It reports mean pixel
difference and `NEEDS_REVIEW` on large changes. Intentional time-of-day
or weather changes need separate storyboard-aware validation.

These functions do not estimate frame-to-frame flow, recover occluded
faces, prove artistic merit, determine copyright ownership, or create
a missing image. They leave all creative and commercial approvals FALSE.

## Missing production capacity

Cline's Phase 3 created layered sprite and art contracts, but the tested
legacy `image.pollinations.ai` URL returned non-PNG content. HTTP status
200 alone is **NOT** readiness evidence. Pollinations' published newer
API lives at `gen.pollinations.ai` and official documentation calls
for an authorized secret key for generation. On the authorized Kahta
machine, a single keyless 256x256 diagnostic GET against the modern
endpoint returned HTTP 401 Unauthorized; it yielded no usable image.
Do not fetch a paid image or assume commercial rights without explicit
authorization. A provider
is only READY after a real decoded image, model/provenance record and
rights review; otherwise report BLOCKED.

Actual high-quality artwork, background generation, lighting, natural
acting/IK, timed motion, long-form end-to-end rendering and pilot
creative review remain required for an approved professional release.
