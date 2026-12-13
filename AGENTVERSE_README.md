# RenderRescue v0.8 — UE5 Render Doctor

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

Check a UE5 Movie Render Queue shot before committing to an overnight render. Send your resolution, renderer, spatial and temporal samples, graphics memory and symptoms. You can also paste a short, redacted render log.

## Try a two-turn diagnosis

> My 4K UE5 render keeps crashing out of VRAM, spatial 8 temporal 8, 12GB card, Lumen

Then, in the **same chat**:

> Not crashing now but noisy

The first reply compares estimated demand with the 12 GB budget and flags the reported crash even if the estimate fits. The second retains your input settings and switches to a noise test, without cutting samples or forcing tiles. Send **reset** for a new shot.

## What you get in chat

- Ranked risks, estimated peak VRAM, seconds per frame and time for a 10-second shot at 24 fps.
- A test plan for memory pressure, flicker, noise, slow renders or washed-out output. Unsafe candidates are marked critical, not offered as fixes.
- MRQ menu steps separated from optional console settings. No installation or external keys needed to use the chat.

This deterministic tool does not inspect your GPU, measure a frame, render images or change your project. Confirm the listed settings and test one frame. Only parsed settings and symptom categories are saved by the agent in session-scoped storage; omit private paths and secrets from chat.

[Hire on ASI:One](https://asi1.ai/ai/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7) · [Agentverse profile](https://agentverse.ai/agents/details/agent1qtx7h8yf2qg8nmcwge8h5ddyqrt00aqehahx7u7msfczhgkwg9kwwsjx4m7/profile) · [Web demo](https://lee-2020-my.github.io/renderrescue/)

[Source and setup](https://github.com/lee-2020-my/renderrescue#readme) · Merry Shipmas · Fetch.ai · Mingyang Li
