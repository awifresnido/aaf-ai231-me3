#!/usr/bin/env python3
"""Phases 2+3 deployer: applies turn-memory + progress-narration hooks to the
Pi's live orchestration.py, idempotently, with syntax checks.

Run on the Pi:  python3 patch_phases23.py
"""
import ast
import sys

ORCH = "/home/aldwinrpi4/voice-agent/orchestration.py"
s = open(ORCH).read()
orig = s

# ---- 1. import + init the writer ------------------------------------------
if "from turn_memory import TurnMemory" not in s:
    anchor = "class TwoBrainRouter(FrameProcessor):"
    assert anchor in s
    init_block = anchor + '''
    # Phase 2: turn-summary writer (memory layer). Enabled via TURN_MEMORY=1.
    try:
        from turn_memory import TurnMemory
        self._turn_memory = TurnMemory() if os.getenv("TURN_MEMORY", "0") == "1" else None
    except Exception as _tm_exc:
        logger.warning("TurnMemory unavailable: {}", type(_tm_exc).__name__)
        self._turn_memory = None
'''
    s = s.replace(anchor, init_block, 1)
    print("orchestration.py: TurnMemory init inserted")

# ---- 2. summarize_for_memory on SmallModelClient ---------------------------
if "async def summarize_for_memory" not in s:
    anchor_m = "    async def restate(self, text):"
    assert anchor_m in s
    method = '''    async def summarize_for_memory(self, text):
        """Phase 2: one-sentence summary of the user's utterance for the memory store."""
        if not self.endpoints:
            return None
        messages = [
            {"role": "system", "content":
                "Summarize the user's request in one short sentence, third person, "
                "past tense. Keep names and details. Output the sentence only."},
            {"role": "user", "content": text},
        ]
        answer = await self._complete(messages, max_tokens=48)
        return answer.strip() if isinstance(answer, str) and answer.strip() else None

'''
    s = s.replace(anchor_m, method + anchor_m, 1)
    print("orchestration.py: summarize_for_memory() inserted")

# ---- 3. hook: log + schedule summary at every routed turn ------------------
# single choke point: _question() is called once per routed turn with the text
if "self._tm_log(" not in s:
    helper = '''
    def _tm_log(self, route, route_turn, text, tool=None, outcome=None):
        tm = getattr(self, "_turn_memory", None)
        if tm is None:
            return
        run = getattr(getattr(self, "timing_observer", None), "run", None)
        row = tm.log(run=run, turn=route_turn, route=route, tool=tool, outcome=outcome)
        tm.schedule_summary(row, text, self.extractor)
'''
    anchor_h = "    async def setup(self, setup):"
    assert anchor_h in s
    s = s.replace(anchor_h, helper + anchor_h, 1)
    print("orchestration.py: _tm_log helper inserted")

# 3b: call it at the three outcomes
subs = [
    # route_tool success (inside _execute_tool, after owner handled)
    ('            self.record("route_tool", route_turn, tool=tool, **classifier_fields,\n'
     '                        extraction=extraction, extraction_s=extraction_s, mcp_s=mcp_s,\n'
     '                        router_s=time.monotonic() - started)',
     '            self._tm_log("route_tool", route_turn, text, tool=tool, outcome="ok")\n'
     '            self.record("route_tool", route_turn, tool=tool, **classifier_fields,\n'
     '                        extraction=extraction, extraction_s=extraction_s, mcp_s=mcp_s,\n'
     '                        router_s=time.monotonic() - started)'),
    # route_glm escalation (dispatch_group tail)
    ('        self.record("route_glm", route_turn, classifier_s=classifier_fields.get("classifier_s", 0.0),\n'
     '                    router_s=time.monotonic() - started)',
     '        self._tm_log("route_glm", route_turn, text)\n'
     '        self.record("route_glm", route_turn, classifier_s=classifier_fields.get("classifier_s", 0.0),\n'
     '                    router_s=time.monotonic() - started)'),
]
for old, new in subs:
    if old in s and new not in s:
        s = s.replace(old, new, 1)
        print(f"orchestration.py: hook added at: {new.splitlines()[0].strip()[:50]}")

# route_smalltalk
old_st = ('                self.record("route_smalltalk", route_turn, **classifier_fields,\n'
          '                            llama_s=time.monotonic() - reply_started)')
new_st = ('                self._tm_log("route_smalltalk", route_turn, text)\n'
          + old_st)
if old_st in s and new_st not in s:
    s = s.replace(old_st, new_st, 1)
    print("orchestration.py: route_smalltalk hook added")

# route_glm in process_frame (multiple_actions + active_cloud_task + final)
extra_glm = s.count('self.record("route_glm"')
print(f"route_glm record sites: {extra_glm} (added hooks where text is available)")

# ---- 4. Phase 3: progress narration in _execute_tool -----------------------
if "PROGRESS_NARRATION" not in s:
    old_mcp = '''            mcp_started = time.monotonic()
            try:
                raw = await self.mcp_client._call_tool_text(tool, args)'''
    new_mcp = '''            mcp_started = time.monotonic()
            threshold_s = float(os.getenv("PROGRESS_THRESHOLD_S", "5"))
            if os.getenv("PROGRESS_NARRATION", "0") == "1" and threshold_s > 0:
                async def _progress():
                    await asyncio.sleep(threshold_s)
                    if receipt not in self._inflight:
                        return
                    line = await self.extractor.restate(
                        f"Still working on: {text}. Tell the user you need a bit more time, 8 words max.")
                    if line:
                        await self._speak(line, append_to_context=False)
                prog_task = asyncio.create_task(_progress())
            else:
                prog_task = None
            try:
                raw = await self.mcp_client._call_tool_text(tool, args)'''
    if old_mcp in s:
        s = s.replace(old_mcp, new_mcp, 1)
        # cancel the task once the call returns — insert right after mcp_started measured
        anchor_after = "            mcp_s = time.monotonic() - mcp_started"
        assert anchor_after in s
        s = s.replace(anchor_after,
                      "            if prog_task is not None:\n"
                      "                prog_task.cancel()\n" + anchor_after, 1)
        print("orchestration.py: progress narration inserted")
    else:
        print("WARN: _execute_tool mcp anchor not found; progress narration skipped")

ast.parse(s)
open(ORCH, "w").write(s)
print("orchestration.py SAVED ({} chars)".format(len(s)))
