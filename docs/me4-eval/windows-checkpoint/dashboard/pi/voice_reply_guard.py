"""Speak a fallback when a completed model stream yields neither text nor tool calls."""
from contextvars import ContextVar

_reply_output = ContextVar("voice_reply_output", default=False)
EMPTY_REPLY = "I couldn't finish that reply. Please try asking again."


class VoiceReplyGuard:
    async def _process_context(self, context):
        token = _reply_output.set(False)
        try:
            await super()._process_context(context)
            if not _reply_output.get():
                self._context_timing.record("llm_empty_spoken_reply")
                # Send through normal TTS aggregation before the model end frame.
                # The audio transport owns playback and speaking-state changes.
                await self._push_llm_text(EMPTY_REPLY)
        finally:
            _reply_output.reset(token)

    async def _push_llm_text(self, text):
        if text.strip():
            _reply_output.set(True)
        await super()._push_llm_text(text)

    async def run_function_calls(self, function_calls):
        if function_calls:
            _reply_output.set(True)
        await super().run_function_calls(function_calls)
