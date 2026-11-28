"""Require recognized speech for a barge-in during document generation."""
from pipecat.frames.frames import VADUserStartedSpeakingFrame
from pipecat.turns.types import ProcessFrameResult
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
