"""Comprehensive runtime tests for ZYRQUEN Ω∞ Native Intelligence Workflow.

Covers:
1. Core Intelligence Cycle (UNDERSTAND -> REASON -> ACT -> VERIFY -> LEARN)
2. Multi-step Reasoning Engine & Capability Honesty Guard
3. Permission Control (read_only, approval_required Fail-Closed ApprovalGate, admin approval)
4. Verification Engine & Anti-Fake-Success Enforcement (NO_EVIDENCE / tampering / failing tests)
5. Verified Learning Pipeline (OHEM, splits, dedup, near-dup, leakage quarantine, Gemini Ground Truth block)
6. Tier-2 Authorization, Candidate vs Active Checkpoint Separation, Retention & Non-Overwrite Preservation
7. Intelligence Source Separation (Native Model, Workflow Engine, Verified Memory, Gemini External Runtime)
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import zyrquen_core as zc  # noqa: E402
from intelligence_workflow import (  # noqa: E402
    approve_intelligence_run,
    curate_verified_learning_item,
    get_intelligence_run,
    get_intelligence_workflow_overview,
    init_workflow_intelligence_schema,
    promote_candidate_checkpoint_tier2,
    submit_intelligence_command,
    train_candidate_checkpoint_tier2,
    verify_intelligence_run,
)


class IntelligenceWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_iw_test_")
        self.data_dir = Path(self._tmp.name)
        self.ckpt_dir = self.data_dir / "checkpoints"
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "test_iw.db"
        self._prev_data_dir = os.environ.get("ZYRQUEN_DATA_DIR")
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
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
        if self._prev_data_dir is None:
            os.environ.pop("ZYRQUEN_DATA_DIR", None)
        else:
            os.environ["ZYRQUEN_DATA_DIR"] = self._prev_data_dir
        self._tmp.cleanup()

    def test_five_stage_cycle_and_source_separation(self) -> None:
        res = submit_intelligence_command(
            self.conn,
            {
                "command": "Inspect python_core intelligence_workflow syntax and dependency graph",
                "target_path": "python_core/intelligence_workflow.py",
                "permission_policy": "read_only",
                "user_id": "u-user",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(res["ok"])
        run = res["run"]
        self.assertEqual(run["status"], "PASS")
        orchestration = run["plan"].get("tool_orchestration") or {}
        self.assertGreater(orchestration.get("step_count", 0), 0)
        self.assertEqual(orchestration.get("execution_policy"), "READY_LOCAL_READ_ONLY_ONLY")
        orchestrated_calls = [
            item for item in run["tool_activity"]
            if item.get("orchestration_run_id")
        ]
        self.assertEqual(len(orchestrated_calls), orchestration["step_count"])
        self.assertTrue(all(item["status"] in {"COMPLETED", "PARTIAL_SUCCESS"} for item in orchestrated_calls))
        stages = [s["stage"] for s in run["cycle"]]
        self.assertEqual(stages, ["UNDERSTAND", "REASON", "ACT", "VERIFY", "LEARN"])
        self.assertTrue(all(s["status"] == "PASS" for s in run["cycle"]))

        # Source Separation must explicitly separate all 4 provenance lanes with Native-First primary & disabled-by-default external runtime
        src = run["source_attribution"]
        self.assertEqual(src["native_model"]["source_name"], "ZYRQUEN Native Model")
        self.assertTrue(src["native_model"]["is_primary"])
        self.assertFalse(src["native_model"]["fallback_to_external_allowed"])
        self.assertEqual(src["workflow_engine"]["source_name"], "Workflow Engine")
        self.assertEqual(src["verified_memory"]["source_name"], "Verified Memory")
        self.assertEqual(src["external_runtime"]["source_name"], "Gemini External Runtime")
        self.assertEqual(src["external_runtime"]["status"], "DISABLED_BY_DEFAULT")
        self.assertFalse(src["external_runtime"]["enabled_by_default"])
        self.assertFalse(src["external_runtime"]["auto_invoke"])
        self.assertFalse(src["external_runtime"]["fallback_allowed"])
        self.assertFalse(src["external_runtime"]["used"])
        self.assertFalse(src["external_runtime"]["verified_as_ground_truth"])
        self.assertEqual(src["provenance"]["primary_intelligence"], "ZYRQUEN Native Model")
        self.assertEqual(src["provenance"]["execution_mode"], "NATIVE_FIRST")
        self.assertTrue(src["provenance"]["fallback_to_external_forbidden"])

        # Native Model must never claim unverified capabilities when no checkpoint/eval exists
        honesty = run["plan"]["capability_honesty_audit"]
        self.assertFalse(honesty["has_active_neural_checkpoint"])
        self.assertEqual(honesty["native_model_supports_verified"], [])
        self.assertGreater(len(honesty["native_model_unverified"]), 0)

        # Evidence integrity must pass with real SHA-256 hashes
        self.assertEqual(run["verification"]["evidence_integrity"]["status"], "PASS")
        self.assertTrue(run["verification"]["can_claim_success"])
        self.assertGreater(len(run["evidence"]), 2)

    def test_permission_control_read_only_blocks_mutations_and_approval_gate_repairs(self) -> None:
        # 1. read_only strictly blocks file edits
        blocked = submit_intelligence_command(
            self.conn,
            {
                "command": "Repair buggy arithmetic function in sandbox",
                "permission_policy": "read_only",
                "candidate_edits": {"calc.py": "def add(a: int, b: int) -> int:\n    return a + b\n"},
                "user_id": "u-dev",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(blocked["ok"])
        self.assertEqual(blocked["run"]["status"], "BLOCKED")
        self.assertFalse(blocked["run"]["verification"]["can_claim_success"])

        # 2. approval_required pauses at PENDING_APPROVAL with diff preview before applying patch
        pending = submit_intelligence_command(
            self.conn,
            {
                "command": "Repair buggy add_nums in sandbox ws_repair and verify unit tests",
                "permission_policy": "approval_required",
                "workspace": "ws_repair",
                "sandbox_files": {
                    "calc_mod.py": "def add_nums(a: int, b: int) -> int:\n    return a - b\n",
                    "test_calc_mod.py": (
                        "import unittest\n"
                        "from calc_mod import add_nums\n"
                        "class CalcTest(unittest.TestCase):\n"
                        "    def test_add(self):\n"
                        "        self.assertEqual(add_nums(4, 6), 10)\n"
                        "if __name__ == '__main__':\n"
                        "    unittest.main()\n"
                    ),
                },
                "candidate_edits": {
                    "calc_mod.py": "def add_nums(a: int, b: int) -> int:\n    return a + b\n",
                },
                "user_id": "u-dev",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(pending["ok"])
        run_id = pending["run"]["id"]
        self.assertEqual(pending["run"]["status"], "PENDING_APPROVAL")
        self.assertIsNotNone(pending["run"]["pending_action"])

        # Non-admin cannot approve
        non_admin_approve = approve_intelligence_run(
            self.conn,
            {
                "run_id": run_id,
                "decision": "approve",
                "admin_id": "u-dev",
                "admin_email": "dev@zyrquen.local",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertFalse(non_admin_approve["ok"])
        self.assertEqual(non_admin_approve["status"], "BLOCKED")

        # Admin approves -> applies confined WorkspaceTransaction edit, runs sandbox unittest, passes
        approved = approve_intelligence_run(
            self.conn,
            {
                "run_id": run_id,
                "decision": "approve",
                "admin_id": "u-admin",
                "admin_email": "admin@zyrquen.local",
                "user_role": "admin",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(approved["ok"])
        done_run = approved["run"]
        self.assertEqual(done_run["status"], "PASS")
        self.assertEqual(done_run["verification"]["unit_tests"]["status"], "PASS")
        self.assertTrue(done_run["verification"]["can_claim_success"])
        self.assertEqual(done_run["cycle"][4]["stage"], "LEARN")
        self.assertEqual(done_run["cycle"][4]["status"], "PASS")

    def test_no_evidence_and_tampering_reject_fake_success(self) -> None:
        no_ev = submit_intelligence_command(
            self.conn,
            {
                "command": "Verify syntax without running tests",
                "permission_policy": "read_only",
                "skip_verify": True,
                "user_id": "u-1",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(no_ev["ok"])
        run_id = no_ev["run"]["id"]
        self.assertEqual(no_ev["run"]["status"], "NO_EVIDENCE")
        self.assertEqual(no_ev["run"]["evidence"], [])

        claim = verify_intelligence_run(
            self.conn,
            {"run_id": run_id, "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertFalse(claim["ok"])
        self.assertTrue(claim["rejected"])
        self.assertEqual(claim["status"], "NO_EVIDENCE")

        # Failing unit tests in sandbox produce FAIL and capture failure_case w/ root_cause + OHEM
        failing = submit_intelligence_command(
            self.conn,
            {
                "command": "Verify failing calculator sandbox tests",
                "permission_policy": "approval_required",
                "workspace": "ws_fail",
                "sandbox_files": {
                    "broken.py": "def mul(a: int, b: int) -> int:\n    return a + b\n",
                    "test_broken.py": (
                        "import unittest\n"
                        "from broken import mul\n"
                        "class BrokenTest(unittest.TestCase):\n"
                        "    def test_mul(self):\n"
                        "        self.assertEqual(mul(3, 5), 15)\n"
                        "if __name__ == '__main__':\n"
                        "    unittest.main()\n"
                    ),
                },
                "user_id": "u-1",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(failing["ok"])
        self.assertEqual(failing["run"]["status"], "FAIL")
        self.assertEqual(failing["run"]["verification"]["unit_tests"]["status"], "FAIL")
        self.assertFalse(failing["run"]["verification"]["can_claim_success"])

        # Tamper evidence hash in DB -> re-claim must fail
        ev_list = list(failing["run"]["evidence"])
        ev_list[0]["sha256"] = "0" * 64
        with self.conn:
            self.conn.execute(
                "UPDATE intelligence_workflow_runs SET evidence_json=? WHERE id=?",
                (json.dumps(ev_list), failing["run"]["id"]),
            )
        tamper_claim = verify_intelligence_run(
            self.conn,
            {"run_id": failing["run"]["id"], "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertFalse(tamper_claim["ok"])
        self.assertTrue(tamper_claim["rejected"])

    def test_learning_pipeline_ground_truth_leakage_dedup_ohem_and_tier2_checkpoints(self) -> None:
        # 1. Gemini External Runtime output MUST be rejected as Ground Truth / learning evidence even if verification flags are passed
        for v_flag in (False, True):
            rejected_gemini = curate_verified_learning_item(
                self.conn,
                {
                    "input_text": f"What is AST invariant for binary ops? ({v_flag})",
                    "expected_output": "External runtime guess",
                    "source_origin": "Gemini External Runtime",
                    "verified_by_runner": v_flag,
                    "independent_verification_passed": v_flag,
                    "evidence_sha256": "a" * 64 if v_flag else None,
                    "user_id": "u-admin",
                },
            )
            self.assertFalse(rejected_gemini["ok"])
            self.assertEqual(rejected_gemini["reason"], "UNVERIFIED_EXTERNAL_OUTPUT_CANNOT_BE_GROUND_TRUTH")

        # 2. Curate verified unseen_test anchor item, then verify exact & near-duplicate leakage quarantine
        unseen_item = curate_verified_learning_item(
            self.conn,
            {
                "input_text": "Repair zero division guard inside telemetry aggregator module",
                "expected_output": "return total / count if count else 0.0",
                "source_origin": "Workflow Engine",
                "verified_by_runner": True,
                "independent_verification_passed": True,
                "evidence_sha256": "a" * 64,
                "preferred_split": "unseen_test",
                "user_id": "u-admin",
            },
        )
        self.assertTrue(unseen_item["ok"])
        self.assertEqual(unseen_item["item"]["split_assignment"], "unseen_test")

        exact_dup = curate_verified_learning_item(
            self.conn,
            {
                "input_text": "Repair zero division guard inside telemetry aggregator module",
                "expected_output": "return total / count if count else 0.0",
                "source_origin": "Workflow Engine",
                "verified_by_runner": True,
                "independent_verification_passed": True,
                "evidence_sha256": "b" * 64,
                "preferred_split": "train",
                "user_id": "u-admin",
            },
        )
        self.assertFalse(exact_dup["ok"])
        self.assertTrue(exact_dup["duplicate_detected"])

        near_dup_leak = curate_verified_learning_item(
            self.conn,
            {
                "input_text": "Repair zero division guard inside telemetry aggregator module!",
                "expected_output": "return total / count if count else 0.0 # safe",
                "source_origin": "Workflow Engine",
                "verified_by_runner": True,
                "independent_verification_passed": True,
                "evidence_sha256": "c" * 64,
                "preferred_split": "train",
                "user_id": "u-admin",
            },
        )
        self.assertFalse(near_dup_leak["ok"])
        self.assertTrue(near_dup_leak["leakage_blocked"])
        self.assertEqual(near_dup_leak["item"]["split_assignment"], "blocked_quarantine")

        # 3. Populate distinct verified OHEM training & validation records
        distinct_samples = [
            ("Normalize SHA256 digest verification for checkpoint manifest files", "PASS(sha256_verify)", "train", 1.5, None),
            ("Enforce fail closed approval gate before applying sandbox diffs", "PASS(approval_gate)", "train", 1.8, None),
            ("Compute topological dependency order for multi step reasoning plan", "PASS(dag_sort)", "train", 1.6, None),
            ("Handle empty evidence array without claiming PASS status", "FAIL(no_evidence_guard)", "train", 2.4, "missing_evidence"),
            ("Verify continual anchor retention loss stays within threshold", "PASS(retention_eval)", "validation", 1.4, None),
        ]
        for inp, exp, sp, weight, rc in distinct_samples:
            r = curate_verified_learning_item(
                self.conn,
                {
                    "record_kind": "failure_case" if rc else "verified_example",
                    "input_text": inp,
                    "expected_output": exp,
                    "root_cause": rc,
                    "source_origin": "Workflow Engine",
                    "verified_by_runner": True,
                    "independent_verification_passed": True,
                    "evidence_sha256": "d" * 64,
                    "preferred_split": sp,
                    "hardness_hint": weight,
                    "build_manifest": True,
                    "user_id": "u-admin",
                },
            )
            self.assertTrue(r["ok"], msg=f"Failed curating {inp}: {r}")

        # 4. Tier-2 Gate blocks non-admin and unconfirmed admin
        blocked_train = train_candidate_checkpoint_tier2(
            self.conn,
            self.ckpt_dir,
            {"user_id": "u-admin", "user_role": "admin", "actor_email": "admin@zyrquen.local", "tier2_authorized": False},
        )
        self.assertFalse(blocked_train["ok"])
        self.assertEqual(blocked_train["reason"], "TIER2_AUTHORIZATION_REQUIRED")

        # 5. Tier-2 authorized admin creates Candidate Checkpoint WITHOUT touching Active Checkpoint
        cand_res = train_candidate_checkpoint_tier2(
            self.conn,
            self.ckpt_dir,
            {
                "user_id": "u-admin",
                "user_role": "admin",
                "actor_email": "admin@zyrquen.local",
                "tier2_authorized": True,
                "epochs": 3,
            },
        )
        self.assertTrue(cand_res["ok"], msg=str(cand_res))
        self.assertTrue(cand_res["active_weights_untouched"])
        self.assertIsNone(cand_res["active_checkpoint_id"])
        cand_id = cand_res["candidate_checkpoint"]["id"]
        self.assertIn("retention_score", cand_res["retention_evaluation"])
        self.assertTrue(cand_res["dataset"]["manifest_hash"])

        # Promote Candidate -> Active requires Tier-2 auth as well
        blocked_promote = promote_candidate_checkpoint_tier2(
            self.conn,
            {"user_id": "u-admin", "user_role": "admin", "actor_email": "admin@zyrquen.local", "tier2_authorized": False},
        )
        self.assertFalse(blocked_promote["ok"])

        promoted = promote_candidate_checkpoint_tier2(
            self.conn,
            {
                "user_id": "u-admin",
                "user_role": "admin",
                "actor_email": "admin@zyrquen.local",
                "tier2_authorized": True,
                "candidate_checkpoint_id": cand_id,
            },
        )
        self.assertTrue(promoted["ok"])
        self.assertEqual(promoted["active_checkpoint_id"], cand_id)

        # 6. Subsequent Tier-2 training creates a NEW Candidate checkpoint (v2) preserving active v1 untouched!
        cand_res2 = train_candidate_checkpoint_tier2(
            self.conn,
            self.ckpt_dir,
            {
                "user_id": "u-admin",
                "user_role": "admin",
                "actor_email": "admin@zyrquen.local",
                "tier2_authorized": True,
                "epochs": 2,
            },
        )
        self.assertTrue(cand_res2["ok"], msg=str(cand_res2))
        self.assertEqual(cand_res2["active_checkpoint_id"], cand_id)
        self.assertNotEqual(cand_res2["candidate_checkpoint"]["id"], cand_id)

        overview = get_intelligence_workflow_overview(self.conn)
        self.assertEqual(overview["native_model_status"]["total_checkpoints"], 2)
        self.assertEqual(overview["native_model_status"]["active_checkpoint"]["id"], cand_id)
        self.assertEqual(
            overview["native_model_status"]["candidate_checkpoint"]["id"],
            cand_res2["candidate_checkpoint"]["id"],
        )
        self.assertIsNotNone(get_intelligence_run(self.conn, overview["runs"][0]["id"]) if overview["runs"] else True)


if __name__ == "__main__":
    unittest.main()
