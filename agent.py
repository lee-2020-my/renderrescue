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

from engine import VERSION, parse_fields, diagnose_values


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
