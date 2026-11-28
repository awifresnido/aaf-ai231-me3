"""Shared, page-level document index for benchmark and voice QA."""
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3

from document_intake import read_pages


def database():
    path = Path(os.getenv("ME4_DOCUMENT_DB", "~/voice-agent-tools/documents.db")).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS document_pages USING fts5(
        collection UNINDEXED, page_id UNINDEXED, markdown, image_path UNINDEXED,
        tokenize='porter unicode61'
    )""")
    return db


def ingest(collection, directory):
    mixed = os.getenv("ME4_MIXED_INTAKE") == "1"
    pages = read_pages(directory, mixed)
    if not pages:
        raise ValueError("No supported document pages found")
    with closing(database()) as db, db:
        db.execute("DELETE FROM document_pages WHERE collection = ?", (collection,))
        db.executemany(
            "INSERT INTO document_pages VALUES (?, ?, ?, ?)",
            ((collection, page_id, *page) for page_id, page in pages.items()),
        )
    return len(pages)


def search_documents(collection, question, k=10):
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", question.lower())))[:64]
    if not terms or k <= 0:
        return []
    query = " OR ".join(f'"{term}"' for term in terms)
    with closing(database()) as db:
        rows = db.execute(
            """SELECT page_id, markdown, image_path FROM document_pages
               WHERE document_pages MATCH ? AND collection = ?
               ORDER BY bm25(document_pages), page_id LIMIT ?""",
            (query, collection, min(k, 100)),
        ).fetchall()
    return [dict(page_id=page, markdown=text, image_path=image) for page, text, image in rows]

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("collection")
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    print(f"Indexed {ingest(args.collection, args.source)} pages")
