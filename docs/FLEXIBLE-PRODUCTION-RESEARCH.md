# Flexible production and documentary research

The studio is not limited to eight-minute cartoons. Eight minutes remains a
default when duration is omitted, not a minimum or a fixed runtime. Requests
such as "1 dakikalik short", "30 dakika film", "1 saatlik film" and
"1 saat 30 dakika film" set the brief and screenplay duration. Explicit request
duration takes precedence over config. Ambiguous alternatives fail instead of
silently choosing a duration. Current local request guard: 1..7200 whole seconds.

Formats: animation, short, film, series, documentary, historical_drama. They can
also be selected explicitly in studio-production-config.json -> studio or
idea.production. Per-idea production fields override studio defaults. Useful
fields are production_type, target_duration_seconds, research_required and
research_topic. A supplied research_topic is preferable for complex requests.

Brief.production contains a bounded five-minute execution chunk plan. It is
planning metadata; it is not dispatched as a segmented renderer in this change.
The native PCM mix now writes gaps and real voice samples in bounded blocks
rather than allocating the entire movie soundtrack. It validates format,
overlap, out-of-bounds timing and truncated WAV data, and removes partial output
on cancellation/failure. A real one-hour synthetic PCM mix is covered by tests
with a Python allocation peak below 4 MiB. This is not a one-hour movie render.
Art generation processes the full accepted scene list; the old [:24] silent
scene truncation was removed.

## Documentary and historical path

The actual native story stage now collects research before calling the story
model whenever the brief requires it. WikiResearch uses public HTTPS MediaWiki
search plus page extracts and revisions. It performs no paid model/API calls.
The existing generic tools/research_loop.py remains unchanged. ResearchStore
requires a real source Git commit and SPDX evidence, so it is deliberately not
populated with fictional commit hashes for web pages.

Official API references:
- https://www.mediawiki.org/wiki/API:Search
- https://www.mediawiki.org/wiki/Extension:TextExtracts

Up to four bounded secondary-source extracts are stored in research.json with
URLs, collection time, revision IDs/timestamps and SHA-256. These are discovery
evidence, not a historical-truth verdict, primary-source research completion,
or permission to reuse photographs/music/voice/images. Source text is explicitly
marked as untrusted data in the model prompt. An empty or failed retrieval
blocks the story model; there is no invented research fallback.

Each factual scene must reference known source IDs. Dialogue must be labelled
narration, dramatization or quotation. A quotation must reference its exact
source excerpt and exactly match its spoken text. Runtime validation and the
independent stage acceptance both check those references. This verifies
traceability, not the truth or original authorship of the cited passage.
editorial_fact_check_required remains true; owner_approved stays false.
Existing cast IDs are presenters/actors, not proven historical identities.

Live connectivity was checked separately using "printing press" purely as an
adapter smoke test: four sources and page revision identifiers were received.
See flexible-research-connectivity.json and its raw output. No documentary on
that topic was commissioned or completed.

## Remaining production gates

- Full-quality historical person/costume/era preparation needs researched
  canonical character profiles and validated assets. The native cast still
  uses the existing core catalog; this change does not invent a historical cast.
- The previous series_direction API can pin future canonical model/rig/voice
  outputs; native long-form dispatch does not yet automatically consume it.
- The existing universal 2D fallback retains its 72,000-frame resource guard.
  A one-hour video needs a validated long-form backend or future segmented
  rendering/assembly; five-minute plan chunks do not prove that integration.
- Existing file size, process time, hardware, story scene-count and human
  review gates still apply. The expanded duration setting is not a claim that
  every two-hour job can render under current worker resource budgets.
- Primary-source corroboration, disputed-fact review, media rights and visual/
  performance quality remain necessary before a historical production release.
- Cline character3d files and dirty AHOS-work-s1 were not edited.

Repeat regression: python scripts/verify_flexible_production.py.
Raw command, stdout/stderr, exit code and generated_at are in
docs/flexible-production-evidence.json. All test assets are synthetic.
