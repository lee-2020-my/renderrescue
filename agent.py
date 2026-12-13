"""RenderRescue ACP entry point for Agentverse Hosted Agents."""
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

"""RenderRescue. The portable rules below are also compiled for the static site."""
import re


def search(pattern, text):
    match = re.search(pattern, text, re.I | re.ASCII)
    return [match.group(0), *match.groups()] if match else None


def remove(pattern, text):
    return re.sub(pattern, " ", text, flags=re.I | re.ASCII)


# BEGIN portable rules
VERSION = "v0.8"
DEFAULTS = {
    "width": 1920, "height": 1080, "spatial_samples": 1, "temporal_samples": 1,
    "tile_count": 1, "renderer": "lumen", "scene_complexity": "medium",
    "vram_available_gb": 12, "gpu_tier": "balanced", "symptoms": [],
}
ESTIMATE_CONFIG = {
    "scene_vram_gb": {"low": 2.5, "medium": 4.5, "high": 7.0},
    "render_target_gb_per_mp": 0.35,
    "renderer_vram_multiplier": {"deferred": 1.0, "lumen": 1.25, "path_tracer": 1.6},
    "sec_per_mp_per_sample": {"deferred": 0.08, "lumen": 0.18, "path_tracer": 0.55},
    "complexity_time_factor": {"low": 0.7, "medium": 1.0, "high": 1.6},
    "gpu_tier_factor": {"entry": 1.35, "balanced": 1.0, "high_end": 0.72},
    "tile_time_overhead": 0.03,
}
RESOLUTIONS = {
    "8k": [7680, 4320], "4k": [3840, 2160], "uhd": [3840, 2160],
    "1440p": [2560, 1440], "2k": [2560, 1440], "1080p": [1920, 1080], "720p": [1280, 720],
}
POOL = r"texture\s+(?:streaming\s+)?pool\s+(?:is\s+)?"
OVER_BUDGET = r"over\s+(?:(?:by\s+)?\d+(?:\.\d+)?\s*[kmgt]?i?b\s+)?budget"
SYMPTOMS = {
    "oom": r"\bout of (?:video )?(?:memory|vram)\b|\boom\b|显存爆|爆显存|显存(?:不足|不够|耗尽|溢出)|内存不足",
    "gpu_fault": r"dxgi_error_device_(?:hung|removed|reset)|\btdr\b|gpu\s*(?:crash(?:ed|es|ing)?|timed?\s*out|超时|挂起|崩溃)|d3d\s+device\s+removed|设备移除|设备挂起|显卡超时|驱动超时",
    "crash": r"\bcrash(?:ed|es|ing)?\b|(?:渲染(?:时)?|引擎)?(?:崩溃|崩了|闪退)",
    "noise": r"\b(?:noise|noisy|fireflies|grainy)\b|噪点|噪波|噪声",
    "washed_out": r"\b(?:washed[ -]?out|too bright|grey|gray|flat looking)\b|发灰|发白|灰蒙蒙",
    "slow": r"\b(?:slow|takes forever|hours per frame)\b|太慢|渲染慢",
    "flicker": r"\b(?:flicker(?:ing)?|shimmer(?:ing)?)\b|闪烁|抖动|闪屏",
    "texture_pool": POOL + OVER_BUDGET + "|纹理池超预算",
}
CASES = {
    "mrq_4k_oom": ["MRQ 4K OOM", "Runs out of graphics memory", "4K Lumen spatial 8 temporal 8, 8GB card, out of video memory"],
    "lumen_interior_noise": ["Lumen noise", "Fireflies and flickering light", "1440p Lumen spatial 4 temporal 8, 16GB card, noise and flicker"],
    "path_tracer_slow": ["Path Tracer marathon", "A frame takes forever", "4K Path Tracer spatial 16 temporal 4, 24GB card, very slow"],
    "washed_out": ["Washed-out output", "Grey or flat EXR in comp", "1080p Lumen spatial 4 temporal 4, 16GB card, washed out EXR"],
}


