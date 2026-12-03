import asyncio
import unittest

from dashboard.pi.voice_reply_guard import EMPTY_REPLY, VoiceReplyGuard


class Model:
    def __init__(self):
        self.frames = []
        self._context_timing = self

    async def _process_context(self, response):
        if response == "tool":
            await self.run_function_calls(["registered tool"])
        elif response == "text":
            await self._push_llm_text("Spoken result.")
        elif response == "interrupted":
            raise asyncio.CancelledError

    async def _push_llm_text(self, text):
        self.frames.append(text)

    async def run_function_calls(self, calls):
        self.frames.extend(calls)

    def record(self, event):
        self.frames.append(event)


class GuardedModel(VoiceReplyGuard, Model):
    pass


class VoiceReplyGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_fallback_only_when_response_has_no_text_or_tool(self):
        for response, expected in (
            ("reasoning only", ["llm_empty_spoken_reply", EMPTY_REPLY]),
            ("tool", ["registered tool"]),
            ("text", ["Spoken result."]),
        ):
            with self.subTest(response=response):
                model = GuardedModel()
                await model._process_context(response)
                self.assertEqual(model.frames, expected)

    async def test_cancelled_response_does_not_speak_fallback(self):
        model = GuardedModel()
        with self.assertRaises(asyncio.CancelledError):
            await model._process_context("interrupted")
        self.assertEqual(model.frames, [])
