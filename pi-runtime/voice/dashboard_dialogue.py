"""In-memory conversation and a local-only bridge to the Pi voice worker."""
import asyncio
import json
import os
import time
from uuid import uuid4
from collections import deque
from contextlib import suppress
from pathlib import Path

from pipecat.frames.frames import (
    InputAudioRawFrame, InterimTranscriptionFrame, LLMMessagesAppendFrame,
    TranscriptionFrame, TTSTextFrame,
)
from pipecat.observers.base_observer import BaseObserver
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor


class RecordingLease:
    """Exclusively reserve local mic input for a browser recording."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.token = None
        self.phase = None
        self.until = 0.0

    @property
    def active(self):
        return self.clock() < self.until

    def apply(self, action, token=None):
        if action == "begin":
            if self.active:
                raise ValueError("A Speak recording is already in progress.")
            self.token = uuid4().hex
            self.phase = "recording"
            self.until = self.clock() + 45
            return {"token": self.token}
        if action == "release":
            if self.token == token:
                self.until = 0.0
            return {"ok": True}
        if not self.active or token != self.token:
            raise ValueError("This Speak recording expired. Start a new recording.")
        if action == "renew" and self.phase == "recording":
            self.until = self.clock() + 45
        elif action == "claim" and self.phase == "recording":
            self.phase = "sending"
            self.until = self.clock() + 120
        elif action == "submit" and self.phase == "sending":
            self.phase = "submitted"
        else:
            raise ValueError("This Speak recording has already been submitted.")
        return {"ok": True}


class LocalMicGate(FrameProcessor):
    def __init__(self, lease, frame_types):
        super().__init__()
        self.lease = lease
        self.frame_types = frame_types

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM and self.lease.active and isinstance(frame, self.frame_types):
            return
        await self.push_frame(frame, direction)


class DashboardDialogue(BaseObserver):
    def __init__(self, run_id, user_aggregator):
        super().__init__(observe_every_push=False)
        self.run_id = run_id
        self.messages = deque(maxlen=100)
        self.sequence = 0
        self.recording = RecordingLease()
        self.microphone_gate = LocalMicGate(self.recording, InputAudioRawFrame)
        self.transcript_gate = LocalMicGate(self.recording, (InterimTranscriptionFrame, TranscriptionFrame))

        @user_aggregator.event_handler("on_user_turn_stopped")
        async def on_user_turn_stopped(aggregator, strategy, message):
            self.add("user", message.content)

    def add(self, role, text):
        if not isinstance(text, str) or not text.strip():
            return
        text = text.strip()
        if role == "assistant" and self.messages and self.messages[-1]["role"] == role:
            previous = self.messages[-1]
            previous["text"] = (previous["text"] + " " + text)[:12000]
            return
        self.sequence += 1
        self.messages.append({"id": self.sequence, "role": role, "text": text[:12000]})

    async def on_push_frame(self, data):
        if (data.first_push and data.direction == FrameDirection.DOWNSTREAM
                and isinstance(data.frame, TTSTextFrame)):
            self.add("assistant", data.frame.text)

    async def serve(self, worker):
        path = Path(os.environ.get("DASHBOARD_VOICE_SOCKET", "/run/user/%d/me3-dashboard-voice.sock" % os.getuid()))
        server = await asyncio.start_unix_server(
            lambda reader, writer: self.handle(worker, reader, writer),
            path=path, limit=65536,
        )
        path.chmod(0o600)
        return server

    async def handle(self, worker, reader, writer):
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 3))
            action = request.get("action")
            if action == "recording":
                response = self.recording.apply(request.get("command"), request.get("token"))
            elif action == "snapshot":
                response = {"run_id": self.run_id, "messages": list(self.messages)}
            elif action == "submit":
                message = request.get("text")
                if not isinstance(message, str) or not 0 < len(message.strip()) <= 12000:
                    raise ValueError("A message must contain 1–12000 characters.")
                if request.get("token"):
                    self.recording.apply("submit", request["token"])
                await worker.queue_frames([
                    LLMMessagesAppendFrame([{"role": "user", "content": message.strip()}], run_llm=True),
                ])
                self.add("user", message)
                response = {"accepted": True}
            else:
                raise ValueError("Unknown dialogue action.")
        except (AttributeError, ValueError, TimeoutError) as exc:
            response = {"error": str(exc)}
        try:
            writer.write(json.dumps(response).encode() + b"\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            writer.close()
            with suppress(BrokenPipeError, ConnectionResetError):
                await writer.wait_closed()
