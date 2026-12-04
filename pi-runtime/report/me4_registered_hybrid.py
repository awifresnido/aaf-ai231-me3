"""Opt-in retrieval comparison for registered SQLite corpora."""

import array
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
import sys
from time import perf_counter

from benchmark_ai221 import fuse_rankings, unit
from me4_bundle import embeddings
from me4_reviewer_jobs import index_path
from me4_splade import rank_pages


MODES = {
    "A": (("bm25", .5), ("lightrag-naive", .5)),
    "B": (("bm25", 1),),
    "C": (("bm25", 1 / 3), ("splade", 1 / 3), ("lightrag-naive", 1 / 3)),
    "D": (("bm25", .5), ("splade", .5)),
}


def corpus_db(kind, location):
    if kind == "pilot":
        return location, ("SELECT 'AI221 acid-plant report, ' || page_id, markdown "
                          "FROM document_pages WHERE collection='ai221-enriched'")
    if kind == "finals":
        return index_path(location), "SELECT citation,text FROM pages"
    raise ValueError("Hybrid comparison is available for AI221 enriched and AI222 Finals")


@lru_cache(maxsize=4)
def documents(path, stamp, sql):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        return {citation: text for citation, text in db.execute(sql) if text and text.strip()}


@lru_cache(maxsize=4)
def chunk_vectors(path, stamp):
    index = json.loads(path.read_text(encoding="utf-8"))
    dimension = index["embedding_dim"]
    matrix = array.array("f", base64.b64decode(index["matrix"], validate=True))
    if sys.byteorder != "little":
        matrix.byteswap()
    if dimension != 1536 or len(matrix) != len(index["data"]) * dimension:
        raise ValueError("Unexpected LightRAG chunk index format")
    return [(entry["file_path"], unit(matrix[i:i+dimension]))
            for entry, i in zip(index["data"], range(0, len(matrix), dimension), strict=True)]


def lightrag_rank(kind, docs, question):
    configured = os.getenv(f"ME4_HYBRID_{kind.upper()}_CHUNKS")
    if not configured or not (path := Path(configured)).is_file():
        raise ValueError(f"LightRAG chunk index unavailable for {kind}")
    chunks = chunk_vectors(path, path.stat().st_mtime_ns)
    if kind == "pilot":
        chunks = [("AI221 acid-plant report, " + key, vector) for key, vector in chunks]
    if {key for key, _ in chunks} != set(docs):
        raise ValueError(f"LightRAG chunk index does not cover the selected {kind} corpus")
    query = unit(embeddings([question], timeout=8)[0])
    scores = sorted(((sum(a*b for a, b in zip(query, vector, strict=True)), key)
                     for key, vector in chunks), key=lambda pair: (-pair[0], pair[1]))
    return list(dict.fromkeys(key for score, key in scores[:10] if score >= .2))


def retrieve(registry, kind, location, question, mode):
    started = perf_counter()
    lexical = registry.hits(question, kind, location)
    rank = {"bm25": list(dict.fromkeys(row["citation"] for row in lexical))}
    if mode == "B":
        return lexical, {"config": mode, "branches": rank, "fused": rank["bm25"],
                         "retrieval_ms": round((perf_counter() - started) * 1000, 1)}
    db, sql = corpus_db(kind, location)
    docs = documents(db, db.stat().st_mtime_ns, sql)
    if mode == "C":
        with ThreadPoolExecutor(max_workers=2) as pool:
            sparse = pool.submit(rank_pages, kind, docs, question)
            dense = pool.submit(lightrag_rank, kind, docs, question)
            rank["splade"] = sparse.result()
            rank["lightrag-naive"] = dense.result()
    elif mode == "D":
        rank["splade"] = rank_pages(kind, docs, question)
    else:
        rank["lightrag-naive"] = lightrag_rank(kind, docs, question)
    fused = fuse_rankings((rank[branch], weight) for branch, weight in MODES[mode])[:6]
    trace = {"config": mode, "branches": rank, "fused": fused,
             "retrieval_ms": round((perf_counter() - started) * 1000, 1)}
    return [{"id": f"S{i}", "citation": key, "kind": "pdf_page", "excerpt": docs[key][:2200]}
            for i, key in enumerate(fused, 1)], trace


def build_finals_chunks(source_hash, output):
    """Build a LightRAG-compatible chunk vector snapshot, one chunk per cited slide."""
    path, sql = corpus_db("finals", source_hash)
    docs = sorted(documents(path, path.stat().st_mtime_ns, sql).items())
    matrix = array.array("f")
    for offset in range(0, len(docs), 24):
        vectors = embeddings([text for _, text in docs[offset:offset+24]])
        for vector in vectors:
            if len(vector) != 1536:
                raise ValueError("Unexpected embedding dimension")
            matrix.extend(vector)
    if sys.byteorder != "little":
        matrix.byteswap()
    payload = {"embedding_dim": 1536, "data": [{"file_path": cite} for cite, _ in docs],
               "matrix": base64.b64encode(matrix.tobytes()).decode("ascii")}
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream)
