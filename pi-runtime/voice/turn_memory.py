"""Phase 2 — turn-summary writer for the ME4 memory layer.

Writes one row per routed turn into the `turns` table of the existing memory
database (same file as memory_store.py's `facts`, separate table — facts have
their own 500-row eviction cap and must not be crowded out by turn logs).

Design (docs/memory-layer-design.md):
- fire-and-forget from the hot path: insert is sync-but-fast, summary is an
  async Llama-3B call scheduled with asyncio.create_task
- store a one-sentence SUMMARY, never the raw transcript (privacy by design)
- WAL mode so the MCP memory server process and this writer can share the file
- every failure is swallowed and logged: memory must never break the bot
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time

logger = logging.getLogger("turn_memory")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  run TEXT,
  turn INTEGER,
  route TEXT,
  tool TEXT,
  outcome TEXT,
  duration_s REAL,
  summary TEXT
);
"""


def default_db_path() -> str:
    """Same file the memory MCP server uses (memory_tools_mcp_server._db_path)."""
    base = (os.getenv("ME4_TURN_MEMORY_DIR") or os.getenv("MEMORY_DB_DIR")
            or os.path.expanduser("~/voice-agent-tools"))
    return os.path.join(base, "memory.db")


class TurnMemory:
    def __init__(self, db_path: str | None = None, max_rows: int = 5000):
        self._path = db_path or default_db_path()
        self._max = max_rows
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.OperationalError:
            pass
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    # ---- hot-path insert (fast, sync) -----------------------------------
    def log(self, *, run: str | None, turn, route: str, tool: str | None = None,
            outcome: str | None = None, duration_s: float | None = None) -> int | None:
        try:
            cur = self._conn.execute(
                "INSERT INTO turns(ts, run, turn, route, tool, outcome, duration_s) "
                "VALUES (?,?,?,?,?,?,?)",
                (time.time(), run, turn, route, tool, outcome, duration_s))
            self._trim()
            self._conn.commit()
            return cur.lastrowid
        except Exception as exc:  # never break the bot
            logger.warning("turn_memory.log failed: {}", type(exc).__name__)
            return None

    def _trim(self) -> None:
        count = self._conn.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
        while count > self._max:
            self._conn.execute(
                "DELETE FROM turns WHERE id = (SELECT id FROM turns ORDER BY id LIMIT 1)")
            count -= 1

    # ---- async summary (fire-and-forget) --------------------------------
    def schedule_summary(self, row_id: int | None, user_text: str, extractor) -> None:
        """Summarize the user's utterance with the idle 3B and attach it to the row."""
        if row_id is None or not user_text or extractor is None:
            return

        async def _run():
            try:
                summary = await extractor.summarize_for_memory(user_text)
                if summary:
                    self._conn.execute("UPDATE turns SET summary=? WHERE id=?",
                                       (summary, row_id))
                    self._conn.commit()
            except Exception as exc:
                logger.warning("turn_memory.summary failed: {}", type(exc).__name__)

        try:
            asyncio.get_running_loop().create_task(_run())
        except RuntimeError:
            pass

    def recent(self, limit: int = 10) -> list[dict]:
        try:
            rows = self._conn.execute(
                "SELECT ts, run, turn, route, tool, outcome, duration_s, summary "
                "FROM turns ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
            keys = ("ts", "run", "turn", "route", "tool", "outcome", "duration_s", "summary")
            return [dict(zip(keys, r)) for r in rows]
        except Exception:
            return []

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass
