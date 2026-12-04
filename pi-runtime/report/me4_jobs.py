"""Durable, single-worker task execution for the ME4 demo."""
from contextlib import closing, contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
from threading import Event, Thread
from urllib.error import HTTPError, URLError
import uuid


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def digest(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def list_saved_jobs(db):
    return [dict(row) for row in db.execute("""
        SELECT jobs.id, jobs.kind, jobs.collection, jobs.revision, jobs.status, jobs.artifact,
               COALESCE(job_titles.title, substr(json_extract(jobs.brief, '$.objective'), 1, 140)) AS title
        FROM jobs LEFT JOIN job_titles ON job_titles.job = jobs.id
        WHERE jobs.status!='deleted' ORDER BY jobs.rowid
    """)]


class TaskBlocked(ValueError):
    """The job needs input or a configuration change before continuing."""


class JobRunner:
    def __init__(self, root, tasks, snapshot, model, context_chars=40000):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.tasks = tasks
        self.snapshot = snapshot
        self.model = model
        self.context_chars = context_chars
        self.wake = Event()
        self.stop = Event()
        with closing(self.connect()) as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, kind TEXT, collection TEXT, source_hash TEXT,
                    revision INTEGER, brief TEXT, status TEXT, artifact TEXT, error TEXT);
                CREATE TABLE IF NOT EXISTS events(
                    seq INTEGER PRIMARY KEY, job TEXT, kind TEXT, data TEXT);
                CREATE INDEX IF NOT EXISTS job_events ON events(job,seq);
                CREATE TABLE IF NOT EXISTS results(
                    job TEXT, step TEXT, fingerprint TEXT, output TEXT,
                    PRIMARY KEY(job,step,fingerprint));
                CREATE TABLE IF NOT EXISTS attempts(
                    job TEXT, step TEXT, revision INTEGER, token TEXT, status TEXT);
                CREATE TABLE IF NOT EXISTS job_selection(
                    client TEXT PRIMARY KEY, job TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS job_titles(
                    job TEXT PRIMARY KEY, title TEXT NOT NULL);
            """)

        from me4_task_continuity import initialize

        initialize(self)

    def connect(self):
        db = sqlite3.connect(self.root / "jobs.sqlite", timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @contextmanager
    def transaction(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def event(self, db, job, kind, data):
        db.execute("INSERT INTO events(job,kind,data) VALUES(?,?,?)",
                   (job, kind, encode(data)))

    def create(self, kind, collection, objective, *, select_for=None):
        if not isinstance(kind, str) or kind not in self.tasks:
            raise ValueError("Unknown task type")
        if not isinstance(objective, str) or not 0 < len(objective.strip()) <= 4000:
            raise ValueError("Enter a task brief of up to 4,000 characters")
        source = self.snapshot(collection)
        brief = {"objective": objective.strip(), "guidance": [], "corrected": {}}
        with self.transaction() as db:
            existing = None
            if select_for:
                existing = db.execute("SELECT id FROM jobs WHERE status!='deleted' AND kind=? AND collection=? AND "
                                      "source_hash=? ORDER BY rowid DESC LIMIT 1",
                                      (kind, collection, digest(source))).fetchone()
            if existing:
                job = existing["id"]
            else:
                job = uuid.uuid4().hex
                directory = self.root / job
                directory.mkdir()
                self.write(directory / "source.json", encode(source).encode())
                db.execute("INSERT INTO jobs VALUES(?,?,?,?,1,?,'queued',NULL,NULL)",
                           (job, kind, collection, digest(source), encode(brief)))
                self.event(db, job, "created", {"revision": 1, "brief": brief})
            if select_for:
                db.execute("""INSERT INTO job_selection VALUES(?,?)
                    ON CONFLICT(client) DO UPDATE SET job=excluded.job""", (select_for, job))
        self.wake.set()
        return self.status(job)

    def list_jobs(self):
        with closing(self.connect()) as db:
            return list_saved_jobs(db)

    def create_draft(self, client, title):
        """Save a named task until an executable brief and inputs are available."""
        title = " ".join(title.split())
        if not 0 < len(title) <= 140:
            raise ValueError("Enter a task name of up to 140 characters")
        with self.transaction() as db:
            existing = db.execute("""
                SELECT jobs.id FROM jobs JOIN job_titles ON job_titles.job = jobs.id
                WHERE jobs.kind='draft' AND jobs.status!='deleted' AND job_titles.title=? COLLATE NOCASE
            """, (title,)).fetchone()
            job = existing["id"] if existing else uuid.uuid4().hex
            if not existing:
                brief = {"objective": "", "guidance": [], "corrected": {}}
                db.execute("INSERT INTO jobs VALUES(?,'draft',NULL,NULL,1,?,'draft',NULL,NULL)",
                           (job, encode(brief)))
                db.execute("INSERT INTO job_titles VALUES(?,?)", (job, title))
                self.event(db, job, "created", {"revision": 1, "title": title})
            db.execute("""INSERT INTO job_selection VALUES(?,?)
                ON CONFLICT(client) DO UPDATE SET job=excluded.job""", (client, job))
        return self.status(job)

    def selected_job(self, client):
        with closing(self.connect()) as db:
            row = db.execute("SELECT job FROM job_selection WHERE client=?", (client,)).fetchone()
        return row["job"] if row else None

    def select_job(self, client, job):
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status!='deleted'", (job,)).fetchone():
                raise KeyError("Unknown job")
            db.execute("""INSERT INTO job_selection VALUES(?,?)
                ON CONFLICT(client) DO UPDATE SET job=excluded.job""", (client, job))

    def rename(self, job, title):
        if not isinstance(title, str):
            raise ValueError("Enter a task name of up to 140 characters")
        title = " ".join(title.split())
        if not 0 < len(title) <= 140:
            raise ValueError("Enter a task name of up to 140 characters")
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status!='deleted'", (job,)).fetchone():
                raise KeyError("Unknown task")
            db.execute("""INSERT INTO job_titles(job,title) VALUES(?,?)
                          ON CONFLICT(job) DO UPDATE SET title=excluded.title""", (job, title))
        return title

    def delete(self, job):
        with self.transaction() as db:
            row = db.execute("SELECT status FROM jobs WHERE id=? AND status!='deleted'", (job,)).fetchone()
            if row is None:
                raise KeyError("Unknown task")
            if row["status"] == "running":
                raise ValueError("Wait for the task to finish before deleting it.")
            db.execute("UPDATE jobs SET status='deleted' WHERE id=?", (job,))
            db.execute("DELETE FROM job_selection WHERE job=?", (job,))
            self.event(db, job, "deleted", {"previous_status": row["status"]})

    def attach_corpus(self, job, corpus):
        with self.transaction() as db:
            row = db.execute("SELECT kind,collection FROM jobs WHERE id=? AND status!='deleted'",
                             (job,)).fetchone()
            if row is None or row["kind"] != "draft":
                raise ValueError("Select a draft task before attaching a corpus.")
            if row["collection"] != corpus:
                db.execute("UPDATE jobs SET collection=? WHERE id=?", (corpus, job))
                self.event(db, job, "corpus_attached", {"corpus": corpus})

    def status(self, job, after=0):
        with closing(self.connect()) as db:
            db.execute("BEGIN")
            row = db.execute("""
                SELECT jobs.*, COALESCE(job_titles.title, substr(json_extract(jobs.brief, '$.objective'), 1, 140)) AS title
                FROM jobs LEFT JOIN job_titles ON job_titles.job = jobs.id
                WHERE jobs.id=? AND jobs.status!='deleted'
            """, (job,)).fetchone()
            if row is None:
                raise KeyError("Unknown job")
            result = dict(row)
            result["brief"] = json.loads(row["brief"])
            result["events"] = [
                dict(seq=e["seq"], kind=e["kind"], data=json.loads(e["data"]))
                for e in db.execute(
                    "SELECT seq,kind,data FROM events WHERE job=? AND seq>? ORDER BY seq LIMIT 100",
                    (job, after))
            ]
        return result

    def queue_draft(self, client, job, kind, collection, attached, objective, source):
        brief = {"objective": objective, "guidance": [], "corrected": {}}
        with self.transaction() as db:
            row = db.execute("""SELECT jobs.status, jobs.collection FROM jobs
                JOIN job_selection ON job_selection.job=jobs.id
                WHERE jobs.id=? AND job_selection.client=?""", (job, client)).fetchone()
            if row is None or row["status"] != "draft" or row["collection"] != attached:
                raise ValueError("The selected draft or its source changed. Check the active task and try again.")
            directory = self.root / job
            directory.mkdir(exist_ok=True)
            self.write(directory / "source.json", encode(source).encode())
            db.execute("""UPDATE jobs SET kind=?, collection=?, source_hash=?, brief=?, status='queued'
                WHERE id=?""", (kind, collection, digest(source), encode(brief), job))
            self.event(db, job, "queued", {"revision": 1, "brief": brief, "corpus": collection})
        self.wake.set()

    def task_questions(self, job, collection):
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT data FROM events WHERE job=? AND kind='task_answer'
                AND json_extract(data,'$.collection')=? ORDER BY seq DESC LIMIT 4""",
                              (job, collection)).fetchall()
        return [json.loads(row["data"]) for row in reversed(rows)]

    def record_task_answer(self, job, collection, question, answer, *, citations=(), evidence=None):
        from me4_task_continuity import is_workflow_turn

        if is_workflow_turn(question):
            return
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM jobs WHERE id=? AND collection=? AND status!='deleted'",
                          (job, collection)).fetchone():
                self.event(db, job, "task_answer", {
                    "collection": collection, "question": question, "answer": answer, "citations": list(citations),
                    "evidence": evidence,
                })

    def revise(self, job, text, correction=None):
        if not re.fullmatch(r"[a-f0-9]{32}", job):
            raise KeyError("Unknown job")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 2000:
            raise ValueError("Enter a clarification of up to 2,000 characters")
        if correction is not None:
            if not isinstance(correction, dict) or set(correction) != {"label", "old", "new", "source"}:
                raise ValueError("A correction requires label, old, new and source")
            if any(not isinstance(v, str) or not v.strip() or len(v) > 250
                   for v in correction.values()):
                raise ValueError("Correction fields require 1Ã¢â‚¬â€œ250 characters")
            correction = {k: v.strip() for k, v in correction.items()}
        with self.transaction() as db:
            row = db.execute("SELECT revision,brief,kind FROM jobs WHERE id=? AND status!='deleted'", (job,)).fetchone()
            if row is None:
                raise KeyError("Unknown job")
            if row["kind"] == "draft":
                raise ValueError("The draft needs an executable task type and source before it can run.")
            if correction:
                source = json.loads((self.root / job / "source.json").read_text(encoding="utf-8"))
                if not any(r["id"] == correction["source"] and correction["old"] in r["text"]
                           for r in source):
                    raise ValueError("The original value must occur in the selected source")
            revision = row["revision"] + 1
            brief = json.loads(row["brief"])
            if correction and correction["label"] in brief["corrected"]:
                previous = brief["corrected"][correction["label"]]
                if (correction["source"], correction["old"]) != (previous["source"], previous["old"]):
                    raise ValueError("Use the original report source and value when revising a correction")
            event = db.execute(
                "INSERT INTO events(job,kind,data) VALUES(?,'update_applied',?)",
                (job, encode(dict(revision=revision, text=text.strip(), correction=correction)))
            ).lastrowid
            if correction:
                brief["corrected"][correction["label"]] = dict(correction, event=event)
            else:
                brief["guidance"].append(text.strip())
            db.execute("UPDATE jobs SET revision=?,brief=?,status='queued',error=NULL WHERE id=?",
                       (revision, encode(brief), job))
        self.wake.set()

    def retry(self, job):
        with self.transaction() as db:
            changed = db.execute(
                "UPDATE jobs SET status='queued',error=NULL WHERE id=? AND status='blocked'", (job,))
            if changed.rowcount != 1:
                raise ValueError("Only blocked jobs can be retried")
            self.event(db, job, "retry", {})
        self.wake.set()

    def start(self):
        self.thread = Thread(target=self.work, name="long-horizon-worker", daemon=True)
        self.thread.start()

    def work(self):
        # Hold a separate on-host SQLite lock for the worker lifetime. A crash
        # releases it without clocks or blocking transactions in jobs.sqlite.
        with closing(sqlite3.connect(self.root / "worker-lock.sqlite", timeout=0)) as lock:
            try:
                lock.execute("BEGIN EXCLUSIVE")
            except sqlite3.OperationalError:
                logging.exception("Long-horizon worker lock unavailable")
                return
            self.work_locked()

    def work_locked(self):
        with self.transaction() as db:
            db.execute("UPDATE attempts SET status='interrupted' WHERE status='running'")
            db.execute("UPDATE jobs SET status='queued' WHERE status='running'")
        while not self.stop.is_set():
            try:
                self.run_next()
            except Exception:
                logging.exception("Long-horizon worker could not advance")
            self.wake.wait(0.5)
            self.wake.clear()

    def run_next(self):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY rowid LIMIT 1").fetchone()
            if row is None:
                return False
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (row["id"],))
        job, rev = row["id"], row["revision"]
        try:
            self.execute(row)
        except Exception as exc:
            if not isinstance(exc, (TaskBlocked, ValueError, HTTPError, URLError, TimeoutError)):
                logging.exception("Long-horizon job failed")
            message = str(exc)[:350] if isinstance(exc, (ValueError, HTTPError, URLError, TimeoutError)) else "Job failed. Check the service log."
            with self.transaction() as db:
                db.execute("UPDATE attempts SET status='failed' WHERE job=? AND revision=? AND status='running'",
                           (job, rev))
                changed = db.execute(
                    "UPDATE jobs SET status='blocked',error=? WHERE id=? AND revision=?",
                    (message, job, rev))
                if changed.rowcount:
                    self.event(db, job, "blocked", {"revision": rev, "reason": message})
        return True

    def execute(self, row):
        job, rev = row["id"], row["revision"]
        brief = json.loads(row["brief"])
        source = json.loads((self.root / job / "source.json").read_text(encoding="utf-8"))
        if digest(source) != row["source_hash"]:
            raise TaskBlocked("Pinned collection snapshot changed")
        task = self.tasks[row["kind"]]
        outputs = {}
        for key, dependencies, inputs in task.plan(brief):
            inputs = dict(inputs, upstream={name: outputs[name] for name in dependencies})
            fingerprint = digest([task.version, row["source_hash"], key, inputs])
            token = uuid.uuid4().hex
            with self.transaction() as db:
                if not self.matches(db, job, rev):
                    return
                cached = db.execute(
                    "SELECT output FROM results WHERE job=? AND step=? AND fingerprint=?",
                    (job, key, fingerprint)).fetchone()
                if cached:
                    outputs[key] = json.loads(cached["output"])
                    self.event(db, job, "step_reused", {"step": key, "revision": rev})
                    continue
                db.execute("INSERT INTO attempts VALUES(?,?,?,?,'running')", (job, key, rev, token))
                self.event(db, job, "step_started", {"step": key, "revision": rev})
            output = task.run(key, inputs, source, lambda prompt: self.generate(job, rev, prompt))
            with self.transaction() as db:
                current = self.matches(db, job, rev)
                changed = db.execute(
                    "UPDATE attempts SET status=? WHERE token=? AND status='running'",
                    ("done" if current else "superseded", token))
                if not current or not changed.rowcount:
                    return
                outputs[key] = output
                db.execute("INSERT INTO results VALUES(?,?,?,?)", (job, key, fingerprint, encode(output)))
                self.event(db, job, "step_done", {"step": key, "revision": rev})
        files = task.render(brief, outputs)
        version = f"{rev}-{digest(files)[:16]}"
        folder = self.root / job / version
        folder.mkdir(exist_ok=True)
        manifest = {name: hashlib.sha256(content.encode()).hexdigest() for name, content in files.items()}
        for name, content in files.items():
            if not re.fullmatch(r"[a-z][a-z0-9.-]*", name):
                raise ValueError("Invalid artifact filename")
            self.write(folder / name, content.encode())
        self.write(folder / "manifest.json", encode(manifest).encode())
        self.sync_dir(folder.parent)
        for name, expected in manifest.items():
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != expected:
                raise TaskBlocked("Artifact manifest verification failed")
        with self.transaction() as db:
            changed = db.execute(
                "UPDATE jobs SET artifact=?,status='complete',error=NULL WHERE id=? AND revision=? AND status='running'",
                (version, job, rev))
            if changed.rowcount:
                self.event(db, job, "published", {"revision": rev, "artifact": version})

    @staticmethod
    def matches(db, job, revision):
        return db.execute("SELECT 1 FROM jobs WHERE id=? AND revision=? AND status='running'",
                          (job, revision)).fetchone() is not None

    def generate(self, job, rev, prompt):
        # Required inputs stay exact. Older activity stays on disk and enters
        # the model context as ordered, bounded event references.
        with closing(self.connect()) as db:
            if not self.matches(db, job, rev):
                raise TaskBlocked("Revision superseded")
            recent = db.execute(
                "SELECT seq,kind FROM events WHERE job=? ORDER BY seq DESC LIMIT 12",
                (job,)).fetchall()
            archived = db.execute(
                "SELECT MIN(seq),MAX(seq),COUNT(*) FROM events WHERE job=? AND seq<?",
                (job, recent[-1]["seq"] if recent else 0)).fetchone()
        activity = {"recent": [dict(entry) for entry in reversed(recent)],
                    "older_range": list(archived)}
        payload = encode(dict(inputs=prompt, activity=activity))
        if len(payload.encode()) > self.context_chars:
            payload = encode(dict(inputs=prompt))
        if len(payload.encode()) > self.context_chars:
            raise TaskBlocked("Model input exceeds the job context budget")
        if self.stop.is_set():
            raise TaskBlocked("The worker is stopping")
        return self.model(payload)

    @staticmethod
    def sync_dir(path):
        if os.name != "nt":
            descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)

    @classmethod
    def write(cls, path, content):
        temp = path.with_name("." + path.name + ".tmp")
        with temp.open("wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temp.replace(path)
        cls.sync_dir(path.parent)

    def artifact(self, job, version, name):
        if not re.fullmatch(r"[a-f0-9]{32}", job) or not re.fullmatch(r"[0-9]+-[a-f0-9]{16}", version):
            raise KeyError("Unknown artifact")
        if not re.fullmatch(r"[a-z][a-z0-9.-]*", name):
            raise KeyError("Unknown artifact file")
        with closing(self.connect()) as db:
            published = db.execute(
                "SELECT 1 FROM events WHERE job=? AND kind='published' AND json_extract(data,'$.artifact')=?",
                (job, version)).fetchone()
        if not published:
            raise KeyError("Unknown artifact")
        folder = self.root / job / version
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        if name not in manifest:
            raise KeyError("Unknown artifact file")
        body = (folder / name).read_bytes()
        if hashlib.sha256(body).hexdigest() != manifest[name]:
            raise ValueError("Artifact integrity check failed")
        return body
