"""Regression checks for revision fencing and recovery with a fixture model."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from me4_jobs import JobRunner, TaskBlocked
from me4_report_jobs import ReportTask, openrouter_model


SOURCE = [
    {"id": "report-01", "text": "Background context objective methodology method data experiment."},
    {"id": "report-02", "text": "Results performance metrics discussion implications. Orchid 42 kg; Cedar 27 kg."},
]


class JobTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.tasks = {kind: ReportTask(kind) for kind in ("website", "memo")}
        self.callback = None
        self.calls = []
        self.runner = JobRunner(Path(self.temp.name), self.tasks, lambda _: SOURCE, self.model)

    def model(self, payload):
        data = json.loads(payload)["inputs"]
        self.calls.append(data)
        if self.callback:
            callback, self.callback = self.callback, None
            callback()
        updates = data["corrections"]
        if "bars" in data["instruction"]:
            return {"unit": "kg", "bars": [
                {"label": "Orchid", "value": "42", "source": "report-02"},
                {"label": "Cedar", "value": "27", "source": "report-02"},
                *([{"label": "Orchid", "value": updates[0]["new"], "source": updates[0]["id"]}]
                  if updates else []),
                *([{"label": "Orchid", "value": "27", "source": "report-02"}]
                  if updates and "previous chart" not in data["instruction"] else []),
            ]}
        if data["section"] == "summary":
            return {"text": "Buod" if "Filipino summary" in data["guidance"] else "Grounded summary"}
        refs = [entry["id"] for entry in data["evidence"]]
        if updates:
            refs.append(updates[0]["id"])
        return {"text": "Grounded text", "citations": refs}

    def test_steering_reuses_evidence_and_fences_inflight_publication(self):
        runner = self.runner
        job = runner.create("website", "fixture", "Website with a chart")["id"]
        self.assertTrue(runner.run_next())
        first = runner.status(job)["artifact"]
        self.assertIn(b"42 kg", runner.artifact(job, first, "index.html"))
        runner.revise(job, "Filipino summary")
        self.callback = lambda: runner.revise(job, "Correct Orchid", {
            "label": "Orchid", "old": "42", "new": "49", "source": "report-02",
        })
        runner.run_next()
        self.assertEqual(runner.status(job)["artifact"], first)
        self.assertEqual(runner.status(job)["status"], "queued")
        runner.run_next()
        state = runner.status(job)
        self.assertEqual(state["status"], "complete")
        self.assertEqual(state["revision"], 3)
        self.assertTrue(any(event["kind"] == "step_reused" for event in state["events"]))
        body = runner.artifact(job, state["artifact"], "index.html")
        self.assertIn(b"Buod", body)
        self.assertIn(b"Sources used by the summarized sections: report-01, report-02", body)
        self.assertEqual(body.count(b"49 kg"), 1)
        self.assertTrue(any("previous chart" in call["instruction"] for call in self.calls))
        self.assertNotIn(b"42 kg", body)
        self.assertIn(b"the report lists 42", body)
        corrected_inputs = [row for call in self.calls if call.get("section") and call.get("corrections")
                            for row in call.get("evidence", []) if row["id"] == "report-02"]
        self.assertTrue(corrected_inputs)
        self.assertTrue(all("[superseded value] kg" in row["text"] for row in corrected_inputs))
        self.assertIn(b"42 kg", runner.artifact(job, first, "index.html"))

    def test_pending_worker_restart_and_memo(self):
        job = self.runner.create("memo", "fixture", "Draft a memo")["id"]
        with self.runner.transaction() as db:
            db.execute("UPDATE jobs SET status='running' WHERE id=?", (job,))
            db.execute("INSERT INTO attempts VALUES(?, 'write:results', 1, 'old', 'running')", (job,))
        replacement = JobRunner(Path(self.temp.name), self.tasks, lambda _: SOURCE, self.model)
        replacement.start()
        try:
            from time import monotonic, sleep
            deadline = monotonic() + 5
            while replacement.status(job)["status"] != "complete" and monotonic() < deadline:
                sleep(0.02)
            state = replacement.status(job)
            self.assertEqual(state["status"], "complete")
            self.assertIn(b"Briefing memo", replacement.artifact(job, state["artifact"], "index.html"))
            with closing(replacement.connect()) as db:
                self.assertEqual(db.execute("SELECT status FROM attempts WHERE token='old'").fetchone()[0],
                                 "interrupted")
        finally:
            replacement.stop.set()
            replacement.wake.set()
            replacement.thread.join(2)

    def test_http_job_panel_and_versioned_preview(self):
        import importlib.util
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        from types import SimpleNamespace
        from unittest.mock import patch
        from urllib.request import Request, urlopen

        class PilotHandler(BaseHTTPRequestHandler):
            def _body(self):
                return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            def _json(self, value, status=200):
                body = json.dumps(value).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        spec = importlib.util.spec_from_file_location("fixture_demo", Path(__file__).with_name("me4_demo_server.py"))
        demo = importlib.util.module_from_spec(spec)
        with patch.dict("sys.modules", {"me4_bundle": SimpleNamespace(),
                                        "me4_adapter": SimpleNamespace(Handler=PilotHandler)}):
            spec.loader.exec_module(demo)
        demo.Handler.jobs = self.runner
        with ThreadingHTTPServer(("127.0.0.1", 0), demo.Handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                with urlopen(url, timeout=5) as response:
                    self.assertIn(b'job-panel', response.read())
                request = Request(url + "/jobs", json.dumps({
                    "kind": "website", "collection": "fixture", "objective": "Draft a website",
                }).encode(), {"Content-Type": "application/json"})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 202)
                    job = json.load(response)["id"]
                other = self.runner.create("memo", "fixture", "Policy briefing")["id"]
                with urlopen(url + "/jobs", timeout=5) as response:
                    self.assertEqual([row["id"] for row in json.load(response)["jobs"]], [other, job])
                for command, expected in (
                    ("switch to the website job", "Draft a website"),
                    ("this job", "Draft a website"),
                    ("switch to job one", "Policy briefing"),
                    ("status of this job", "Policy briefing"),
                    ("Is my website finished?", "Draft a website"),
                    ("Any updates on my websites?", "Draft a website"),
                    ("Can you list the recent jobs that you have?", "Task 2, Draft a website"),
                    ("List the recent jobs that you are have.", "Task 1, Policy briefing"),
                    ("Which job is currently active right now?", "Policy briefing"),
                    ("check what task are you currently on", "Policy briefing"),
                    ("Select task number 2", "Draft a website"),
                    ("I meant task number 2", "Task 2, Draft a website"),
                    ("Select task 1", "Policy briefing"),
                    ("Which task is currently running?", "No report task is running."),
                    ("Delete this task", "Deleting saved report tasks is unavailable."),
                ):
                    voice_request = Request(url + "/jobs/voice", json.dumps({"text": command}).encode(),
                                            {"Content-Type": "application/json"})
                    with urlopen(voice_request, timeout=5) as response:
                        self.assertIn(expected, json.load(response)["reply"])
                self.assertEqual(self.runner.selected_job("pi-voice"), other)
                selection = Request(url + "/jobs/voice/selection", json.dumps({"job": job}).encode(),
                                    {"Content-Type": "application/json"})
                with urlopen(selection, timeout=5) as response:
                    self.assertEqual(json.load(response)["active_job"], job)
                with urlopen(url + "/jobs", timeout=5) as response:
                    self.assertEqual(json.load(response)["active_job"], job)
                rename_request = Request(
                    url + "/jobs/voice", b'{"text":"Rename this task to Pilot Website"}',
                    {"Content-Type": "application/json"},
                )
                with urlopen(rename_request, timeout=5) as response:
                    self.assertIn("Pilot Website", json.load(response)["reply"])
                with urlopen(url + "/jobs", timeout=5) as response:
                    self.assertEqual(json.load(response)["jobs"][1]["title"], "Pilot Website")
                rename_request = Request(
                    url + f"/jobs/{job}/rename", b'{"title":"Forecasting Report"}',
                    {"Content-Type": "application/json"},
                )
                with urlopen(rename_request, timeout=5) as response:
                    self.assertEqual(json.load(response)["title"], "Forecasting Report")
                with urlopen(url + f"/jobs/{job}", timeout=5) as response:
                    record = json.load(response)
                    self.assertEqual(record["title"], "Forecasting Report")
                    self.assertEqual(record["brief"]["objective"], "Draft a website")
                    self.assertEqual(record["revision"], 1)
                self.runner.run_next()
                with urlopen(url + f"/jobs/{job}/preview", timeout=5) as response:
                    self.assertIn("/artifacts/", response.url)
                    self.assertIn(b"Report overview", response.read())
                request = Request(url + f"/jobs/{job}/updates", b'{"text":"Filipino summary"}',
                                  {"Content-Type": "application/json"})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 202)
                context_request = Request(url + "/jobs/voice",
                                          b'{"text":"What is the active task about?"}',
                                          {"Content-Type": "application/json"})
                with urlopen(context_request, timeout=5) as response:
                    reply = json.load(response)["reply"]
                    self.assertIn("Objective: Draft a website", reply)
                    self.assertIn("Latest instruction: Filipino summary", reply)
                    self.assertIn("revision 2", reply)
                self.runner.run_next()
                self.runner.run_next()
                with urlopen(url + f"/jobs/{job}?after=0", timeout=5) as response:
                    self.assertEqual(json.load(response)["revision"], 2)
                for command, expected in (
                    ("Find the task with revision two", "Task 2, Forecasting Report"),
                    ("Which task is at revision two?", "revision 2"),
                    ("Switch to the task with revision two", "Selected task"),
                    ("Switch to revision 9", "No saved task is currently at revision 9"),
                ):
                    req = Request(url + "/jobs/voice", json.dumps({"text": command}).encode(),
                                  {"Content-Type": "application/json"})
                    with urlopen(req, timeout=5) as response:
                        self.assertIn(expected, json.load(response)["reply"])
                with urlopen(url + f"/jobs/{job}/preview", timeout=5) as response:
                    self.assertIn(b"Buod", response.read())
            finally:
                server.shutdown()
                thread.join(5)

    def test_voice_switch_accepts_a_slow_task_service_confirmation(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from threading import Thread
        from time import sleep
        from me4_voice_jobs import request_voice_reply

        class DelayedSelection(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                sleep(2.2)
                body = b'{"reply":"Selected task two."}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), DelayedSelection) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                self.assertEqual(request_voice_reply(server.server_port, "Switch to task two"),
                                 "Selected task two.")
            finally:
                server.shutdown()
                thread.join(5)

    def test_model_retries_malformed_structured_output(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        def response(content):
            return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}

        api = Mock(side_effect=[response(None), response("not JSON"), response('```json\n{"text":"ok"}\n```')])
        with patch("me4_report_jobs.time.sleep"), self.assertLogs(level="WARNING") as log:
            result = openrouter_model(SimpleNamespace(MODEL="fixture", api=api), "{}")
        self.assertEqual(result, {"text": "ok"})
        self.assertEqual(api.call_count, 3)
        self.assertEqual(api.call_args.args[1]["response_format"], {"type": "json_object"})
        self.assertNotIn("not JSON", " ".join(log.output))

        api = Mock(return_value=response(""))
        with patch("me4_report_jobs.time.sleep"), self.assertLogs(level="WARNING"):
            with self.assertRaisesRegex(TaskBlocked, "three attempts"):
                openrouter_model(SimpleNamespace(MODEL="fixture", api=api), "{}")
        self.assertEqual(api.call_count, 3)

    def test_filipino_summary_retries_an_english_response(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        def response(text):
            return {"choices": [{"message": {"content": json.dumps({"text": text})}, "finish_reason": "stop"}]}

        api = Mock(side_effect=[response("The report forecasts temperature."),
                                response("Ang ulat ay tungkol sa mga temperatura ng planta.")])
        with patch("me4_report_jobs.time.sleep"), self.assertLogs(level="WARNING"):
            result = openrouter_model(SimpleNamespace(MODEL="fixture", api=api),
                                      '{"inputs":{"output_language":"Filipino"}}')
        self.assertTrue(result["text"].startswith("Ang ulat"))
        self.assertEqual(api.call_count, 2)
        self.assertIn("Tagalog", api.call_args.args[1]["messages"][0]["content"])

    def test_chart_rejects_a_substitute_for_a_requested_value(self):
        evidence = [{"id": "report-01", "text": "A 5.83 kg, B 7.86 kg, C 7.73 kg"}]
        bars = [
            {"label": "A", "value": "5.83", "source": "report-01"},
            {"label": "C", "value": "7.73", "source": "report-01"},
        ]
        with self.assertRaisesRegex(TaskBlocked, "omitted a value"):
            ReportTask.chart_data(evidence, [], ["Chart 5.83 versus 7.86"], lambda _: {
                "unit": "kg", "bars": bars,
            })

    def test_context_guard_blocks_without_provider_call(self):
        self.runner.context_chars = 128
        job = self.runner.create("website", "fixture", "Draft a website")["id"]
        self.runner.run_next()
        self.assertEqual(self.runner.status(job)["status"], "blocked")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
