# AHOS Studio: production acceptance

The product is an animation studio, not a single cartoon or a fixed cast.
A brief starts a series episode, film, documentary, or short. These formats
share character continuity, localization, rendering, editing and release
checks; their storytelling, duration, delivery and review rules differ.

Use [the existing studio roadmap](../AHOS_CARTOON_STUDIO_ROADMAP.md) for
milestone status and acceptance. Do not mark the roadmap complete on the
basis of this document, a module name, a green planning test, or a render
whose QA result is incomplete.

| Stage | Reuse | Proof still required for production |
| --- | --- | --- |
| Brief and format | Existing story, shot and acting contracts | A structured brief, not the default two-line fixture, drives the output. Different formats apply documented review rules. Documentary claims, footage, and rights are independently reviewed. |
| Series and character identity | Series bible, character memory, rig factory, asset registry | Lock a versioned character ID, reference design, model, rig and voice identity; keep them stable across independently produced episodes. New characters are allowed without editing production code. |
| Scene, sound and edit | Timeline, Blender, FFmpeg and run evidence | Produce a new 60–90 s narrated story in one repeatable run, with visible acting, real cuts, and a shared timeline. The current two-asset scene renderer is an adapter, not an architecture limit. |
| Dubbing and subtitles | Audio and localization memory, language policies | The same picture has independently verified Turkish and German audio/subtitles with consistent speaker identity and timing; then validate Arabic, French, Spanish and Kurmanji separately. A configured language code alone is not delivery. |
| Release and operations | Existing quality gate, checkpoint and evidence | Audited, cost-controlled runs with one writer per checkout, separate publish approval, verified outputs, and independent negative tests. The release gate must reject missing, truncated, or visibly out-of-sync audio. |

## Ordered production milestones

1. **Repeatable scene baseline.** Rebuild two technical fixtures from source and
   render them in a clean run. Record picture and AAC stream timing independently;
   prerecorded audio proves offline transport, not synthesis or translated dialogue.
2. **First real pilot.** Supply an original brief and scripted dialogue. Make
   the existing audio adapter accept repeated speakers as separate line IDs
   rather than collapsing them into a single entry per character. Get a 60–90
   second scene through visual, dialogue, sound, and release review.
3. **Series continuity and dubbing.** Reuse the same versioned character
   assets in a second independently produced story; make a German dub of the
   first. Verify both exports before expanding the language and format matrix.
4. **Full-length and format expansion.** Only after that, validate the
   eight-minute episode, short, film, and documentary paths with format-specific
   acceptance, then prove multiple episodes in sequence.

Do not weaken release thresholds to turn a technical preview into a PASS.

## Reproduce the offline technical baseline

Use Blender 4.5.16 LTS, FFmpeg/FFprobe and Python with Pillow. Place all outputs
in a fresh run directory. Rebuild the fixture rigs with the existing
`tools/studio_backends/rig_factory.py` and the checked-in
`artifacts/character3d/*-rig/*-spec.json` files. The base `.blend` files under
`studio/assets/character-library` are models, not the finished rigs.

Set `AHOS_BLENDER_EXE` to the Blender executable and
`AHOS_CHARACTER_BLENDS` to an ordered `aden=/path/to/rig.blend,kaan=/path/to/rig.blend`
mapping. Set `AHOS_PRERECORDED_AUDIO_JSON` to a local JSON file mapping
the two character IDs to approved audio files. A bad local manifest fails
without fallback to network TTS. Use matching recorded lines for a dialogue
review; substitute audio is only a technical fixture.

```sh
PYTHONPATH=ahos_core python -m ahos.production_engine \
  --episode offline-technical-fixture --characters aden,kaan --quality preview \
  --render --run-id offline-five-shot-001 --root /path/to/isolated-runs
```

Check `run.json`, `evidence/evidence.json` and the final MP4 together. Exit 2
means a preview was exported but did not pass the full release gate.
