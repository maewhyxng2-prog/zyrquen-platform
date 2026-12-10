"""Contract tests for tools/run_r6_r7_baseline_comparison.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tools.run_r6_r7_baseline_comparison as runner


class R6R7BaselineComparisonTests(unittest.TestCase):
    def test_missing_checkpoint_is_blocked_and_writes_signed_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "out"
            bundle = runner.run_baseline_comparison(
                champion_path=tmp_path / "missing_110056.json.gz",
                candidate_path=tmp_path / "missing_130056.json.gz",
                out_dir=out_dir,
            )
            self.assertEqual(bundle["overall_status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["champion"]["status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["candidate"]["status"], "BLOCKED")
            self.assertFalse(bundle["actions_taken"]["checkpoints_modified"])
            self.assertFalse(bundle["actions_taken"]["training_executed"])
            self.assertFalse(bundle["actions_taken"]["git_push_executed"])

            ev_path = Path(bundle["evidence_file_path"])
            sha_path = Path(bundle["evidence_sha256_path"])
            self.assertTrue(ev_path.is_file())
            self.assertTrue(sha_path.is_file())
            self.assertEqual(runner.sha256_file(ev_path), bundle["evidence_file_sha256"])

    def test_sha256_mismatch_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champion-bytes")
            cand.write_bytes(b"candidate-bytes")

            bundle = runner.run_baseline_comparison(
                champion_path=champ,
                candidate_path=cand,
                champion_sha256="0" * 64,
                candidate_sha256=runner.sha256_file(cand),
                out_dir=tmp_path / "out",
            )
            self.assertEqual(bundle["overall_status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["champion"]["status"], "BLOCKED")
            self.assertEqual(bundle["checkpoints"]["candidate"]["status"], "PASS")

    def test_separates_neural_vs_rule_based_and_5_state_taxonomy(self) -> None:
        fake_r6_champ = {
            "status": "PASS",
            "repairable_total": 4,
            "repairable_passed": 4,
            "repairable_pass_rate": 1.0,
            "negative_total": 2,
            "negative_abstained": 2,
            "negative_abstention_rate": 1.0,
            "regression_broken_count": 0,
            "regression_break_rate": 0.0,
            "localization_top1_rate": 1.0,
            "localization_top3_rate": 1.0,
            "avg_contrastive_margin": 0.25,
            "attribution_summary": {
                "synthesis_attempted_count": 6,
                "synthesis_ast_valid_count": 0,
                "synthesis_ast_valid_rate": 0.0,
                "synthesis_accepted_count": 0,
                "verified_native_synthesized_count": 0,
                "verified_structural_reranked_count": 4,
                "reranking_nonzero_margin_count": 4,
                "reranking_positive_margin_count": 2,
                "max_seq_len": 256,
                "generation_budget_cap": 96,
            },
        }
        fake_r6_cand = dict(fake_r6_champ, avg_contrastive_margin=0.10)
        fake_r7 = {
            "status": "PASS",
            "agents": [
                {
                    "agent_id": "zyrquen_candidate_r1_r5",
                    "checkpoint_sha256": "b" * 64,
                    "parameter_count": 24024,
                    "model_trained": True,
                    "task_resolution_rate": 1.0,
                    "negative_abstention_rate": 1.0,
                    "overall_verified_accuracy": 1.0,
                    "regression_break_rate": 0.0,
                    "localization_top1_rate": 1.0,
                    "avg_contrastive_margin": 0.12,
                    "execution_cost": {"elapsed_sec": 1.0},
                    "results": [],
                },
                {
                    "agent_id": "zyrquen_baseline_step8500",
                    "checkpoint_sha256": "a" * 64,
                    "parameter_count": 24024,
                    "model_trained": True,
                    "task_resolution_rate": 1.0,
                    "negative_abstention_rate": 1.0,
                    "overall_verified_accuracy": 1.0,
                    "regression_break_rate": 0.0,
                    "localization_top1_rate": 1.0,
                    "avg_contrastive_margin": 0.30,
                    "execution_cost": {"elapsed_sec": 1.0},
                    "results": [],
                },
                {"agent_id": "untrained_native_cold_v4", "task_resolution_rate": 1.0, "negative_abstention_rate": 1.0, "regression_break_rate": 0.0, "avg_contrastive_margin": 0.0},
                {"agent_id": "naive_heuristic", "task_resolution_rate": 0.25, "negative_abstention_rate": 1.0, "regression_break_rate": 0.0},
                {"agent_id": "localization_only_abstainer", "task_resolution_rate": 0.0, "negative_abstention_rate": 1.0, "regression_break_rate": 0.0},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "step110056.json.gz"
            cand = tmp_path / "step130056.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def dummy(): return 1\n"}) + "\n", encoding="utf-8")

            champ_sha = runner.sha256_file(champ)
            cand_sha = runner.sha256_file(cand)
            fake_r7["agents"][0]["checkpoint_sha256"] = cand_sha
            fake_r7["agents"][1]["checkpoint_sha256"] = champ_sha
            # Reverse order to verify array index is ignored and agent_id + SHA-256 matching works
            fake_r7["agents"] = list(reversed(fake_r7["agents"]))

            with mock.patch.object(
                runner.r6,
                "evaluate_r6_unseen_generalization",
                side_effect=[fake_r6_champ, fake_r6_cand, fake_r6_champ],
            ), mock.patch.object(
                runner.r7,
                "evaluate_r7_competitive_benchmark",
                return_value=fake_r7,
            ):
                bundle = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=champ_sha,
                    candidate_sha256=cand_sha,
                    training_files=[train_f],
                    out_dir=tmp_path / "out",
                    include_native_synthesis=True,
                )

            r6_ch_cls = bundle["r6_unseen_eval"]["champion"]["classification"]
            self.assertEqual(r6_ch_cls["rule_based_pipeline_status"], "PASS")
            self.assertEqual(r6_ch_cls["neural_synthesis_status"], "FAIL")
            self.assertEqual(r6_ch_cls["neural_reranking_status"], "FAIL")
            self.assertEqual(r6_ch_cls["hidden_test_status"], "NOT RUN")
            self.assertEqual(bundle["r6_unseen_eval"]["status"], "UNVERIFIED")
            self.assertEqual(bundle["overall_status"], "UNVERIFIED")
            self.assertEqual(bundle["comparison"]["hidden_tests"], "NOT RUN")
            self.assertEqual(bundle["comparison"]["neural_patch_synthesis"], "FAIL")
            self.assertEqual(bundle["comparison"]["candidate_vs_champion_r6_margin_delta"], -0.15)
            self.assertEqual(bundle["comparison"]["candidate_vs_champion_r7_margin_delta"], -0.18)
            self.assertIn(bundle["overall_status"], runner.ALLOWED_STATUSES)
            self.assertEqual(
                bundle["shared_conditions"]["training_corpus_for_leakage_audit"]["files"][0]["sha256"],
                runner.sha256_file(train_f),
            )

    def test_empty_training_corpus_blocks_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            with mock.patch.object(runner, "DEFAULT_TRAINING_CANDIDATE_PATHS", (tmp_path / "nonexistent.jsonl",)):
                bundle = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=runner.sha256_file(champ),
                    candidate_sha256=runner.sha256_file(cand),
                    training_files=[],
                    out_dir=tmp_path / "out",
                )
            self.assertEqual(bundle["overall_status"], "BLOCKED")
            self.assertTrue(Path(bundle["evidence_file_path"]).is_file())

    def test_r6_requires_both_champion_and_candidate_pass(self) -> None:
        pass_r6 = {
            "status": "PASS",
            "repairable_total": 4,
            "repairable_passed": 4,
            "repairable_pass_rate": 1.0,
            "negative_total": 2,
            "negative_abstained": 2,
            "negative_abstention_rate": 1.0,
            "regression_broken_count": 0,
            "regression_break_rate": 0.0,
            "localization_top1_rate": 1.0,
            "localization_top3_rate": 1.0,
            "avg_contrastive_margin": 0.3,
            "attribution_summary": {
                "synthesis_attempted_count": 6,
                "synthesis_ast_valid_count": 4,
                "synthesis_ast_valid_rate": 0.67,
                "synthesis_accepted_count": 4,
                "verified_native_synthesized_count": 4,
                "verified_structural_reranked_count": 0,
                "reranking_nonzero_margin_count": 4,
                "reranking_positive_margin_count": 4,
                "max_seq_len": 256,
                "generation_budget_cap": 96,
            },
        }
        unverified_r6 = dict(pass_r6)
        unverified_r6["attribution_summary"] = {
            "synthesis_attempted_count": 0,
            "synthesis_ast_valid_count": 0,
            "synthesis_ast_valid_rate": 0.0,
            "synthesis_accepted_count": 0,
            "verified_native_synthesized_count": 0,
            "verified_structural_reranked_count": 4,
            "reranking_nonzero_margin_count": 4,
            "reranking_positive_margin_count": 4,
            "max_seq_len": 256,
            "generation_budget_cap": 96,
        }
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def dummy(): return 1\n"}) + "\n", encoding="utf-8")

            with mock.patch.object(
                runner.r6,
                "evaluate_r6_unseen_generalization",
                side_effect=[pass_r6, unverified_r6, unverified_r6],
            ):
                bundle = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=runner.sha256_file(champ),
                    candidate_sha256=runner.sha256_file(cand),
                    training_files=[train_f],
                    out_dir=tmp_path / "out",
                    run_r7=False,
                )
            self.assertEqual(bundle["r6_unseen_eval"]["status"], "UNVERIFIED")
            self.assertEqual(bundle["overall_status"], "UNVERIFIED")

    def test_r7_sha256_mismatch_blocks_instead_of_trusting_array(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def dummy(): return 1\n"}) + "\n", encoding="utf-8")
            bad_r7 = {
                "status": "PASS",
                "agents": [
                    {"agent_id": "zyrquen_candidate_r1_r5", "checkpoint_sha256": "f" * 64},
                    {"agent_id": "zyrquen_baseline_step8500", "checkpoint_sha256": runner.sha256_file(champ)},
                ],
            }
            with mock.patch.object(runner.r7, "evaluate_r7_competitive_benchmark", return_value=bad_r7):
                bundle = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=runner.sha256_file(champ),
                    candidate_sha256=runner.sha256_file(cand),
                    training_files=[train_f],
                    out_dir=tmp_path / "out",
                    run_r6=False,
                    run_r7=True,
                )
            self.assertEqual(bundle["r7_competitive_benchmark"]["status"], "BLOCKED")
            self.assertEqual(bundle["overall_status"], "BLOCKED")

    def test_r7_preserves_blocked_and_unknown_becomes_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "champ.json.gz"
            cand = tmp_path / "cand.json.gz"
            champ.write_bytes(b"champ")
            cand.write_bytes(b"cand")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def dummy(): return 1\n"}) + "\n", encoding="utf-8")
            champ_sha = runner.sha256_file(champ)
            cand_sha = runner.sha256_file(cand)

            with mock.patch.object(runner.r7, "evaluate_r7_competitive_benchmark", return_value={"status": "BLOCKED"}):
                b1 = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=champ_sha,
                    candidate_sha256=cand_sha,
                    training_files=[train_f],
                    out_dir=tmp_path / "out1",
                    run_r6=False,
                    run_r7=True,
                )
            self.assertEqual(b1["r7_competitive_benchmark"]["status"], "BLOCKED")

            weird_r7 = {
                "status": "SOMETHING_UNKNOWN",
                "agents": [
                    {"agent_id": "a1", "checkpoint_sha256": champ_sha, "task_resolution_rate": 1.0, "negative_abstention_rate": 1.0, "regression_break_rate": 0.0, "avg_contrastive_margin": 0.1},
                    {"agent_id": "a2", "checkpoint_sha256": cand_sha, "task_resolution_rate": 1.0, "negative_abstention_rate": 1.0, "regression_break_rate": 0.0, "avg_contrastive_margin": 0.1},
                ],
            }
            with mock.patch.object(runner.r7, "evaluate_r7_competitive_benchmark", return_value=weird_r7):
                b2 = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=champ_sha,
                    candidate_sha256=cand_sha,
                    training_files=[train_f],
                    out_dir=tmp_path / "out2",
                    run_r6=False,
                    run_r7=True,
                )
            self.assertEqual(b2["r7_competitive_benchmark"]["status"], "UNVERIFIED")
            self.assertEqual(b2["overall_status"], "UNVERIFIED")

    def test_custom_checkpoint_identity_is_forwarded_and_recorded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            champ = tmp_path / "step12456.json.gz"
            cand = tmp_path / "step12556.json.gz"
            champ.write_bytes(b"step12456")
            cand.write_bytes(b"step12556")
            train_f = tmp_path / "train.jsonl"
            train_f.write_text(json.dumps({"text": "def dummy(): return 1\\n"}) + "\\n", encoding="utf-8")
            champ_sha = runner.sha256_file(champ)
            cand_sha = runner.sha256_file(cand)
            fake_r7 = {
                "status": "PASS",
                "agents": [
                    {"agent_id": "zyrquen_candidate_step12556", "checkpoint_sha256": cand_sha,
                     "task_resolution_rate": 1.0, "negative_abstention_rate": 1.0,
                     "regression_break_rate": 0.0, "avg_contrastive_margin": 0.2},
                    {"agent_id": "zyrquen_baseline_step12456", "checkpoint_sha256": champ_sha,
                     "task_resolution_rate": 1.0, "negative_abstention_rate": 1.0,
                     "regression_break_rate": 0.0, "avg_contrastive_margin": 0.1},
                    {"agent_id": "untrained_native_cold_v4"},
                    {"agent_id": "naive_heuristic"},
                    {"agent_id": "localization_only_abstainer"},
                ],
            }
            with mock.patch.object(
                runner.r7, "evaluate_r7_competitive_benchmark", return_value=fake_r7
            ) as evaluate:
                bundle = runner.run_baseline_comparison(
                    champion_path=champ,
                    candidate_path=cand,
                    champion_sha256=champ_sha,
                    candidate_sha256=cand_sha,
                    training_files=[train_f],
                    out_dir=tmp_path / "out",
                    run_r6=False,
                    run_r7=True,
                    champion_step=12456,
                    candidate_step=12556,
                    champion_agent_id="zyrquen_baseline_step12456",
                    candidate_agent_id="zyrquen_candidate_step12556",
                )
            self.assertEqual(evaluate.call_args.kwargs["baseline_agent_id"], "zyrquen_baseline_step12456")
            self.assertEqual(evaluate.call_args.kwargs["candidate_agent_id"], "zyrquen_candidate_step12556")
            self.assertEqual(bundle["comparison"]["champion_step"], 12456)
            self.assertEqual(bundle["comparison"]["candidate_step"], 12556)
            self.assertEqual(bundle["r7_competitive_benchmark"]["champion"]["role"], "champion_step12456")
            self.assertEqual(bundle["r7_competitive_benchmark"]["candidate"]["role"], "candidate_step12556")

    def test_classify_r7_agent_preserves_not_evaluated_regression_status(self) -> None:
        cls = runner._classify_r7_agent(
            {
                "agent_id": "localization_only_abstainer",
                "task_resolution_rate": 0.0,
                "negative_abstention_rate": 1.0,
                "regression_break_rate": None,
                "regression_safety_status": "NOT_EVALUATED",
                "regression_coverage": 0.0,
                "regression_evaluated_count": 0,
            },
            "localization_only_abstainer",
        )
        self.assertEqual(cls["regression_safety_status"], "NOT_EVALUATED")
        self.assertIsNone(cls["metrics"]["regression_break_rate"])
        self.assertEqual(cls["metrics"]["regression_coverage"], 0.0)
        self.assertEqual(cls["pipeline_status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
