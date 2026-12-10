import unittest

from python_core.ci_repair.v6_evaluation import (
    best_accepted_rank,
    summarize_task_ranks,
)


class V6EvaluationMetricsTests(unittest.TestCase):
    def test_multiple_accepted_candidates_use_best_rank(self):
        ranked = [
            {"candidate_index": 0, "rank": 1},
            {"candidate_index": 1, "rank": 2},
            {"candidate_index": 2, "rank": 3},
        ]
        self.assertEqual(best_accepted_rank(ranked, [0, 1, 1]), 2)

    def test_single_accepted_candidate(self):
        ranked = [
            {"candidate_index": 0, "rank": 1},
            {"candidate_index": 1, "rank": 2},
        ]
        self.assertEqual(best_accepted_rank(ranked, [1, 0]), 1)

    def test_top1_top3_and_mrr(self):
        report = summarize_task_ranks(
            [
                {"task_id": "a", "group": "imports", "gold_rank": 1},
                {"task_id": "b", "group": "imports", "gold_rank": 2},
                {"task_id": "c", "group": "types", "gold_rank": 4},
            ],
            blocked_tasks=1,
            invalid_tasks=1,
            total_tasks=5,
        )
        self.assertEqual(report["status"], "EVALUATED")
        self.assertEqual(report["evaluated_tasks"], 3)
        self.assertEqual(report["blocked_tasks"], 1)
        self.assertEqual(report["invalid_tasks"], 1)
        self.assertAlmostEqual(report["coverage"], 0.6)
        self.assertAlmostEqual(report["top1_accuracy"], 1 / 3)
        self.assertAlmostEqual(report["top3_accuracy"], 2 / 3)
        self.assertAlmostEqual(report["mrr"], (1 + 0.5 + 0.25) / 3)
        self.assertEqual(report["by_group"]["imports"]["tasks"], 2)

    def test_no_evaluable_tasks_does_not_report_zero_accuracy(self):
        report = summarize_task_ranks(
            [],
            blocked_tasks=2,
            invalid_tasks=1,
            total_tasks=3,
        )
        self.assertEqual(report["status"], "NO_EVALUABLE_TASKS")
        self.assertIsNone(report["top1_accuracy"])
        self.assertIsNone(report["mrr"])
        self.assertEqual(report["coverage"], 0.0)


if __name__ == "__main__":
    unittest.main()
