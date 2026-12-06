# AHOS Studio soundbed / dialogue mix integration v1

The existing `tools/music_worker.py` is reused for procedural scores and
explicitly recognized one-shot sound effects, not replaced by a new AI model.
Its old pure-Python composer can be selected with
`AHOS_STUDIO_BOUNDED_AUDIO=1` for the native bounded Windows child process.
This avoids loading NumPy native heaps in the 512 MiB job.

## Studio activation

In `studio-production-config.json`, with `paid_usd: 0`:

```json
{
  "paid_usd": 0,
  "studio": {"music_worker_enabled": true}
}
```

By default, the flag is **false**, preserving the original dialogue-only
`mix` stage for existing productions.

When explicitly enabled, native `mix` requires:
- authentic `voice/voices.json` with correctly placed PCM16 WAV files;
- `story/story.json`, `shots/direction.json`, and `shots/audio-beats.json`;
- independent recomputation of director and music-worker input plans;
- total duration **at most 300 seconds**, until longer productions have
  verified low-memory scalable music generation.

The native worker produces a real `score-job/audio/bed.wav`, while
`write_dialogue_mix` places the previously approved voice at exact
offsets. `add_verified_soundbed` streams the two PCM tracks in 8192-frame
blocks, reduces music to 20% of its level under dialogue, bounds clipping,
and writes the single `mix/mix.wav`. The existing `assembly` stage then
maps just that WAV as the final MP4's audio stream; it never duplicates
animation-embedded speech.

### Independent validation

`soundbed-report.json` records SHA256 for the real bed, dialogue and
final mix, producer identity, cue counts and unsupported/unmatched
instructions. QA independently recomputes these hashes, verifies final
PCM length and rejects forged rights/commercial/creative approvals.
A positive cue count only means a recognized procedural SFX was rendered,
not that the requested cinematic sound design is complete.

Limitations:
- This technical fallback generates simple procedural melodic patterns,
  not professional, copyright-cleared commercial music. Even generated
  material must have its rights and originality reviewed before release.
- The legacy procedural tool supports a limited set of sound descriptors.
  Unmatched ambience and sound cues are recorded in the report, rather
  than claimed as generated. High-quality ambience synthesis and actual
  voice/music loudness QA remain future gates.
- Existing procedural music is **not** a film composer's performance.
  No character, VFX or realistic animation is created by this change.
- Long-film soundbed generation beyond five minutes remains BLOCKED
  rather than silently reverting or attempting unbounded synthesis.
- Test suites include a real audio+video MP4 and negative tamper/format/
  overlap/duration checks, not merely mocked producers.
