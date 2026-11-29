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
    docmeta = {}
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
        meta_manifest = directory / "docmeta.json"
        if meta_manifest.is_file():
            docmeta = json.loads(meta_manifest.read_text(encoding="utf-8"))
            validate_document_metadata(docmeta, pages)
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
            db.execute("""CREATE TABLE IF NOT EXISTS document_meta (
                collection TEXT, name TEXT, data TEXT,
                PRIMARY KEY (collection, name)
            )""")
            db.execute("DELETE FROM document_meta WHERE collection = ?", (collection,))
            db.executemany(
                "INSERT INTO document_meta VALUES (?, ?, ?)",
                ((collection, name, json.dumps(entry, ensure_ascii=False))
                 for name, entry in docmeta.get("documents", {}).items()),
            )
        db.execute("DELETE FROM document_pages WHERE collection = ?", (collection,))
        db.executemany(
            "INSERT INTO document_pages VALUES (?, ?, ?, ?)",
            ((collection, page_id, *page) for page_id, page in pages.items()),
        )
    return len(pages)


def validate_document_metadata(docmeta, pages):
    """Reject a manifest that is not backed by verified page structure."""
    if not isinstance(docmeta, dict) or not isinstance(docmeta.get("documents"), dict):
        raise ValueError("Invalid document metadata manifest")
    for name, entry in docmeta["documents"].items():
        if not isinstance(entry, dict):
            raise ValueError("Invalid document metadata entry")
        title_pages = entry.get("title_pages", [])
        if not all(p in pages for p in title_pages):
            raise ValueError(f"Document metadata title page not in collection: {name}")
        author_pages = entry.get("author_pages", [])
        if not all(p in pages for p in author_pages):
            raise ValueError(f"Document metadata author page not in collection: {name}")
        toc = entry.get("toc") or {}
        if toc and not all(p in pages for p in toc.get("source_pages", [])):
            raise ValueError(f"Document metadata ToC page not in collection: {name}")
        if not isinstance(entry.get("pdf_page_count"), int) or entry["pdf_page_count"] <= 0:
            raise ValueError("Invalid pdf_page_count")
        for model in entry.get("models", []):
            if model.get("page") not in pages:
                raise ValueError(f"Model source page not in collection: {model}")


def load_document_meta(collection):
    """Return the document metadata mapping for a collection (empty when absent)."""
    with closing(database()) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'document_meta'"
        ).fetchone():
            return {}
        rows = db.execute(
            "SELECT name, data FROM document_meta WHERE collection = ?", (collection,),
        ).fetchall()
    return {name: json.loads(data) for name, data in rows}


DOCUMENT = re.compile(
    r"\b(?P<document>graphical abstract|abstract|ai221 report|report|paper|study)\b", re.IGNORECASE)


def resolve_document(question, docmeta):
    """Match explicit document references in a question against manifest aliases.

    Returns (document_name, explicit) where explicit is True when the question
    names a specific document that no other manifest document also claims.
    """
    if not docmeta:
        return None, False
    doc_matches = []
    for match in DOCUMENT.finditer(question):
        token = match["document"].casefold()
        named = [name for name, entry in docmeta.items()
                 if token in [a.casefold() for a in entry.get("aliases", [])]]
        if len(named) == 1:
            doc_matches.append(named[0])
        elif len(named) > 1:
            # ambiguous across documents ("abstract" style alias overlap)
            return None, False
    if not doc_matches:
        if len(docmeta) == 1:
            return next(iter(docmeta)), False
        return None, False
    if len(set(doc_matches)) > 1:
        return None, False
    return doc_matches[0], True


NUMBER_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
                "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
                "ten": "10"}

