# AHOS Studio: bounded timeline render (existing engine extension)

This is **not another agent framework or image/3D model**. It extends
`studio_timeline.py` and the existing `TalkingSceneBackend` to reuse
speaking PNG frames produced from verified voice WAV, TEST_ONLY idle
motion, the existing `make_video` FFmpeg renderer and the verified
`studio_segment_assembly.py` concat consumer.

## Why
The older technical timeline materialized every frame in one global
array and refused >72,000 frames. A 60-minute, 24-fps episode needs
86,400 frames and would fail that resource guard.

The updated path handles timed shots with a bounded **per-chunk frame
buffer**; default chunks are at most 300 seconds. It stages the actual
MP4 chunks, validates each against FFprobe/sha256 and then concatenates
them into a silent animation. The native Studio animation stage still
returns its normal `animation.mp4`, followed by the existing sound
mix and final assembly. No new scheduler or queue was introduced.

## Selection

- `TalkingSceneBackend` timed shots with total_frames > 72,000:
  automatically select bounded chunks (currently 300 seconds each).
- Setting `studio.talking.timeline_chunk_seconds` to 1..300 also opts
  into this mode for shorter technical tests.
- Other short-form productions retain their existing render path.
- Time values, source-frame indexes, overlap and segment SHA/codec/
  duration are validated. Missing speech frames or swapped WAV hashes
  block the operation.

## Cautions

The existing 2D rig is **TEST_ONLY**. This branch is a technical
render pipeline, not proof of professionally consistent character
animation or a finished one-hour film. Running long scenes on a
CPU may exceed available time/disk. Current individual video subprocess
limits and independent release/rights QA must still be measured and
enforced before unattended long-form operation.

Actual Blender-produced canonical character rigs, licensed voice,
sound design/music, factual documentary review, camera/VFX and human
creative approval are separate unmet production gates.

The tests cover real short multi-chunk MP4 creation, cross-chunk
speech, contiguous numeric frame ordering beyond frame 999, rejection
of overlaps/missing frames and **route selection** for a one-hour
request without pretending to have rendered a one-hour film.