def normalize(values):
    s = DEFAULTS.copy()
    s.update(values)
    for name, low, high in [["width", 320, 16384], ["height", 240, 16384],
                            ["spatial_samples", 1, 256], ["temporal_samples", 1, 256],
                            ["tile_count", 1, 64]]:
        s[name] = max(low, min(int(s[name]), high))
    s["vram_available_gb"] = max(1, float(s["vram_available_gb"]))
    for key, choices in [["renderer", "renderer_vram_multiplier"], ["gpu_tier", "gpu_tier_factor"],
                         ["scene_complexity", "scene_vram_gb"]]:
        if s[key] not in ESTIMATE_CONFIG[choices]:
            s[key] = DEFAULTS[key]
    return s


def parse_fields(text):
    text = text.replace("\u00a0", " ").replace("\u202f", " ")
    values = {}
    warnings = []
    size = search(r"\b(\d{3,5})\s*[x×]\s*(\d{3,5})\b", text)
    rx = search(r"(?:ResolutionX|OutputWidth)\s*[=:]\s*(\d{1,5})\b", text)
    ry = search(r"(?:ResolutionY|OutputHeight)\s*[=:]\s*(\d{1,5})\b", text)
    label = ""
    if rx and ry:
        values["width"], values["height"] = int(rx[1]), int(ry[1])
    elif size:
        values["width"], values["height"] = int(size[1]), int(size[2])
    else:
        for key in RESOLUTIONS:
            if search(r"\b" + key + r"\b", text):
                values["width"], values["height"] = RESOLUTIONS[key]
                label = key.upper()
                break
    for field, pattern in [
        ["spatial_samples", r"\bspatial(?:\s*samplecount|\s+samples?)?|空间采样"],
        ["temporal_samples", r"\btemporal(?:\s*samplecount|\s+samples?)?|时间采样"],
        ["tile_count", r"\b(?:tiles?|tile\s*count)"],
    ]:
        match = search("(?:" + pattern + r")\s*[=:：]?\s*(\d{1,5})\b", text)
        if match:
            values[field] = int(match[1])
    spp = search(r"\b(?:samplesperpixel|spp)\s*[:=]?\s*(\d{1,5})\b", text)
    if spp and "spatial_samples" not in values and "temporal_samples" not in values:
        values["spatial_samples"] = int(spp[1])
        warnings.append("SPP alone is a spatial estimate; confirm MRQ Spatial and Temporal counts.")
    grid = search(r"\b(?:tiles?|tile\s*count)\s*[=:]?\s*(\d{1,3})\s*[x×]\s*(\d{1,3})\b", text)
    tx = search(r"TileCountX\s*[:=]?\s*(\d{1,3})\b", text)
    ty = search(r"TileCountY\s*[:=]?\s*(\d{1,3})\b", text)
    if grid or tx or ty:
        x = int(grid[1]) if grid else (int(tx[1]) if tx else 0)
        y = int(grid[2]) if grid else (int(ty[1]) if ty else 0)
        if x == y and x > 0:
            values["tile_count"] = x
        else:
            if "tile_count" in values:
                values.pop("tile_count")
            warnings.append("MRQ needs a square grid. Confirm Tile Count per side; ignored unmatched axes.")
    if search(r"path[ _-]*trac(?:er|ing)|路径追踪", text):
        values["renderer"] = "path_tracer"
    elif search(r"\blumen\b|勒门", text):
        values["renderer"] = "lumen"
    elif search(r"\bdeferred\b", text):
        values["renderer"] = "deferred"
    memory = search(r"(\d{1,4}(?:\.\d+)?)\s*gi?b\s*(?:vram|card|gpu|显存)", text)
    if not memory:
        memory = search(r"(?:\bvram|显存)\s*[:=：]?\s*(\d{1,4}(?:\.\d+)?)\s*(?:gi?b)?\b", text)
    if memory:
        values["vram_available_gb"] = float(memory[1])
    for key, pattern in [["scene_complexity", r"(?:scene(?: complexity)?|complexity)\s*[:=]?\s*(low|medium|high)\b"],
                         ["gpu_tier", r"gpu tier\s*[:=]?\s*(entry|balanced|high_end)\b"]]:
        match = search(pattern, text)
        if match:
            values[key] = match[1].lower()
    signals = []
    denied = []
    for name in SYMPTOMS:
        pattern = SYMPTOMS[name]
        negative = (r"(?:\b(?:no|not|without|never)\s+(?:(?:longer|more|any|crashing)\s+)*|没有|没再|没|无|不再|不是|不)"
                    + "(?:" + pattern + ")")
        source = remove(SYMPTOMS["gpu_fault"], text) if name == "crash" else text
        if search(pattern, remove(negative, source)):
            signals.append(name)
        elif search(negative, source):
            denied.append(name)
    if "crash" in signals and ("oom" in signals or "gpu_fault" in signals):
        signals.remove("crash")
    if "crash" in denied or search(r"(?:不再|不|没再|没有|没)崩(?:了|溃)?", text):
        for symptom in ["crash", "oom", "gpu_fault"]:
            if symptom not in denied and symptom not in signals:
                denied.append(symptom)
    if search(POOL + r"(?:within\s+budget|(?:not|no longer)\s+" + OVER_BUDGET + ")", text):
        denied.append("texture_pool")
    found = values.copy()
    if "width" in values:
        resolution = str(found.pop("width")) + "x" + str(found.pop("height"))
        found["resolution"] = label + " (" + resolution + ")" if label else resolution
    return {"values": values, "found": found, "signals": signals, "denied": denied, "warnings": warnings}


