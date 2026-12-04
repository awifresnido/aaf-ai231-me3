"""Memory tools MCP server (ME4).

Fourth stdio MCP server for the voice agent: persistent long-term memory for
the LLM (remember / recall / forget) over sqlite FTS5, stored at
~/voice-agent-tools/memory.db (separate from state.db). Tool contract matches
the house style: every tool returns {"ok": bool, "spoken": str, ...} where
spoken is the TTS-safe utterance for confirmations. recall additionally
returns structured facts for the LLM to compose an answer from (recall
answers are never pre-rendered).

Run: .venv/bin/python memory_tools_mcp_server.py   (stdio transport)
Env: MEMORY_DB_DIR  (default ~/voice-agent-tools) - directory for memory.db
"""
from __future__ import annotations

import json
import os
import re
import uuid
from functools import wraps
from pathlib import Path
from contextlib import suppress
import asyncio

from mcp.server.mcpserver import MCPServer

sys_path = str(Path(__file__).resolve().parents[1])
if sys_path not in __import__("sys").path:
    __import__("sys").path.insert(0, sys_path)

from stall_diagnostics import Diagnostics, META_KEY  # noqa: E402
from memory_store import MemoryStore  # noqa: E402

diagnostics = Diagnostics.from_env("mcp")


class ProfiledMemoryServer(MCPServer):
    """Same diagnostics wrapper shape as voice_tools' ProfiledToolServer."""

    async def call_tool(self, name, arguments, context=None):
        if diagnostics is None:
            return await super().call_tool(name, arguments, context)
        ctx = context if context is not None else self.get_context()
        try:
            meta = ctx.request_context.meta or {}
            call_id = meta.get(META_KEY, "")
        except (ValueError, AttributeError):
            call_id = ""
        if not isinstance(call_id, str) or not re.fullmatch(r"[0-9a-f]{32}", call_id):
            call_id = uuid.uuid4().hex
        with diagnostics.call(call_id), diagnostics.span(
                "mcp_server_call", tool=name, arguments=arguments) as end_fields:
            result = await super().call_tool(name, arguments, ctx)
            payload = getattr(result, "structured_content", None)
            if payload is None:
                content = getattr(result, "content", [])
                payload = getattr(content[0], "text", None) if content else None
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except ValueError:
                    payload = None
            if isinstance(payload, dict):
                end_fields["result"] = {"ok": payload.get("ok")}
            return result

    async def run_stdio_async(self):
        if diagnostics is None:
            return await super().run_stdio_async()
        task = asyncio.create_task(diagnostics.monitor_loop())
        try:
            return await super().run_stdio_async()
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def trace_tool(fn):
    if diagnostics is None:
        return fn

    @wraps(fn)
    def measured(*args, **kwargs):
        with diagnostics.span("tool_execute", tool=fn.__name__):
            return fn(*args, **kwargs)

    return measured


def _db_dir() -> str:
    d = os.path.expanduser(os.getenv("MEMORY_DB_DIR", "~/voice-agent-tools"))
    os.makedirs(d, exist_ok=True)
    return d


def _db_path() -> str:
    return os.path.join(_db_dir(), "memory.db")


server = ProfiledMemoryServer(
    name="memory-tools",
    version="1.0.0",
    instructions=(
        "Long-term memory tools for the voice agent: remember durable facts "
        "the user shares, recall them before answering when relevant, and "
        "forget on request. All return a dict with ok/spoken."
    ),
)

STATE = MemoryStore(_db_path())
if diagnostics:
    diagnostics.emit("memory_server_configuration", db_path=_db_path())


@server.tool(
    name="remember",
    description=(
        "Save a durable fact to long-term memory. Use when the user shares "
        "stable info worth remembering across sessions (preferences, names, "
        "projects, decisions, schedules). fact: one concise self-contained "
        "sentence. category: profile | preference | project | schedule | general."
    ),
)
@trace_tool
def remember(fact: str, category: str = "general") -> dict:
    if not (fact or "").strip():
        return {"ok": False, "spoken": "Nothing to remember."}
    try:
        STATE.remember(fact, category)
    except ValueError:
        return {"ok": False, "spoken": "Nothing to remember."}
    return {"ok": True, "spoken": f"Noted: {fact.strip()}"}


@server.tool(
    name="recall",
    description=(
        "Search long-term memory for facts matching a query. Call BEFORE "
        "answering if the user references something they may have told you "
        "before. Returns matching facts as a list."
    ),
)
@trace_tool
def recall(query: str, limit: int = 5) -> dict:
    hits = STATE.recall(query or "", max(1, min(int(limit), 10)))
    facts = [h["fact"] for h in hits]
    return {"ok": True, "spoken": "", "facts": facts, "count": len(facts)}


@server.tool(
    name="forget",
    description=(
        "Delete the most relevant remembered fact matching a query. Use when "
        "the user asks to forget or correct something."
    ),
)
@trace_tool
def forget(query: str) -> dict:
    removed = STATE.forget(query or "")
    if removed:
        return {"ok": True, "spoken": "Forgotten."}
    return {"ok": False, "spoken": "I don't have anything matching that."}


if __name__ == "__main__":
    server.run("stdio")
