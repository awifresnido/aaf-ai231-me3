"""Regression tests for the Jev HTTP contract and corpus evidence ordering."""
import io
import json
import os
import unittest
from unittest.mock import patch

from me4_corpus_registry import CorpusRegistry
from me4_jev import rerank_groups


def passages(prefix):
    return [{"id": f"S{i}", "citation": f"{prefix} page {i}", "excerpt": f"{prefix} text {i}"}
            for i in range(1, 7)]


class FixtureRegistry(CorpusRegistry):
    def __init__(self):
        pass

    def entries(self):
        return {name: (name, "whoosh", name) for name in ("Reviewer", "GitHub", "AI221")}

    @staticmethod
    def hits(question, kind, location):
        return passages(location)


class JevTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"ME4_JEV_RERANK": "1", "TYPESAFE_API_KEY": "fixture"})
        env.start()
        self.addCleanup(env.stop)

    def provider(self, request, timeout):
        payload = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.typesafe.ai/v1/systemone")
        self.assertLessEqual(timeout, 2)
        state = payload["state"]
        self.assertEqual(set(state["passages"]), set(payload["questions"]))
        self.assertTrue(all(q["type"] == "score" for q in payload["questions"].values()))
        scores = {key: {"score": 3 if row["text"].endswith(" 6") else 0}
                  for key, row in state["passages"].items()}
        return io.BytesIO(json.dumps({"answers": scores}).encode())

    def test_single_and_multi_corpus_keep_scope_and_rerank_before_cutoff(self):
        registry = FixtureRegistry()

        def model(payload):
            hits = json.loads(payload)["inputs"]["sources"]
            self.assertNotIn("AI221", str(hits))
            picked = [row["id"] for row in hits if row["excerpt"].endswith(" 6")]
            return {"text": "Fixture answer", "citations": picked}

        with patch("me4_jev.urlopen", side_effect=self.provider) as http:
            single = registry.answer("Reviewer", "Question", model)
            multi = registry.answer_many(["Reviewer", "GitHub"], "Compare", model)
        self.assertTrue(single["reranked"] and multi["reranked"])
        self.assertEqual(http.call_count, 2)
        self.assertEqual(multi["sources"], ["Reviewer — Reviewer page 6", "GitHub — GitHub page 6"])

    def test_provider_timeout_or_invalid_result_preserves_baseline(self):
        groups = [passages("Reviewer")]
        with patch("me4_jev.urlopen", side_effect=TimeoutError):
            self.assertEqual(rerank_groups("Question", groups), (groups, False))
        with patch("me4_jev.urlopen", return_value=io.BytesIO(b'{"answers":{}}')):
            self.assertEqual(rerank_groups("Question", groups), (groups, False))

    def test_opt_in_required(self):
        with patch.dict(os.environ, {"ME4_JEV_RERANK": "0"}), patch("me4_jev.urlopen") as http:
            groups = [passages("Reviewer")]
            self.assertEqual(rerank_groups("Question", groups), (groups, False))
        http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
