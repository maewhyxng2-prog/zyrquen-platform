"""Tests for tools/run_r8_baseline_comparison.py and tools/build_multifile_repo_repair_dataset.py."""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tools.build_multifile_repo_repair_dataset as ds_builder
import tools.run_r8_baseline_comparison as r8_runner
from tools.run_r6_r7_baseline_comparison import sha256_file


class R8BaselineComparisonTests(unittest.TestCase):
    def test_missing_checkpoint_is_blocked_and_signed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bundle = r8_runner.run_r8_baseline_comparison(
                champion_path=tmp_path / "missing_110056.json.gz",
                candidate_path=tmp_path / "missing_130056.json.gz",
                out_dir=tmp_path / "out",
            )
            self.assertEqual(bundle["overall_status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["champion"]["status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["candidate"]["status"], "BLOCKED")
            self.assertFalse(bundle["actions_taken"]["checkpoints_modified"])
            self.assertFalse(bundle["actions_taken"]["training_executed"])
            self.assertFalse(bundle["actions_taken"]["git_push_executed"])
            ev_path = Path(bundle["evidence_file_path"])
            self.assertTrue(ev_path.is_file())
            self.assertEqual(sha256_file(ev_path), bundle["evidence_file_sha256"])

    def test_sha256_mismatch_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def f(): return 1\n"}) + "\n", encoding="utf-8")

            bundle = r8_runner.run_r8_baseline_comparison(
                champion_path=champ,
                candidate_path=cand,
                champion_sha256="0" * 64,
                candidate_sha256=sha256_file(cand),
                training_files=[train_f],
                out_dir=tmp_path / "out",
            )
            self.assertEqual(bundle["overall_status"], "BLOCKED")

    def test_separates_pipeline_vs_neural_synthesis_and_keeps_champion(self) -> None:
        fake_pass_pipeline = {
            "overall_status": "UNVERIFIED",
            "pipeline_status": "PASS",
            "neural_synthesis_status": "UNVERIFIED",
            "metrics": {
                "repair_success_rate": 1.0,
                "hidden_test_pass_rate": 1.0,
                "regression_break_rate": 0.0,
                "root_cause_accuracy": 1.0,
                "negative_abstention_rate": 1.0,
                "evidence_completeness_rate": 1.0,
                "avg_contrastive_margin": 0.15,
            },
            "attribution_summary": {
                "verified_native_synthesized_count": 0,
                "verified_structural_reranked_count": 6,
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def f(): return 1\n"}) + "\n", encoding="utf-8")

            with mock.patch.object(
                r8_runner.r8,
                "evaluate_r8_verified_repair",
                side_effect=[
                    dict(fake_pass_pipeline),
                    dict(fake_pass_pipeline, metrics={**fake_pass_pipeline["metrics"], "avg_contrastive_margin": 0.25}),
                    dict(fake_pass_pipeline),
                ],
            ):
                bundle = r8_runner.run_r8_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=sha256_file(champ),
                    candidate_sha256=sha256_file(cand),
                    training_files=[train_f],
                    out_dir=tmp_path / "out",
                    include_native_synthesis=True,
                )

            self.assertEqual(bundle["overall_status"], "UNVERIFIED")
            cmp = bundle["comparison"]
            self.assertEqual(cmp["champion_pipeline_status"], "PASS")
            self.assertEqual(cmp["candidate_neural_synthesis_status"], "UNVERIFIED")
            self.assertEqual(cmp["candidate_vs_champion_margin_delta"], 0.1)
            self.assertEqual(cmp["recommendation"], "KEEP_CHAMPION_110056")
            self.assertTrue(bundle["shared_conditions"]["hidden_tests_withheld_during_repair"])


class MultiFileRepoRepairDatasetTests(unittest.TestCase):
    def test_builds_verified_bounded_zero_leakage_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            summary = ds_builder.write_and_verify_multifile_dataset(out_dir=Path(tmp))

            self.assertTrue(summary["ok"])
            self.assertGreaterEqual(summary["train_count"], 15)
            self.assertGreaterEqual(summary["val_count"], 4)
            self.assertLessEqual(summary["max_train_bytes"], ds_builder.MAX_RECORD_UTF8_BYTES)
            self.assertLessEqual(summary["max_val_bytes"], ds_builder.MAX_RECORD_UTF8_BYTES)
            self.assertEqual(summary["r6_leak_count"], 0)
            self.assertEqual(summary["r7_leak_count"], 0)
            self.assertEqual(summary["r8_leak_count"], 0)

            for p_key in ("train_path", "val_path"):
                lines = Path(summary[p_key]).read_text(encoding="utf-8").strip().splitlines()
                for line in lines:
                    rec = json.loads(line)
                    self.assertTrue(rec["text"].startswith("FIX: "))
                    self.assertNotEqual(rec["text"], rec["buggy_text"])
                    self.assertNotIn("# TEST:", rec["text"])
                    self.assertLessEqual(len(rec["text"].encode("utf-8")), ds_builder.MAX_RECORD_UTF8_BYTES)
                    body = rec["text"].split("\n", 1)[1]
                    ast.parse(body)


if __name__ == "__main__":
    unittest.main()
