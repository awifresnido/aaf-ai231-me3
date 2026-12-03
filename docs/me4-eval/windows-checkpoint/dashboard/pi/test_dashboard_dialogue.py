"""Regression tests for keeping local hands-free input out of a Speak recording."""
import unittest
from unittest.mock import AsyncMock, patch

from pipecat.frames.frames import (
    InputAudioRawFrame, InterimTranscriptionFrame, LLMMessagesAppendFrame, TranscriptionFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from dashboard_dialogue import LocalMicGate, RecordingLease


class RecordingLeaseTests(unittest.TestCase):
    def test_records_exclusively_and_submits_once(self):
        lease = RecordingLease()
        token = lease.apply("begin")["token"]
        with self.assertRaises(ValueError):
            lease.apply("begin")
        lease.apply("release", "a different tab")
        self.assertTrue(lease.active)
        with self.assertRaises(ValueError):
            lease.apply("submit", token)
        lease.apply("claim", token)
        with self.assertRaises(ValueError):
            lease.apply("claim", token)
        lease.apply("submit", token)
        with self.assertRaises(ValueError):
            lease.apply("submit", token)
        lease.apply("release", token)
        self.assertFalse(lease.active)

    def test_disconnected_browser_expires_without_leaving_mic_muted(self):
        now = 100
        lease = RecordingLease(lambda: now)
        token = lease.apply("begin")["token"]
        now += 40
        lease.apply("renew", token)
        now += 46
        self.assertFalse(lease.active)
        replacement = lease.apply("begin")["token"]
        lease.apply("release", token)
        self.assertNotEqual(token, replacement)
        self.assertTrue(lease.active)


class LocalMicGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_audio_and_interim_and_final_transcripts_are_dropped_during_speak(self):
        lease = RecordingLease()
        token = lease.apply("begin")["token"]
        direction = FrameDirection.DOWNSTREAM
        with patch.object(FrameProcessor, "process_frame", new_callable=AsyncMock):
            for types, frame in (
                (InputAudioRawFrame, InputAudioRawFrame(b"\0\0", 16000, 1)),
                ((InterimTranscriptionFrame, TranscriptionFrame), InterimTranscriptionFrame("partial", "mic", "now")),
                ((InterimTranscriptionFrame, TranscriptionFrame), TranscriptionFrame("final", "mic", "now")),
            ):
                with self.subTest(frame=type(frame).__name__):
                    gate = LocalMicGate(lease, types)
                    gate.push_frame = AsyncMock()
                    await gate.process_frame(frame, direction)
                    gate.push_frame.assert_not_called()
                    submitted = LLMMessagesAppendFrame([{"role": "user", "content": "Explicit send"}], run_llm=True)
                    await gate.process_frame(submitted, direction)
                    gate.push_frame.assert_awaited_once_with(submitted, direction)
            lease.apply("release", token)
            gate.push_frame.reset_mock()
            await gate.process_frame(frame, direction)
            gate.push_frame.assert_awaited_once_with(frame, direction)
