"""Build a saved website from excerpts pinned to a registered corpus."""
import re
from html import escape
from pathlib import Path

from me4_corpus_registry import CorpusRegistry
from me4_jobs import TaskBlocked
from me4_voice_jobs import progress


def queue_website(runner, registry, client, objective):
    selected = runner.selected_job(client)
    if not selected:
        return "Create or select a draft task first."
    job = runner.status(selected)
    if job["kind"] != "draft":
        return "That task already has a brief. " + progress(job)

    entries = registry.entries()
    named = re.search(r"\b(?:from|of|using|based on) (?:the )?(.+?) (?:corpus|purpose)\b", objective)
    attached = job["collection"]
    corpus = attached
    if named and named[1] not in {"this", "selected", "attached", "current", "saved"}:
        matches = registry.match_name(named[1], entries)
        if len(matches) != 1:
            return "I couldn't identify one corpus in that brief. Say list corpora for the exact names."
        corpus = matches[0]
    if corpus not in entries:
        return "Attach a saved corpus to this task before starting the website."
    if attached and corpus != attached:
        return "The brief names a different corpus from the task's saved source. Attach the source you want first."

    label, kind, location = entries[corpus]
    source = {"label": label, "title": job["title"], "kind": kind, "location": str(location)}
    runner.queue_draft(client, selected, "corpus-website", corpus, attached, objective, source)
    reply = f"Queued the website for {job['title']} using {label}. I'll announce verified milestones."
    if re.search(r"\btelegram\b", objective):
        reply += " When the preview is ready, say send the preview link to my Telegram."
    return reply


class CorpusWebsiteTask:
    version = 3

    def plan(self, brief):
        return [("write corpus summary", [], {"objective": brief["objective"]})]

    def run(self, key, inputs, source, generate):
        evidence = source.get("evidence")
        if evidence is None:
            label = source["label"]
            kind = source["kind"]
            location = source["location"] if kind == "finals" else Path(source["location"])
            excerpts = {}
            for query in (inputs["objective"], f"{label} overview introduction contents",
                          "implementation examples exercises notebooks"):
                for hit in CorpusRegistry.hits(query, kind, location)[:4]:
                    if hit["excerpt"].strip():
                        excerpts.setdefault(hit["citation"], hit["excerpt"][:900])
            evidence = [dict(id=f"S{i}", citation=citation, excerpt=excerpt)
                        for i, (citation, excerpt) in enumerate(excerpts.items(), 1)]
        if not evidence:
            raise TaskBlocked(f"No indexed excerpts were found in {source['label']}.")
        result = generate({
            "section": "corpus overview",
            "objective": inputs["objective"],
            "instructions": ("Write a concise overview for a website using only these excerpts. "
                             "Use paragraphs and cite supporting source IDs inline, such as [S1]. "
                             "Return all used IDs in citations. Describe the scope of the evidence."),
            "sources": evidence,
        })
        allowed = {item["id"] for item in evidence}
        text = result.get("text")
        listed = result.get("citations")
        inline = set(re.findall(r"\[(S\d+)\]", text or ""))
        if (not text or not isinstance(listed, list) or not inline
                or any(not isinstance(item, str) or item not in allowed for item in listed)
                or inline != set(listed)):
            return {"text": "\n".join(f"[{item['id']}] {item['excerpt']}" for item in evidence[:5]),
                    "label": source["label"], "title": source["title"],
                    "sources": evidence[:5], "excerpts_only": True}
        return {"text": text, "label": source["label"], "title": source["title"],
                "sources": [item for item in evidence if item["id"] in inline]}

    def render(self, brief, outputs):
        summary = outputs["write corpus summary"]
        title, label = escape(summary["title"]), escape(summary["label"])
        heading = "Selected source excerpts" if summary.get("excerpts_only") else "Overview"
        paragraphs = "".join(f"<p>{escape(part)}</p>" for part in summary["text"].split("\n") if part.strip())
        sources = "".join(f"<li>[{item['id']}] {escape(item['citation'])}</li>" for item in summary["sources"])
        return {"index.html": (
            '<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title}</title><style>body{{font:1.1rem/1.65 system-ui;color:#1c2834;'
            'background:#f4f7fa;margin:0}main{max-width:48rem;margin:3rem auto;padding:0 1.5rem}'
            'section{border-top:1px solid #a4b4bf;margin-top:2rem}</style>'
            f'<main><h1>{title}</h1><p>Corpus: {label}</p><h2>{heading}</h2>{paragraphs}'
            f'<section><h2>Sources</h2><ul>{sources}</ul></section></main></html>'
        )}
