"""Local browser intake and existing ME4-compatible document endpoints."""
import json
import os
import re
from tempfile import NamedTemporaryFile
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, ProxyHandler

import me4_bundle as bundle
from me4_adapter import Handler as PilotHandler
from me4_jobs import JobRunner
from me4_report_jobs import ReportTask, openrouter_model, snapshot
import me4_reviewer_jobs as reviewer
from me4_corpus_registry import CorpusRegistry
from me4_corpus_website import CorpusWebsiteTask, queue_website
from me4_session_memory import CITATION_REQUEST, REFERENCE
from me4_voice_jobs import parse, progress, resolve_preview, spoken_step, task_corpus_request, voice_job_command


def create_runner():
    tasks = {kind: ReportTask(kind) for kind in ("website", "memo")}
    tasks["reviewer"] = reviewer.ReviewerTask()
    tasks["corpus-website"] = CorpusWebsiteTask()
    root = Path(os.getenv("ME4_JOB_ROOT", "~/me4-jobs")).expanduser()
    return JobRunner(root, tasks, lambda collection: (
        reviewer.snapshot() if collection == reviewer.COLLECTION else snapshot(bundle, collection)),
                     lambda payload: openrouter_model(bundle, payload))


def session_answer(registry, client, keys, question, *, web=False, task=None):
    is_zip = len(keys) == 1 and re.fullmatch(r"[a-f0-9]{32}", keys[0])
    if not is_zip and any(key not in registry.entries() for key in keys):
        raise KeyError("Unknown corpus")
    scope = json.dumps([task, sorted(keys)])
    epoch, history, older = registry.memory.context(client, scope, question)
    if CITATION_REQUEST.fullmatch(question):
        sources = history[-1]["sources"] if history else []
        text = ("The previous answer cited " + "; ".join(sources) + "." if sources
                else "The previous answer had no verified citations.")
        result = dict(answer=text, cited=sources,
                      route="citation-followup" if sources else "citation-unavailable")
    elif is_zip:
        result = bundle.answer(keys[0], question, history, web)
    else:
        query = question
        substantive = [turn for turn in history if not CITATION_REQUEST.fullmatch(turn["question"])]
        if substantive and REFERENCE.search(question):
            earlier = older or substantive[-1]["question"]
            query = f"{question}\nEarlier user question for context: {earlier}"

        def lookup():
            try:
                return bundle.lookup_web(question)
            except (URLError, TimeoutError, KeyError, IndexError, ValueError, RuntimeError):
                return []

        def model(payload):
            return openrouter_model(bundle, payload)

        grounded = (registry.answer(keys[0], query, model, lookup=lookup if web else None)
                    if len(keys) == 1 else
                    registry.answer_many(keys, query, model, lookup=lookup if web else None))
        result = dict(grounded, answer=grounded["reply"], cited=grounded["sources"],
                      route="registered-corpus")
    result["turn_id"] = registry.memory.record(client, scope, epoch, question,
                                               result["answer"], result["cited"])
    return dict(result, reply=result["answer"], sources=result["cited"], session=client)


def answer_task_documents(runner, registry, client, question):
    selected = runner.selected_job(client)
    if not selected:
        return "Select a saved task first."
    job = runner.status(selected)
    collection = job["collection"]
    if not collection:
        return f"{job['title']} has no source attached. Upload its ZIP or attach a registered corpus."
    if re.fullmatch(r"[a-f0-9]{32}", collection):
        state = bundle.status(collection)["state"]
        if state not in {"ready", "offline-ready", "embedding"}:
            return f"The ZIP for {job['title']} is {state}."
    else:
        if collection not in registry.entries():
            return f"The saved source for {job['title']} is unavailable."
    web = bool(re.search(r"\b(?:web|internet|online)\b", question, re.I))
    reply = session_answer(registry, client, [collection], question, web=web, task=selected)["answer"]
    runner.record_task_answer(selected, collection, question, reply)
    return reply


