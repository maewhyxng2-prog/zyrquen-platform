"""Tests for ZYRQUEN V2 PureContinualTrainerV2 (Checkpoint 10056) Core Bridge & Tier-2 HMAC Governance."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import zyrquen_core as zc  # noqa: E402
from intelligence_workflow import init_workflow_intelligence_schema  # noqa: E402
from tools.resume_v2_lab import load_texts_from_file  # noqa: E402
from v2_resume_bridge import (  # noqa: E402
    MAX_STEPS_PER_ROUND,
    STEP10056_ARCH_SIGNATURE,
    STEP10056_EXPECTED_SHA256,
    STEP10056_ROUND2_SCOPE,
    STEP10056_SCOPE,
    audit_repair_dataset_zero_leakage,
    compute_verified_improvement,
    decide_v2_step10056_approval,
    execute_v2_step10056_resume_training,
    inspect_v2_step10056_status,
    request_v2_step10056_approval,
    verify_step10056_architecture_invariant,
)


class V2Step10056ResumeBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_v2_bridge_test_")
        self.data_dir = Path(self._tmp.name)
        self.ckpt_dir = self.data_dir / "checkpoints"
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "test_v2_bridge.db"
        self.wf_db_path = self.data_dir / "workflow_governance.db"
        self._prev_env = {
            k: os.environ.get(k)
            for k in ("ZYRQUEN_DATA_DIR", "ZYRQUEN_WORKFLOW_DB_PATH", "ZYRQUEN_APPROVAL_SECRET")
        }
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
        os.environ["ZYRQUEN_WORKFLOW_DB_PATH"] = str(self.wf_db_path)
        os.environ.pop("ZYRQUEN_APPROVAL_SECRET", None)
        zc.DATA_DIR = self.data_dir
        zc.CHECKPOINT_DIR = self.ckpt_dir
        zc.DB_PATH = self.db_path
        zc.init_db()
        self.conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        init_workflow_intelligence_schema(self.conn)

    def tearDown(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        for key, prev in self._prev_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        self._tmp.cleanup()

    def test_status_verifies_checkpoint_10056_and_2round_training_plan(self) -> None:
        status = inspect_v2_step10056_status(self.data_dir)
        self.assertTrue(status["ok"], msg=str(status))
        self.assertEqual(status["trainer_class"], "PureContinualTrainerV2")
        self.assertEqual(status["model_class"], "PureNativeTransformerLMV2")
        self.assertEqual(status["architecture_invariant"], STEP10056_ARCH_SIGNATURE)

        ckpt = status["checkpoint"]
        self.assertIsNotNone(ckpt)
        self.assertEqual(ckpt["global_step"], 10056)
        self.assertEqual(ckpt["sha256"], STEP10056_EXPECTED_SHA256)
        self.assertTrue(ckpt["sha256_verified"])
        self.assertTrue(ckpt["optimizer_resume_info"]["optimizer_state_complete"])
        self.assertTrue(ckpt["optimizer_resume_info"]["m_state_present"])
        self.assertTrue(ckpt["optimizer_resume_info"]["v_state_present"])
        self.assertFalse(status["governance"]["secret_configured"])

        plan = status["training_plan"]
        self.assertEqual(plan["total_steps"], 1000)
        self.assertEqual(plan["max_steps_per_round"], 500)
        self.assertEqual(plan["checkpoint_every_steps"], 100)
        self.assertTrue(plan["gpu_only"])
        self.assertEqual(len(plan["rounds"]), 2)
        self.assertEqual(plan["rounds"][0]["scope"], STEP10056_SCOPE)
        self.assertEqual(plan["rounds"][1]["scope"], STEP10056_ROUND2_SCOPE)

    def test_scaled_coding_repair_zero_leakage_audit_passes(self) -> None:
        train_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_scaled_coding_repair.jsonl"
        val_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "val_scaled_coding_repair.jsonl"
        audit = audit_repair_dataset_zero_leakage(
            load_texts_from_file(train_p),
            load_texts_from_file(val_p),
        )
        self.assertTrue(audit["isolation_pass"])
        self.assertEqual(audit["r6_leak_count"], 0)
        self.assertGreaterEqual(audit["train_count"], 50)

    def test_repo_repair_expanded_dataset_verified_and_zero_leakage(self) -> None:
        from tools.build_expanded_repo_repair_dataset import MAX_RECORD_UTF8_BYTES, build_expanded_records

        built_train, built_val = build_expanded_records()
        self.assertGreaterEqual(len(built_train), 160)
        self.assertGreaterEqual(len(built_val), 15)

        train_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_repo_repair_v2_expanded.jsonl"
        val_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "val_repo_repair_v2_expanded.jsonl"
        self.assertTrue(train_p.is_file())
        self.assertTrue(val_p.is_file())

        train_texts = load_texts_from_file(train_p)
        val_texts = load_texts_from_file(val_p)
        self.assertEqual(len(train_texts), len(built_train))
        self.assertEqual(len(val_texts), len(built_val))
        self.assertLessEqual(max(len(t.encode("utf-8")) for t in train_texts), MAX_RECORD_UTF8_BYTES)
        self.assertLessEqual(max(len(t.encode("utf-8")) for t in val_texts), MAX_RECORD_UTF8_BYTES)

        audit = audit_repair_dataset_zero_leakage(train_texts, val_texts)
        self.assertTrue(audit["isolation_pass"])
        self.assertEqual(audit["r6_leak_count"], 0)

        os.environ["ZYRQUEN_APPROVAL_SECRET"] = "zyrquen-tier2-test-hmac-secret-2026"
        req = request_v2_step10056_approval(
            self.data_dir,
            {"user_id": "u-admin", "round_number": 1, "dataset_preset": "repo_repair_expanded"},
        )
        self.assertTrue(req["ok"], msg=str(req))

    def test_architecture_mutation_and_verified_improvement_helpers(self) -> None:
        mutated_trainer = SimpleNamespace(
            model=SimpleNamespace(
                cfg=SimpleNamespace(vocab_size=258, d_model=48, n_heads=4, n_layers=2, d_ff=96),
                parameter_count=lambda: 71088,
            )
        )
        with self.assertRaises(ValueError):
            verify_step10056_architecture_invariant(mutated_trainer)

        pre = {
            "val": {"loss": 2.4},
            "regression_coding": {"avg_loss": 2.1, "exec_pass_rate": 0.5, "syntax_valid_rate": 0.5},
            "unseen_coding": {"avg_loss": 2.6, "exec_pass_rate": 0.0, "syntax_valid_rate": 0.0},
            "r6_unseen_repos": {"avg_contrastive_margin": 0.01},
        }
        post = {
            "val": {"loss": 1.8},
            "regression_coding": {"avg_loss": 1.7, "exec_pass_rate": 0.5, "syntax_valid_rate": 1.0},
            "unseen_coding": {"avg_loss": 1.9, "exec_pass_rate": 0.5, "syntax_valid_rate": 1.0},
            "r6_unseen_repos": {"avg_contrastive_margin": 0.04},
        }
        imp = compute_verified_improvement(pre, post)
        self.assertFalse(imp["forgetting_detected"])
        self.assertTrue(imp["improvement_verified"])
        self.assertEqual(imp["val_loss_delta"], -0.6)
        self.assertEqual(imp["unseen_exec_delta"], 0.5)

    def test_tier2_hmac_governance_round_bounds_and_fail_closed_cuda_gate(self) -> None:
        # 1. Missing approval secret blocks governance request
        no_secret = request_v2_step10056_approval(self.data_dir, {"user_id": "u-dev"})
        self.assertFalse(no_secret["ok"])
        self.assertEqual(no_secret["reason"], "TIER2_APPROVAL_SECRET_NOT_CONFIGURED")

        # 2. Configure explicit >=16 char HMAC secret and request Tier-2 approval
        os.environ["ZYRQUEN_APPROVAL_SECRET"] = "zyrquen-tier2-test-hmac-secret-2026"
        bad_round = request_v2_step10056_approval(
            self.data_dir,
            {"user_id": "u-dev", "round_number": 3},
        )
        self.assertFalse(bad_round["ok"])
        self.assertEqual(bad_round["reason"], "INVALID_ROUND_NUMBER")

        req = request_v2_step10056_approval(
            self.data_dir,
            {"user_id": "u-dev", "round_number": 1, "dataset_preset": "scaled_coding_repair"},
        )
        self.assertTrue(req["ok"], msg=str(req))
        self.assertEqual(req["status"], "PENDING_APPROVAL")
        approval_id = req["approval"]["id"]

        # 3. Non-admin cannot approve
        non_admin = decide_v2_step10056_approval(
            self.data_dir,
            {
                "approval_id": approval_id,
                "decision": "approve",
                "admin_id": "u-dev",
                "user_role": "user",
            },
        )
        self.assertFalse(non_admin["ok"])
        self.assertEqual(non_admin["reason"], "APPROVAL_VIOLATION")

        # 4. Admin signs Tier-2 HMAC approval ticket
        approved = decide_v2_step10056_approval(
            self.data_dir,
            {
                "approval_id": approval_id,
                "decision": "approve",
                "admin_id": "u-admin",
                "user_role": "admin",
                "reason": f"Authorized Round 1 (max {MAX_STEPS_PER_ROUND} steps) from step 10056",
            },
        )
        self.assertTrue(approved["ok"], msg=str(approved))
        self.assertEqual(approved["status"], "APPROVED")
        self.assertTrue(approved["approval"]["signature_present"])

        # 5. Missing/invalid approval_id fails closed
        bad_exec = execute_v2_step10056_resume_training(
            self.conn,
            self.ckpt_dir,
            self.data_dir,
            {
                "user_id": "u-admin",
                "user_role": "admin",
                "actor_email": "admin@zyrquen.local",
                "approval_id": "nonexistent-ticket",
            },
        )
        self.assertFalse(bad_exec["ok"])
        self.assertEqual(bad_exec["reason"], "APPROVAL_VIOLATION")

        # 6. With valid ticket in CPU-only container, require_cuda=True blocks cleanly without consuming ticket
        exec_res = execute_v2_step10056_resume_training(
            self.conn,
            self.ckpt_dir,
            self.data_dir,
            {
                "user_id": "u-admin",
                "user_role": "admin",
                "actor_email": "admin@zyrquen.local",
                "approval_id": approval_id,
                "round_number": 1,
                "steps": 500,
                "checkpoint_every": 100,
                "dataset_preset": "scaled_coding_repair",
                "require_cuda": True,
            },
        )
        if not exec_res["cuda_probe"]["cuda_available"]:
            self.assertFalse(exec_res["ok"])
            self.assertEqual(exec_res["status"], "WAITING_FOR_CUDA")
            self.assertFalse(exec_res["gate_open"])
            self.assertTrue(exec_res["governance_verified"])
            self.assertFalse(exec_res["approval_ticket_consumed"])
            self.assertEqual(exec_res["trainer_class"], "PureContinualTrainerV2")
            self.assertEqual(exec_res["seed_checkpoint"]["global_step"], 10056)


if __name__ == "__main__":
    unittest.main()
