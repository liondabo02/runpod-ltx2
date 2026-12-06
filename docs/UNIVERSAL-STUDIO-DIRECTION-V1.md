# AHOS Universal Studio Direction — v1

The existing music and SFX engines were found at
`tools/music_worker.py`, `tools/score_engine.py`, and
`tools/sfx_events.py`. This improvement does NOT replace those workers
or install another queue, and is not tied to Aden/the current 16 characters.

## Production data contract

The `brief` stage accepts an explicit owner-created `universe_id` from
`idea.production.universe_id` (or studio config). Only validated safe IDs
are accepted. The ID is carried in the story production metadata. The
`shots` stage builds:
- `shots.json` (the unchanged old shot artifact);
- `direction.json` (time-aligned acting, camera, music, SFX, ambience, VFX);
- `audio-beats.json` (the existing music worker's `beat_sheet.json` input
  structure, with non-authorized planning/provenance metadata).

All scene starts/ends are checked against the exact film runtime, and cues
cannot extend beyond their source scene. IDs are stable and deduplicated
per production; theme SHA-256 identities are stable for
`universe_id + theme_id`, independent of episode. Identically named
themes in different fictional universes deliberately have different IDs.

Optional fields under each `story.scenes[*].direction`:

```json
{
  "music": {"theme_id": "journey_theme", "mood": "mysterious"},
  "camera": "tracking",
  "acting": [
    {"character_id": "character-id-from-cast", "emotion": "curiosity"}
  ],
  "sfx": [
    {"offset_seconds": 3, "description": "wooden door closes"}
  ],
  "ambience": [
    {"offset_seconds": 0, "duration_seconds": 20, "description": "wind"}
  ],
  "vfx": [
    {"offset_seconds": 10, "duration_seconds": 2, "description": "dust in sunbeam"}
  ]
}
```

All categories refer to screenplay **instructions**, not already rendered
audio/CG, and preserve the original descriptions. The existing music worker
can consume `audio-beats.json` copied to a local episode
`beat_sheet.json`; a real 2-second WAV was created in an offline
integration test. Avoid rendering an unapproved soundtrack automatically:
commercial music rights, final mix, audio levels and QC must be verified.

## QA and no false green

The `shots` stage existing manifest SHA covers both new files.
Independent Studio acceptance recomputes each cue against the original
story. Altered rights flags, cue offsets, scene lengths or universe IDs
are rejected even if a manifest SHA is forged. Missing direction is
rejected for stories that explicitly requested directed scenes or a
persistent universe. Old undirected projects remain readable.

`direction.json` explicitly includes:
`media_rendered=false`, `music_generated=false`,
`sound_effects_generated=false`, `visual_effects_generated=false`,
`creative_approved=false`, and `rights_verified=false`.
The beat-sheet adapter is also marked `PLANNED_NOT_RENDERED`.

This is a general-purpose **director-to-worker interface**. It is not
proof that the current machine can render realistic 3D, long films,
professional scores, visual effects or all character emotions. The
existing 3D character factory and its distinct Cline branch have not
been modified in this work.
