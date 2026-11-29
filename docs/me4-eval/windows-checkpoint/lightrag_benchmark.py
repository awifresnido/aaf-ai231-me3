"""Prepare Hermes-compatible cases and score a fresh LightRAG comparison."""

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

from accuracy_trial import evidence, score
from benchmark_ai221 import fuse_rankings, weighted_rank


CONFIGS = ("bm25", "bm25_multi_rrf", "bm25_rerank", "bm25_multi_rrf_rerank", "naive", "mix")
GRAPH_MODES = ("local", "global", "hybrid")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--rankings", type=Path)
    parser.add_argument("--pages", type=Path)
    parser.add_argument("--lexical-results", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    cases = {case["id"]: case for case in manifest if not case.get("history")}
    if not args.rankings:
        print(json.dumps([
            {field: case[field] for field in ("id", "question", "gold")}
            for case in cases.values()
        ], indent=2))
        return

    if not args.pages:
        parser.error("--pages is required when scoring rankings")
    pages = {path.stem: path.read_text(encoding="utf-8")
             for path in sorted(args.pages.glob("*.md"))}
    raw = defaultdict(dict)
    for line in args.rankings.read_text(encoding="utf-8-sig").splitlines():
        row = json.loads(line)
        case, config = row["case"], row["config"]
        if case not in cases or config not in (*CONFIGS, *GRAPH_MODES, "bm25_depth25"):
            parser.error(f"Unexpected case/config: {case}/{config}")
        if config in raw[case]:
            parser.error(f"Duplicate result: {case}/{config}")
        if ("gold" in row and set(row["gold"]) != set(cases[case]["gold"])) or (
                "gold" not in row and not row.get("error")):
            parser.error(f"Gold labels do not match the frozen manifest for {case}")
        if not set(row.get("pages", [])).issubset(pages):
            parser.error(f"Unknown page ID in {case}/{config}")
        raw[case][config] = row

    present = {config for rows in raw.values() for config in rows}
    expected = (*CONFIGS, *(config for config in ("bm25_depth25", *GRAPH_MODES) if config in present))
    missing = [(case, config) for case in cases for config in expected if config not in raw[case]]
    if missing:
        parser.error(f"Missing runs: {len(missing)}. First missing pair: {missing[0]}")

    lexical_hybrid = {}
    tfidf = {}
    if args.lexical_results:
        results = json.loads(args.lexical_results.read_text(encoding="utf-8-sig"))
        for row in results["rows"]:
            if row["config"] not in ("bm25_depth25_tfidf_50", "tfidf"):
                continue
            target = tfidf if row["config"] == "tfidf" else lexical_hybrid
            case_id = row["case"]
            if (case_id not in cases or case_id in target
                    or set(row["gold"]) != set(cases[case_id]["gold"])
                    or not set(row["ranked"]).issubset(pages)):
                parser.error(f"Invalid lexical hybrid result for {case_id}")
            target[case_id] = row["ranked"]
        if lexical_hybrid.keys() != cases.keys() or tfidf.keys() != cases.keys():
            parser.error("Lexical rankings and LightRAG must have identical case IDs")

    variants = defaultdict(list)
    for case_id, case in cases.items():
        configurations = raw[case_id]
        for config, row in configurations.items():
            variants[config].append(make_row(case, row.get("pages", []), pages,
                                             row.get("elapsed_ms"), row.get("error")))
        for mode in GRAPH_MODES:
            if mode not in configurations:
                continue
            left, right = configurations["bm25"], configurations[mode]
            ranking = weighted_rank(left.get("pages", []), right.get("pages", []), .5)[:10]
            failures = [branch["error"] for branch in (left, right) if branch.get("error")]
            variants[f"bm25_{mode}_50_50"].append(
                make_row(case, ranking, pages, None, ", ".join(failures) or None))
        for mode in ("naive", "mix"):
            if tfidf:
                right = configurations[mode]
                ranking = weighted_rank(tfidf[case_id], right.get("pages", []), .5)[:10]
                variants[f"tfidf_{mode}_50_50"].append(
                    make_row(case, ranking, pages, None, right.get("error")))
            if lexical_hybrid:
                right = configurations[mode]
                for weight in (25, 50, 75):
                    ranking = weighted_rank(lexical_hybrid[case_id], right.get("pages", []),
                                            weight / 100)[:10]
                    name = f"lexical_hybrid_{mode}_{weight}_{100 - weight}"
                    variants[name].append(make_row(case, ranking, pages, None, right.get("error")))
            for lexical in ("bm25", "bm25_depth25"):
                if lexical not in configurations:
                    continue
                left, right = configurations[lexical], configurations[mode]
                for weight in (25, 50, 75) if lexical == "bm25" else (50,):
                    ranking = weighted_rank(left.get("pages", []), right.get("pages", []),
                                            weight / 100)[:10]
                    name = f"{lexical}_{mode}_{weight}_{100 - weight}"
                    failures = [branch["error"] for branch in (left, right) if branch.get("error")]
                    variants[name].append(make_row(case, ranking, pages, None,
                                                   ", ".join(failures) or None))
        if lexical_hybrid:
            variants["lexical_hybrid"].append(make_row(case, lexical_hybrid[case_id], pages,
                                                       None, None))
            variants["tfidf"].append(make_row(case, tfidf[case_id], pages, None, None))
            for bm25_config in ("bm25", "bm25_depth25"):
                if bm25_config not in configurations:
                    continue
                lexical, vector = configurations[bm25_config], configurations["naive"]
                ranking = fuse_rankings((
                    (tfidf[case_id], .30),
                    (lexical.get("pages", []), .40),
                    (vector.get("pages", []), .30),
                ))[:10]
                errors = [branch["error"] for branch in (lexical, vector) if branch.get("error")]
                variants[f"tfidf_{bm25_config}_naive_30_40_30"].append(
                    make_row(case, ranking, pages, None, ", ".join(errors) or None))

    summaries = {}
    for name, rows in variants.items():
        summaries[name] = {}
        for split in ("all", "development", "holdout"):
            selected = [row for row in rows if split == "all" or row["split"] == split]
            timing = [row["elapsed_ms"] for row in selected
                      if row["elapsed_ms"] is not None and not row["branch_error"]]
            summaries[name][split] = {
                **{f"ranked_at_{k}": score(selected, "ranked", k) for k in (2, 5, 10)},
                "selected_text_at_5": score(selected, "text", 5),
                "branch_errors": sum(bool(row["branch_error"]) for row in selected),
                "median_measured_ms": statistics.median(timing) if timing else None,
            }
    print(json.dumps({"summaries": summaries, "rankings": variants,
                      "history_cases_excluded": [case["id"] for case in manifest
                                                 if case.get("history")]}, indent=2))


def make_row(case, ranking, corpus, elapsed, error):
    text, images = evidence(case["question"], ranking, corpus, targeted_images=True)
    return dict(case=case["id"], split=case["split"], gold=case["gold"], ranked=ranking,
                text=text, images=images, elapsed_ms=elapsed, branch_error=error)


if __name__ == "__main__":
    main()