def find_document_metadata_answer(collection, question):
    """Answer document-identity questions from intake-verified metadata.

    Returns None when the question is not a metadata question, or
    (answer_text, source_pages, kind) where kind identifies the lookup type.
    source_pages may be [] for file-level facts (e.g. PDF page count).
    """
    if os.getenv("ME4_DOCUMENT_TITLES") != "1":
        return None
    normalized = re.sub(r"['']", "", question.casefold())
    normalized = re.sub(r"\b(one|two|three|four|five|six|seven|eight|nine|zero)\b",
                        lambda m: NUMBER_WORDS[m[0]], normalized)
    docmeta = load_document_meta(collection)
    if not docmeta:
        return None
    # "On what page did you find that?" probes the PREVIOUS answer's evidence;
    # the metadata path has no page provenance for it — defer to BM25/voice state.
    if re.search(r"\b(?:what|which) page\b", normalized) and re.search(r"\b(?:find|found|did you|did that|source)\b", normalized):
        return None
    document, explicit = resolve_document(question, docmeta)
    if document is None:
        metadata_topic = re.search(
            r"\b(?:section|chapter|author|page count|how many pages|model [ab0-9]+)\b", normalized)
        if not metadata_topic:
            return None
        # No document named: choose the single document that carries the
        # matching metadata (ToC for sections/models, authors for author
        # questions); ask which document when more than one qualifies.
        candidates = [name for name, entry in docmeta.items()
                      if (entry.get("toc", {}).get("entries")
                          if re.search(r"\b(?:section|chapter|model [ab0-9]+)\b", normalized)
                          else entry.get("authors"))]
        if len(candidates) == 1:
            document = candidates[0]
        else:
            return "Which document do you mean?", [], "clarify"
    entry = docmeta.get(document) if document else None
    if entry is None:
        return None
    sources = entry.get("author_pages") or entry.get("title_pages") or []

    # author
    if re.search(r"\bwho (?:is|are|wrote) (?:the )?(?:author|authors)(?: of (?:the )?(?:report|paper|study|document|graphical abstract|abstract))?\b", normalized) \
       or re.search(r"\bwho is (?:the )?(?:author|author of)\b", normalized):
        authors = entry.get("authors") or []
        if not authors:
            return None
        return (f"{', '.join(authors)}", entry.get("author_pages", []), "author")

    # PDF page count (file metadata, no page citation)
    if re.search(r"\bhow many pages\b", normalized) \
       or re.search(r"\bpage count\b", normalized) \
       or re.search(r"\bnumber of pages\b", normalized):
        count = entry.get("pdf_page_count")
        if count is None:
            return "I don't know", [], "page_count"
        return (f"The PDF has {count} pages.", [], "page_count")

    # section number -> name, and name -> number
    num = re.search(r"\bwhat(?:'s| is) section(?: number)?\s*([0-9]+)\b", normalized)
    if num:
        wanted = num[1]
        for item in (entry.get("toc", {}).get("entries") or []) + (entry.get("toc", {}).get("subsections") or []):
            if item["number"] == wanted:
                return (f"Section {wanted} is {item['name']}.",
                        entry.get("toc", {}).get("source_pages", []), "toc")
        return "I don't know", [], "toc"
    m = re.search(r"\bwhich section(?: number)? is ([^?!.]+)", normalized)
    if m:
        wanted = re.sub(r"\s+", " ", m[1]).strip()
        if wanted.startswith("the "):
            wanted = wanted[4:]
        for item in (entry.get("toc", {}).get("entries") or []) + (entry.get("toc", {}).get("subsections") or []):
            if item["name"].casefold() == wanted.casefold() or wanted.casefold() in item["name"].casefold():
                return (f"{item['name']} is section {item['number']}.",
                        entry.get("toc", {}).get("source_pages", []), "toc")
        return None

    # model aliases
    m = re.search(r"\bwhat(?:'s| is) model ([ab0-9]+)\b", normalized)
    if m:
        wanted = m[1].upper()
        for model in entry.get("models", []):
            if model["alias"].upper() == f"MODEL {wanted}":
                return (f"Model {wanted} is {model['name']}.", [model["page"]], "model")
        return None
    return None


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


FIGURE_QUERY = re.compile(r"\b(?P<kind>figure|table|fig\.?)\s+(?P<num>\d+)", re.IGNORECASE)


def figure_evidence_pages(collection, question, timing=None):
    """Pages whose markdown names the figure/table asked about (ME4_FIGURE_RECALL).

    BM25 ranks pages by term frequency, so a page containing "Figure 2." can
    sit outside the top-10 for a figure question. When the question names a
    figure or table, scan the collection for the exact caption prefix and
    return those pages so the answer path can promote them into evidence.
    """
    started = perf_counter()
    match = FIGURE_QUERY.search(question)
    if not match or os.getenv("ME4_FIGURE_RECALL") != "1":
        return []
    needle = re.compile(
        rf"\b{match.group('kind')}\.?\s+{match.group('num')}\s*[\.:]", re.IGNORECASE)
    with closing(database(timing)) as db:
        rows = db.execute(
            """SELECT page_id, markdown, image_path FROM document_pages
               WHERE collection = ? AND document_pages MATCH ?""",
            (collection, f'"{match.group('kind')}" OR "{match.group('num')}"'),
        ).fetchall()
    pages = [
        dict(page_id=page, markdown=text, image_path=image)
        for page, text, image in rows if needle.search(text or "")
    ]
    if timing is not None:
        timing["figure_recall_ms"] = round((perf_counter() - started) * 1000, 2)
    return pages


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
