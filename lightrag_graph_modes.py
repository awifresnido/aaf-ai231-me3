"""Run the additional LightRAG graph modes with Hermes's benchmark setup."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(os.environ["ME4_REPO"]) / "pi"))
import me4_compare_retrieval as comparison


async def process(mode, question, args, records, rag, stages):
    start = perf_counter()
    try:
        result = await rag.aquery_data(
            question, param=comparison.QueryParam(mode=mode, top_k=10, chunk_top_k=10,
                                                   enable_rerank=False),
        )
        if result.get("status") not in {None, "success"}:
            raise RuntimeError("LightRAG retrieval failed")
        return list(dict.fromkeys(chunk["file_path"]
                                  for chunk in result.get("data", {}).get("chunks", [])
                                  if chunk.get("file_path") in records))
    finally:
        stages["lightrag"] = round((perf_counter() - start) * 1000, 1)


async def run(args):
    records = {path.stem for path in args.pages.glob("*.md")}
    cases = json.loads(args.cases.read_text(encoding="utf-8-sig"))
    status = json.loads((args.index / "kv_store_doc_status.json").read_text())
    if set(status) != records or any(entry["status"] != "processed" for entry in status.values()):
        raise ValueError("Index does not match the benchmark page pack")
    rag = comparison.LightRAG(
        working_dir=str(args.index), llm_model_func=comparison.complete,
        llm_model_name=os.environ["ME4_SHADOW_TEXT_MODEL"],
        embedding_func=comparison.EmbeddingFunc(
            embedding_dim=1536, max_token_size=8191, func=comparison.embed),
        llm_model_max_async=3, max_parallel_insert=3, entity_extract_max_gleaning=0,
    )
    await rag.initialize_storages()
    errors = 0
    try:
        for case in cases:
            for mode in ("local", "global", "hybrid"):
                stages = {}
                row = dict(case=case["id"], config=mode, gold=case["gold"], jobs=1, stages=stages)
                start = perf_counter()
                try:
                    row["pages"] = await process(mode, case["question"], args, records, rag, stages)
                except Exception as error:
                    row["error"] = type(error).__name__
                    errors += 1
                row["elapsed_ms"] = round((perf_counter() - start) * 1000, 1)
                print(json.dumps(row), flush=True)
    finally:
        await rag.finalize_storages()
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--index", type=Path, required=True)
    raise SystemExit(bool(asyncio.run(run(parser.parse_args()))))
