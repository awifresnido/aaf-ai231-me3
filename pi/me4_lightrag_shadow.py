"""Run LightRAG as an offline shadow retriever for a benchmark-style page pack."""
import argparse
import asyncio
import json
from http.client import RemoteDisconnected
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from lightrag import LightRAG, QueryParam
from lightrag.utils import EmbeddingFunc
import numpy as np


async def proxy(endpoint, payload):
    def read():
        request = Request(
            f"{os.environ['ME4_SHADOW_PROXY'].rstrip('/')}/{endpoint}",
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                "Content-Type": "application/json",
            },
        )
        with urlopen(request, timeout=60) as response:
            return json.load(response)
    for attempt in range(4):
        try:
            return await asyncio.to_thread(read)
        except HTTPError as error:
            if error.code not in {429, 502, 503, 504} or attempt == 3:
                raise
            retry_after = error.headers.get("Retry-After", "")
            error.close()
            delay = min(30, int(retry_after)) if retry_after.isdecimal() else 2 ** (attempt + 1)
        except (URLError, TimeoutError, RemoteDisconnected):
            if attempt == 3:
                raise
            delay = 2 ** (attempt + 1)
        await asyncio.sleep(delay)


async def complete(prompt, system_prompt=None, history_messages=None, **kwargs):
    messages = [{"role": "system", "content": system_prompt}] if system_prompt else []
    messages.extend(history_messages or [])
    messages.append({"role": "user", "content": prompt})
    model = os.environ["ME4_SHADOW_TEXT_MODEL"]
    payload = {"model": model, "messages": messages, "temperature": 0}
    if model.startswith("z-ai/"):
        payload["reasoning"] = {"effort": "none"}
    response = await proxy("chat/completions", payload)
    return response["choices"][0]["message"]["content"]


async def embed(texts):
    response = await proxy("embeddings", {
        "model": "openai/text-embedding-3-small", "input": texts,
    })
    return np.array([item["embedding"] for item in sorted(response["data"], key=lambda item: item["index"])])


async def run(args):
    records = {path.stem: path.read_text(encoding="utf-8").strip()
               for path in sorted(args.pages.glob("*.md"))
               if not args.page or path.stem in args.page}
    records = {key: value for key, value in records.items() if value}
    if not records:
        raise ValueError("No nonempty pages selected")
    args.workspace.mkdir(parents=True, exist_ok=True)
    rag = LightRAG(
        working_dir=str(args.workspace), llm_model_func=complete,
        llm_model_name=os.environ["ME4_SHADOW_TEXT_MODEL"],
        embedding_func=EmbeddingFunc(embedding_dim=1536, max_token_size=8191, func=embed),
        llm_model_max_async=3, max_parallel_insert=3, entity_extract_max_gleaning=0,
    )
    await rag.initialize_storages()
    try:
        await rag.ainsert(list(records.values()), ids=list(records), file_paths=list(records))
        for page_id in records:
            status = await rag.doc_status.get_by_id(page_id)
            if not status or status.get("status") != "processed":
                raise RuntimeError(f"LightRAG did not finish indexing {page_id}")
        for mode in ("naive", "mix"):
            result = await rag.aquery_data(
                args.question, param=QueryParam(mode=mode, top_k=10, chunk_top_k=10, enable_rerank=False),
            )
            chunks = result.get("data", {}).get("chunks", [])
            pages = list(dict.fromkeys(chunk.get("file_path") for chunk in chunks
                                       if chunk.get("file_path") in records))
            print(json.dumps({"mode": mode, "pages": pages}), flush=True)
    finally:
        await rag.finalize_storages()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pages", type=Path)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("question")
    parser.add_argument("--page", action="append", help="Limit the smoke test to selected page IDs")
    asyncio.run(run(parser.parse_args()))
