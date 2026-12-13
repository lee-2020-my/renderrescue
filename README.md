# RenderRescue — UE5 Render Doctor

Merry Shipmas hackathon project. Main challenge: **Fetch.ai · Get your agent
hired** (ASI:One). Power-Up: **Shelled AI**. Second Power-Up slot intentionally
left open pending a Nebius/Luxor feasibility test.

RenderRescue diagnoses UE5 render problems — out of VRAM, noise, washed-out
output, renders that take forever — and returns a ranked fix list with
before/after estimates and a copy-paste console-variable block.

## What's here (v0.8 — agent source in repo)

| File | What it is |
|---|---|
| `engine.py` | Pure-Python diagnostic engine. No external APIs, no keys. Hard-parses pasted UE5 logs / MRQ config text, estimates peak VRAM + seconds/frame, ranks issues, emits CVar block + checklist. |
| `index.html` | Single-file, no-dependency, no-login demo page. English UI, 4 one-click failure cases, paste-a-log diagnosis, CVar copy button. JS port of the same model/coefficients as `engine.py`. |
| `tests/test_engine.py` | Unit tests for parsing, estimation monotonicity, and preset diagnoses. |
| `examples/sample_log.txt` | Example pasted log for trying the parser. |
| `agent.py` | Hosted Agentverse agent source (uAgents Chat Protocol), same estimate model as engine/page. |
| `AGENTVERSE_README.md` | Agentverse profile text with innovationlab + hackathon badges. |

## Run it

```bash
# Demo page (any static server, or just open the file)
python3 -m http.server 8000
# then open http://localhost:8000/

# Engine CLI: paste a log on stdin, get JSON diagnosis
cat examples/sample_log.txt | python3 engine.py

# Tests
python3 -m unittest discover -s tests -v
```

## Architecture

```
pasted log / MRQ config ──► parse_text()  ──► RenderSettings + symptom signals
form / preset settings  ───────────────────► diagnose()
                                                ├─ estimate()  before
                                                ├─ ranked issue rules
                                                ├─ apply fixes ─► estimate() after
                                                └─ CVar block + checklist
```

The same core logic is intended to back three surfaces:
1. this public no-login page (peer feedback + real users),
2. an ASI:One / Agentverse agent (Fetch.ai challenge, uAgents + Chat Protocol),
3. optionally a model-backed explanation layer (second Power-Up, TBD).

## Estimation model — read this before trusting numbers

All VRAM / frame-time numbers are **rough estimates** from a transparent
heuristic in `ESTIMATE_CONFIG` (scene base memory by complexity, render-target
memory per megapixel divided by tile factor, seconds per megapixel per sample
by renderer). They exist for **relative before/after comparison** — "this
change should roughly halve peak memory" — not as promises of exact times on
real hardware. Coefficients are tunable; calibrating them against 2–3 real
machines is a planned iteration.

## Known limitations

- Parser covers common MRQ/log spellings (resolution, Spatial/Temporal
  SampleCount, TileCount / tiles=2x2, Lumen vs Path Tracer, OOM signals,
  EN/CN symptom keywords). Exotic config formats will fall back to defaults.
- Suggested CVars are starting points — verify each in the UE console with
  autocomplete; availability varies by engine version and project settings.
- No image/log-file upload yet (paste text only); no accounts, no storage.
- ASI:One agent link and model badge on the page are honest placeholders
  ("coming soon" / "not connected yet") until the agent is published.

## Roadmap (hackathon week)

- v0.1 public link + peer feedback 2/2/1 gate
- ASI:One agent wrapping `engine.py` (uAgents, Agentverse, Chat Protocol)
- Real-user evidence from UE communities; iterate on feedback
- Decide second Power-Up (Nebius vs Luxor) by feasibility test, not vibes


## ASI:One agent

RenderRescue is live on Agentverse as a hosted agent and hireable in ASI:One chat:

- Chat: https://asi1.ai/ai/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7
- Handle: `@renderrescue-ue5-doc`
- Agentverse profile: https://agentverse.ai/agents/details/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7/profile

It asks follow-up questions when the problem is underspecified, parses pasted
logs/settings, returns ranked issues with before/after estimates and a
copy-paste CVar block, and keeps per-sender state for follow-up tuning.
