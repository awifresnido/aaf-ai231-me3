"""Checkpointed AI222 reviewer built from the five pinned lecture decks."""
import hashlib
from html import escape
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
import subprocess

from me4_jobs import TaskBlocked, digest


COLLECTION = "ai222-finals"
TITLE = "AI222 finals reviewer"
REPO = "https://github.com/roatienza/Deep-Learning-Experiments"
DECKS = (
    ("Autoencoders", "1KLCEY8VTBMvbjcxn-bEdK6Ai1XjpcInJ"),
    ("Variational Autoencoders", "1h6Drro3lZ6nUpxSKZbCwShWAuue-F-gp"),
    ("Generative Adversarial Networks", "1Kx2BgTBd2oXVJAlhjPPs97JySbhAE5uM"),
    ("Normalizing Flows", "1oxRNdTCjhk-V0noGhx3Wh4b48Z0veVlJ"),
    ("Flow Matching and Diffusion Models", "16nYQnJlKJMPRRhzOSQyBAMCq_Vb3OWeS"),
)


def workspace():
    return Path(os.getenv("ME4_REVIEWER_WORKSPACE", "~/workspace")).expanduser()


def snapshot():
    reference = workspace() / "claude_artifact.md"
    if not reference.is_file():
        raise ValueError("The reviewer format reference is missing from the workspace.")
    source = [{"id": "format-reference", "text": reference.read_text(encoding="utf-8")[:4000]}]
    for title, drive_id in DECKS:
        path = workspace() / f"d_{drive_id}.pdf"
        if not path.is_file():
            raise ValueError(f"Missing downloaded PDF for {title}.")
        source.append({"id": drive_id, "text": title, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                       "url": f"https://drive.google.com/file/d/{drive_id}/view"})
    return source


def index_path(source_hash):
    root = Path(os.getenv("ME4_REVIEWER_INDEX_DIR", "~/voice-agent-tools/ai222-indexes")).expanduser()
    return root / f"{source_hash}.sqlite"


def search_index(source_hash, question):
    words = list(dict.fromkeys(re.findall(r"[^\W_]+", question.lower())))[:24]
    if not words:
        return []
    path = index_path(source_hash)
    if not path.is_file():
        raise KeyError("The reviewer slide index is not ready")
    expression = " OR ".join(f'"{word}"' for word in words)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        broad = db.execute(
            "SELECT citation,text FROM pages WHERE pages MATCH ? ORDER BY bm25(pages) LIMIT 5",
            (expression,)).fetchall()
        focused = []
        if len(words) > 1:
            found = []
            for word in words:
                frequency = db.execute("SELECT count(*) FROM pages WHERE pages MATCH ?", (f'"{word}"',)).fetchone()[0]
                if frequency:
                    found.append((frequency, -len(word), word))
            if found:
                focused = db.execute(
                    "SELECT citation,text FROM pages WHERE pages MATCH ? ORDER BY bm25(pages) LIMIT 3",
                    (f'"{min(found)[2]}"',)).fetchall()
        return [{"citation": citation, "text": text}
                for citation, text in list(dict.fromkeys([*focused, *broad]))[:6]]


