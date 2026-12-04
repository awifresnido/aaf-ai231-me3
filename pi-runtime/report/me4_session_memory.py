"""Persistent, evidence-scoped conversational turns for ME4 document QA."""
from contextlib import closing
import json
import re
from uuid import uuid4


REFERENCE = re.compile(r"\b(?:that|those|it|its|they|their|this|the previous)\b", re.I)
CITATION_REQUEST = re.compile(
    r"(?:what|which) (?:page|row|slide|source)s? "
    r"(?:did you (?:find|get|read|see)\b.*|(?:was|is|were) (?:that|it|those|the answer)\b.*)"
    r"|(?:cite|show)(?: me)? (?:your |the )?(?:previous )?(?:sources?|citations?)\b.*", re.I)


class SessionMemory:
    def __init__(self, runner):
        self.runner = runner
        with closing(runner.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS qa_epochs (
                    session TEXT PRIMARY KEY, epoch INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS qa_turns (
                    seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, session TEXT NOT NULL,
                    scope TEXT NOT NULL, epoch INTEGER NOT NULL, question TEXT NOT NULL,
                    answer TEXT NOT NULL, sources TEXT NOT NULL, recorded_at TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS qa_turn_scope ON qa_turns(session,scope,epoch,seq);
                CREATE VIRTUAL TABLE IF NOT EXISTS qa_turn_search USING fts5(question,answer);
                CREATE TRIGGER IF NOT EXISTS qa_turn_search_insert AFTER INSERT ON qa_turns BEGIN
                    INSERT INTO qa_turn_search(rowid,question,answer)
                    VALUES(new.seq,new.question,new.answer);
                END;
            """)

    @staticmethod
    def reset_context(db, session):
        db.execute("""INSERT INTO qa_epochs VALUES (?,1) ON CONFLICT(session)
                      DO UPDATE SET epoch=epoch+1""", (session,))

    def context(self, session, scope, question):
        with closing(self.runner.connect()) as db:
            row = db.execute("SELECT epoch FROM qa_epochs WHERE session=?", (session,)).fetchone()
            epoch = row["epoch"] if row else 0
            rows = db.execute("""SELECT question,answer,sources FROM qa_turns
                WHERE session=? AND scope=? AND epoch=? ORDER BY seq DESC LIMIT 4""",
                              (session, scope, epoch)).fetchall()
            terms = list(dict.fromkeys(re.findall(r"[^\W_]{4,}", question.casefold())))[:12]
            older = None
            if len(rows) == 4 and terms and REFERENCE.search(question):
                query = " OR ".join(f'"{term}"' for term in terms)
                older = db.execute("""SELECT t.question FROM qa_turn_search
                    JOIN qa_turns t ON t.seq=qa_turn_search.rowid
                    WHERE qa_turn_search MATCH ? AND t.session=? AND t.scope=? AND t.epoch=?
                    AND t.seq < (SELECT seq FROM qa_turns WHERE session=? AND scope=? AND epoch=?
                                 ORDER BY seq DESC LIMIT 1 OFFSET 3)
                    ORDER BY rank LIMIT 1""", (query, session, scope, epoch, session, scope, epoch)).fetchone()
        history = [dict(row, sources=json.loads(row["sources"])) for row in reversed(rows)]
        return epoch, history, older["question"] if older else None

    def record(self, session, scope, epoch, question, answer, sources):
        turn = uuid4().hex
        with self.runner.transaction() as db:
            db.execute("""INSERT INTO qa_turns(id,session,scope,epoch,question,answer,sources)
                          VALUES(?,?,?,?,?,?,?)""",
                       (turn, session, scope, epoch, question, answer, json.dumps(sources)))
        return turn
