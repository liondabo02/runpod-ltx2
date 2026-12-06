# AHOS Studio segmented assembly v1 — verified consumer, not renderer

This code does **not** make new character art, speech, music, or scenes.
It consumes externally rendered real compatible MP4 chunks, plus an optional
bounded-duration complete PCM WAV mix. It preserves their order, validates
sha256, codec settings, actual duration, and expected total runtime, then
uses the installed 2013 FFmpeg concat demuxer without modern filters.

Production stays unapproved: segment report explicitly records
`long_render_verified=false` and `commercial_release_approved=false`.
The native assembly stage also retains `owner_approved=false`.

## Native integration

For production ID `<id>`, when
`studio-production/<id>/animation/segment-plan.json` exists,
the native `assembly` stage uses the validated segmented route.

Segments live in
`studio-production/<id>/animation/segments/chunk-000.mp4`, etc.
The complete dialogue mix lives in `studio-production/<id>/mix/mix.wav`.
When the manifest is absent, the pre-existing single-video assembly
remains unchanged.

Example `segment-plan.json` (two one-second chunks):

```json
{
  "target_duration_seconds": 2,
  "segments": [
    {
      "file": "chunk-000.mp4",
      "start_seconds": 0.0,
      "duration_seconds": 1.0,
      "sha256": "<actual 64-char sha256 of first real MP4>"
    },
    {
      "file": "chunk-001.mp4",
      "start_seconds": 1.0,
      "duration_seconds": 1.0,
      "sha256": "<actual 64-char sha256 of second real MP4>"
    }
  ]
}
```

All files must be original chunks from the same authorized production,
with one video stream each, identical codec/size/pixel format/frame rate
and no embedded soundtrack. Whole-movie PCM WAV is required in the native
path. Segments may not overlap, skip time, exceed the requested runtime,
or reference another directory. Genuine FFprobe and SHA tests are required.

Result:
- `assembly/episode.mp4` (technical output, not creative approval)
- `assembly/segment-assembly-report.json` (measured output, source hashes)
- `assembly/manifest.json` (existing native stage acceptance hashes)

## Limits and next step

The output will *not* be created if chunks have not actually rendered.
Real per-scene animation, character consistency, sound design and
creative editorial review still need to precede an approved release.

The existing bounded process runner enforces memory/time limits, currently
120 seconds for each concat/mux command, and accepts at most 7200 seconds of
media. Longer files need measured throughput/capacity tests and potentially
durable staged retries; do not infer 1-hour render support from a 2-second
concat test. The segment consumer deliberately does not bypass the existing
independent QA and release controls.
