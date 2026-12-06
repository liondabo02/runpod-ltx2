# Series continuity and scene multimedia planning

This is a local Python foundation, not a renderer or a finished studio.
Entry points: ahos.series_direction.lock_series, load_series, plan_episode.

## Reused components

- CharacterBibleStore: existing versioned SQLite profiles and content hashes.
- studio_rights.digest and MAX_FILE: actual byte fingerprints and file limits.
- tools/acting_notes.py: existing face/body/gaze parser; unmatched directions block.
- tools/music_worker.py: existing deterministic per-series musical theme.
- studio_timeline / studio_voice_binding / studio_av: existing rendering and audio
  timeline downstream. This change does not install an automatic runtime hook.
- tools/series_memory.py remains the legacy beat-sheet story memory; it is not
  silently migrated, overwritten or treated as a reliable asset identity lock.
- tools/sfx_events.py remains the object-contact SFX renderer; this new API accepts
  explicit scene cues rather than guessing object contacts or manufacturing audio.
- Cognitive worker emotions are operational agent policy, not character acting;
  that module is deliberately not used to invent performance instructions.

## Use

Give each production its own CharacterBibleStore database and identity lock path.
Register profiles in that existing store, then call lock_series(path,
series_id=..., store=..., characters={character_id: {model: absolute_path,
rig: absolute_path, voice: absolute_path}}). Keys shown here are Python strings.
Registration requires existing nonempty bytes for all three assets.
It does not inspect GLB structure or prove a human/character voice identity.

The lock pins profile hash/version and model/rig/voice SHA-256, with a series ID.
Creation is exclusive. No automatic rebaseline, character generation, or owner
override of a pinned identity exists in this API. A deliberate redesign requires
a separate explicitly reviewed lock and a new production revision. Do not remove
the old lock to hide continuity drift. The checksum detects accidental edits;
it is not a signature against a malicious writer.

plan_episode(lock_path=..., series_id=..., episode_id=..., store=...,
screenplay=...) reads that lock and verifies the characters used in this episode.
The screenplay contains target_duration_seconds and ordered scenes. Each scene
requires scene_id, duration_seconds, cast_ids. Dialogue speaker IDs must be in
that scene's cast. Optional character_state maps cast IDs to costume, emotion,
pose and condition; identity fields are rejected. Optional acting text uses the
existing Turkish/limited-English acting parser. Emotion is valence [-1,1] and
arousal [0,1]. Setting, objective, action_summary, camera and lighting are retained.

Optional cues contain cue_id (unique across the episode), kind (music, sfx,
ambience or vfx), direction, start_seconds, duration_seconds, asset_path and
license_evidence_path. Cue time is scene-relative on input and episode-absolute
on output. A cue must fit its scene; NaN, infinity, bool and negative time fail.
Missing assets or license evidence block technical_plan_passed. Silent scenes may
have no cues; a planner never fabricates absent screenplay directions.

Result includes frozen identity references, scene state, acting phases, stable
series music theme, cue byte/evidence hashes and explicit issues.
technical_plan_passed is only a local planning check. Every result says rendered
false, commercial_release_approved false and legal_review_required true. A text
file called a license is evidence to review, never automatic clearance. Render
and delivery consumers must enforce this gate and recheck hashes at consumption;
automatic runtime dispatch and independent rendered-image/audio QA remain future
integration work.

## Cline coordination / ownership

Observed Cline branch: feature/cline-character-3d-v1 at c3c9c68a.
Its tools/character3d, test_character3d, glb_fixtures and character3d artifacts
remain exclusively untouched. No cherry-pick or claimed acceptance of those
assets is included. This API can pin future validated outputs without editing
the character factory. Main AHOS-work-s1 remains untouched.

All new fixtures are labelled TEST_ONLY synthetic bytes. They are not real model,
rig, voice assets or valid license grants. No paid/network production service runs.

Verification is recorded separately in docs/series-direction-evidence.json;
the shared CLINE-KANIT.md is not edited because the user reserved Cline's files.
