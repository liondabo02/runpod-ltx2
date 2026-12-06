# AHOS Studio — Blender speech/visual QA repair

This is a repair to the *existing* scene3d pipeline, not a second render
engine or character-specific production architecture. The original P4
two-character pilot is an offline regression fixture only. Future shows
and movies must select their characters from the universe cast library.

## Root cause, independently reproduced

The original `pipeline_p4.quality()` used one sampled image per second
for the eight-second second shot (eight samples). It then indexed the
speaking interval using global time = 9 rather than local second-shot
time = 9 - 8 = 1. Its slice started beyond the length of the samples
and therefore yielded **zero regardless of actual lip animation**.
This alone could not establish whether the rendered mouth moved.

Blender initially had sparse positive-only envelope keyframes that
interpolated through silent gaps. The updated builder writes every
scene-frame sample, inserting zero values into silence, so a voice's
shape-key cannot remain open simply due to missing silence keyframes.
The real Blender 4.5 scene was independently reloaded and all 384
per-frame shape-key values were evaluated.

## Proof from actual Blender/WAV inputs (not a synthetic pass)

Two existing TTS WAV files and original scene cues produced measured
curve-to-WAV envelope correlations:
- speaker 1: 0.9882; zero mouth-active frames during silence
- speaker 2: 0.9825; one mouth-active frame during silence

The values mean `TIMING_PASS_VISUAL_UNVERIFIED`, NOT phoneme-viseme
approval. Using four paired Blender Workbench still images at a fixed
camera, frame and pose, the only commanded difference was opening
versus closing the mouth shape-key. Independent PIL pixel-difference QA
found:
- one actor: 1,917 mouth-ROI pixels changing; visible deformation
- other actor: 16 mouth-ROI pixels changing; **NEEDS_REVIEW** (too small
  to assert visually understandable speaking).

The scene-level gate therefore stays BLOCKED for professional mouth
animation despite the good temporal correlation.

The new pair QA validates image dimensions, source PNGs, a
camera-projected mouth ROI, and rejects frame changes outside its
ROI, frozen frames, or tiny changes. Both technical sound alignment and
controlled visible deformation are independently measured.

**Important:** this probe is not a full encoded-video motion correlation,
a speech-phoneme detector, or a subjective visual-quality assessment.
It never sets `phoneme_viseme_sync_approved` or commercial-release
approval to true. A separate practical render playback/creative QA
remains required.

The old 97.5px "foot slide" metric is a lower-image silhouette proxy
contaminated by camera motion. It remains displayed as diagnostic data
with `foot_slide_verified=false`, not a PASS.

## Pipeline

- `tools/scene3d/lipsync_contract.py`: universal WAV → per-frame
  sound envelope, offset alignment and correlation contract
- `tools/scene3d/lipsync_probe_qa.py`: independent actual mouth/face
  render difference and Blender curve-to-WAV verification
- `tools/scene3d/build_two_shot.py`: dense zero-aware mouth keyframes;
  Blender per-frame evaluated proof and controlled closed/open stills
- `tools/scene3d/pipeline_p4.py`: retire invalid image-based zero metric,
  attach separate QA evidence, fail on Blender nonzero exit
- `tests/test_scene3d_lipsync_contract.py`: positive + negative
  frame timing, silence, wrong offsets, image visibility, tampering
  and old P4 quality regression

The `--qa-only --mouth-probe` Blender mode validates shape keys without
rerendering all 384 animation frames. Standard production can emit
both the full movie and the probe evidence.

No new accounts, proprietary image models, paid services or large
Blender assets were required. All created real media remain local;
only bounded code, tests, and small evidence JSON may be committed.

Remaining blockers include low face pixel visibility in wide shots,
proper viseme-based articulation, real foot contact measurements,
professional scene/lighting quality, speaker identity review, licensed
voice release and long-form end-to-end trials.


## Actual fresh 16-second rerender (local on Kahta)

The old audio and canonical Blender rigs were reused, while all
384 animation frames were re-rendered with dense zero-aware mouth
keyframes. The MP4 was re-encoded with the existing `pipeline_p4.encode`
and its H.264 video + AAC mono audio streams were independently checked
by FFprobe. It is not a new character demo.

Local output (large video not committed):
`C:\actions-runner\_work\AHOS-SCENE-LIPSYNC-QA\artifacts\scene-p4-v2\scene-p4.mp4`

- duration 16.043s; 640x360; 384 frames, two shots
- new MP4 SHA256 `e9a8587abca7ceeff84232a78fd93e2e7c038cb6b1cf1b95ac726d60e233e867`
- original P4 MP4 SHA256 `9fc925a45f470f4bde3d122eddb854ee8db972e94cd045aba1b4848b0613b3f8`
- independent Blender evaluated curves: 0.9825 and 0.9882 WAV envelope correlation
- controlled render-pair QA: one speaker clearly visible mouth deformation
  (1,905 ROI changed pixels); other speaker only 16 changed ROI pixels
  (NEEDS_REVIEW; wide-frame mouth too small)
- `foot_slide_verified=false`, `phoneme_viseme_sync_approved=false`,
  `professional_visual_quality_approved=false`, and
  `commercial_release_approved=false` remain in force.

Focused plus adjacent Cline tests: 65 passed, 0 failed using the explicit
worktree-local `PYTHONPATH` to prevent accidentally importing AHOS from
another checked-out repository.

Small evidence record:
`artifacts/scene-lipsync-qa/EVIDENCE.json`

Next creative blockers: solve small-mouth visibility for the wide-shot
speaker, use independent camera-aware/3D-world-space foot contact checks,
obtain reliable phoneme-to-viseme support with correct voice licensing,
and perform a subjective full-clip review before release.
