"""Exercise ACP envelopes and storage without connecting to a live agent."""
from pathlib import Path
import runpy
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from uagents.storage import KeyValueStore
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
)

from build import ROOT, hosted_source
from engine import PRESETS, diagnose

with patch("uagents.Agent"):  # Do not publish a manifest during offline tests.
    import agent


class AgentTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = directory.name
        self.session = uuid4()

    async def send(self, text, sender="artist", session=None, event=None):
        # Re-open storage every turn: hosted agents cannot rely on process globals.
        storage = KeyValueStore("renderrescue", cwd=self.root)
        ctx = SimpleNamespace(storage=storage, send=AsyncMock(), session=session or self.session)
        parts = [event] if event else []
        if text:
            parts.append(TextContent(type="text", text=text))
        incoming = ChatMessage(content=parts)
        await agent.handle_message(ctx, sender, incoming)
        calls = ctx.send.await_args_list
        ack = calls[0].args[1]
        self.assertIsInstance(ack, ChatAcknowledgement)
        self.assertEqual(ack.acknowledged_msg_id, incoming.msg_id)
        if not text:
            self.assertEqual(len(calls), 1)
            return
        self.assertEqual(len(calls), 2)
        target, outgoing = calls[1].args
        self.assertEqual(target, sender)
        self.assertIsInstance(outgoing, ChatMessage)
        return outgoing.text()

    async def test_follow_up_keeps_settings_and_replaces_symptoms(self):
        first = await self.send("4K Lumen spatial 8 temporal 8, 12GB card, crashing out of VRAM")
        self.assertIn("v0.8", first)
        self.assertIn("a crash was reported", first)
        second = await self.send("Not crashing now but noisy")
        self.assertIn("3840x2160 lumen · spatial 8 temporal 8 · Tile Count 1 per side · 12 GB", second)
        self.assertIn("Visible noise", second)
        self.assertNotIn("crash", second)
        self.assertNotIn("Candidate", second)
        self.assertNotIn("Visible noise", await self.send("no noise"))

    async def test_crash_follow_up_in_chinese(self):
        first = await self.send("4K 渲染崩了，空间采样 4 时间采样 8，16GB 显存")
        self.assertIn("cause unknown", first)
        self.assertNotIn("TDR", first)
        second = await self.send("现在不崩了，但有噪点")
        self.assertIn("3840x2160 lumen · spatial 4 temporal 8 · Tile Count 1 per side · 16 GB", second)
        self.assertNotIn("crash", second)
        self.assertIn("Visible noise", second)
        self.assertIn("TDR", await self.send("GPU 超时"))
        self.assertNotIn("TDR", await self.send("现在不崩了"))

    async def test_budget_changes_but_proposal_never_becomes_input(self):
        first = await self.send(PRESETS["mrq_4k_oom"]["text"])
        self.assertIn("CRITICAL: After settings still over VRAM budget", first)
        self.assertIn("Tile Count 2 per side", first)
        self.assertNotIn("Test checklist:", first)
        next_turn = await self.send("16 GB card")
        self.assertIn("Tile Count 1 per side", next_turn)
        self.assertIn("a crash was reported", next_turn)
        self.assertNotIn("CRITICAL", next_turn)

    async def test_chat_explains_imprecise_inputs(self):
        await self.send("4K Lumen")
        self.assertIn("3840x2160", await self.send("空间采样 8×8"))
        reply = await self.send("Path Tracer spp=64 tiles=2x3")
        self.assertIn("SPP alone is a spatial estimate", reply)
        self.assertIn("square grid", reply)

    async def test_memory_after_sample_label_is_not_a_sample_count(self):
        reply = await self.send("512 samples per pixel 24 GB VRAM")
        self.assertIn("spatial 512", reply)
        self.assertIn("24 GB available", reply)

    async def test_resolved_pool_warning(self):
        await self.send("4K texture pool over budget")
        reply = await self.send("the texture pool is not over budget, 16GB card")
        self.assertIn("3840x2160", reply)
        self.assertNotIn("Texture pool over budget", reply)

    async def test_session_boundaries_reset_and_unrecognized_input(self):
        await self.send("4K Path Tracer 24GB card very slow")
        self.assertIn("1920x1080", await self.send("noise", sender="other"))
        self.assertIn("1920x1080", await self.send("noise", session=uuid4()))
        self.assertIn("What resolution", await self.send("hello"))
        self.assertIn("3840x2160 path_tracer", await self.send("noisy"))
        self.assertIn("Cleared", await self.send("reset"))
        self.assertIn("1920x1080", await self.send("noise"))
        await self.send("4K", event=StartSessionContent())
        await self.send("", event=EndSessionContent())
        self.assertIn("1920x1080", await self.send("noise"))

    def test_profile_starters_are_plain_text_and_actionable(self):
        starters = (ROOT / "AGENTVERSE_STARTERS.txt").read_text(encoding="ascii").splitlines()
        self.assertEqual(len(starters), 3)
        for prompt, symptom in zip(starters, ["oom", "crash", "washed_out"]):
            with self.subTest(prompt=prompt):
                self.assertEqual(agent.turn(prompt, None)["signals"], [symptom])

    def test_standalone_agent_has_the_same_protocol_and_rules(self):
        code = hosted_source()
        self.assertNotIn("from engine import", code)
        path = Path(self.root) / "agent.py"
        path.write_text(code, encoding="utf-8")
        with patch("uagents.Agent") as hosted:
            bundle = runpy.run_path(str(path))
            hosted.return_value.include.assert_called_once_with(bundle["protocol"], publish_manifest=True)
        self.assertTrue(bundle["protocol"].verify())
        self.assertEqual(bundle["protocol"].digest, agent.protocol.digest)
        for preset in PRESETS.values():
            self.assertEqual(bundle["turn"](preset["text"], None), diagnose(text=preset["text"]))
        for text in ["4K 渲染崩了", "渲染崩溃，GPU 超时", "渲染崩了，显存不足",
                     "render crashed after a GPU driver timeout", "渲染崩了，GPU\u3000超时",
                     "didn’t crash, just noisy", "Path Tracer spp=512", "render crashed and noisy"]:
            self.assertEqual(bundle["turn"](text, None), diagnose(text=text))
        result = bundle["turn"]("4K spatial 8 temporal 8 12GB card crashing out of VRAM", None)
        follow_up = bundle["turn"]("Not crashing now but noisy", result["settings"])
        self.assertEqual(follow_up["signals"], ["noise"])
        self.assertEqual(follow_up["settings"]["width"], 3840)
