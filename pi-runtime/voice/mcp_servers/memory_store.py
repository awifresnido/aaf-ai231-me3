"""Persistent memory store for the ME4 memory layer.

sqlite FTS5-backed fact store: remember / recall / forget with dedupe and an
optional capacity cap. No external dependencies. Kept separate from the MCP
transport so it can be unit-tested standalone (tests/test_memory_store.py).
"""
from __future__ import annotations

import sqlite3
import time

MAX_FACTS = 500

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fact TEXT NOT NULL,
  category TEXT DEFAULT 'general',
  created_ms REAL,
  source TEXT DEFAULT 'voice'
);
CREATE VIRTUAL TABLE IF NOT EXISTS facts_fts USING fts5(
  fact, category, content='facts', content_rowid='id'
);
CREATE TRIGGER IF NOT EXISTS facts_ai AFTER INSERT ON facts BEGIN
  INSERT INTO facts_fts(rowid, fact, category) VALUES (new.id, new.fact, new.category);
END;
CREATE TRIGGER IF NOT EXISTS facts_ad AFTER DELETE ON facts BEGIN
  INSERT INTO facts_fts(facts_fts, rowid, fact, category)
  VALUES ('delete', old.id, old.fact, old.category);
END;
"""


def _fts_safe(query: str) -> str:
    """Quote each whitespace token; FTS treats them as implicit ANDs."""
    return " ".join('"' + tok.replace('"', '""') + '"' for tok in (query or "").split())


class MemoryStore:
    def __init__(self, path: str, max_facts: int = MAX_FACTS):
        self._path = path
        self._max = max_facts
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def remember(self, fact: str, category: str = "general", source: str = "voice") -> int:
        """Insert a fact. Dedupes exact matches; evicts oldest beyond the cap.

        Returns the row id of the stored fact (existing id if deduped).
        """
        fact = (fact or "").strip()
        if not fact:
            raise ValueError("empty fact")

        existing = self._conn.execute(
            "SELECT id FROM facts WHERE fact = ?", (fact,)).fetchone()
        if existing:
            return existing[0]

        cur = self._conn.execute(
            "INSERT INTO facts(fact, category, created_ms, source) VALUES (?,?,?,?)",
            (fact, (category or "general").strip() or "general", time.time() * 1000, source))

        count = self._conn.execute("SELECT COUNT(*) FROM facts").fetchone()[0]
        while count > self._max:
            self._conn.execute(
                "DELETE FROM facts WHERE id = (SELECT id FROM facts ORDER BY id LIMIT 1)")
            count -= 1

        self._conn.commit()
        return cur.lastrowid

    def recall(self, query: str, limit: int = 5) -> list[dict]:
        """FTS search; user query is always treated as a quoted phrase."""
        try:
            rows = self._conn.execute(
                "SELECT f.id, f.fact, f.category, f.created_ms FROM facts f "
                "JOIN facts_fts t ON f.id = t.rowid WHERE facts_fts MATCH ? "
                "ORDER BY f.created_ms DESC LIMIT ?",
                (_fts_safe(query), int(limit))).fetchall()
        except sqlite3.OperationalError:
            return []
        return [{"id": r[0], "fact": r[1], "category": r[2]} for r in rows]

    def forget(self, query: str) -> bool:
        """Delete the single most relevant fact matching the query."""
        try:
            row = self._conn.execute(
                "SELECT f.id FROM facts f JOIN facts_fts t ON f.id = t.rowid "
                "WHERE facts_fts MATCH ? ORDER BY f.created_ms ASC LIMIT 1",
                (_fts_safe(query),)).fetchone()
        except sqlite3.OperationalError:
            return False
        if not row:
            return False
        self._conn.execute("DELETE FROM facts WHERE id = ?", (row[0],))
        self._conn.commit()
        return True

    def close(self) -> None:
        self._conn.close()
