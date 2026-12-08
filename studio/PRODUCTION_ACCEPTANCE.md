# AHOS Studio: production acceptance

The product is an animation studio, not a single cartoon or a fixed cast.
A brief starts a series episode, film, documentary, or short. These formats
share character continuity, localization, rendering, editing and release
checks; their storytelling, delivery and review rules differ. Duration is an
input to the project, not a quality target: a one-minute piece and a one-hour
production both use the same scene-based workflow. Long runs must resume at
scene boundaries and verify the assembled runtime.

Use [the existing studio roadmap](../AHOS_CARTOON_STUDIO_ROADMAP.md) for
milestone status and acceptance. Do not mark the roadmap complete on the
basis of this document, a module name, a green planning test, or a render
whose QA result is incomplete.

| Stage | Reuse | Proof still required for production |
| --- | --- | --- |
| Brief and format | Existing story, shot and acting contracts | A structured brief, not the default two-line fixture, drives the output. Different formats apply documented review rules. Documentary claims, footage, and rights are independently reviewed. |
| Series and character identity | Series bible, character memory, rig factory, asset registry | Lock a versioned character ID, reference design, model, rig and voice identity; keep them stable across independently produced episodes. New characters are allowed without editing production code. |
| Scene, sound and edit | Existing 2D design assets, rigging, timeline, FFmpeg and run evidence | Produce an original acted sequence in the approved 2D style, with readable staging, a clear emotional beat, clean cuts and synced audio. No fixed runtime. |
| Dubbing and subtitles | Audio and localization memory, language policies | The same picture has independently verified Turkish and German audio/subtitles with consistent speaker identity and timing; then validate Arabic, French, Spanish and Kurmanji separately. A configured language code alone is not delivery. |
| Release and operations | Existing quality gate, checkpoint and evidence | Audited, cost-controlled runs with one writer per checkout, separate publish approval, verified outputs, and independent negative tests. The release gate must reject missing, truncated, or visibly out-of-sync audio. |

## Studio workers own production

The owner supplies the brief and runtime. The showrunner routes it to the
existing writer, character and art, 2D render, voice and localization, edit,
and independent QA workers. A hand-drawn or externally generated picture
is not evidence that a worker can design or animate. Keep the existing 2D
worker chain (`tools/showrunner.py` → `tools/render_worker.py` →
`tools/render2d.py`) as the integration target; one-off diagnostic renderers
are not the production path. Record which worker generated each artifact.

The showrunner and writer persist the project's `requested_seconds` in the
beat sheet. The render worker checks that duration for a full export,
including before chunked jobs, without deleting the series' legacy minimum
for older projects that have no explicit request. Preview windows are not
full deliveries.

## Art direction: 2D first

Prioritize original character designs and drawn backgrounds. Study classic animation
for readable silhouettes, expressive poses, strong staging, contrasting layouts
and comic timing, not for copying characters, shots or assets. Mix controlled
2D rigs with hand-drawn expressions, key poses, holds and effects where they
improve performance. Treat 3D as an optional support for layout or reusable
props only when it materially improves the result. Do not incur new costs for
a renderer or provider without approval.

## Ordered production milestones

1. **Approve a 2D style and performance reference.** Prove original silhouettes,
   expressions, character scale, purposeful staging and an attractive background.
   Test two or more shots with a clear action and reaction. Frame count alone
   is not acceptance, and the sample does not set the runtime for other work.
2. **Build the first complete story at its requested duration.** The brief and
   scripted dialogue drive scene generation. Store repeated speakers as separate
   line IDs. Keep artistable scenes independently renderable and resumable.
3. **Prove continuity and dubbing.** Reuse the same versioned character assets in
   a second independently produced story; verify a German dub of the first.
   Then expand the languages and format-specific delivery checks.
4. **Prove longer productions without a new pipeline.** Assemble independently
   tested scenes, check continuity, dubbing, and final duration against the brief.
   Do not treat any particular episode length as the definition of a finished studio.

Do not weaken release thresholds to turn a technical preview into a PASS.

## Archived diagnostic: offline 3D fixture (not the target look)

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