def rounded(value, scale):
    return int(value * scale + 0.5) / scale


def estimate_values(s, cfg):
    mp = s["width"] * s["height"] / 1000000
    tiles = s["tile_count"] ** 2
    samples = s["spatial_samples"] * s["temporal_samples"]
    scene = cfg["scene_vram_gb"][s["scene_complexity"]]
    # Only tile-local targets shrink. Reserve full-frame accumulation conservatively.
    target = cfg["render_target_gb_per_mp"] * mp / tiles
    accum = 0.06 * mp * (s["spatial_samples"] ** 0.5)
    vram = (scene + target + accum) * cfg["renderer_vram_multiplier"][s["renderer"]]
    seconds = (mp * samples * cfg["sec_per_mp_per_sample"][s["renderer"]]
               * cfg["complexity_time_factor"][s["scene_complexity"]]
               * (1 + cfg["tile_time_overhead"] * (tiles - 1))
               * cfg["gpu_tier_factor"][s["gpu_tier"]])
    return {"vram_gb": rounded(vram, 10), "sec_per_frame": rounded(seconds, 10),
            "megapixels": rounded(mp, 100), "total_samples": samples,
            "gpu_tier": s["gpu_tier"], "fits_in_vram": vram <= s["vram_available_gb"]}


def issue(severity, title, evidence, fix):
    return {"severity": severity, "title": title, "evidence": evidence, "fix": fix}


