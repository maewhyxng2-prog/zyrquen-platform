#!/usr/bin/env python3
"""Integration tests connecting real repository context, inspection, isolated repair,
unified diff SHA-256 verification, isolated test telemetry, immutable evidence manifest,
Tier-2 HMAC approval gate, and Verified Learn gating.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PYTHON_CORE = Path(__file__).resolve().parents[1]
REPO_ROOT = PYTHON_CORE.parent
for p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import intelligence_workflow as iw  # noqa: E402
import zyrquen_core as zc  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _create_temp_git_repo(root: Path, files: dict[str, str]) -> tuple[Path, str]:
    repo = root / "sample_repo"
    repo.mkdir(parents=True, exist_ok=True)
    for rel, content in files.items():
        fp = repo / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(content, encoding="utf-8")
    _git(repo, "init")
    _git(repo, "config", "user.name", "Test Engineer")
    _git(repo, "config", "user.email", "tester@zyrquen.local")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "Initial fixture commit")
    head = _git(repo, "rev-parse", "HEAD")
    return repo, head


def _open_temp_db(tmp: Path) -> tuple[sqlite3.Connection, Path]:
    data_dir = tmp / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "checkpoints").mkdir(parents=True, exist_ok=True)
    zc.DATA_DIR = data_dir
    zc.CHECKPOINT_DIR = data_dir / "checkpoints"
    zc.DB_PATH = data_dir / "test_iw.db"
    zc.init_db()
    conn = sqlite3.connect(str(zc.DB_PATH), timeout=15.0)
    conn.row_factory = sqlite3.Row
    iw.init_workflow_intelligence_schema(conn)
    return conn, data_dir


class RepoDiffWorkflowIntegrationTests(unittest.TestCase):
    def test_complete_isolated_repo_workflow_diff_sha256_tier2_hmac_and_immutable_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            buggy_src = "def add(a: int, b: int) -> int:\n    return a - b\n"
            test_src = (
                "import unittest\n"
                "from calc import add\n\n"
                "class CalcTest(unittest.TestCase):\n"
                "    def test_add(self):\n"
                "        self.assertEqual(add(2, 3), 5)\n"
                "        self.assertEqual(add(10, 4), 14)\n"
            )
            repo, orig_head = _create_temp_git_repo(tmp, {"calc.py": buggy_src, "test_calc.py": test_src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Fix add subtraction bug in calc.py and run unit tests",
                        "repo_path": str(repo),
                        "mode": "auto",
                        "permission_policy": "approval_required",
                        "repo_verify_tests": ["test_calc.py"],
                        "user_id": "member-1",
                        "user_role": "user",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertTrue(res["ok"], res)
                run = res["run"]
                self.assertEqual(run["status"], "PENDING_APPROVAL")

                # 1. Real Repository Context captured
                ctx = run["repo_context"]
                self.assertEqual(ctx["head"], orig_head)
                self.assertEqual(ctx["working_tree_status"], "CLEAN")
                self.assertTrue(ctx["repo_identity"])
                self.assertTrue(ctx["branch"])

                # 2. Real Inspection output stored
                insp = run["inspection"]
                self.assertEqual(insp["status"], "PASS")
                self.assertEqual(insp["exit_status"], 0)
                self.assertIn("calc.py", insp["inspected_files"])
                self.assertIn("test_calc.py", insp["inspected_files"])
                self.assertIn("INSPECTED_FILES=", insp["output"])

                # 3. Original repository MUST remain 100% untouched before approval
                self.assertEqual((repo / "calc.py").read_text(encoding="utf-8"), buggy_src)
                self.assertEqual(_git(repo, "status", "--porcelain"), "")
                self.assertEqual(_git(repo, "rev-parse", "HEAD"), orig_head)

                # 4. Real unified diff & exact byte-level SHA-256
                ds = run["diff_summary"]
                self.assertFalse(ds["is_empty"])
                self.assertEqual(ds["changed_files"], ["calc.py"])
                self.assertGreaterEqual(ds["additions"], 1)
                self.assertGreaterEqual(ds["deletions"], 1)
                self.assertIn("+    return a + b", ds["unified_diff"])
                expected_sha = hashlib.sha256(ds["unified_diff"].encode("utf-8")).hexdigest()
                self.assertEqual(ds["diff_sha256"], expected_sha)

                # 5. Isolated test telemetry captured
                ut = run["verification"]["unit_tests"]
                self.assertEqual(ut["status"], "PASS")
                self.assertEqual(ut["exit_code"], 0)
                self.assertEqual(ut["workspace"], "isolated_workspace")
                self.assertTrue(ut["command"])
                self.assertTrue(ut["timestamp"])

                # 6. Pre-approval success claim MUST fail
                premature = iw.verify_intelligence_run(
                    conn, {"run_id": run["id"], "action": "claim_success", "data_dir": str(data_dir)}
                )
                self.assertFalse(premature["ok"])
                self.assertTrue(premature.get("rejected"))

                # 7. Admin approves using real Tier-2 HMAC ticket & exact diff SHA-256
                ticket = run["tier2_approval"]
                self.assertTrue(ticket["hmac_protected"])
                self.assertEqual(ticket["status"], "pending")

                approved = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "approve",
                        "approval_id": ticket["approval_id"],
                        "approval_hmac": ticket["signature_hmac"],
                        "expected_diff_sha256": expected_sha,
                        "admin_id": "admin-1",
                        "admin_email": "admin@zyrquen.local",
                        "user_role": "admin",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertTrue(approved["ok"], approved)
                final_run = approved["run"]
                self.assertEqual(final_run["status"], "PASS")
                self.assertTrue(final_run["verification"]["can_claim_success"])
                self.assertIn("return a + b", (repo / "calc.py").read_text(encoding="utf-8"))

                # No auto-commit or push occurred: HEAD is identical
                self.assertEqual(_git(repo, "rev-parse", "HEAD"), orig_head)

                # 8. Evidence manifest is complete & immutable (DB trigger blocks mutation)
                manifest = final_run["evidence_manifest"]
                self.assertTrue(manifest["immutable"])
                self.assertTrue(final_run["evidence_sealed"])
                self.assertEqual(manifest["workflow_id"], run["id"])
                self.assertEqual(manifest["repo_identity"], ctx["repo_identity"])
                self.assertEqual(manifest["original_head"], orig_head)
                self.assertEqual(manifest["changed_files"], ["calc.py"])
                self.assertEqual(manifest["diff_sha256"], expected_sha)
                self.assertEqual(manifest["test_results"]["status"], "PASS")

                with self.assertRaises(sqlite3.DatabaseError):
                    with conn:
                        conn.execute(
                            "UPDATE intelligence_workflow_runs SET evidence_manifest_json='{}' WHERE id=?",
                            (run["id"],),
                        )

                # 9. Verified Learn recorded verified outcome
                learn_stage = [s for s in final_run["cycle"] if s["stage"] == "LEARN"][0]
                self.assertEqual(learn_stage["status"], "PASS")
                q_count = conn.execute(
                    "SELECT COUNT(*) FROM verified_learning_queue WHERE run_id=? AND verification_status='VERIFIED'",
                    (run["id"],),
                ).fetchone()[0]
                self.assertEqual(q_count, 1)
            finally:
                conn.close()

    def test_invalid_or_inaccessible_repository_is_rejected_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            empty_dir = tmp / "empty_dir"
            empty_dir.mkdir()
            file_target = tmp / "not_a_dir.txt"
            file_target.write_text("hello", encoding="utf-8")
            conn, data_dir = _open_temp_db(tmp)
            try:
                for bad_path in (
                    str(tmp / "does_not_exist"),
                    str(file_target),
                    "/etc",
                    str(empty_dir),
                    "   ",
                ):
                    res = iw.submit_repo_repair_workflow(
                        conn,
                        {
                            "command": "Inspect repository",
                            "repo_path": bad_path,
                            "data_dir": str(data_dir),
                        },
                    )
                    self.assertFalse(res["ok"], f"Expected rejection for {bad_path}")
                    self.assertEqual(res["status"], "BLOCKED")
                    self.assertEqual(res["reason"], "INVALID_REPOSITORY")
            finally:
                conn.close()

    def test_empty_diff_is_blocked_and_never_enters_approval_or_verified_learn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            clean_src = "def mul(a: int, b: int) -> int:\n    return a * b\n"
            test_src = (
                "import unittest\nfrom calc import mul\n"
                "class T(unittest.TestCase):\n"
                "    def test_mul(self): self.assertEqual(mul(3, 4), 12)\n"
            )
            repo, _ = _create_temp_git_repo(tmp, {"calc.py": clean_src, "test_calc.py": test_src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Apply identical edit",
                        "repo_path": str(repo),
                        "repo_edits": {"calc.py": clean_src},
                        "repo_verify_tests": ["test_calc.py"],
                        "data_dir": str(data_dir),
                    },
                )
                self.assertFalse(res["ok"])
                self.assertEqual(res["status"], "BLOCKED")
                run = res["run"]
                self.assertTrue(run["diff_summary"]["is_empty"])
                self.assertIsNone(run["diff_summary"]["diff_sha256"])
                self.assertIsNone(run["pending_action"])
                self.assertEqual(_git(repo, "status", "--porcelain"), "")
                self.assertFalse(run["verification"]["can_claim_success"])
                self.assertEqual(run["evidence_manifest"]["diff_sha256"], None)

                claim = iw.verify_intelligence_run(
                    conn, {"run_id": run["id"], "action": "claim_success", "data_dir": str(data_dir)}
                )
                self.assertFalse(claim["ok"])
                self.assertTrue(claim.get("rejected"))
            finally:
                conn.close()

    def test_failed_isolated_tests_block_approval_preserve_original_repo_and_block_learning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            orig_src = "def add(a: int, b: int) -> int:\n    return a - b\n"
            test_src = (
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self): self.assertEqual(add(2, 3), 5)\n"
            )
            repo, orig_head = _create_temp_git_repo(tmp, {"calc.py": orig_src, "test_calc.py": test_src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                bad_edit = "def add(a: int, b: int) -> int:\n    return a * b\n"
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Attempt broken repair",
                        "repo_path": str(repo),
                        "repo_edits": {"calc.py": bad_edit},
                        "repo_verify_tests": ["test_calc.py"],
                        "data_dir": str(data_dir),
                    },
                )
                self.assertTrue(res["ok"])
                run = res["run"]
                self.assertEqual(run["status"], "FAIL")
                self.assertIsNone(run["pending_action"])
                self.assertEqual(run["verification"]["unit_tests"]["status"], "FAIL")
                self.assertNotEqual(run["verification"]["unit_tests"]["exit_code"], 0)
                self.assertFalse(run["verification"]["can_claim_success"])

                # Original repo untouched
                self.assertEqual((repo / "calc.py").read_text(encoding="utf-8"), orig_src)
                self.assertEqual(_git(repo, "status", "--porcelain"), "")
                self.assertEqual(_git(repo, "rev-parse", "HEAD"), orig_head)

                # Verified Learn must reject learning verified_example from failed run
                learn_try = iw.curate_verified_learning_item(
                    conn,
                    {
                        "run_id": run["id"],
                        "record_kind": "verified_example",
                        "input_text": "Learn from failed patch",
                        "expected_output": "FAIL",
                        "source_origin": "Workflow Engine",
                        "verified_by_runner": True,
                        "independent_verification_passed": True,
                        "evidence_sha256": run["evidence"][-1]["sha256"],
                    },
                )
                self.assertFalse(learn_try["ok"])
                self.assertEqual(learn_try["reason"], "UNVERIFIED_RUN_CANNOT_LEARN")
            finally:
                conn.close()

    def test_client_supplied_hash_is_never_accepted_and_mismatch_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            buggy_src = "def add(a: int, b: int) -> int:\n    return a - b\n"
            test_src = (
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self): self.assertEqual(add(2, 3), 5)\n"
            )
            repo, _ = _create_temp_git_repo(tmp, {"calc.py": buggy_src, "test_calc.py": test_src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                spoof_hash = "0" * 64
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Fix add subtraction bug",
                        "repo_path": str(repo),
                        "repo_verify_tests": ["test_calc.py"],
                        "diff_sha256": spoof_hash,
                        "evidence_sha256": "f" * 64,
                        "manifest_sha256": "e" * 64,
                        "data_dir": str(data_dir),
                    },
                )
                run = res["run"]
                real_hash = hashlib.sha256(run["diff_summary"]["unified_diff"].encode("utf-8")).hexdigest()
                self.assertNotEqual(run["diff_summary"]["diff_sha256"], spoof_hash)
                self.assertEqual(run["diff_summary"]["diff_sha256"], real_hash)
                self.assertEqual(run["evidence_manifest"]["diff_sha256"], real_hash)

                mismatch = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "approve",
                        "expected_diff_sha256": spoof_hash,
                        "admin_id": "admin-1",
                        "admin_email": "admin@zyrquen.local",
                        "user_role": "admin",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertFalse(mismatch["ok"])
                self.assertEqual(mismatch["reason"], "DIFF_SHA256_MISMATCH")
                self.assertEqual((repo / "calc.py").read_text(encoding="utf-8"), buggy_src)
            finally:
                conn.close()

    def test_missing_or_tampered_evidence_marked_incomplete_and_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            src = "def inc(x: int) -> int:\n    return x + 1\n"
            repo, _ = _create_temp_git_repo(tmp, {"inc.py": src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                # Inspect-only run without tests or diff -> incomplete manifest -> NO_EVIDENCE / UNVERIFIED
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Read-only inspect without tests",
                        "repo_path": str(repo),
                        "mode": "inspect",
                        "permission_policy": "read_only",
                        "data_dir": str(data_dir),
                    },
                )
                run = res["run"]
                self.assertEqual(run["status"], "UNVERIFIED")
                self.assertEqual(run["verification"]["unit_tests"]["status"], "NOT RUN")
                self.assertIn(run["verification"]["evidence_integrity"]["status"], {"NO_EVIDENCE", "UNVERIFIED"})
                self.assertFalse(run["verification"]["can_claim_success"])

                claim = iw.verify_intelligence_run(
                    conn, {"run_id": run["id"], "action": "claim_success", "data_dir": str(data_dir)}
                )
                self.assertFalse(claim["ok"])
                self.assertTrue(claim.get("rejected"))

                # Missing manifest check directly
                chk_missing = iw._verify_evidence_manifest(None)
                self.assertEqual(chk_missing["status"], "NO_EVIDENCE")
                chk_tampered = iw._verify_evidence_manifest({**run["evidence_manifest"], "diff_sha256": "bad"})
                self.assertEqual(chk_tampered["status"], "FAIL")
            finally:
                conn.close()

    def test_approval_rejection_and_tier2_hmac_enforcement_preserve_original_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            buggy_src = "def add(a: int, b: int) -> int:\n    return a - b\n"
            test_src = (
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n"
                "    def test_add(self): self.assertEqual(add(2, 3), 5)\n"
            )
            repo, orig_head = _create_temp_git_repo(tmp, {"calc.py": buggy_src, "test_calc.py": test_src})
            conn, data_dir = _open_temp_db(tmp)
            try:
                res = iw.submit_intelligence_command(
                    conn,
                    {
                        "command": "Fix add bug",
                        "repo_path": str(repo),
                        "repo_verify_tests": ["test_calc.py"],
                        "data_dir": str(data_dir),
                    },
                )
                run = res["run"]

                # Non-admin refused
                non_admin = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "approve",
                        "admin_id": "u1",
                        "user_role": "user",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertFalse(non_admin["ok"])
                self.assertEqual(non_admin["status"], "BLOCKED")

                # Wrong Tier-2 HMAC refused
                bad_hmac = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "approve",
                        "approval_id": run["tier2_approval"]["approval_id"],
                        "approval_hmac": "forged_hmac_signature",
                        "admin_id": "admin-1",
                        "admin_email": "admin@zyrquen.local",
                        "user_role": "admin",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertFalse(bad_hmac["ok"])
                self.assertEqual(bad_hmac["reason"], "TIER2_HMAC_APPROVAL_VIOLATION")
                self.assertEqual((repo / "calc.py").read_text(encoding="utf-8"), buggy_src)

                # Explicit rejection
                rejected = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "reject",
                        "reason": "Human reviewer declined patch",
                        "admin_id": "admin-1",
                        "admin_email": "admin@zyrquen.local",
                        "user_role": "admin",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertTrue(rejected["ok"])
                rej_run = rejected["run"]
                self.assertEqual(rej_run["status"], "BLOCKED")
                self.assertTrue(rej_run["evidence_sealed"])
                self.assertEqual((repo / "calc.py").read_text(encoding="utf-8"), buggy_src)
                self.assertEqual(_git(repo, "status", "--porcelain"), "")
                self.assertEqual(_git(repo, "rev-parse", "HEAD"), orig_head)

                # Replay after rejection is blocked
                replay = iw.approve_intelligence_run(
                    conn,
                    {
                        "run_id": run["id"],
                        "decision": "approve",
                        "admin_id": "admin-1",
                        "user_role": "admin",
                        "data_dir": str(data_dir),
                    },
                )
                self.assertFalse(replay["ok"])
                self.assertEqual(replay["status"], "BLOCKED")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