class ReviewerTask:
    version = "reviewer-v1"

    def plan(self, brief):
        for index, (title, _) in enumerate(DECKS, 1):
            yield f"extract deck {index}", (), {"index": index, "title": title}
        yield "index finals slides", tuple(f"extract deck {index}" for index in range(1, 6)), {}
        for index, (title, _) in enumerate(DECKS, 1):
            yield f"write deck {index}", (f"extract deck {index}",), {
                "index": index, "title": title, "brief": brief,
            }
        yield "verify reviewer", tuple(f"write deck {index}" for index in range(1, 6)), {}

    def run(self, key, inputs, source, generate):
        if key == "index finals slides":
            rows = [(f"{deck['text']} / PDF page {number}", text)
                    for index, deck in enumerate(source[1:], 1)
                    for number, text in inputs["upstream"][f"extract deck {index}"]]
            path = index_path(digest(source))
            path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(path, timeout=10)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS pages USING fts5(citation UNINDEXED, text)")
                db.execute("DELETE FROM pages")
                db.executemany("INSERT INTO pages VALUES (?, ?)", rows)
            return {"indexed_pages": len(rows)}
        if key == "verify reviewer":
            page = render_reviewer(inputs["upstream"])
            if page.count("<section ") != len(DECKS) or page.count("<details>") < len(DECKS) * 2:
                raise TaskBlocked("The reviewer is missing lessons or quiz answers.")
            return {"html": page}
        index, title = inputs["index"], inputs["title"]
        deck = source[index]
        if key.startswith("extract"):
            path = workspace() / f"d_{deck['id']}.pdf"
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != deck["sha256"]:
                raise TaskBlocked(f"The pinned PDF for {title} is missing or has changed.")
            python = os.getenv("ME4_REVIEWER_PDF_PYTHON", str(workspace() / "venv/bin/python"))
            script = """import json, sys, pymupdf
with pymupdf.open(sys.argv[1]) as doc:
    print(json.dumps([[n, ' '.join(page.get_text().split())[:700]]
                      for n, page in enumerate(doc, 1)]))
"""
            try:
                result = subprocess.run([python, "-c", script, str(path)], capture_output=True,
                                        check=True, timeout=90, encoding="utf-8")
            except (OSError, subprocess.SubprocessError) as exc:
                raise TaskBlocked(f"PDF extraction failed for {title}.") from exc
            pages = [[number, text] for number, text in json.loads(result.stdout) if text]
            if not pages:
                raise TaskBlocked(f"No slide text was extracted for {title}.")
            return pages
        pages = inputs["upstream"][f"extract deck {index}"]
        # Spread the excerpts across the deck so later topics stay represented.
        stride = max(1, (len(pages) + 27) // 28)
        excerpts = [[number, text[:420]] for number, text in pages[::stride]]
        lesson = generate({
            "instruction": "Write an AI222 study lesson from the supplied PDF excerpts. "
                           "Return JSON with exactly these fields: motivation, example, ideas, proof, further "
                           "(nonempty strings), and quiz (at least two items, each with question, answer "
                           "and page). Also return page for the lesson. Use integer PDF page numbers "
                           "from excerpts only. Include a comparison with a related model if supported. "
                           "Use plain text, including for equations.",
            "topic": title, "brief": inputs["brief"], "format": source[0]["text"], "excerpts": excerpts,
        })
        valid_pages = {number for number, _ in excerpts}
        fields = ("motivation", "example", "ideas", "proof", "further")
        quiz = lesson.get("quiz")
        if (not all(isinstance(lesson.get(field), str) and lesson[field].strip() for field in fields)
                or type(lesson.get("page")) is not int or lesson["page"] not in valid_pages
                or not isinstance(quiz, list) or not 2 <= len(quiz) <= 12
                or any(not isinstance(item, dict)
                       or not all(isinstance(item.get(field), str) and item[field].strip()
                                  for field in ("question", "answer"))
                       or type(item.get("page")) is not int or item["page"] not in valid_pages
                       for item in quiz)):
            raise TaskBlocked(f"The model returned an incomplete lesson or invalid slide citations for {title}.")
        return {"title": title, "url": deck["url"], **{field: lesson[field] for field in fields},
                "page": lesson["page"], "quiz": quiz}

    def render(self, brief, outputs):
        return {"index.html": outputs["verify reviewer"]["html"]}


def render_reviewer(lessons):
    navigation, sections = [], []
    for index, lesson in enumerate(lessons.values(), 1):
        title = escape(lesson["title"])
        navigation.append(f'<li><a href="#lesson-{index}">{title}</a></li>')
        url = escape(lesson["url"], quote=True)
        items = []
        for item in lesson["quiz"]:
            items.append(f'<details><summary>{escape(item["question"])}</summary>'
                         f'<p>{escape(item["answer"])}</p><a href="{url}#page={item["page"]}">'
                         f'Lecture PDF, page {item["page"]}</a></details>')
        for field, heading in (("motivation", "Why it matters"), ("example", "Worked example"),
                               ("ideas", "Ideas and slides"), ("proof", "Proof guide"),
                               ("further", "Explore further")):
            items.append(f'<h3>{heading}</h3><p>{escape(lesson[field])}</p>')
        items.append(f'<a href="{url}#page={lesson["page"]}">Lecture PDF, page {lesson["page"]}</a>')
        sections.append(f'<section id="lesson-{index}"><h2>{title}</h2>{"".join(items)}</section>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><title>AI222 finals reviewer</title>'
            '<style>body{font:1rem/1.6 system-ui;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#193044}'
            'section{margin-top:3rem}details{background:#eef4f6;padding:.75rem;margin:.5rem 0}'
            'summary{cursor:pointer;font-weight:600}p{white-space:pre-line}</style>'
            '<main><h1>AI222 finals reviewer</h1><p>Try each question before opening the answer.</p>'
            f'<nav aria-label="Lectures"><ol>{"".join(navigation)}</ol></nav>{"".join(sections)}</main></html>')