def diagnose_values(values, parsed):
    s = normalize(values)
    signals = s["symptoms"]
    before = estimate_values(s, ESTIMATE_CONFIG)
    candidate = s.copy()
    issues = []
    steps = []
    cvars = []
    noisy = "noise" in signals or "flicker" in signals
    over = not before["fits_in_vram"]
    if over:
        issues.append(issue("critical", "Peak VRAM over budget (OOM risk)",
                            "Estimated memory exceeds the available budget.",
                            "Check scene residency and render one frame before queuing a shot."))
        if "oom" in signals or not signals or signals == ["slow"]:
            candidate["tile_count"] = max(2, s["tile_count"])
    elif "oom" in signals:
        issues.append(issue("medium", "Estimate fits VRAM, but a crash was reported",
                            "Texture and scene memory can exceed this estimate.",
                            "Measure peak usage with stat RHI and check texture streaming before retrying."))
    if "crash" in signals:
        issues.append(issue("high", "Render crash: cause unknown",
                            "A crash alone does not identify a memory or device fault.",
                            "Check the first error in Saved/Logs. Share a redacted excerpt around the failure."))
    if "gpu_fault" in signals:
        issues.append(issue("high", "GPU device fault: check for TDR timeout",
                            "Device removal or a hang alone does not prove OOM.",
                            "Inspect the surrounding GPU crash log for timeout, driver or allocation errors."))
    if "texture_pool" in signals:
        issues.append(issue("high", "Texture pool over budget", "Streaming pressure was reported.",
                            "Check stat streaming and reduce texture pressure before allocating more VRAM."))
    if "slow" in signals:
        if before["total_samples"] >= 32 and not noisy and "washed_out" not in signals and not over:
            candidate["spatial_samples"] = max(1, int(s["spatial_samples"] / 2))
            if s["spatial_samples"] == 1:
                candidate["temporal_samples"] = int(s["temporal_samples"] / 2)
            issues.append(issue("medium", "High sample cost", "Spatial × Temporal drives frame time.",
                                "Try fewer samples for previews only; compare noise and motion at delivery size."))
        else:
            issues.append(issue("medium", "Slow frame reported", "Samples alone do not explain every slow frame.",
                                "Profile lighting, translucency and streaming on one frame."))
    if s["renderer"] == "path_tracer":
        steps.append("Path Tracer: MRQ > Anti-Aliasing > Spatial × Temporal determines total samples; "
                     "do not stack another SPP override. Check denoising on a short sequence.")
    if noisy:
        if s["renderer"] == "lumen":
            fix = "Check emissive hotspots and warm-up. A/B a short sequence for noise, ghosting and seams; keep sample counts."
            cvars.append("r.Lumen.ScreenProbeGather.Temporal.MaxFramesAccumulated 16")
        elif s["renderer"] == "path_tracer":
            fix = "Compare a short Path Tracer sequence for fireflies, motion and denoising artifacts before changing samples."
        else:
            fix = "Compare temporal history, motion vectors and exposure over a short sequence."
        issues.append(issue("medium", "Visible noise / flicker", "Image instability was reported.", fix))
        steps.append(fix)
    if "washed_out" in signals:
        color = ("MRQ > Color Output: verify OCIO and Disable Tone Curve against the delivery spec. "
                 "Check camera / post-process exposure, then the EXR display transform in AE, Nuke or DaVinci; avoid applying it twice.")
        issues.append(issue("medium", "Washed-out output: check the color pipeline",
                            "Grey or flat output was reported.", color))
        steps.append(color)
    n = candidate["tile_count"]
    if n > 1:
        steps.append("MRQ > High Resolution > Tile Count = " + str(n) + " per side (" + str(n)
                     + "x" + str(n) + " = " + str(n*n) + " tiles). TAA is unsupported; check screen-space effects and seams.")
    if candidate["spatial_samples"] != s["spatial_samples"] or candidate["temporal_samples"] != s["temporal_samples"]:
        steps.append("Preview only: MRQ > Anti-Aliasing > Spatial Sample Count = " + str(candidate["spatial_samples"])
                     + ", Temporal Sample Count = " + str(candidate["temporal_samples"]) + ".")
    after = estimate_values(candidate, ESTIMATE_CONFIG)
    if not after["fits_in_vram"]:
        issues.insert(0, issue("critical", "After settings still over VRAM budget",
                               "The candidate is not safe for a full sequence.",
                               "Reduce scene residency or output resolution and recheck one frame."))
        cvars = []
    for warning in parsed["warnings"]:
        issues.append(issue("medium", "Confirm input", "An input needs clarification.", warning))
    if not issues:
        issues.append(issue("low", "No dominant failure signal", "No matching fault was detected.",
                            "Validate a short test render before committing to a sequence."))
    ranked = []
    for level in ["critical", "high", "medium", "low"]:
        for item in issues:
            if item["severity"] == level:
                ranked.append(item)
    if not steps:
        steps.append(ranked[0]["fix"])
    if not after["fits_in_vram"]:
        steps.insert(0, "STOP: After settings still over VRAM budget. Do not queue the sequence.")
    copy_lines = []
    for step in steps:
        copy_lines.append("; " + step)
    if cvars:
        copy_lines.append("; Optional CVar for an A/B test only (check your UE version):")
        copy_lines.extend(cvars)
    missing = []
    for key in ["resolution", "renderer", "spatial_samples", "temporal_samples", "tile_count",
                "vram_available_gb", "scene_complexity", "gpu_tier"]:
        if key not in parsed["found"]:
            missing.append(key)
    return {
        "settings": s, "parsed_from_text": parsed["found"], "defaulted_fields": missing,
        "signals": signals, "before": before, "after": after, "after_settings": candidate,
        "issues": ranked, "cvar_block": "\n".join(cvars), "checklist": steps,
        "copy_text": "\n".join(copy_lines),
        "savings": {"vram_pct": savings(before["vram_gb"], after["vram_gb"]),
                    "time_pct": savings(before["sec_per_frame"], after["sec_per_frame"])},
        "shot_conversion": {"seconds": 10, "fps": 24, "frames": 240,
                            "before_hours": rounded(before["sec_per_frame"] * 240 / 3600, 10),
                            "after_hours": rounded(after["sec_per_frame"] * 240 / 3600, 10)},
        "disclaimer": "Planning estimates only. Test a frame before queuing a shot.",
    }


