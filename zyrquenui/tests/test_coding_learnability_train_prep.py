"""Tests for Coding Learnability GPU preflight, model budget, SFT audit, and Tier-2 HMAC gate."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from apps.core.native.coding_learnability_train_prep import (
    DEFAULT_COLAB_DRIVE_OUTPUT_ROOT,
    LegacyResumeForbiddenError,
    assert_no_legacy_resume,
    evaluate_coding_generations,
    prepare_coding_model_config,
    prepare_colab_output_plan,
    run_gpu_preflight,
    run_learnability_readiness,
    verify_learnability_dataset,
    verify_tier2_governance_gate,
)
from apps.core.workflow.governance import WorkflowGovernance, WorkflowStepSpec
from apps.core.workflow.store import WorkflowStore


class CodingLearnabilityTrainPrepTests(unittest.TestCase):
    def test_gpu_preflight_blocks_without_cuda_and_forbids_cpu_fallback(self):
        with self.assertRaises(ValueError):
            run_gpu_preflight(allow_cpu_fallback=True)
        res = run_gpu_preflight(allow_cpu_fallback=False)
        self.assertEqual(res["status"], "BLOCKED_NO_GPU")
        self.assertFalse(res["can_train"])
        self.assertTrue(res["cpu_fallback_disabled"])

    def test_legacy_checkpoint_resume_and_output_paths_forbidden(self):
        for bad_path in (
            "checkpoints/step10000.pt",
            "ZYRQUEN_BACKUP/step11000",
            "v2_teacher_transfer_run5000_step6600.json.gz",
            "checkpoint_v2/latest.pt",
        ):
            with self.assertRaises(LegacyResumeForbiddenError):
                assert_no_legacy_resume(bad_path)
            with self.assertRaises(LegacyResumeForbiddenError):
                prepare_coding_model_config(1000, resume_from=bad_path)

        with self.assertRaises(LegacyResumeForbiddenError):
            prepare_colab_output_plan("run1", output_root="/content/drive/MyDrive/ZYRQUEN_BACKUP")

        plan = prepare_colab_output_plan(
            "learnability_missing_return_v1_run_01",
            output_root=DEFAULT_COLAB_DRIVE_OUTPUT_ROOT,
        )
        self.assertFalse(plan["overwrite_existing_checkpoints"])
        self.assertIn("ZYRQUEN_LEARNABILITY_RUNS", plan["run_output_dir"])

    def test_coding_model_config_and_parameter_budget(self):
        prep = prepare_coding_model_config(1000)
        cfg = prep["model_config"]
        self.assertEqual(cfg["d_model"], 128)
        self.assertEqual(cfg["n_layers"], 4)
        self.assertEqual(cfg["n_heads"], 4)
        self.assertEqual(cfg["d_ff"], 352)
        self.assertEqual(cfg["max_seq_len"], 256)
        self.assertEqual(prep["estimated_num_parameters"], 931_968)
        self.assertTrue(prep["within_5m_budget"])
        self.assertTrue(prep["fresh_init_only"])

    def test_tier2_governance_hmac_single_use_and_anti_self_approval(self):
        # Missing credentials -> BLOCKED_TIER2
        missing_gate = verify_tier2_governance_gate()
        self.assertEqual(missing_gate["status"], "BLOCKED_TIER2")
        self.assertFalse(missing_gate["can_start_optimizer"])

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "wf.db"
            secret = "test-tier2-hmac-secret-32bytes!!"
            store = WorkflowStore(db_path)
            gov = WorkflowGovernance(store, approval_secret=secret)

            step = WorkflowStepSpec(
                step_key="learnability_gpu_train",
                handler_key="training.execute",
                tier="tier2_approval",
                action_type="training.execute",
            )
            run_row, _ = store.create_run(
                workflow_key="native_training",
                workflow_version="1.0.0",
                trigger_type="manual",
                trigger_dedup_key="dedup-learn-1",
                trigger_payload={},
                steps=[step.to_dict()],
                requested_by_user_id="dev-user-1",
            )
            run_id = run_row["id"]
            req = gov.ensure_pending_approval(
                run_id=run_id,
                step=step,
                requested_by_user_id="dev-user-1",
                scope="learnability:missing_return_v1",
            )

            # Unapproved pending ticket -> BLOCKED_TIER2
            pending = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id=run_id,
                approval_secret=secret,
            )
            self.assertEqual(pending["status"], "BLOCKED_TIER2")

            # Admin signs HMAC ticket
            gov.decide_approval(
                req["id"],
                approve=True,
                approver_user_id="admin-user-99",
                approver_role="admin",
                reason="Verified learnability preflight",
            )

            # Wrong secret -> BLOCKED_TIER2
            bad_hmac = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id=run_id,
                approval_secret="wrong-secret",
            )
            self.assertEqual(bad_hmac["status"], "BLOCKED_TIER2")

            # Wrong run_id binding -> BLOCKED_TIER2
            bad_run = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id="other-run",
                approval_secret=secret,
            )
            self.assertEqual(bad_run["status"], "BLOCKED_TIER2")

            # Valid read-only check passes without consuming
            valid_ro = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id=run_id,
                approval_secret=secret,
                consume=False,
            )
            self.assertTrue(valid_ro["approved"])
            self.assertFalse(valid_ro["consumed"])

            # Single-use consume succeeds once, then replay is rejected
            consumed = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id=run_id,
                approval_secret=secret,
                consume=True,
            )
            self.assertEqual(consumed["status"], "TIER2_CONSUMED")
            self.assertTrue(consumed["consumed"])

            replay = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req["id"],
                run_id=run_id,
                approval_secret=secret,
                consume=True,
            )
            self.assertEqual(replay["status"], "BLOCKED_TIER2")
            self.assertFalse(replay["approved"])

            # Self-approval attempt rejected
            self_run_row, _ = store.create_run(
                workflow_key="native_training",
                workflow_version="1.0.0",
                trigger_type="manual",
                trigger_dedup_key="dedup-self-1",
                trigger_payload={},
                steps=[step.to_dict()],
                requested_by_user_id="admin-user-99",
            )
            self_run_id = self_run_row["id"]
            req_self = gov.ensure_pending_approval(
                run_id=self_run_id,
                step=step,
                requested_by_user_id="admin-user-99",
                scope="learnability:missing_return_v1",
            )
            gov.decide_approval(
                req_self["id"],
                approve=True,
                approver_user_id="admin-user-99",
                approver_role="admin",
                reason="self",
            )
            self_res = verify_tier2_governance_gate(
                db_path=db_path,
                approval_id=req_self["id"],
                run_id=self_run_id,
                approval_secret=secret,
            )
            self.assertEqual(self_res["status"], "BLOCKED_TIER2")
            self.assertIn("Self-approval", self_res["reason"])

    def test_dataset_verification_sft_alignment_and_readiness_report(self):
        ds_res = verify_learnability_dataset("data/coding_learnability_v1")
        self.assertEqual(ds_res["status"], "PASS")
        self.assertEqual(ds_res["split_counts"], {"train": 1000, "val": 50, "unseen": 100})
        self.assertEqual(ds_res["leakage_count"], 0)
        self.assertEqual(ds_res["duplicate_count"], 0)
        self.assertEqual(ds_res["missing_support_files"], 0)
        self.assertEqual(ds_res["token_limit_failures"], 0)
        for sp in ("train", "val", "unseen"):
            self.assertTrue(ds_res["sft_alignment"][sp]["target_only_loss_verified"])

        # Missing target dataset directory must report BLOCKED_DATASET_MISSING without creating substitutes
        missing_ds = verify_learnability_dataset("data/coding_learnability_missing_return_v1_20261202")
        self.assertEqual(missing_ds["status"], "BLOCKED_DATASET_MISSING")

        readiness = run_learnability_readiness(dataset_dir="data/coding_learnability_v1")
        self.assertEqual(readiness["overall_status"], "BLOCKED_NO_GPU")
        self.assertFalse(readiness["optimizer_started"])
        self.assertFalse(readiness["checkpoint_written"])
        self.assertEqual(readiness["governance_gate"]["status"], "BLOCKED_TIER2")
        self.assertEqual(readiness["model_preparation"]["estimated_num_parameters"], 931_968)

    def test_functional_evaluation_helper(self):
        rows = [
            {
                "fixed_code": "def add(a, b):\n    return a + b\n",
                "test_code": "assert add(2, 3) == 5\n",
                "support_files": {},
            },
            {
                "fixed_code": "def mul(a, b):\n    return a * b\n",
                "test_code": "assert mul(3, 4) == 12\n",
                "support_files": {},
            },
        ]
        preds = [
            "def add(a, b):\n    return a + b\n",
            "def mul(a, b):\n    _ = a * b\n",
        ]
        ev = evaluate_coding_generations(rows, preds)
        self.assertEqual(ev["count"], 2)
        self.assertEqual(ev["exact_match"], 0.5)
        self.assertEqual(ev["functional_pass_rate"], 0.5)
        self.assertEqual(ev["output_diversity"], 1.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
