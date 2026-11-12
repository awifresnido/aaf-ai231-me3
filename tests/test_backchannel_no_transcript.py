"""An unrecognized turn must not interrupt its own spoken fallback."""
import asyncio
from pathlib import Path
import sys
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pi"))
from backchannel import BackchannelProcessor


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