def savings(before, after):
    return int((1 - after / before) * 100) if before else 0


def run_case(text, base, overrides):
    parsed = parse_fields(text)
    s = base.copy()
    s.update(parsed["values"])
    s.update(overrides)
    if text or "symptoms" not in s:
        s["symptoms"] = parsed["signals"]
    return diagnose_values(s, parsed)


protocol = Protocol(spec=chat_protocol_spec)


def turn(text, previous):
    """Remember input settings, never proposed changes or raw conversations."""
    parsed = parse_fields(text)
    if not (parsed["values"] or parsed["signals"] or parsed["denied"] or parsed["warnings"]):
        return None
    values = dict(previous or {})
    values.update(parsed["values"])
    if parsed["signals"]:
        values["symptoms"] = parsed["signals"]
    else:
        values["symptoms"] = [
            symptom for symptom in values.get("symptoms", []) if symptom not in parsed["denied"]
        ]
    return diagnose_values(values, parsed)


def reply(result):
    s = result["settings"]
    candidate = result["after_settings"]
    before, after = result["before"], result["after"]
    shot = result["shot_conversion"]
    lines = [
        f"RenderRescue {VERSION} · UE5",
        f"{s['width']}x{s['height']} {s['renderer']} · spatial {s['spatial_samples']} "
        f"temporal {s['temporal_samples']} · Tile Count {s['tile_count']} per side · "
        f"{s['vram_available_gb']:g} GB available · {s['scene_complexity']} scene · {s['gpu_tier']} GPU",
        f"Estimated peak: {before['vram_gb']:.1f} → {after['vram_gb']:.1f} GB; "
        f"frame: {before['sec_per_frame']:.1f} → {after['sec_per_frame']:.1f}s.",
        f"10s at 24fps: {shot['before_hours']:.1f} → {shot['after_hours']:.1f} hours (estimate).",
    ]
    if candidate != s:
        lines.append(f"Candidate only: spatial {candidate['spatial_samples']}, temporal "
                     f"{candidate['temporal_samples']}, Tile Count {candidate['tile_count']} per side.")
    for finding in result["issues"]:
        detail = finding["fix"]
        if after["fits_in_vram"] and detail in result["checklist"]:
            detail = finding["evidence"]
        lines.append(f"- {finding['severity'].upper()}: {finding['title']}. {detail}")
    if after["fits_in_vram"]:
        lines.extend(["Test checklist:", result["copy_text"]])
    else:
        lines.append("Do not queue these settings. Reduce memory use and test one frame first.")
    lines.append("Confirm the inputs above; missing fields use prior settings or defaults. "
                 "Send new settings or symptoms, or 'reset' for a new shot.")
    return "\n".join(lines)


@protocol.on_message(ChatMessage)
async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(sender, ChatAcknowledgement(
        timestamp=datetime.now(timezone.utc), acknowledged_msg_id=msg.msg_id
    ))
    key = f"renderrescue:{VERSION}:{sender}:{ctx.session}"
    starting = any(isinstance(part, StartSessionContent) for part in msg.content)
    ending = any(isinstance(part, EndSessionContent) for part in msg.content)
    text = msg.text().strip()
    reset = text.lower() in ("reset", "new shot", "重置")
    if (starting or ending or reset) and ctx.storage.get(key) is not None:
        ctx.storage.remove(key)
    if not text or ending:
        return

    result = None if reset else turn(text, ctx.storage.get(key))
    if result is None:
        prefix = "Cleared this shot. " if reset else ""
        answer = (f"RenderRescue {VERSION} · {prefix}What resolution, renderer, available VRAM and "
                  "symptoms do you have? Try: 4K Lumen spatial 8 temporal 8, 12GB card, out of VRAM.")
    else:
        ctx.storage.set(key, result["settings"])
        answer = reply(result)
    await ctx.send(sender, ChatMessage(timestamp=datetime.now(timezone.utc), msg_id=uuid4(),
                                      content=[TextContent(type="text", text=answer)]))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    pass


agent = Agent()
agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
