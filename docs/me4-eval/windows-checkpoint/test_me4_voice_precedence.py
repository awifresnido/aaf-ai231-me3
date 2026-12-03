"""Replay ordinary voice turns with a saved session and a selected corpus."""
import asyncio
import os
import unittest
from unittest.mock import patch

from me4_voice_jobs import calendar_question, route_corpus_question, route_voice_job


class VoicePrecedenceTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"ME4_VOICE_JOB_PORT": "8017", "ME4_VOICE_JOB_DB": "fixture"})
        env.start()
        self.addCleanup(env.stop)
        self.requests = []

    def registry(self, port, fields):
        self.requests.append(fields)
        if "question" in fields:
            return {"reply": "Fixture citation"}
        return {"active_corpus": "ai222-finals",
                "corpora": [{"id": "ai222-finals", "title": "corpus two"}]}

    def test_dates_bypass_both_document_routes(self):
        with patch("me4_voice_jobs.corpus_request", self.registry):
            for question in ("What's the date today?", "Give me the date today.", "What day is it today?"):
                self.assertTrue(calendar_question(question))
                self.assertIsNone(asyncio.run(route_voice_job(question)))
                self.assertEqual(asyncio.run(route_corpus_question(question, True)), (None, True))
        self.assertFalse(self.requests)
        self.assertFalse(calendar_question("What is the date on the report?"))

    def test_corpus_status_reads_registry_without_searching(self):
        with patch("me4_voice_jobs.corpus_request", self.registry):
            for question in ("What is your active purpose?", "Give me your active corpus."):
                self.assertIsNone(asyncio.run(route_voice_job(question)))
                self.assertEqual(asyncio.run(route_corpus_question(question, True)),
                                 ("The selected corpus is corpus two.", True))
        self.assertEqual(self.requests, [{}, {}])

    def test_progress_uses_session_and_document_scope_is_explicit(self):
        with patch("me4_voice_jobs.request_voice_reply", return_value="Session complete") as session:
            self.assertEqual(asyncio.run(route_voice_job("Do you have an update?")), "Session complete")
            self.assertIsNone(asyncio.run(route_voice_job("What are normalizing flows?")))
            session.assert_called_once_with(8017, "Do you have an update?")
            self.assertEqual(asyncio.run(route_voice_job("For this session, explain normalizing flows.")),
                             "Session complete")
        with patch("me4_voice_jobs.corpus_request", self.registry), \
                patch("me4_voice_jobs.read_local_corpus_selection", return_value="ai222-finals"):
            question = "What are normalizing flows?"
            self.assertEqual(asyncio.run(route_corpus_question(question, True)), ("Fixture citation", True))
        self.assertEqual(self.requests[-1], {"question": question, "corpus": "ai222-finals"})
