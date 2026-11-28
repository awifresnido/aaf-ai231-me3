#!/usr/bin/env python3
"""Fix: move TurnMemory init from class body into TwoBrainRouter.__init__."""
import ast

ORCH = "/home/aldwinrpi4/voice-agent/orchestration.py"
s = open(ORCH).read()

bad = '''class TwoBrainRouter(FrameProcessor):
    # Phase 2: turn-summary writer (memory layer). Enabled via TURN_MEMORY=1.
    try:
        from turn_memory import TurnMemory
        self._turn_memory = TurnMemory() if os.getenv("TURN_MEMORY", "0") == "1" else None
    except Exception as _tm_exc:
        logger.warning("TurnMemory unavailable: {}", type(_tm_exc).__name__)
        self._turn_memory = None
'''
assert bad in s, "class-body block not found"
s = s.replace(bad, "class TwoBrainRouter(FrameProcessor):\n", 1)

anchor = '''        self._inflight = set()'''
assert anchor in s, "__init__ anchor not found"
init_fix = '''        # Phase 2: turn-summary writer (memory layer). Enabled via TURN_MEMORY=1.
        try:
            from turn_memory import TurnMemory
            self._turn_memory = TurnMemory() if os.getenv("TURN_MEMORY", "0") == "1" else None
        except Exception as _tm_exc:
            logger.warning("TurnMemory unavailable: {}", type(_tm_exc).__name__)
            self._turn_memory = None
        self._inflight = set()'''
s = s.replace(anchor, init_fix, 1)

ast.parse(s)
open(ORCH, "w").write(s)
print("FIXED: init moved into __init__")
