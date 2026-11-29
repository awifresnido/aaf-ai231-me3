"""Fresh AI221 retrieval benchmark using the local corpus and local models."""

import argparse
import json
import math
import re
import statistics
import sqlite3
import time
import urllib.request
from pathlib import Path
from collections import Counter

from accuracy_trial import bm25, evidence, score


def embed(text, model):
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/embed",
        json.dumps({"model": model, "input": text}).encode(),
        {"Content-Type": "application/json"},
    )
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=300) as response:
        vectors = json.load(response)["embeddings"]
    return vectors, (time.perf_counter() - started) * 1000


def weighted_rank(lexical, semantic, weight):
    return fuse_rankings(((lexical, weight), (semantic, 1 - weight)))


def fuse_rankings(weighted_page_lists):
    scores = {}
    for pages, factor in weighted_page_lists:
        for rank, page in enumerate(pages, 61):
            scores[page] = scores.get(page, 0) + factor / rank
    return sorted(scores, key=lambda page: (-scores[page], page))


def unit(vector):
    magnitude = math.sqrt(sum(value * value for value in vector))
    return [value / magnitude for value in vector]


def lexical_vector_rank(pages, question):
    def terms(text):
        words = re.findall(r"[^\W_]+", text.casefold())
        return Counter(words + [f"{a} {b}" for a, b in zip(words, words[1:])])

    indexed = {page: terms(text) for page, text in pages.items()}
    frequencies = Counter(word for counts in indexed.values() for word in counts)

    def weights(counts):
        return {word: (1 + math.log(count)) * (1 + math.log(len(pages) / frequency))
                for word, count in counts.items() if (frequency := frequencies[word])}

    query = weights(terms(question))
    scores = {}
    for page, counts in indexed.items():
        vector = weights(counts)
        similarity = sum(weight * vector.get(word, 0) for word, weight in query.items())
        if similarity:
            scores[page] = similarity / math.sqrt(sum(weight ** 2 for weight in vector.values()))
    return sorted(scores, key=lambda page: (-scores[page], page))[:10]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("pages", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--tfidf", action="store_true")
    args = parser.parse_args()
    cases = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    pages = {path.stem: path.read_text(encoding="utf-8")
             for path in sorted(args.pages.glob("*.md"))}
    assert cases and len({case["id"] for case in cases}) == len(cases), "Expected unique case IDs"
    assert len(pages) == 42, "Expected the 42-page AI221 corpus"
    assert all(set(case["gold"]).issubset(pages) for case in cases), "Unknown gold page ID"
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE pages USING fts5(id UNINDEXED, markdown, tokenize='porter unicode61')")
    db.executemany("INSERT INTO pages VALUES (?, ?)", pages.items())
    index_ms = None
    vectors = {}
    if args.model:
        matrix, index_ms = embed(list(pages.values()), args.model)
        vectors = {page: unit(vector) for page, vector in zip(pages, matrix, strict=True)}
    rows = []
    diagnostics = []
    for case in cases:
        if case.get("history"):
            diagnostics.append({"case": case["id"], "status": "requires conversation replay"})
            continue
        question = case["question"]
        start = time.perf_counter()
        lexical = bm25(db, question, 25)
        lexical_ms = (time.perf_counter() - start) * 1000
        rankings = {"bm25": lexical[:10], "bm25_depth25": lexical}
        vector_ms = None
        if vectors or args.tfidf:
            vector_label = "local_vector" if vectors else "tfidf"
            if vectors:
                matrix, vector_ms = embed(question, args.model)
                query = unit(matrix[0])
                vector_rank = sorted(vectors, key=lambda page:
                                     (-sum(a * b for a, b in zip(vectors[page], query)), page))[:10]
            else:
                vector_rank = lexical_vector_rank(pages, question)
            rankings[vector_label] = vector_rank
            for weight in (.25, .50, .75):
                rankings[f"bm25_{vector_label}_{int(weight * 100)}"] = weighted_rank(
                    lexical[:10], vector_rank, weight)[:10]
            rankings[f"bm25_depth25_{vector_label}_50"] = weighted_rank(lexical, vector_rank, .5)[:10]
        for config, ranking in rankings.items():
            text, images = evidence(question, ranking, pages, targeted_images=True)
            rows.append(dict(case=case["id"], split=case["split"], capability=case["capability"],
                             gold=case["gold"], config=config, ranked=ranking,
                             text=text, images=images, lexical_ms=lexical_ms, vector_ms=vector_ms))
    summaries = {}
    for config in dict.fromkeys(row["config"] for row in rows):
        group = [row for row in rows if row["config"] == config]
        summaries[config] = {}
        for split in ("all", "development", "holdout"):
            selected = [row for row in group if split == "all" or row["split"] == split]
            summaries[config][split] = {
                **{f"ranked_at_{k}": score(selected, "ranked", k) for k in (2, 5, 10)},
                "text_at_5": score(selected, "text", 5),
            }
        if config == "bm25_depth25":
            summaries[config]["all"]["ranked_at_25"] = score(group, "ranked", 25)
    vector_times = [row["vector_ms"] for row in rows if row["config"] == "local_vector"]
    print(json.dumps(dict(summaries=summaries, diagnostics=diagnostics, rows=rows,
                          local_index_ms=index_ms, embedding_model=args.model,
                          query_embedding_median_ms=statistics.median(vector_times)
                          if vector_times else None), indent=2))


if __name__ == "__main__":
    main()
