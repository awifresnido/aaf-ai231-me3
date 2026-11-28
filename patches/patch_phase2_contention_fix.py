#!/usr/bin/env python3
"""Fix Phase 2 GPU contention: delay summary until the turn is over, and skip
if a new turn started meanwhile. One variable: SUMMARY_DELAY_S (default 4s)."""
import ast

ORCH = "/home/aldwinrpi4/voice-agent/orchestration.py"
s = open(ORCH).read()

# 1. add a turn counter bumped at every _tm_log call
old_helper = '''    def _tm_log(self, route, route_turn, text, tool=None, outcome=None):
        tm = getattr(self, "_turn_memory", None)
        if tm is None:
            return
        run = getattr(getattr(self, "timing_observer", None), "run", None)
        row = tm.log(run=run, turn=route_turn, route=route, tool=tool, outcome=outcome)
        tm.schedule_summary(row, text, self.extractor)
'''
new_helper = '''    def _tm_log(self, route, route_turn, text, tool=None, outcome=None):
        tm = getattr(self, "_turn_memory", None)
        if tm is None:
            return
        run = getattr(getattr(self, "timing_observer", None), "run", None)
        row = tm.log(run=run, turn=route_turn, route=route, tool=tool, outcome=outcome)
        # Phase 2 contention fix: the 3B is shared with the router path on the
        # Jetson, so summarize only after the turn has fully settled. A newer
        # turn bumping _tm_seq cancels this summary (GPU stays free for the bot).
        delay_s = float(os.getenv("SUMMARY_DELAY_S", "4"))
        if delay_s <= 0:
            tm.schedule_summary(row, text, self.extractor)
            return
        import asyncio as _aio
        seq = self._tm_seq = getattr(self, "_tm_seq", 0) + 1

        async def _deferred():
            await _aio.sleep(delay_s)
            if seq != getattr(self, "_tm_seq", 0):
                return  # a newer turn started; skip to keep the GPU free
            tm.schedule_summary(row, text, self.extractor)
        try:
            asyncio.get_running_loop().create_task(_deferred())
        except RuntimeError:
            pass
'''
assert old_helper in s, "_tm_log helper not found"
s = s.replace(old_helper, new_helper, 1)

ast.parse(s)
open(ORCH, "w").write(s)
print("contention fix applied")
