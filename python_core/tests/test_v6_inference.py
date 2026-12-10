import unittest

import torch

from python_core.ci_repair.v6_ranker import V6Ranker
from python_core.ci_repair.v6_inference import rank_task_candidates


class V6InferenceAdapterTests(unittest.TestCase):
    def test_task_candidates_are_encoded_and_ranked(self):
        torch.manual_seed(11)
        model = V6Ranker().eval()
        task = {
            "symbol": "parse",
            "category": "type_error",
            "buggy_text": "def parse(x):\n    return int(x, base=10)",
            "failure": "TypeError: unexpected keyword",
            "candidates": [
                {"label": 0, "patch": "return int(x)\n"},
                {"label": 1, "patch": "return int(x, 10)\n"},
            ],
        }
        result = rank_task_candidates(model, task)
        self.assertEqual(result["status"], "SCORED")
        self.assertEqual(result["scored_count"], 2)
        self.assertEqual(result["blocked_count"], 0)
        self.assertEqual([x["rank"] for x in result["ranked"]], [1, 2])
        self.assertFalse(result["correctness_verified"])

    def test_oversized_candidate_is_blocked_without_truncation(self):
        model = V6Ranker().eval()
        task = {
            "symbol": "x",
            "category": "syntax",
            "buggy_text": "x",
            "failure": "failure",
            "candidates": [
                {"label": 1, "patch": "x" * 400},
                {"label": 0, "patch": "ok"},
            ],
        }
        result = rank_task_candidates(model, task)
        self.assertEqual(result["blocked_count"], 1)
        self.assertEqual(result["scored_count"], 1)
        self.assertEqual(result["blocked"][0]["status"], "BLOCKED")
        self.assertEqual(result["ranked"][0]["candidate_index"], 1)


if __name__ == "__main__":
    unittest.main()
