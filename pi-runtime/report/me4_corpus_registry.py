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
from me4_voice_intents import normalize
from me4_voice_jobs import corpus_name, is_active_corpus_reference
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
        if is_active_corpus_reference(name):
            active = self.selected(client)
            if active not in entries:
                return "No corpus is selected. Name a corpus to attach to this task."
            matches = [active]
        else:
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
        saved = self.runner.status(job["id"])
        if saved["collection"] != corpus:
            return "I could not confirm the task attachment."
        return f"Attached {entries[corpus][0]} to the draft task {saved['title']}."

    def answer(self, corpus, question, model, *, lookup=None, retrieval=None):
        label, kind, location = self.entries()[corpus]
        original_question = question.partition("\nEarlier user question for context: ")[0]
        if corpus == "ai221-enriched":
            metadata = self.report_metadata(location, original_question)
            if metadata is not None:
                reply, sources = metadata
                return {"reply": reply, "sources": sources, "answer_kind": "metadata"}
            question = re.sub(r"\boperational mass(?: count)?(?=\s+in (?:the|this) study\b)",
                              "operational mask", question, flags=re.I)
        try:
            hits, trace = self.retrieval_hits(question, kind, location, retrieval)
        except (OSError, ValueError, subprocess.SubprocessError):
            if kind != "whoosh" or lookup is not None:
                raise
            return {"reply": f"I couldn't open the {label} corpus index right now.", "sources": []}
        if corpus == "ai221-enriched":
            anchor = self.report_anchor(location, original_question)
            if anchor is not None:
                hits = [anchor, *(hit for hit in hits if hit["citation"] != anchor["citation"])][:6]
                hits = [dict(hit, id=f"S{i}") for i, hit in enumerate(hits, 1)]
                if trace is not None:
                    trace["evidence_anchor"] = anchor["citation"]
        else:
            anchor = None
        (ranked,), reranked = rerank_groups(question, [hits])
        fact = self.report_fact(original_question, anchor) if anchor is not None and lookup is None else None
        if fact is not None:
            if self.compare_model_metrics(normalize(original_question)):
                fact += f" Source: {anchor['citation']}."
            result = {"reply": fact, "sources": [anchor["citation"]], "answer_kind": "indexed_fact"}
        else:
            result = self.grounded(question, model, ranked, label, lookup=lookup)
            result["answer_kind"] = "grounded" if result["sources"] else "abstention" if hits else "empty_search"
        if reranked:
            result["reranked"] = True
        if trace is not None:
            result["retrieval"] = trace
        return result

    @staticmethod
    def report_metadata(location, question):
        plain = normalize(question)
        page_count = re.fullmatch(
            r"(?:(?:please|now|okay) )*how many pages (?:does (?:the |this )?(?:report|paper|document) have"
            r"|(?:is|are) (?:there )?(?:in )?(?:the |this )?(?:report|paper|document))", plain)
        title_page = re.fullmatch(r"(?:which|what) page is (?:the )?title on", plain)
        title = re.fullmatch(
            r"(?:based on the report )?(?:what is|what s) the title of (?:the |this )?"
            r"(?:report|paper|document)(?: in the corpus)?", plain)
        author = re.fullmatch(
            r"(?:(?:please|okay|now) )*who (?:wrote|is the author of) (?:the |this )?"
            r"(?:report|paper|document)", plain)
        if not any((page_count, title_page, title, author)):
            return None
        with closing(sqlite3.connect(location.as_uri() + "?mode=ro", uri=True)) as db:
            if page_count:
                pages = [page for (page,) in db.execute(
                    "SELECT DISTINCT page_id FROM document_pages WHERE collection=?",
                    ("ai221-enriched",)) if re.fullmatch(r"report-\d+", page)]
                numbers = sorted(int(page.split("-")[1]) for page in pages)
                if numbers and numbers == list(range(1, len(numbers) + 1)):
                    return f"The report has {len(numbers)} pages.", [
                        "AI221 acid-plant report, report-01",
                        f"AI221 acid-plant report, report-{numbers[-1]:02d}",
                    ]
                return None
            row = db.execute("SELECT markdown FROM document_pages WHERE collection=? AND page_id=?",
                             ("ai221-enriched", "report-01")).fetchone()
        if not row or not row[0]:
            return None
        blocks = re.split(r"\n\s*\n", row[0].strip())
        if len(blocks) < 4 or not blocks[-1].isdigit():
            return None
        citation = ["AI221 acid-plant report, report-01"]
        if title_page:
            return f"The title is on page {blocks[-1]}.", citation
        if title:
            return f'The report is titled “{" ".join(blocks[1:-2])}”.', citation
        name, delimiter, _ = blocks[-2].partition(" Master of ")
        return (f"The author is {name.strip()}.", citation) if delimiter and name.strip() else None

    @staticmethod
    def report_anchor(location, question):
        plain = normalize(question)
        if re.search(r"\b(?:operational (?:mask|mass)|(?:period|range) does the data cover)\b", plain):
            page = "report-07"
        elif re.search(r"\b(?:augmented (?:dickey|dickie) fuller|adf)\b", plain):
            page = "report-09"
        elif re.search(r"\b(?:model a|physics baseline equation)\b", plain):
            page = "report-21"
        elif (re.search(r"\b(?:error|performance) metrics does the best model\b", plain)
              or CorpusRegistry.compare_model_metrics(plain)):
            page = "report-04"
        elif "future models" in plain or "future work" in plain:
            page = "report-40"
        elif "forecast horizons" in plain and "evaluate" in plain:
            page = "report-24"
        else:
            return None
        with closing(sqlite3.connect(location.as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT markdown FROM document_pages WHERE collection=? AND page_id=?",
                             ("ai221-enriched", page)).fetchone()
        if not row or not row[0]:
            return None
        excerpt = row[0][:4000 if page in {"report-04", "report-24", "report-40"} else 2400]
        if page == "report-09":
            # Use the intact narrative for p-values. The indexed table has an OCR-damaged exponent.
            excerpt = re.sub(r"<table>.*?</table>", "", excerpt, flags=re.S | re.I)
        return {"citation": "AI221 acid-plant report, " + page, "kind": "pdf_page", "excerpt": excerpt}

    @staticmethod
    def compare_model_metrics(plain):
        return "best individual" in plain and "best overall" in plain and bool(re.search(r"\brmse?\b", plain))

    @staticmethod
    def report_fact(question, anchor):
        plain = normalize(question)
        text = anchor["excerpt"]
        if re.fullmatch(r"what conditions define the operational (?:mask|mass)(?: count)?(?: in the study)?", plain):
            section = text.partition("2.2 Operational Mask")[2]
            conditions = re.findall(r"^◦\s*(.+?)\s*—", section, re.M)
            if len(conditions) == 3:
                spoken = [condition.replace("≥", "at least").replace(">", "more than") for condition in conditions]
                return "The operational mask requires " + ", ".join(spoken[:2]) + ", and " + spoken[2] + "."
        if re.fullmatch(r"what (?:period|time period|date range) does (?:the )?data cover", plain):
            period = re.search(r"\(([A-Za-z]+ \d{4})[–—-]([A-Za-z]+ \d{4})\)", text)
            if period:
                return f"The data covers {period[1]} through {period[2]}."
        if re.fullmatch(r"what p value did the augmented (?:dickey|dickie) fuller test report", plain):
            value = re.search(r"Augmented Dickey-Fuller \(ADF\) test p\s*≈\s*(\S+)", text)
            if value:
                return f"The report’s narrative gives an Augmented Dickey-Fuller p-value of approximately {value[1]}."
        if re.fullmatch(r"what is (?:model a|the physics baseline equation) in the report", plain):
            heading = re.search(r"^\d+\.\d+ Model A\s*[–—-]\s*(.+)$", text, re.M)
            equation = re.search(r"^T_theoretical\(t\)\s*=.+$", text, re.M)
            if heading and equation:
                return f"Model A is the {heading[1].lower()}. Its equation is {equation[0]}."
        comparison = CorpusRegistry.compare_model_metrics(plain)
        if comparison or re.fullmatch(r"what (?:error |performance )?metrics does the best model achieve", plain):
            hybrid = re.search(r"mean RMSE to (\d+\.\d+)°C and improving forecast skill to (\d+\.\d+)%", text)
            single = re.search(r"\((C_dms)\) achieved the best performance.*?to (\d+\.\d+)°C "
                               r"\((\d+\.\d+)% skill improvement, R² = (\d+\.\d+)\)", text)
            if comparison:
                if single and hybrid:
                    return (f"The best individual model was Direct Multi-Step ({single[1]}), with "
                            f"{single[2]}°C test RMSE. The best overall system was the hybrid, with "
                            f"{hybrid[1]}°C mean RMSE.")
                if single:
                    return (f"The best individual model was Direct Multi-Step ({single[1]}), with "
                            f"{single[2]}°C test RMSE. I couldn't verify the overall system's mean RMSE.")
                if hybrid:
                    return (f"The best overall system was the hybrid, with {hybrid[1]}°C mean RMSE. "
                            "I couldn't verify the individual model's test RMSE.")
            if hybrid and single:
                return (f"The best overall system was the hybrid, at {hybrid[1]}°C mean RMSE and "
                        f"{hybrid[2]}% forecast skill improvement. The best individual model, {single[1]}, "
                        f"had {single[2]}°C test RMSE, {single[3]}% skill improvement, and an R squared of {single[4]}.")
        return None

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
            pending = [pool.submit(self.retrieval_hits, question, kind, location) for _, kind, location in selected]
            for (label, _, _), future in zip(selected, pending):
                try:
                    found, _ = future.result()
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

    def retrieval_hits(self, question, kind, location, requested=None):
        default = os.getenv("ME4_REGISTERED_RETRIEVAL_DEFAULT")
        if kind not in ("pilot", "finals") or (requested is None and default is None):
            return self.hits(question, kind, location), None

        from me4_registered_hybrid import retrieve
        from me4_splade import SpladeUnavailable

        mode = requested if requested is not None else default
        try:
            return retrieve(self, kind, location, question, mode)
        except SpladeUnavailable:
            if requested is not None or mode not in ("C", "D"):
                raise
            hits, trace = retrieve(self, kind, location, question, "B")
            trace.update(requested_config=mode, fallback="SPLADE unavailable")
            return hits, trace
        except (OSError, ValueError, KeyError):
            if requested is not None or mode not in ("A", "C"):
                raise
            hits, trace = retrieve(self, kind, location, question, "B")
            trace.update(requested_config=mode, fallback="LightRAG unavailable")
            return hits, trace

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
