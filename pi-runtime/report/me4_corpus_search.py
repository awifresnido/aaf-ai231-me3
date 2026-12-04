"""Read the standalone AI222 Whoosh index without opening other collections."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys


CORPUS = "AI222"
STOP = set("what which who when where why how does do the is a an for in to it me and or of use uses used using from give "
           "explain cite citation please can you slide slides page pdf notebook source code "
           "ai222 ai 222 course corpus find tell deck".split())


def retrieve(root, question):
    from whoosh.index import open_dir
    from whoosh.qparser import MultifieldParser, OrGroup
    from whoosh.query import And, Term

    root = root.resolve()
    index = open_dir(str(root / f"index_{root.name.lower()}"))
    terms = list(dict.fromkeys(word for word in re.findall(r"\w+", question.lower())
                               if len(word) > 1 and word not in STOP))[:24]
    if not terms:
        return []
    parser = MultifieldParser(["title", "content"], index.schema, fieldboosts={"title": 4},
                              group=OrGroup.factory(0.75))
    query = parser.parse(" ".join(terms))
    lowered = question.lower()
    deck = re.search(r"\b(?:in|from|according to) (?:the )?([a-z][\w -]{1,55}?) "
                     r"(?:slides|deck|pdf|lecture)\b", lowered)
    deck_name = deck[1] if deck else None
    if deck_name in {"variational autoencoder", "variational autoencoders"}:
        deck_name = "vae"
    kinds = []
    if re.search(r"\b(?:slides?|pdf|lecture|deck)\b", lowered):
        kinds.append("pdf_page")
    elif re.search(r"\b(?:vae|variational autoencoders?)\b", lowered) and re.search(
            r"\breparamet(?:er|ri)[a-z]*\b", lowered):
        kinds.append("pdf_page")
        deck_name = deck_name or "vae"
    if re.search(r"\b(?:notebooks?|cells?)\b", lowered):
        kinds.append("notebook")
    if re.search(r"\b(?:python|source files?|code)\b|\.py\b", lowered):
        kinds.append("src")
    hits = []
    with index.searcher() as searcher:
        terms_by_rarity = []
        for word in terms:
            tokens = list(index.schema["content"].process_text(word))
            if len(tokens) == 1:
                frequency = searcher.doc_frequency("content", tokens[0])
                if frequency:
                    terms_by_rarity.append((frequency, -len(word), word))
        precise = min(terms_by_rarity)[2] if terms_by_rarity else None
        for kind in kinds or [None]:
            counts = Counter()
            quota = 8 if deck_name and kind == "pdf_page" else 6 if len(kinds) <= 1 else 3
            restriction = Term("kind", kind) if kind else None
            scoped_query = query
            if deck_name and kind == "pdf_page":
                title_terms = list(index.schema["title"].process_text(deck_name))
                if title_terms:
                    restriction = And([restriction, *(Term("title", term) for term in title_terms)])
                    remaining = [word for word in terms if word not in deck_name.split()]
                    if remaining:
                        scoped_query = parser.parse(" ".join(remaining))
            primary = searcher.search(scoped_query, filter=restriction, limit=36)
            focused = (searcher.search(parser.parse(precise), filter=restriction, limit=3)
                       if precise and not deck_name and len(terms) > 1 else [])
            seen_hits = set()
            for hit in [*primary, *focused]:
                if hit.docnum in seen_hits:
                    continue
                seen_hits.add(hit.docnum)
                source = (root / hit["src"]).resolve()
                path = (root / hit["path"]).resolve()
                if (not source.is_relative_to(root) or not path.is_relative_to(root)
                        or counts[source] >= (quota if deck_name and kind == "pdf_page" else 3)):
                    continue
                try:
                    raw = path.read_text(encoding="utf-8", errors="replace")
                    cite = source.relative_to(root).as_posix()
                    if hit["kind"] == "pdf_page":
                        if deck_name and hit["title"].lower() != deck_name:
                            continue
                        cite = f"{source.name}, PDF page {hit['page']}"
                        excerpt = raw[:1700]
                    elif hit["kind"] == "notebook":
                        cells = json.loads(raw).get("cells", [])
                        ranked = sorted(enumerate(cells, 1), key=lambda pair: -sum(
                            term in "".join(pair[1].get("source", "")).lower() for term in terms))
                        excerpt = "\n".join(f"Cell {number}: {''.join(cell.get('source', ''))[:550]}"
                                            for number, cell in ranked[:3])[:1700]
                    else:
                        lines = raw.splitlines()
                        ranked = sorted(range(len(lines)), key=lambda n: -sum(
                            term in lines[n].lower() for term in terms))
                        selected = sorted({n for match in ranked[:6]
                                           for n in range(max(0, match - 1), min(len(lines), match + 2))})
                        excerpt = "\n".join(f"{n+1}: {lines[n]}" for n in selected)[:1700]
                except (OSError, ValueError, TypeError):
                    continue
                if excerpt.strip():
                    hits.append({"id": f"S{len(hits)+1}", "citation": cite,
                                 "kind": hit["kind"], "excerpt": excerpt})
                    counts[source] += 1
                    if sum(counts.values()) == quota:
                        break
    return hits


def answer(question, model, *, root=None, label="AI222"):
    try:
        hits = corpus_hits(question, root=root)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"reply": f"I couldn't open the {label} corpus index right now.", "sources": []}
    return grounded_answer(question, model, hits, label)


def corpus_hits(question, *, root=None):
    workspace = Path(os.getenv("ME4_REVIEWER_WORKSPACE", "~/workspace")).expanduser()
    python = workspace / "venv/bin/python"
    root = root or workspace / "corpus/AI222"
    result = subprocess.run([str(python), __file__, str(root)],
                            input=question, capture_output=True, text=True, encoding="utf-8",
                            timeout=10, check=True)
    return json.loads(result.stdout)


def grounded_answer(question, model, hits, label, *, multiple=False):
    if not hits:
        return {"reply": f"I couldn't find matching evidence in the {label} corpus.", "sources": []}
    instruction = ("Answer in two to four sentences using only the excerpts. "
                   "If the evidence is insufficient, say what could not be verified and return empty citations. "
                   "Cite only source IDs from the supplied list. Do not invent filenames, pages or facts. "
                   "Preserve exact units, signs and exponents. Prefer legible text over OCR-damaged numbers. "
                   "Distinguish the best individual model from the best overall system when both are reported.")
    if multiple:
        instruction += (" Distinguish each corpus using the corpus prefix in its citations. "
                        "Use and cite a source from each corpus when it supports the answer.")
    if any(hit.get("kind") == "web" for hit in hits):
        instruction += (" Distinguish uploaded or indexed documents from public web sources. "
                        "Preserve units and dates, show calculations, and explain any conflict in evidence.")
    prompt = {"inputs": {"section": "corpus_answer", "question": question, "sources": hits,
                         "instructions": instruction}}
    generated = model(json.dumps(prompt, ensure_ascii=False))
    by_id = {hit["id"]: hit["citation"] for hit in hits}
    source_ids = generated.get("citations")
    answer = generated.get("text")
    if (not isinstance(answer, str) or not answer.strip()
            or not isinstance(source_ids, list) or not source_ids
            or any(not isinstance(item, str) or item not in by_id for item in source_ids)):
        return {"reply": f"I couldn't verify an answer from the {label} sources I retrieved.", "sources": []}
    citations = list(dict.fromkeys(by_id[item] for item in source_ids))[:4]
    return {"reply": answer.strip() + " Sources are " + " and ".join(citations) + ".",
            "sources": citations}


if __name__ == "__main__":
    print(json.dumps(retrieve(Path(sys.argv[1]), sys.stdin.read()), ensure_ascii=False))
