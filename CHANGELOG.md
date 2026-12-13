# Changelog

## v0.8 bilingual fix — 2026-12-13

Crash is now its own signal (English + Chinese: crashed / 崩了 / 闪退),
separate from OOM and GPU device faults, so "My 4K render crashed" asks
for the first log error instead of guessing memory. Agentverse starters
updated (`AGENTVERSE_STARTERS.txt`).

## v0.8 — 2026-12-13 (dual-model audit fixes)

External dual-model re-audit scored v0.7 at 52/100 (up from 45) and found
the web page, Python engine and hosted agent had drifted apart. Fixes:
hosted agent source (`agent.py`) and Agentverse profile text with
innovationlab + hackathon badges now live in this repo; one estimate
model everywhere (only tile-local targets shrink with Tile Count squared,
accumulation reserved full-frame, tile time overhead per tile); Tile
Count is per side everywhere (TileCountX=2/TileCountY=2 parses as 2, not
4); noise cases keep sample counts; an After estimate still over VRAM is
marked critical and not offered as a fix.

## v0.7 — 2026-12-13 (peer-feedback fix #2)

Second peer feedback (@snommaki, "Yes, smooth"): first-time visitors
should see the result format without clicking Diagnose first. Page now
shows a read-only example diagnosis (4K OOM case: before/after estimate,
plain-language shot conversion, ranked finding, MRQ fix steps) above the
form, plus a link to the GitHub README. Feedback gate complete:
Given 2/2, Received 2/2, both notes shipped as v0.4 and v0.7.

## v0.6 — 2026-12-13 (parser audit fixes)

Natural-language input now parses ("spatial 8 temporal 8, 12GB card,
crashing out of VRAM"), "Out of video memory" is recognised, negations
("no noise, no OOM") and words like Bloom no longer false-trigger.

## v0.5 — 2026-12-13 (external audit fixes)

Strict external audit (45/100) found the four preset cards only filled the
form without symptoms, so three presets reported "no major failure". Presets
now carry their symptom text and diagnose on one click. Washed-out output no
longer cuts samples; an After estimate still over VRAM now says so instead
of offering a copyable fix; unverified MoviePipeline CVars, r.ScreenPercentage
and r.Streaming.PoolSize 0 removed — copy block now separates MRQ menu steps
from verified CVars; Tile Count labelled per side (2 = 2x2 = 4 tiles);
Lumen CVars no longer emitted for Path Tracer.

## v0.4 — 2026-12-13 (peer-feedback fix)

First peer feedback (@n3hc0921): raising GPU VRAM to 16 GB left a CRITICAL
"over VRAM budget" verdict even though the estimate fit. Fixed in engine and
page: over-budget is now judged by estimate vs available VRAM; when the
estimate fits but a crash was reported, the verdict flips to a headroom
explanation (scene/texture memory the estimate does not model).

## v0.3 — 2026-12-13 (ASI:One agent live)

Hosted Agentverse agent `RenderRescue UE5 Render Doctor`
(@renderrescue-ue5-doc) deployed and tested in ASI:One chat: structured
diagnosis for a 4K VRAM crash, follow-up tuning from remembered state
("not crashing now but noisy"), and Chinese follow-up questions for an
underspecified problem instead of a fabricated prescription. Demo page now
links to the live agent instead of a coming-soon badge.

## v0.2 — 2026-12-13 (built with Shelled AI)

Imported this repo into Shelled AI and iterated there, then exported, verified
locally (11 unit tests pass), and merged back. Fixes from an independent
review of v0.1:

- Pasting a log no longer leaks state from a previously clicked preset case,
  and re-diagnosing no longer overwrites manual form edits. The page now shows
  which fields were parsed from text vs. defaulted/manual.
- Browser-side log parsing now matches the Python engine: VRAM GB/GiB,
  8K/2K/UHD/720p, ResolutionX/Y, SamplesPerPixel/spp, TileCountX/Y, flicker,
  Chinese keywords, DXGI_ERROR_DEVICE_HUNG, GPU Crashed / D3D Device Removed,
  texture pool over budget.
- UE5 correctness: washed-out output is treated as a color pipeline issue
  (OCIO / tonemapper / exposure) — `r.Tonemapper.Sharpen` is explicitly not
  recommended as a color fix. MRQ Tile Count is documented under High
  Resolution (value 2 = 2×2 tiles), not Anti-Aliasing. Lumen noise and Path
  Tracer cases now emit real CVar blocks.
- Estimates: GPU tier selector affects time estimates, Before/After parameter
  table shown next to the numbers, and a plain-language shot conversion
  (10s at 24fps = 240 frames: X hours → Y hours). JS estimate mirrors
  `engine.py` coefficients; tiles lower peak VRAM with a small time overhead.
- "Coming soon / not connected" badges moved from the hero to a roadmap
  section. Local diagnosis history added.

## v0.1 — 2026-12-13

Day 1 prototype: pure-Python diagnosis engine (log/MRQ parsing, VRAM and
seconds/frame estimates, ranked issues, CVar block), single-file no-login
demo page with 4 one-click failure cases, 13 unit tests. Deployed to GitHub
Pages and linked from the Merry Shipmas dashboard. Peer feedback given 2/2.
