"""Build and search citation-level SPLADE sparse vectors for registered corpora."""

import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import tempfile
import textwrap
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


MODEL = "naver/splade-v3-distilbert"


class SpladeUnavailable(ValueError):
    pass


def encode(text):
    endpoint = os.getenv("ME4_SPLADE_URL")
    if not endpoint:
        raise SpladeUnavailable("SPLADE endpoint is not configured")
    request = Request(endpoint.rstrip("/") + "/encode",
                      json.dumps({"text": text}).encode(),
                      {"Content-Type": "application/json"})
    for attempt in range(3):
        try:
            with urlopen(request, timeout=3) as response:
                vector = json.load(response)
            if vector["model"] != MODEL:
                raise ValueError("SPLADE model mismatch")
            weights = dict(zip(vector["indices"], vector["values"], strict=True))
            if any(type(term) is not int or term < 0 or not math.isfinite(weight)
                   or weight <= 0 for term, weight in weights.items()):
                raise ValueError("Invalid sparse vector")
            return weights
        except HTTPError as exc:
            if exc.code != 429 or attempt == 2:
                raise SpladeUnavailable(f"SPLADE encoder returned HTTP {exc.code}") from exc
            exc.close()
            sleep(.51)
        except (URLError, OSError, ValueError, TypeError, KeyError) as exc:
            raise SpladeUnavailable("SPLADE encoder unavailable") from exc


def document_digest(docs):
    return hashlib.sha256(json.dumps(sorted(docs.items())).encode()).hexdigest()


@lru_cache(maxsize=4)
def postings(path, stamp, digest):
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload["model"] != MODEL or payload["digest"] != digest:
        raise SpladeUnavailable("SPLADE index does not match the selected corpus")
    inverted = defaultdict(list)
    for citation, vector in payload["pages"].items():
        for term, weight in vector.items():
            inverted[int(term)].append((citation, weight))
    return inverted


def rank_pages(kind, docs, question):
    configured = os.getenv(f"ME4_SPLADE_{kind.upper()}_INDEX")
    if not configured:
        raise SpladeUnavailable(f"SPLADE index is not configured for {kind}")
    return rank_index(Path(configured), docs, question)


def rank_index(path, docs, question):
    try:
        inverted = postings(path, path.stat().st_mtime_ns, document_digest(docs))
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise SpladeUnavailable("SPLADE index unavailable") from exc
    scores = defaultdict(float)
    for term, weight in encode(question).items():
        for citation, doc_weight in inverted.get(term, ()):
            scores[citation] += weight * doc_weight
    return sorted(scores, key=lambda citation: (-scores[citation], citation))[:10]


def build_index(docs, output):
    pages = {}
    for citation, document in sorted(docs.items()):
        combined = {}
        overlap = ""
        for chunk in textwrap.wrap(" ".join(document.split()), width=360):
            for term, weight in encode(overlap + chunk).items():
                combined[term] = max(combined.get(term, 0), weight)
            overlap = " ".join(chunk.split()[-8:]) + " "
            sleep(.51)
        pages[citation] = combined
        if len(pages) % 20 == 0:
            print(f"Indexed {len(pages)}/{len(docs)} pages", flush=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            json.dump({"model": MODEL, "digest": document_digest(docs), "pages": pages},
                      stream, separators=(",", ":"))
            stream.close()
            temporary.replace(output)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"Indexed {len(pages)} pages into {output}", flush=True)


if __name__ == "__main__":
    from me4_registered_hybrid import corpus_db, documents

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("pilot", "finals"))
    parser.add_argument("location", help="Pilot database path or Finals source hash")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    location = Path(args.location) if args.kind == "pilot" else args.location
    database, sql = corpus_db(args.kind, location)
    build_index(documents(database, database.stat().st_mtime_ns, sql), args.output)
