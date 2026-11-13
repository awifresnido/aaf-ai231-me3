"""An unrecognized turn must not interrupt its own spoken fallback."""
import asyncio
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pi"))
from backchannel import BackchannelProcessor
from pipecat.frames.frames import TranscriptionFrame, VADUserStartedSpeakingFrame, VADUserStoppedSpeakingFrame
from pipecat.processors.frame_processor import FrameDirection


@pytest.mark.asyncio
async def test_fallback_waits_for_playback_without_interrupting():
    output = SimpleNamespace(playback_busy_until=time.monotonic() + 0.12)
    tts = SimpleNamespace(queue_frame=AsyncMock())
    processor = BackchannelProcessor(output_transport=output, tts_service=tts)
    processor.push_frame = AsyncMock()
    task = asyncio.create_task(processor._fire_no_transcript(0))
    await asyncio.sleep(0.04)
    tts.queue_frame.assert_not_awaited()
    await task
    tts.queue_frame.assert_awaited_once()
    processor.push_frame.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["_user_speaking", "_turn_transcript"])
async def test_new_speech_or_transcript_cancels_fallback(event):
    output = SimpleNamespace(playback_busy_until=time.monotonic() + 0.15)
    tts = SimpleNamespace(queue_frame=AsyncMock())
    processor = BackchannelProcessor(output_transport=output, tts_service=tts)
    task = asyncio.create_task(processor._fire_no_transcript(0))
    await asyncio.sleep(0.03)
    setattr(processor, event, True)
    await task
    tts.queue_frame.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("transcript_before_stop", [True, False])
async def test_transcript_around_vad_stop_never_triggers_fallback(transcript_before_stop):
    tts = SimpleNamespace(queue_frame=AsyncMock())
    processor = BackchannelProcessor(output_transport=SimpleNamespace(playback_busy_until=0), tts_service=tts)
    processor.enabled = True
    processor.no_transcript_s = 0.08
    processor.deadline_ms = 1000
    processor.push_frame = AsyncMock()
    transcript = TranscriptionFrame("recognized speech", "user", "now")
    with patch("backchannel.FrameProcessor.process_frame", new=AsyncMock()):
        await processor.process_frame(VADUserStartedSpeakingFrame(), FrameDirection.UPSTREAM)
        if transcript_before_stop:
            await processor.process_frame(transcript, FrameDirection.DOWNSTREAM)
        await processor.process_frame(VADUserStoppedSpeakingFrame(), FrameDirection.UPSTREAM)
        if not transcript_before_stop:
            await processor.process_frame(transcript, FrameDirection.DOWNSTREAM)
        await asyncio.sleep(0.15)
        tts.queue_frame.assert_not_awaited()
        processor._cancel_task()
        processor._cancel_long()


@pytest.mark.asyncio
async def test_empty_new_turn_triggers_fallback_after_previous_transcript():
    tts = SimpleNamespace(queue_frame=AsyncMock())
    processor = BackchannelProcessor(output_transport=SimpleNamespace(playback_busy_until=0), tts_service=tts)
    processor.enabled = True
    processor.no_transcript_s = 0.08
    processor.deadline_ms = 1000
    processor.push_frame = AsyncMock()
    with patch("backchannel.FrameProcessor.process_frame", new=AsyncMock()):
        await processor.process_frame(VADUserStartedSpeakingFrame(), FrameDirection.UPSTREAM)
        await processor.process_frame(TranscriptionFrame("recognized", "user", "now"), FrameDirection.DOWNSTREAM)
        await processor.process_frame(VADUserStoppedSpeakingFrame(), FrameDirection.UPSTREAM)
        await processor.process_frame(VADUserStartedSpeakingFrame(), FrameDirection.UPSTREAM)
        await processor.process_frame(VADUserStoppedSpeakingFrame(), FrameDirection.UPSTREAM)
        await asyncio.sleep(0.15)
        tts.queue_frame.assert_awaited_once()
        processor._cancel_task()


@pytest.mark.asyncio
async def test_played_answer_cancels_no_transcript_fallback():
    tts = SimpleNamespace(queue_frame=AsyncMock())
    output = SimpleNamespace(playback_busy_until=0, _playback_burst_id=2)
    processor = BackchannelProcessor(output_transport=output, tts_service=tts)
    processor._filler_burst_prev = 0
    await processor._fire_no_transcript(0)
    tts.queue_frame.assert_not_awaited()
