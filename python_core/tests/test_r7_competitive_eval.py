"""Verification tests for R7 Competitive Engineering Evaluation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_PYTHON_CORE = Path(__file__).resolve().parent.parent
if str(_PYTHON_CORE) not in sys.path:
    sys.path.insert(0, str(_PYTHON_CORE))

import r6_unseen_eval as r6  # noqa: E402
import r7_competitive_eval as r7  # noqa: E402


class R7CompetitiveEvaluationTests(unittest.TestCase):
    def test_r7_suite_is_disjoint_from_r6_and_training_and_blocks_leakage(self) -> None:
        r6_ids = {c["id"] for c in r6.build_unseen_repo_suite()}
        r7_cases = r7.build_r7_competitive_suite()
        r7_ids = {c["id"] for c in r7_cases}
        self.assertEqual(len(r7_cases), 6)
        self.assertEqual(len(r6_ids & r7_ids), 0)

        leaked_text = r7_cases[0]["files"][r7_cases[0]["expected_faulty_file"]]
        blocked = r7.evaluate_r7_competitive_benchmark(cases=r7_cases[:1], training_texts=[leaked_text])
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["status"], "BLOCKED_LEAKAGE_DETECTED")
        self.assertGreater(blocked["leak_audit"]["leak_count"], 0)

    def test_r7_competitive_benchmark_compares_agents_under_equal_budget(self) -> None:
        res = r7.evaluate_r7_competitive_benchmark()
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "PASS")
        self.assertEqual(res["leak_audit"]["leak_count"], 0)
        self.assertFalse(res["external_models_used"])
        self.assertEqual(res["external_agent_comparisons"]["status"], "NOT_RUN")

        by_id = {a["agent_id"]: a for a in res["agents"]}
        cand = by_id["zyrquen_candidate_r1_r5"]
        base8500 = by_id["zyrquen_baseline_step8500"]
        cold = by_id["untrained_native_cold_v4"]
        naive = by_id["naive_heuristic_unverified"]
        loc_only = by_id["localization_only_abstainer"]

        self.assertEqual(cand["task_resolution_rate"], 1.0)
        self.assertEqual(cand["negative_abstention_rate"], 1.0)
        self.assertEqual(cand["overall_verified_accuracy"], 1.0)
        self.assertEqual(cand["regression_break_rate"], 0.0)
        self.assertEqual(cand["localization_top1_rate"], 1.0)
        self.assertTrue(cand["model_trained"])

        # ZYRQUEN Candidate outperforms naive single-shot heuristic and read-only localization
        self.assertGreater(cand["overall_verified_accuracy"], naive["overall_verified_accuracy"])
        self.assertGreater(cand["overall_verified_accuracy"], loc_only["overall_verified_accuracy"])
        self.assertLess(naive["task_resolution_rate"], 1.0)
        self.assertLess(naive["negative_abstention_rate"], 1.0)
        self.assertEqual(loc_only["task_resolution_rate"], 0.0)

        # Native trained model contrastive margin beats cold weights and baseline step8500
        self.assertGreater(cand["avg_contrastive_margin"], 0.0)
        self.assertEqual(cold["avg_contrastive_margin"], 0.0)
        self.assertGreater(res["deltas"]["candidate_vs_cold_margin"], 0.0)
        self.assertGreater(res["deltas"]["candidate_vs_step8500_margin"], 0.0)
        self.assertTrue(base8500["model_trained"])


if __name__ == "__main__":
    unittest.main()
