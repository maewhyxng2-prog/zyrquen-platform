from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
PYTHON_CORE_DIR = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intelligence_workflow as iw  # noqa: E402
import zyrquen_core as zc  # noqa: E402
from legacy_compat import (  # noqa: E402
    BuildValidationInterface,
    BuildValidationUnavailable,
    CodeContractViolation,
    LanguageRegistryViolation,
    ProgrammingLanguageRegistry,
    StaticValidationContractViolation,
    StaticValidationInterface,
    UnsupportedStaticValidationError,
    analyze_code_output,
    analyze_code_task,
)


class TestReasoningContract(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_rc_test_")
        self.data_dir = Path(self._tmp.name)
        self.ckpt_dir = self.data_dir / "checkpoints"
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "test_rc.db"
        self._prev_data_dir = os.environ.get("ZYRQUEN_DATA_DIR")
        self._prev_zc_data_dir = zc.DATA_DIR
        self._prev_zc_ckpt_dir = zc.CHECKPOINT_DIR
        self._prev_zc_db_path = zc.DB_PATH
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
        zc.DATA_DIR = self.data_dir
        zc.CHECKPOINT_DIR = self.ckpt_dir
        zc.DB_PATH = self.db_path
        zc.init_db()
        self.conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        iw.init_workflow_intelligence_schema(self.conn)

    def tearDown(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        zc.DATA_DIR = self._prev_zc_data_dir
        zc.CHECKPOINT_DIR = self._prev_zc_ckpt_dir
        zc.DB_PATH = self._prev_zc_db_path
        if self._prev_data_dir is None:
            os.environ.pop("ZYRQUEN_DATA_DIR", None)
        else:
            os.environ["ZYRQUEN_DATA_DIR"] = self._prev_data_dir
        self._tmp.cleanup()

    def test_contract_exception_hierarchy_and_fail_closed_build_interface(self) -> None:
        self.assertTrue(issubclass(CodeContractViolation, ValueError))
        self.assertTrue(issubclass(StaticValidationContractViolation, ValueError))
        self.assertTrue(issubclass(LanguageRegistryViolation, ValueError))
        self.assertTrue(issubclass(UnsupportedStaticValidationError, ValueError))
        with self.assertRaises(BuildValidationUnavailable):
            BuildValidationInterface().validate({"task_id": "t1"}, {"files": []})

    def test_static_and_code_task_output_contracts(self) -> None:
        registry = ProgrammingLanguageRegistry()
        validator = StaticValidationInterface(registry)

        valid_static = validator.validate("python", "def ok(x: int) -> int:\n    return x + 1\n")
        self.assertEqual(valid_static["status"], "valid")
        self.assertIs(valid_static["executed"], False)
        self.assertEqual(valid_static["problems"], [])

        invalid_static = validator.validate("python", "def broken(:\n")
        self.assertEqual(invalid_static["status"], "invalid")
        self.assertIs(invalid_static["executed"], False)
        self.assertTrue(invalid_static["problems"])

        task_ok = analyze_code_task(
            {
                "task_id": "t-1",
                "objective": "Add helper",
                "language": "python",
                "requirements": ["pure function"],
            },
            registry,
        )
        self.assertEqual(task_ok["status"], "valid_task")

        task_bad = analyze_code_task(
            {"task_id": "t-1", "objective": "Missing reqs", "language": "unknown"},
            registry,
        )
        self.assertEqual(task_bad["status"], "invalid_task")

        out_ok = analyze_code_output(
            {
                "task_id": "t-1",
                "language": "python",
                "files": [{"path": "mod/helper.py", "content": "x = 1\n"}],
            },
            registry,
            expected_task_id="t-1",
        )
        self.assertEqual(out_ok["status"], "valid_output")

        out_bad = analyze_code_output(
            {
                "task_id": "wrong-id",
                "language": "python",
                "files": [{"path": "../escape.py", "content": "x = 1\n"}],
            },
            registry,
            expected_task_id="t-1",
        )
        self.assertEqual(out_bad["status"], "invalid_output")
        self.assertTrue(any("task_id" in p for p in out_bad["problems"]))
        self.assertTrue(any("unsafe" in p.lower() for p in out_bad["problems"]))

    def test_claim_success_rejects_empty_tampered_and_unverified_runs(self) -> None:
        res = iw.submit_intelligence_command(
            self.conn,
            {
                "command": "Inspect python_core legacy_compat syntax and contract checks",
                "target_path": "python_core/legacy_compat.py",
                "permission_policy": "read_only",
                "user_id": "contract-tester",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(res["ok"])
        run_id = res["run"]["id"]

        claim_ok = iw.verify_intelligence_run(
            self.conn,
            {"run_id": run_id, "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertTrue(claim_ok["ok"])
        self.assertEqual(claim_ok["status"], "PASS")

        row = self.conn.execute(
            "SELECT evidence_json, verification_json FROM intelligence_workflow_runs WHERE id=?",
            (run_id,),
        ).fetchone()
        original_ev = json.loads(row["evidence_json"])
        original_ver = json.loads(row["verification_json"])

        # Empty evidence must fail closed as NO_EVIDENCE
        with self.conn:
            self.conn.execute(
                "UPDATE intelligence_workflow_runs SET evidence_json='[]' WHERE id=?",
                (run_id,),
            )
        claim_empty = iw.verify_intelligence_run(
            self.conn,
            {"run_id": run_id, "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertFalse(claim_empty["ok"])
        self.assertTrue(claim_empty["rejected"])
        self.assertEqual(claim_empty["status"], "NO_EVIDENCE")

        # Tampered evidence payload without matching SHA-256 must be rejected
        tampered_ev = json.loads(json.dumps(original_ev))
        tampered_ev[0]["payload"]["tampered"] = True
        with self.conn:
            self.conn.execute(
                "UPDATE intelligence_workflow_runs SET evidence_json=? WHERE id=?",
                (json.dumps(tampered_ev), run_id),
            )
        claim_tampered = iw.verify_intelligence_run(
            self.conn,
            {"run_id": run_id, "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertFalse(claim_tampered["ok"])
        self.assertTrue(claim_tampered["rejected"])

        # Non-PASS verification status must be rejected even with intact evidence
        failed_ver = dict(original_ver)
        failed_ver["overall_status"] = "FAIL"
        failed_ver["can_claim_success"] = False
        with self.conn:
            self.conn.execute(
                "UPDATE intelligence_workflow_runs SET evidence_json=?, verification_json=? WHERE id=?",
                (json.dumps(original_ev), json.dumps(failed_ver), run_id),
            )
        claim_unverified = iw.verify_intelligence_run(
            self.conn,
            {"run_id": run_id, "action": "claim_success", "data_dir": str(self.data_dir)},
        )
        self.assertFalse(claim_unverified["ok"])
        self.assertTrue(claim_unverified["rejected"])
        self.assertEqual(claim_unverified["status"], "FAIL")

    def test_native_capability_honesty_refuses_unverified_claims(self) -> None:
        honesty = iw._get_native_capability_honesty(self.conn)
        self.assertEqual(honesty["verified_capabilities"], [])
        self.assertFalse(honesty["has_active_neural_checkpoint"])
        self.assertIn("native_sequence_modeling", honesty["unverified_capabilities"])
        self.assertIn("cannot claim unverified capability", honesty["honesty_guard"].lower())


if __name__ == "__main__":
    unittest.main()
