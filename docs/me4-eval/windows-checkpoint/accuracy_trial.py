"""Compare AI221 evidence policies without touching the running adapter."""

import argparse
import json
import math
import re
import sqlite3
from pathlib import Path
from time import perf_counter


def bm25(db, question, limit, phrase=False):
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", question.lower())))[:64]
    if not terms:
        return []
    query = '"' + question + '"' if phrase else " OR ".join(f'"{term}"' for term in terms)
    return [row[0] for row in db.execute(
        "SELECT id FROM pages WHERE pages MATCH ? ORDER BY bm25(pages), id LIMIT ?",
        (query, limit),
    )]


def fuse(lexical, semantic):
    scores = {}
    for ranking in (lexical, semantic):
        for rank, page in enumerate(dict.fromkeys(ranking), 61):
            scores[page] = scores.get(page, 0) + 1 / rank
    return sorted(scores, key=lambda page: (-scores[page], page))


def preserve_exact_hits(db, question, lexical, ranking):
    hits = []
    phrases = re.findall(r'["“]([^"”]+)["”]', question)
    for phrase in phrases:
        if len(re.findall(r"[^\W_]+", phrase)) < 2:
            continue
        matches = bm25(db, phrase, 2, phrase=True)
        if len(matches) == 1 and matches[0] in lexical[:5]:
            hits.extend(matches)
    return list(dict.fromkeys(hits + ranking))


def evidence(question, ranking, pages, targeted_images=False):
    caption = re.search(r"\b(figure|fig\.?|table)\s+(\d+)\b", question, re.I)
    explicit = re.search(r"\bpage\s+(\d+)\b", question, re.I)
    captions = []
    if caption:
        kind = "fig(?:ure)?\\.?" if caption[1].lower().startswith("fig") else "table"
        pattern = re.compile(rf"\b{kind}\s+{caption[2]}\s*[.:]", re.I)
        captions = [page for page, text in pages.items() if pattern.search(text)]
    specified = f"report-{int(explicit[1]):02d}" if explicit else None
    if targeted_images and specified in captions:
        captions = [specified] + [page for page in captions if page != specified]
    extra = [page for page in captions if page not in ranking[:5]]
    text_pages = (extra + ranking)[:5]
    image_priority = []
    if targeted_images:
        if specified in text_pages:
            image_priority.append(specified)
        image_priority.extend(page for page in captions if page in text_pages)
    return text_pages, list(dict.fromkeys(image_priority + text_pages))[:2]


def resolve_followup(question, previous_collection, current_collection, previous_source, title):
    if (previous_collection != current_collection or not previous_source or not title
            or not re.fullmatch(r"\s*(?:what|which) page(?: is (?:that|it) on)?[?.!\s]*", question, re.I)):
        return None
    return {"answer": f"The title is on {previous_source}.", "cited": [previous_source]}


def score(rows, field, cutoff):
    labeled = [row for row in rows if row["gold"]]
    recall, ndcg, complete = [], [], 0
    for row in labeled:
        gold = set(row["gold"])
        ranked = row[field][:cutoff]
        matches = len(gold.intersection(ranked))
        recall.append(matches / len(gold))
        complete += matches == len(gold)
        dcg = sum(1 / math.log2(rank + 2) for rank, page in enumerate(ranked) if page in gold)
        ideal = sum(1 / math.log2(rank + 2) for rank in range(min(cutoff, len(gold))))
        ndcg.append(dcg / ideal)
    return {"recall": round(sum(recall) / len(labeled), 3),
            "ndcg": round(sum(ndcg) / len(labeled), 3),
            "all_evidence": complete, "labeled": len(labeled)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path)
    parser.add_argument("cases", type=Path)
    parser.add_argument("rankings", type=Path)
    args = parser.parse_args()
    pages = {path.stem: path.read_text(encoding="utf-8")
             for path in sorted(args.pages.glob("*.md"))}
    assert len(pages) == 42, "Expected Hermes's 42-page corpus"
    snapshots = {}
    for line in args.rankings.read_text().splitlines():
        row = json.loads(line)
        snapshots[row["case"], row["config"]] = row
    db = sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE pages USING fts5(id UNINDEXED, markdown, tokenize='porter unicode61')")
    db.executemany("INSERT INTO pages VALUES (?, ?)", pages.items())
    rows = []
    for case in json.loads(args.cases.read_text()):
        question = case["question"]
        initial = snapshots[case["id"], "bm25"]["pages"]
        semantic = snapshots[case["id"], "naive"]
        started = perf_counter()
        deep = bm25(db, question, 25)
        hybrid = fuse(initial, semantic.get("pages", []))
        # Retain the original adapter's short circuit for known title queries.
        if initial == ["report-01"] and re.search(r"\btitle\b", question, re.I):
            deep = initial
            hybrid = initial
        improved = preserve_exact_hits(db, question, deep, fuse(deep, semantic.get("pages", [])))
        candidate_ms = (perf_counter() - started) * 1000
        baseline_text, baseline_images = evidence(question, initial, pages)
        hybrid_text, hybrid_images = evidence(question, hybrid, pages)
        improved_text, improved_images = evidence(question, improved, pages, targeted_images=True)
        rows.append(dict(case=case["id"], gold=case["gold"], baseline=initial,
                         hybrid=hybrid, deep_bm25=deep, improved=improved,
                         baseline_text=baseline_text, baseline_images=baseline_images,
                         hybrid_text=hybrid_text, hybrid_images=hybrid_images,
                         improved_text=improved_text, improved_images=improved_images,
                         candidate_local_ms=round(candidate_ms, 3),
                         vector_branch_error=semantic.get("error")))
    # Verify that an identical, ambiguous follow-up only resolves within the prior corpus.
    followup_args = ("What page is that on?", "ai221-enriched")
    followup = resolve_followup(*followup_args, "ai221-enriched", "report-01", True)
    assert followup and followup["cited"] == ["report-01"]
    cross_corpus = resolve_followup(*followup_args, "ferry", "report-01", True)
    assert cross_corpus is None
    fresh = []
    for question, expected in [
        ('Where is the "operational mask" defined?', "report-10"),
        ('Where does the report describe "Model A"?', "report-12"),
        ("What does Fig. 2 on page 8 illustrate?", "report-08"),
    ]:
        lexical = bm25(db, question, 25)
        ranked = preserve_exact_hits(db, question, lexical, lexical)
        text, images = evidence(question, ranked, pages, targeted_images=True)
        fresh.append(dict(question=question, expected=expected, raw_top5=lexical[:5],
                          text=text, images=images))
    metrics = {field: {str(k): score(rows, field, k) for k in cutoffs}
               for field, cutoffs in {
                   "baseline": (2, 5, 10), "hybrid": (2, 5, 10),
                   "deep_bm25": (5, 10, 25), "improved": (2, 5, 10),
                   "baseline_text": (5,), "hybrid_text": (5,), "improved_text": (5,),
               }.items()}
    print(json.dumps(dict(metrics=metrics, rows=rows, fresh_lexical_checks=fresh,
                          followup=followup, cross_corpus_followup=cross_corpus), indent=2))


if __name__ == "__main__":
    main()
