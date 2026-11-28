#!/usr/bin/env python3
"""Phase 1 (ack + plan) patcher for the Pi voice agent.

Patch 1 — bot.py: GLM system instruction gets a restatement-first rule.
Patch 2 — orchestration.py: SmallModelClient.restate() + route_tool ack,
          behind ACK_RESTATEMENT=1 (default off).
Run on the Pi:  python3 patch_phase1_ack.py
"""
import ast
import sys

BOT = "/home/aldwinrpi4/voice-agent/bot.py"
ORCH = "/home/aldwinrpi4/voice-agent/orchestration.py"

# ---------- Patch 1: GLM system instruction ----------
s = open(BOT).read()
anchor = '"normally and do not claim memory."'
addition = anchor + '''
                    "When you receive a request, begin your first spoken sentence by "
                    "restating what Aldwin asked for in your own words and stating "
                    "what you are about to do (12 words or fewer), then answer or "
                    "call the tool. Never start with filler like Sure or Okay."'''
if addition in s:
    print("bot.py: already patched, skipping")
else:
    assert s.count(anchor) == 1, "bot.py anchor not unique"
    s = s.replace(anchor, addition)
    ast.parse(s)
    open(BOT, "w").write(s)
    print("bot.py PATCHED")

# ---------- Patch 2: orchestration.py fast-path ack ----------
s = open(ORCH).read()

# 2a: restate() method on SmallModelClient, inserted before answer()
restate_method = '''    async def restate(self, text):
        """One short spoken acknowledgement of the user's request (Phase 1)."""
        if not self.endpoints:
            return None
        messages = [
            {"role": "system", "content":
                "You are the voice assistant. Output ONE short spoken sentence "
                "that restates what the user just asked for and what you will do. "
                "At most 12 words. No filler like Sure or Okay. Output the "
                "sentence only - no quotes, no explanations."},
            {"role": "user", "content": text},
        ]
        answer = await self._complete(messages, max_tokens=40)
        return answer.strip().strip('"') if isinstance(answer, str) and answer.strip() else None

'''
anchor_m = "    async def answer(self, text):"
if "async def restate" in s:
    print("orchestration.py: restate() already present, skipping insert")
elif anchor_m in s:
    s = s.replace(anchor_m, restate_method + anchor_m, 1)
    print("orchestration.py: restate() inserted")
else:
    sys.exit("orchestration.py: answer() anchor not found")

# 2b: fire the ack at route_tool dispatch, behind ACK_RESTATEMENT=1
ack_block = '''        if owner is not None:
                owner["owner"] = "handled"
            can_record = context is not None and callable(getattr(context, "add_message", None))'''
# find the exact block inside _execute_tool and inject ack before the final _speak
old_speak = '''            if owner is not None:
                owner["owner"] = "handled"
            can_record = context is not None and callable(getattr(context, "add_message", None))'''
new_speak = '''            if owner is not None:
                owner["owner"] = "handled"
            if os.getenv("ACK_RESTATEMENT", "0") == "1":
                ack_started = time.monotonic()
                ack = await self.extractor.restate(text)
                if ack:
                    self.record("ack_restatement", route_turn,
                                ack_s=time.monotonic() - ack_started)
                    await self._speak(ack, append_to_context=False)
            can_record = context is not None and callable(getattr(context, "add_message", None))'''
if 'os.getenv("ACK_RESTATEMENT"' in s:
    print("orchestration.py: ack block already present, skipping")
elif old_speak in s:
    s = s.replace(old_speak, new_speak, 1)
    print("orchestration.py: ack block inserted")
else:
    sys.exit("orchestration.py: _execute_tool anchor not found")

ast.parse(s)
open(ORCH, "w").write(s)
print("orchestration.py PATCHED")
