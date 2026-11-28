"""Require recognized speech for a barge-in during document generation."""
import re

from pipecat.frames.frames import InterimTranscriptionFrame, VADUserStartedSpeakingFrame
from pipecat.turns.types import ProcessFrameResult
from pipecat.turns.user_start.transcription_user_turn_start_strategy import (
    TranscriptionUserTurnStartStrategy,
)
from pipecat.turns.user_start.vad_user_turn_start_strategy import VADUserTurnStartStrategy


class DocumentVADUserTurnStartStrategy(VADUserTurnStartStrategy):
    def __init__(self, pending, timing):
        super().__init__()
        self._pending = pending
        self._timing = timing

    async def process_frame(self, frame):
        if self._pending.is_set() and isinstance(frame, VADUserStartedSpeakingFrame):
            self._timing.record("document_vad_start_deferred")
            return ProcessFrameResult.CONTINUE
        return await super().process_frame(frame)

class DocumentTranscriptionUserTurnStartStrategy(TranscriptionUserTurnStartStrategy):
    """Wait for final speech while a document answer is pending, except for stop commands."""

    def __init__(self, pending, timing):
        super().__init__()
        self._pending = pending
        self._timing = timing

    async def process_frame(self, frame):
        if self._pending.is_set() and isinstance(frame, InterimTranscriptionFrame):
            if not re.fullmatch(r"\s*(?:wait|stop|cancel|hold on|never mind)[.!?]*\s*", frame.text, re.I):
                self._timing.record("document_interim_start_deferred")
                return ProcessFrameResult.CONTINUE
            self._timing.record("document_interim_stop_accepted")
        return await super().process_frame(frame)
