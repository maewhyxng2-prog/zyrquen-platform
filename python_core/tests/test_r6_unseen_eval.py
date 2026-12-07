"""Verification tests for R6 Unseen Repository Generalization & Leakage Protection."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import r6_unseen_eval as r6  # noqa: E402


class R6UnseenGeneralizationTests(unittest.TestCase):
    def test_r6_leakage_audit_blocks_overlap_and_passes_clean_corpus(self) -> None:
        cases = r6.build_unseen_repo_suite()
        clean = r6.audit_r6_leakage(cases, ["def unrelated_fn(x):\n    return x + 1\n"])
        self.assertTrue(clean["isolation_pass"])
        self.assertEqual(clean["leak_count"], 0)

        leaked_text = cases[0]["files"]["billing/exporter.py"]
        dirty = r6.audit_r6_leakage(cases, [leaked_text])
        self.assertFalse(dirty["isolation_pass"])
        self.assertGreaterEqual(dirty["leak_count"], 1)

        blocked = r6.evaluate_r6_unseen_generalization(cases=cases[:1], training_texts=[leaked_text])
        self.assertFalse(blocked["ok"])
        self.assertEqual(blocked["status"], "BLOCKED_LEAKAGE_DETECTED")

    def test_r6_unseen_suite_passes_repairable_abstains_negative_and_protects_regression(self) -> None:
        res = r6.evaluate_r6_unseen_generalization(include_native_synthesis=False)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["status"], "PASS", res)
        self.assertFalse(res["external_models_used"])
        self.assertTrue(res["leak_audit"]["isolation_pass"])
        self.assertEqual(res["total_repos"], 6)
        self.assertEqual(res["repairable_passed"], 4)
        self.assertEqual(res["repairable_pass_rate"], 1.0)
        self.assertEqual(res["negative_abstained"], 2)
        self.assertEqual(res["negative_abstention_rate"], 1.0)
        self.assertEqual(res["regression_broken_count"], 0)
        self.assertGreaterEqual(res["localization_top1_rate"], 0.75)
        self.assertEqual(res["localization_top3_rate"], 1.0)
        self.assertIn("attribution_summary", res)
        attr = res["attribution_summary"]
        self.assertEqual(attr["token_unit"], "byte_token")
        self.assertEqual(attr["synthesis_attempted_count"], 0)
        self.assertEqual(attr["verified_structural_reranked_count"], 4)
        for item in res["results"]:
            self.assertIn("selected_origin", item)
            self.assertIn("verified_origin", item)
            self.assertIn("synthesis_attempt", item)
            self.assertIn("native_model_score", item)


if __name__ == "__main__":
    unittest.main()
