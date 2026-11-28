#!/usr/bin/env python3
"""Pre-warm patch: after the local greeting is queued, fire one cheap MCP tool
call (get_time) and one state RPC (list_reminders) so all lazy-init channels
(MCP stdio session, Jetson SSH state worker) are established before the first
real user turn. Env-gated PREWARM=1. Failure-tolerant: logs timing, never
blocks or crashes boot."""
import ast

BOT = "/home/aldwinrpi4/voice-agent/bot.py"
s = open(BOT).read()

anchor = '''        asyncio.create_task(_local_greeting())'''
assert anchor in s, "greeting anchor not found"

prewarm = anchor + '''

    if (os.getenv("PREWARM", "0").strip() == "1" and TRANSPORT_MODE == "local"
            and not benchmark_mode):
        async def _prewarm():
            # Wait for the greeting to be queued first so warmup traffic can
            # never delay or interleave with the audible greeting.
            out = transport.output()
            for _ in range(75):
                if getattr(out, "_out_stream", None) is not None:
                    break
                await asyncio.sleep(0.2)
            await asyncio.sleep(2.0)
            t0 = time.monotonic()
            try:
                await tools_mcp._call_tool_text("get_time", {})
                mcp_s = time.monotonic() - t0
                timing.record("prewarm", stage="mcp_done", mcp_s=mcp_s)
                t1 = time.monotonic()
                await tools_mcp._call_tool_text("list_reminders", {})
                timing.record("prewarm", stage="state_done",
                              state_s=time.monotonic() - t1, total_s=time.monotonic() - t0)
                logger.info("Pre-warm done: mcp={:.3f}s state={:.3f}s total={:.3f}s",
                            mcp_s, time.monotonic() - t1, time.monotonic() - t0)
            except Exception as exc:
                timing.record("prewarm", stage="failed",
                              error=type(exc).__name__, total_s=time.monotonic() - t0)
                logger.warning("Pre-warm failed (non-fatal): {}", type(exc).__name__)

        asyncio.create_task(_prewarm())
        logger.info("Pre-warm armed (PREWARM=1)")'''

s = s.replace(anchor, prewarm, 1)
ast.parse(s)
open(BOT, "w").write(s)
print("bot.py pre-warm patch applied")
