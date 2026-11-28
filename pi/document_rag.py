"""Shared, page-level document index for benchmark and voice QA."""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from time import perf_counter, thread_time

from document_intake import read_pages


def database(timing=None):
    started = perf_counter()
    path = Path(os.getenv("ME4_DOCUMENT_DB", "~/voice-agent-tools/documents.db")).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path_ready = perf_counter()
    db = sqlite3.connect(path, timeout=5)
    opened = perf_counter()
    try:
        db.execute("PRAGMA journal_mode=WAL")
        wal_ready = perf_counter()
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS document_pages USING fts5(
            collection UNINDEXED, page_id UNINDEXED, markdown, image_path UNINDEXED,
            tokenize='porter unicode61'
        )""")
    except BaseException:
        db.close()
        raise
    if timing is not None:
        timing.update(
            path_ms=round((path_ready - started) * 1000, 2),
            connect_ms=round((opened - path_ready) * 1000, 2),
            wal_ms=round((wal_ready - opened) * 1000, 2),
            schema_ms=round((perf_counter() - wal_ready) * 1000, 2),
        )
    return db


def ingest(collection, directory):
    mixed = os.getenv("ME4_MIXED_INTAKE") == "1"
    evidence_directory = os.getenv("ME4_EVIDENCE_DIR")
    evidence_root = Path(evidence_directory).expanduser().resolve() if evidence_directory else None
    pages = read_pages(directory, mixed, evidence_root)
    if not pages:
        raise ValueError("No supported document pages found")
    if os.getenv("ME4_ARTIFACT_URL") and directory.is_dir():
        manifest = directory / "artifacts.json"
        if manifest.is_file():
            for page_id, artifact in json.loads(manifest.read_text()).items():
                if page_id not in pages or not re.fullmatch(r"[0-9a-f]{64}\.png", artifact):
                    raise ValueError("Invalid page artifact manifest")
                pages[page_id][1] = f"artifact:{artifact}"
    titles = {}
    if os.getenv("ME4_DOCUMENT_TITLES") == "1" and directory.is_dir():
        manifest = directory / "titles.json"
        if manifest.is_file():
            titles = json.loads(manifest.read_text(encoding="utf-8"))
            for page_id, entry in titles.items():
                if (page_id not in pages or not isinstance(entry.get("title"), str)
                        or not entry["title"].strip() or entry["title"] not in " ".join(pages[page_id][0].split())
                        or not isinstance(entry.get("aliases"), list)
                        or not all(isinstance(alias, str) and alias.strip() for alias in entry["aliases"])):
                    raise ValueError("Invalid document title manifest")
    with closing(database()) as db, db:
        if os.getenv("ME4_DOCUMENT_TITLES") == "1":
            db.execute("""CREATE TABLE IF NOT EXISTS document_titles (
                collection TEXT, page_id TEXT, title TEXT, aliases TEXT,
                PRIMARY KEY (collection, page_id)
            )""")
            db.execute("DELETE FROM document_titles WHERE collection = ?", (collection,))
            db.executemany(
                "INSERT INTO document_titles VALUES (?, ?, ?, ?)",
                ((collection, page_id, entry["title"], json.dumps(entry["aliases"]))
                 for page_id, entry in titles.items()),
            )
        db.execute("DELETE FROM document_pages WHERE collection = ?", (collection,))
        db.executemany(
            "INSERT INTO document_pages VALUES (?, ?, ?, ?)",
            ((collection, page_id, *page) for page_id, page in pages.items()),
        )
    return len(pages)


TITLE_QUESTION = re.compile(
    r"(?:what is|whats|tell me|give me) (?:the )?title(?: of (?:the )?(?P<document>[^?!.]+))?[?!. ]*$",
    re.IGNORECASE,
)


def find_document_title(collection, question):
    if os.getenv("ME4_DOCUMENT_TITLES") != "1":
        return None
    normalized = re.sub(r"['’]", "", question.casefold())
    match = TITLE_QUESTION.search(normalized)
    if not match:
        return None
    document = (match["document"] or "").strip()
    with closing(database()) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'document_titles'"
        ).fetchone():
            return None
        titles = db.execute(
            "SELECT page_id, title, aliases FROM document_titles WHERE collection = ?",
            (collection,),
        ).fetchall()
    matches = [(page_id, title) for page_id, title, aliases in titles
               if not document or document in [alias.casefold() for alias in json.loads(aliases)]]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        return None, "Which document do you mean?"
    return None


def search_documents(collection, question, k=10, *, timing=None):
    started = perf_counter()
    cpu_started = thread_time()
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", question.lower())))[:64]
    if not terms or k <= 0:
        return []
    query = " OR ".join(f'"{term}"' for term in terms)
    prepared = perf_counter()
    with closing(database(timing)) as db:
        query_started = perf_counter()
        rows = db.execute(
            """SELECT page_id, markdown, image_path FROM document_pages
               WHERE document_pages MATCH ? AND collection = ?
               ORDER BY bm25(document_pages), page_id LIMIT ?""",
            (query, collection, min(k, 100)),
        ).fetchall()
        query_finished = perf_counter()
    if timing is not None:
        timing.update(
            prepare_ms=round((prepared - started) * 1000, 2),
            query_ms=round((query_finished - query_started) * 1000, 2),
            close_ms=round((perf_counter() - query_finished) * 1000, 2),
            thread_cpu_ms=round((thread_time() - cpu_started) * 1000, 2),
        )
    return [dict(page_id=page, markdown=text, image_path=image) for page, text, image in rows]

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection")
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(f"Indexed {ingest(args.collection, args.source)} pages")
