# RenderRescue v0.8 — UE5 Render Doctor

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

[Hire on ASI:One](https://asi1.ai/ai/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7) · [Agentverse profile](https://agentverse.ai/agents/details/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7/profile) · [Web demo](https://lee-2020-my.github.io/renderrescue/)

Check a shot **before** you queue an overnight render. Paste a redacted UE5 log or Movie Render Queue settings to compare estimated memory and time, rank possible causes, and plan a one-frame test. This is a deterministic calculator, not a GPU monitor or a render service.

Merry Shipmas · Fetch.ai “Get your agent hired” · Shelled AI Power-Up · Mingyang Li

## Try it

> My 4K UE5 render keeps crashing out of VRAM, spatial 8 temporal 8, 12GB card, Lumen

Then, in the **same chat**:

> Not crashing now but noisy

The second turn should retain 3840×2160, Lumen, 8×8 samples and 12 GB. It replaces the crash with a noise check. Use `reset` to forget the shot. In the browser, choose **MRQ 4K OOM** for a separate **8 GB** example: 11.0 → 8.3 GB estimated, **still over budget**. The copy button stays disabled. Change available memory to 16 GB and diagnose again: the estimate fits, but the crash report still warrants investigation.

## Run and test locally

Open `index.html` next to `app.js` and `engine.js` or serve this directory with `python3 -m http.server 8000 --bind 127.0.0.1`. The web demo needs no login, packages, network requests or build step. The CLI requires Python 3.10+ and no third-party modules:

```sh
python3 engine.py < examples/sample_log.txt
```

For all tests use Python 3.10+ and Node.js 18+ on PATH:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The suite exercises parser and diagnosis rules, runs the shipped JavaScript against Python on identical inputs, checks for a stale bundle, and sends real ACP message objects through the handler with local storage and mocked transport. Tests do not register an agent, contact ASI:One or verify a hosted deployment.

## Agentverse deployment

- Handle: `@renderrescue-ue5-doc`
- Address: `agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7`
- This release contains the source. Publishing the site does **not** update the hosted agent. Check the **v0.8** reply prefix after deploying.

1. In the existing [Hosted Agent Build tab](https://docs.agentverse.ai/v-2/documentation/create-agents/hosted-code-editor), paste `agent.py` and add `engine.py` as a second file with its exact name. **Alternatively**, for one paste run `python build.py --agent ../renderrescue_hosted.py` and paste that output alone into the hosted `agent.py`. No keys or seed are embedded. Agentverse provides the identity and protocol packages.
2. Put [AGENTVERSE_README.md](AGENTVERSE_README.md) in the agent listing README, including both [Hackpack](https://www.fetch.ai/events/hackathons/merry-shipmas-2026-a-christmas-hackathon-by-nerdconf-x-fetch-ai/hackpack) badges. Set the separate **Starter Prompts** from [AGENTVERSE_STARTERS.txt](AGENTVERSE_STARTERS.txt), one plain ASCII line per prompt. Updating the code or README alone will not replace these. Save, run, check Agent Logs, and verify the public listing.
3. Open the ASI:One link, sign in if prompted, send both messages above and check the version and retained parameters. Confirm the full task can be completed in chat. The [Agent Chat Protocol](https://docs.agentverse.ai/v-2/documentation/getting-started/enable-chat-protocol) handler acknowledges messages, runs the calculation and replies without a model call.

Only send redacted data. The handler uses Agent Storage keyed by sender and session, not process globals. It stores input settings and symptom categories, not raw logs or proposed changes. Start/end events and `reset` clear the shot. The web demo stores up to five runs locally, with no raw log; Replay restores the settings and symptoms. Clear local history on a shared computer.

After deploying, try `4K 渲染崩了` or `My 4K render crashed` in a new chat. Expect **Render crash: cause unknown**. A crash by itself is not evidence of a driver timeout or exhausted video memory. A separate budget warning can still appear if the entered settings exceed the estimate.

## One ruleset, three surfaces

- `engine.py` owns the defaults, preset prompts, parser, rankings, test plan and estimates. The CLI and `agent.py` use it directly.
- `python build.py` compiles the portable Python rules into the checked-in `engine.js` via PScript. Regenerate after changing rules and run the tests. Never hand-edit the generated file. The browser uses native regular expressions and `app.js` handles only the UI, overrides and local history. The read-only example runs the same preset as the demo.
- Missing values default to 1080p, Lumen, 1×1 samples, one tile, medium scene, balanced GPU and 12 GB. Inspect the displayed inputs: unsupported log formats can fall back to defaults. Standalone SPP is only an estimate when explicit MRQ sample counts are absent.

## Limits and UE5 checks

All estimates are heuristic, **not hardware benchmarks or quality guarantees**. The model keeps scene and accumulation memory resident; only tile-local targets scale with megapixels divided by N². N is [MRQ High Resolution Tile Count per side](https://dev.epicgames.com/documentation/en-us/unreal-engine/cinematic-rendering-image-quality-settings-in-unreal-engine), so 2 means four tiles. Overlap, streaming spikes and driver allocations are not modeled. Time scales with resolution, Spatial × Temporal, renderer, scene, GPU tier and per-tile overhead. Compare unrounded memory with the budget; displayed values are rounded.

Check TAA and screen-space limitations before tiling. Compare short sequences for noise and seams. [Path Tracer](https://dev.epicgames.com/documentation/en-us/unreal-engine/path-tracer-in-unreal-engine) uses MRQ sampling, not a second SPP override. Verify optional Lumen history settings on your engine version and check motion for ghosting. A GPU hang may indicate a timeout rather than memory exhaustion; inspect the [GPU crash context](https://dev.epicgames.com/documentation/unreal-engine/dealing-with-a-gpu-crash-when-using-unreal-engine).