def prepare_reviewer_delivery(runner, client, target):
    job, problem = resolve_preview(runner, client, target)
    if problem:
        return {"reply": problem}
    if job["kind"] not in {"reviewer", "corpus-website"}:
        return {"reply": "Telegram preview delivery is available for reviewer and corpus website jobs."}
    base = os.getenv("ME4_REVIEWER_LAN_BASE", "").rstrip("/")
    url = urlsplit(base)
    if url.scheme not in {"http", "https"} or not url.hostname or url.hostname in {"localhost", "127.0.0.1", "::1"}:
        return {"reply": "A LAN address for the reviewer preview is not configured."}
    prefix = "ai222-reviewer" if job["kind"] == "reviewer" else "corpus-website"
    name = f"{prefix}-{job['id']}-{job['artifact']}.html"
    try:
        html = runner.artifact(job["id"], job["artifact"], "index.html")
        destination = reviewer.workspace() / name
        with NamedTemporaryFile(dir=destination.parent, prefix=".reviewer-", delete=False) as temporary:
            pending = Path(temporary.name)
            try:
                temporary.write(html)
                temporary.close()
                pending.replace(destination)
            finally:
                pending.unlink(missing_ok=True)
        link = f"{base}/{name}"
        with build_opener(ProxyHandler({})).open(link, timeout=3) as response:
            if response.read(len(html) + 1) != html:
                return {"reply": "The LAN preview did not match the saved reviewer. Nothing was sent."}
    except (OSError, ValueError, KeyError):
        return {"reply": "I couldn't verify the LAN reviewer preview. Nothing was sent."}
    return {"reply": None, "telegram_text": f"{job['title']} — verified preview (Pi Wi-Fi or VPN)\n{link}"}


