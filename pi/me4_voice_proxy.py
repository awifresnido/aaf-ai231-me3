"""Run CRB's loopback token proxy between benchmark runs."""
import os
from pathlib import Path
from threading import Event

from crb.proxy import TokenProxy
from crb.state import State


if __name__ == "__main__":
    if os.getenv("ME4_DIRECT_DOCUMENT_ANSWER") != "1":
        raise SystemExit("Set ME4_DIRECT_DOCUMENT_ANSWER=1 to start the voice proxy")
    state = State()
    state.set(phase="voice_document_answer")
    proxy = TokenProxy(state, Path("me4-voice-proxy.jsonl")).start()
    try:
        Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        proxy.stop()
