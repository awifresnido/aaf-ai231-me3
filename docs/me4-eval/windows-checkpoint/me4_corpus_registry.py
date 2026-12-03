"""Discover searchable indexes and share selection between voice and dashboard."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import sqlite3
import subprocess

import me4_corpus_search as search
import me4_reviewer_jobs as reviewer
from me4_voice_jobs import corpus_name
from me4_session_memory import SessionMemory
from me4_jev import rerank_groups


class CorpusRegistry:
    def __init__(self, runner):
        self.runner = runner
        self.memory = SessionMemory(runner)
        with runner.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS corpus_selection(client TEXT PRIMARY KEY, corpus TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS corpus_titles(corpus TEXT PRIMARY KEY, title TEXT NOT NULL)")

    def entries(self):
        entries = {}
        root = reviewer.workspace() / "corpus"
        if root.is_dir():
            for folder in sorted(root.iterdir()):
                if folder.is_symlink() or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", folder.name):
                    continue
                index = folder / f"index_{folder.name.lower()}"
                if not index.is_symlink() and any(index.glob("_MAIN_*.toc")):
                    entries[folder.name.lower()] = (folder.name, "whoosh", folder)
        with closing(self.runner.connect()) as db:
            sources = db.execute("SELECT source_hash FROM jobs WHERE kind='reviewer' AND artifact IS NOT NULL "
                                 "ORDER BY rowid DESC").fetchall()
            titles = dict(db.execute("SELECT corpus,title FROM corpus_titles").fetchall())
        for row in sources:
            if reviewer.index_path(row["source_hash"]).is_file():
                entries["ai222-finals"] = ("AI222 Finals", "finals", row["source_hash"])
                break
        pilot = Path(os.getenv("ME4_JOB_PILOT_DB", "pilot.db")).resolve()
        if pilot.is_file():
            entries["ai221-enriched"] = ("AI221 Acid Plant", "pilot", pilot)
        return {key: (titles.get(key, label), kind, location)
                for key, (label, kind, location) in entries.items()}

    def rename(self, corpus, title):
        if not isinstance(corpus, str) or not isinstance(title, str):
            raise ValueError("Provide a corpus and a name.")
        title = " ".join(title.split())
        word = corpus_name(title)
        if not word or len(title) > 140:
            raise ValueError("Enter a corpus name of up to 140 characters.")
        with self.runner.transaction() as db:
            entries = self.entries()
            if corpus not in entries:
                raise KeyError("Unknown corpus")
            if any(key != corpus and word in {corpus_name(key), corpus_name(label)}
                   for key, (label, _, _) in entries.items()) or (
                    word in {"acid plant", "ai221"} and corpus != "ai221-enriched"):
                raise ValueError("Another corpus already uses that name.")
            db.execute("""INSERT INTO corpus_titles VALUES (?,?)
                ON CONFLICT(corpus) DO UPDATE SET title=excluded.title""", (corpus, title))
        return {"id": corpus, "title": title}

    def selected(self, client):
        with closing(self.runner.connect()) as db:
            row = db.execute("SELECT corpus FROM corpus_selection WHERE client=?", (client,)).fetchone()
        return row["corpus"] if row else None

    def inventory(self, client):
        entries = self.entries()
        active = self.selected(client)
        return {"corpora": [{"id": key, "title": value[0], "status": "ready"}
                            for key, value in entries.items()],
                "active_corpus": active if active in entries else None}

    def describe(self, key):
        title, kind, location = self.entries()[key]
        if kind == "finals":
            decks = ", ".join(name for name, _ in reviewer.DECKS)
            return f"{title} is the five-deck finals slide index: {decks}."
        if kind == "pilot":
            return f"{title} contains the indexed AI221 acid-plant forecasting report."
        folders = [label for folder, label in (("pdf", "PDFs"), ("notebooks", "notebooks"),
                                                ("src", "source files"), ("docs", "supporting documents"))
                   if (location / folder).is_dir()]
        contents = ", ".join(folders)
        return f"{title} is a searchable collection" + (f" with {contents}." if contents else ".")

    def pdf_count(self, key):
        title, kind, location = self.entries()[key]
        if kind == "whoosh":
            count = sum(path.is_file() and not path.is_symlink() and path.suffix.lower() == ".pdf"
                        for path in (location / "pdf").rglob("*"))
        elif kind == "finals":
            index = reviewer.index_path(location)
            with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                citations = db.execute("SELECT DISTINCT citation FROM pages")
                count = len({value.split(" / PDF page ", 1)[0]
                             for (value,) in citations if " / PDF page " in value})
            if not count:
                raise ValueError("The reviewer PDF inventory could not be verified.")
        else:
            with closing(sqlite3.connect(location.as_uri() + "?mode=ro", uri=True)) as db:
                pages = db.execute("SELECT DISTINCT page_id FROM document_pages WHERE collection=?", (key,))
                count = len({value.rsplit("-", 1)[0] for (value,) in pages
                             if re.fullmatch(r"(?:report|abstract)-\d+", value)})
            if not count:
                raise ValueError("The report PDF inventory could not be verified.")
        return f"{title} has {count} PDF {'file' if count == 1 else 'files'}."

    def select(self, client, corpus):
        entries = self.entries()
        if corpus is not None and (not isinstance(corpus, str) or corpus not in entries):
            raise KeyError("Unknown corpus")
        with self.runner.transaction() as db:
            previous = db.execute("SELECT corpus FROM corpus_selection WHERE client=?", (client,)).fetchone()
            if (previous["corpus"] if previous else None) == corpus:
                return {"active_corpus": corpus}
            self.memory.reset_context(db, client)
            if corpus is None:
                db.execute("DELETE FROM corpus_selection WHERE client=?", (client,))
            else:
                db.execute("""INSERT INTO corpus_selection VALUES(?,?)
                    ON CONFLICT(client) DO UPDATE SET corpus=excluded.corpus""", (client, corpus))
        return {"active_corpus": corpus}

    @staticmethod
    def match_name(name, entries):
        key = re.sub(r"^(?:the|my) ", "", corpus_name(name))
        matches = [cid for cid, (label, _, _) in entries.items()
                   if key in {corpus_name(cid), corpus_name(label)}]
        if not matches:
            matches = [cid for cid, (label, _, _) in entries.items()
                       if corpus_name(label).startswith(key + " ")]
        return matches

    def attach_draft(self, client, target, name):
        entries = self.entries()
        matches = self.match_name(name, entries)
        if len(matches) != 1:
            return "I couldn't identify one saved corpus. Say list corpora for the exact names."
        selected = self.runner.selected_job(client)
        target = corpus_name(target)
        target = re.sub(r"^(?:the |my )?(?:current |active |selected )?", "", target)
        target = re.sub(r"^task(?: named| called)?\s+", "", target)
        jobs = self.runner.list_jobs()
        if target in {"task", "this", "this task", "draft", "draft task"}:
            jobs = [job for job in jobs if job["id"] == selected]
        else:
            exact = [job for job in jobs if corpus_name(job["title"]) == target]
            shortened = re.sub(r"\s+task$", "", target)
            jobs = exact or [job for job in jobs if corpus_name(job["title"]) == shortened]
        if len(jobs) != 1:
            return "I couldn't identify one saved task. Say its exact name."
        job, corpus = jobs[0], matches[0]
        try:
            self.runner.attach_corpus(job["id"], corpus)
        except ValueError as exc:
            return str(exc)
        return f"Attached {entries[corpus][0]} to the draft task {job['title']}. It still needs a brief."

    def answer(self, corpus, question, model, *, lookup=None):
        label, kind, location = self.entries()[corpus]
        try:
            hits = self.hits(question, kind, location)
        except (OSError, ValueError, subprocess.SubprocessError):
            if kind != "whoosh" or lookup is not None:
                raise
            return {"reply": f"I couldn't open the {label} corpus index right now.", "sources": []}
        (ranked,), reranked = rerank_groups(question, [hits])
        result = self.grounded(question, model, ranked, label, lookup=lookup)
        if reranked:
            result["reranked"] = True
        return result

    @staticmethod
    def grounded(question, model, hits, label, *, multiple=False, lookup=None):
        external = lookup() if lookup else []
        for source in external:
            hits.append({"id": source["id"], "citation": source["url"],
                         "excerpt": source["excerpt"], "kind": "web",
                         "title": source["title"], "retrieved": source["retrieved"]})
        result = search.grounded_answer(question, model, hits, label, multiple=multiple)
        if lookup and not external:
            result["reply"] += " Public web evidence was unavailable for this answer."
        return result

    def answer_many(self, keys, question, model, *, lookup=None):
        entries = self.entries()
        selected = [entries[key] for key in keys]
        hits, missing = [], []
        closest = {}
        groups = []
        labels = []
        with ThreadPoolExecutor(max_workers=len(selected)) as pool:
            pending = [pool.submit(self.hits, question, kind, location) for _, kind, location in selected]
            for (label, _, _), future in zip(selected, pending):
                try:
                    found = future.result()
                except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
                    missing.append(f"I couldn't open {label}.")
                    continue
                if not found:
                    missing.append(f"I found no matching evidence in {label}.")
                groups.append(found)
                labels.append(label)
        groups, reranked = rerank_groups(question, groups)
        for label, found in zip(labels, groups):
            for item in found[:4]:
                citation = f"{label} — {item['citation']}"
                hits.append(dict(item, id=f"S{len(hits) + 1}", citation=citation))
                if label not in closest or (not reranked and len(closest[label]["excerpt"]) < 120
                                            and len(item["excerpt"]) >= 120):
                    closest[label] = hits[-1]
        result = self.grounded(question, model, hits, "requested corpora", multiple=True, lookup=lookup)
        if reranked:
            result["reranked"] = True
        for label, hit in closest.items():
            if not any(source.startswith(f"{label} — ") for source in result["sources"]):
                excerpt = " ".join(hit["excerpt"].split())[:340]
                result["reply"] += f" Closest passage from {hit['citation']}: {excerpt}"
                result["sources"].append(hit["citation"])
        if missing:
            result["reply"] += " " + " ".join(missing)
        return result

    @staticmethod
    def hits(question, kind, location):
        if kind == "whoosh":
            return search.corpus_hits(question, root=location)
        words = list(dict.fromkeys(re.findall(r"[^\W_]+", question.lower())))
        terms = [word for word in words if word not in search.STOP][:24]
        if kind == "finals":
            rows = reviewer.search_index(location, " ".join(terms))
        else:
            expression = " OR ".join(f'"{word}"' for word in terms)
            rows = []
            if expression:
                with closing(sqlite3.connect(location.as_uri() + "?mode=ro", uri=True)) as db:
                    rows = [{"citation": "AI221 acid-plant report, " + page, "text": text}
                            for page, text in db.execute("""SELECT page_id,markdown FROM document_pages
                                WHERE collection=? AND document_pages MATCH ?
                                ORDER BY bm25(document_pages) LIMIT 6""", ("ai221-enriched", expression))]
        return [{"id": f"S{i}", "citation": row["citation"], "kind": "pdf_page",
                 "excerpt": (row["text"] or "")[:2200]} for i, row in enumerate(rows, 1)]