def demo_page():
    script = Path(__file__).with_name("me4_job_panel.js").read_text(encoding="utf-8")
    return PAGE.replace("/* JOB_PANEL_SCRIPT */", script)

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>ME4 document QA</title><style>body{font:16px/1.5 system-ui;max-width:54rem;margin:3rem auto;padding:0 1rem;color:#182833}section{margin:1.5rem 0}button,input,textarea{font:inherit}textarea{width:100%;min-height:4rem}pre,output{white-space:pre-wrap;overflow-wrap:anywhere}button{padding:.35rem .8rem}small{color:#465965}.job-layout{display:grid;grid-template-columns:minmax(10rem,1fr) 3fr;gap:1rem}
#job-list{list-style:none;padding:0}#job-list li{margin:.5rem 0}
#job-list button{text-align:left;width:100%;overflow-wrap:anywhere}
#job-list button[aria-current=true]{font-weight:bold;border:2px solid #182833}
@media(max-width:42rem){.job-layout{grid-template-columns:1fr}}</style>
<h1>ME4 document QA</h1><section><label>Document ZIP <input id="file" type="file" accept=".zip"></label> <label><input id="offline" type="checkbox" checked> Offline collection (local excerpts only)</label> <label><input id="attach" type="checkbox"> Attach to the selected session</label> <button id="upload">Index ZIP</button>
<p id="state"></p><small id="collection"></small><details><summary>File inventory</summary><pre id="inventory"></pre></details></section>
<section><label for="qa-source">Question source</label> <select id="qa-source"><option value="">Uploaded ZIP</option></select><p><label for="q">Question</label><textarea id="q"></textarea><label><input id="web" type="checkbox"> Include web sources</label> <button id="ask">Ask</button></p></section>
<output id="answer"></output><pre id="sources"></pre>
<section id="job-panel">
<h2>Saved sessions</h2>
<div class="job-layout">
<nav aria-label="Saved sessions">
<button id="job-new">New session</button>
<ul id="job-list"></ul>
</nav>
<div>
<div id="job-create">
<label for="job-kind">Deliverable</label>
<select id="job-kind"><option value="website">Website</option><option value="memo">Briefing memo</option></select>
<label><input type="checkbox" id="job-pilot" checked> Use AI-221 pilot report</label>
<label for="job-brief">Task brief</label>
<textarea id="job-brief" maxlength="4000">Create a website showcasing the report, its context, methodology, results and discussion.</textarea>
<button id="job-start">Start session</button>
</div>
<button id="job-mic" hidden>Speak</button>
<p id="job-voice" role="status"></p>
<details id="job-voice-help" hidden><summary>Voice commands</summary>
<p>Say “Start website” or “Start memo” followed by the brief, “Open session 2”,
“List sessions”, “Status”, or “Clarify” followed by an update. Say “Confirm”
to submit a dictated brief or update.</p>
<p>Your browser may send speech to its speech recognition provider.</p>
</details>
<p id="job-status" role="status"></p>
<p id="job-error" role="alert"></p>
<div id="job-detail" hidden>
<h3 id="job-title"></h3>
<p><a id="job-preview" hidden target="_blank" rel="noopener">Open current preview</a>
<a id="job-download" hidden download>Download HTML</a></p>
<label for="job-update">Clarification</label>
<textarea id="job-update" maxlength="2000"></textarea>
<details><summary>Correct a report value</summary>
<label>Field <input id="correction-label" maxlength="250"></label>
<label>Original <input id="correction-old" maxlength="250"></label>
<label>Replacement <input id="correction-new" maxlength="250"></label>
<label>Source ID <input id="correction-source" maxlength="250"></label>
</details>
<button id="job-steer">Apply update</button> <button id="job-retry" hidden>Retry blocked job</button>
<details><summary>Session activity</summary><pre id="job-events"></pre></details>
</div></div></div>
</section>
<script>
const el=id=>document.getElementById(id);let collection=localStorage.me4Collection||'',timer;
async function refreshCorpora(){const data=await request('/corpora');const select=el('qa-source');select.options.length=1;for(const corpus of data.corpora)select.add(new Option(corpus.title,corpus.id));select.value=data.active_corpus||'';}
async function request(url,options){const r=await fetch(url,options),v=await r.json();if(!r.ok)throw Error(v.error||r.status);return v}
async function refresh(){if(!collection)return;el('collection').textContent='Collection '+collection;try{let s=await request('/status?collection='+collection);el('state').textContent=s.state+' Â· '+s.records+' records Â· '+s.embedded+' embedded';el('inventory').textContent=s.files.map(f=>f.name+' â€” '+f.state+' '+f.detail).join('\n');if(['extracting','embedding'].includes(s.state))timer=setTimeout(refresh,1500)}catch(e){el('state').textContent=e.message}}
el('upload').onclick=async()=>{try{const f=el('file').files[0];if(!f)return;clearTimeout(timer);const r=await request('/upload?offline='+(el('offline').checked?'1':'0')+'&attach='+(el('attach').checked?'1':'0'),{method:'POST',body:f});collection=localStorage.me4Collection=r.collection;await request('/corpora/selection',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({corpus:null})});el('qa-source').value='';el('answer').textContent='';el('sources').textContent='';refresh()}catch(e){el('state').textContent=e.message}};
el('ask').onclick=async()=>{const question=el('q').value.trim();if(!question)return;el('ask').disabled=true;el('answer').textContent='Searchingâ€¦';try{await refreshCorpora();const source=el('qa-source').value||collection;if(!source)throw Error('Select a corpus or upload a ZIP first.');let r=await request('/ask',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({collection:source,question,session:'pi-voice',web:el('web').checked})});el('answer').textContent=r.answer;el('sources').textContent=[r.route,...r.cited].filter(Boolean).join('\n')}catch(e){el('answer').textContent=e.message}finally{el('ask').disabled=false}};el('qa-source').onchange=async()=>{try{await request('/corpora/selection',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({corpus:el('qa-source').value||null})});el('answer').textContent='';el('sources').textContent=''}catch(e){el('answer').textContent=e.message}};refresh();refreshCorpora().catch(e=>{el('state').textContent=e.message});
/* JOB_PANEL_SCRIPT */
</script></html>""".replace("join('\n')","join('\\n')")


class Handler(PilotHandler):
    jobs = None
    corpora = None

    def serve_jobs(self, url):
        path = url.path.split("/")
        if path[2:] == ["voice", "milestone"]:
            args = parse_qs(url.query)
            client = args.get("client", ["pi-voice"])[0]
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", client):
                raise ValueError("Invalid voice client")
            after = int(args.get("after", ["0"])[0])
            job = self.jobs.selected_job(client)
            if not job:
                self._json({"cursor": after, "reply": None})
                return
            details = self.jobs.status(job, after)
            events = details["events"]
            reply = None
            if details["kind"] in {"reviewer", "corpus-website"}:
                title = details["title"]
                for event in events:
                    data = event["data"]
                    if event["kind"] == "step_done":
                        reply = f"{title} update. Completed {spoken_step(data['step'])}."
                    elif event["kind"] == "blocked":
                        reply = f"{title} is blocked. {data['reason']}"
                    elif event["kind"] == "published":
                        reply = f"The preview for {title} is ready in the job dashboard."
            self._json({"cursor": events[-1]["seq"] if events else after, "reply": reply})
            return
        if len(path) < 3 or not re.fullmatch(r"[a-f0-9]{32}", path[2]):
            raise KeyError("Unknown job")
        job = path[2]
        if len(path) == 3:
            after = int(parse_qs(url.query).get("after", ["0"])[0])
            self._json(self.jobs.status(job, after))
        elif path[3:] == ["slide-search"]:
            data = self.jobs.status(job)
            if data["kind"] != "reviewer":
                raise KeyError("This job does not have a reviewer slide index")
            question = parse_qs(url.query).get("q", [""])[0][:500]
            self._json({"pages": reviewer.search_index(data["source_hash"], question)})
        elif path[3:] == ["preview"]:
            data = self.jobs.status(job)
            if not data["artifact"]:
                raise KeyError("The job has no verified preview yet")
            self.send_response(303)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Location", f"/jobs/{job}/artifacts/{data['artifact']}/index.html")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif len(path) == 6 and path[3] == "artifacts":
            body = self.jobs.artifact(job, path[4], path[5])
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.send_header("Cache-Control", "private, max-age=3600, immutable")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            raise KeyError("Unknown job endpoint")

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            body = demo_page().encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif url.path == "/corpora":
            self._json(self.corpora.inventory("pi-voice"))
        elif url.path == "/jobs":
            self._json({"jobs": self.jobs.list_jobs(),
                        "active_job": self.jobs.selected_job("pi-voice")})
        elif url.path.startswith("/jobs/"):
            try:
                self.serve_jobs(url)
            except (KeyError, FileNotFoundError) as exc:
                self._json({"error": str(exc)}, 404)
            except ValueError as exc:
                self._json({"error": str(exc)}, 400)
        elif url.path == "/status":
            try:
                self._json(bundle.status(parse_qs(url.query)["collection"][0]))
            except (ValueError,KeyError) as exc:
                self._json({"error":str(exc)},400)
        else:
            super().do_GET()

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                self._json({"error":"Cross-origin request denied"},403)
                return
            if urlsplit(self.path).path == "/upload":
                length = int(self.headers.get("Content-Length",0))
                if not 0 < length <= 128*1024*1024:
                    raise ValueError("ZIP size must be between 1 byte and 128 MiB")
                options = parse_qs(urlsplit(self.path).query)
                selected = None
                if options.get("attach") == ["1"]:
                    client = options.get("client", ["pi-voice"])[0]
                    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", client):
                        raise ValueError("Invalid voice client")
                    selected = self.jobs.selected_job(client)
                    if not selected or self.jobs.status(selected)["status"] != "draft":
                        raise ValueError("Select a draft task before attaching a ZIP")
                collection = bundle.create(self.rfile.read(length), options.get("offline") == ["1"])
                if selected:
                    self.jobs.attach_corpus(selected, collection)
                self._json({"collection": collection, "attached_task": selected}, 202)
                return
            if self.path == "/jobs/voice/corpus":
                body = self._body()
                client = body.get("client", "pi-voice")
                if not isinstance(client, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", client):
                    raise ValueError("Invalid voice client")
                if "selection" in body:
                    self._json(self.corpora.select(client, body["selection"]))
                    return
                if "rename" in body:
                    self._json(self.corpora.rename(body["corpus"], body["rename"]))
                    return
                if "describe" in body:
                    keys = body["describe"]
                    if not isinstance(keys, list) or not 1 <= len(keys) <= 40 or not all(
                            isinstance(key, str) for key in keys):
                        raise ValueError("Choose between one and forty corpora.")
                    self._json({"reply": " ".join(self.corpora.describe(key) for key in keys)})
                    return
                if "pdf_count" in body:
                    key = body["pdf_count"]
                    if not isinstance(key, str):
                        raise ValueError("Select a corpus first.")
                    self._json({"reply": self.corpora.pdf_count(key)})
                    return
                if "question" not in body:
                    self._json(self.corpora.inventory(client))
                    return
                question = body["question"]
                if not isinstance(question, str) or not 0 < len(question.strip()) <= 2000:
                    raise ValueError("Enter a corpus question of up to 2,000 characters")
                if "corpora" in body:
                    keys = body["corpora"]
                    if not isinstance(keys, list) or not 2 <= len(keys) <= 4 or not all(
                            isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
                        raise ValueError("Choose two to four different corpora.")
                    self._json(session_answer(self.corpora, client, keys, question, web=body.get("web") is True))
                    return
                key = body.get("corpus") or self.corpora.selected(client)
                if key is None:
                    self._json({"reply": None, "sources": []})
                    return
                self._json(session_answer(self.corpora, client, [key], question, web=body.get("web") is True))
                return
            if self.path == "/corpora/selection":
                self._json(self.corpora.select("pi-voice", self._body()["corpus"]))
                return
            if self.path == "/corpora/rename":
                body = self._body()
                self._json(self.corpora.rename(body["corpus"], body["title"]))
                return
            if self.path == "/jobs/voice/selection":
                job = self._body()["job"]
                if not isinstance(job, str) or not re.fullmatch(r"[a-f0-9]{32}", job):
                    raise ValueError("Invalid job ID")
                self.jobs.select_job("pi-voice", job)
                self._json({"active_job": job})
                return
            if self.path == "/jobs/voice":
                body = self._body()
                text, client = body["text"], body.get("client", "pi-voice")
                reply = voice_job_command(self.jobs, text, client)
                command = parse(text)
                if command and command[0] == "attach_task_corpus":
                    draft, source = task_corpus_request(text)
                    self._json({"reply": self.corpora.attach_draft(client, draft, source) if source else
                                "Which corpus should I attach to the task?"})
                elif command and command[0] == "send_preview":
                    self._json(prepare_reviewer_delivery(self.jobs, client, command[1]))
                elif command and command[0] == "build_task_website":
                    self._json({"reply": queue_website(self.jobs, self.corpora, client, command[1])})
                elif command and command[0] == "ask_task_documents":
                    self._json({"reply": answer_task_documents(self.jobs, self.corpora, client, command[1])})
                elif command and command[0] == "last_task_question":
                    selected = self.jobs.selected_job(client)
                    job = self.jobs.status(selected) if selected else None
                    history = self.jobs.task_questions(selected, job["collection"]) if job else []
                    reply = ("Your last saved question for this task was: " + history[-1]["question"]
                             if history else "This task has no saved document questions yet.")
                    self._json({"reply": reply})
                elif command and command[0] == "milestone_progress":
                    job = self.jobs.selected_job(client)
                    if job:
                        details = self.jobs.status(job)
                        reply = progress(details)
                        if details["kind"] in {"reviewer", "corpus-website"}:
                            reply += " I announce verified milestones as they happen."
                    else:
                        reply = "No saved task is selected."
                    self._json({"reply": reply})
                else:
                    self._json({"reply": reply})
                return
            if self.path == "/jobs":
                body = self._body()
                self._json(self.jobs.create(body["kind"], body["collection"], body["objective"]), 202)
                return
            match = re.fullmatch(r"/jobs/([a-f0-9]{32})/(updates|retry|rename|delete)", self.path)
            if match:
                job, action = match.groups()
                if action == "rename":
                    body = self._body()
                    self._json({"id": job, "title": self.jobs.rename(job, body["title"])})
                    return
                if action == "delete":
                    self.jobs.delete(job)
                    self._json({"id": job, "active_job": self.jobs.selected_job("pi-voice")})
                    return
                if action == "updates":
                    body = self._body()
                    self.jobs.revise(job, body["text"], body.get("correction"))
                else:
                    self.jobs.retry(job)
                self._json({"accepted": True}, 202)
                return
            if self.path not in ("/ask","/answer","/retrieve"):
                return super().do_POST()
            req = self._body()
            collection = req.get("collection","")
            if self.path == "/ask" and "session" in req:
                session = req["session"]
                question = req.get("question")
                if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", session):
                    raise ValueError("Invalid session")
                if not isinstance(question, str) or not 0 < len(question.strip()) <= 2000:
                    raise ValueError("Enter a question of up to 2,000 characters")
                if not isinstance(collection, str) or not collection:
                    raise ValueError("Select a collection first.")
                self._json(session_answer(self.corpora, session, [collection], question,
                                          web=req.get("web") is True))
                return
            if self.path == "/ask" or (re.fullmatch("[a-f0-9]{32}",collection)
                                       and req.get("mode","e2e") == "e2e"):
                if self.path == "/retrieve":
                    rows,route = bundle.retrieve(collection,req["question"])
                    self._json({"pages":[row["id"] for row in rows[:int(req.get("k",10))]],"route":route})
                else:
                    result = bundle.answer(collection,req["question"],req.get("history"),req.get("web",False))
                    if self.path == "/answer":
                        body = ("data: "+json.dumps({"delta":result["answer"]})+"\n\n"+
                                "data: "+json.dumps({"done":True,"cited":result["cited"]})+"\n\n").encode()
                        self.send_response(200)
                        self.send_header("Content-Type","text/event-stream")
                        self.send_header("Content-Length",str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    else:
                        self._json(result)
                return
            if self.path == "/answer":
                return self._stream_answer(req)
            from me4_adapter import retrieve
            self._json({"pages":retrieve(collection,req["question"],int(req.get("k",10)))})
        except Exception as exc:
            self._json({"error":str(exc)[:250]},400 if isinstance(exc,(ValueError,KeyError)) else 502)


class DemoServer(ThreadingHTTPServer):
    request_queue_size = 64


if __name__ == "__main__":
    bundle.resume()
    Handler.jobs = create_runner()
    Handler.corpora = CorpusRegistry(Handler.jobs)
    Handler.jobs.start()
    DemoServer(("127.0.0.1",int(os.getenv("ME4_DEMO_PORT",8014))),Handler).serve_forever()
