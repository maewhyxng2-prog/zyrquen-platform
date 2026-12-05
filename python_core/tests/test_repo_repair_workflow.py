"""Approval-gated repository repair: real files, real tests, rollback on failure.

Runs against a throwaway repository root (REPO_ROOT patched) so the real repo is never touched.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
PYTHON_CORE_DIR = TESTS_DIR.parent
REPO_ROOT = PYTHON_CORE_DIR.parent
for _p in (str(REPO_ROOT), str(PYTHON_CORE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import intelligence_workflow as iw  # noqa: E402
import zyrquen_core as zc  # noqa: E402

BUGGY = "def add(a, b):\n    return a - b\n"
FIXED = "def add(a, b):\n    return a + b\n"
TEST = "from pkg.mod import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"


class RepoRepairWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="zyrquen_rr_")
        base = Path(self._tmp.name)
        self.data_dir = base / "data_dir"
        (self.data_dir / "checkpoints").mkdir(parents=True)
        self.repo = base / "repo"
        (self.repo / "pkg").mkdir(parents=True)
        (self.repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
        (self.repo / "pkg" / "mod.py").write_text(BUGGY, encoding="utf-8")
        (self.repo / "pkg" / "test_mod.py").write_text(TEST, encoding="utf-8")
        (self.repo / "data").mkdir()
        (self.repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
        self._prev = os.environ.get("ZYRQUEN_DATA_DIR")
        os.environ["ZYRQUEN_DATA_DIR"] = str(self.data_dir)
        zc.DATA_DIR = self.data_dir
        zc.CHECKPOINT_DIR = self.data_dir / "checkpoints"
        zc.DB_PATH = self.data_dir / "t.db"
        zc.init_db()
        self.conn = sqlite3.connect(str(zc.DB_PATH), timeout=15.0)
        self.conn.row_factory = sqlite3.Row
        iw.init_workflow_intelligence_schema(self.conn)
        self._patch = mock.patch.object(iw, "REPO_ROOT", self.repo)
        self._patch.start()

    def tearDown(self) -> None:
        self._patch.stop()
        self.conn.close()
        if self._prev is None:
            os.environ.pop("ZYRQUEN_DATA_DIR", None)
        else:
            os.environ["ZYRQUEN_DATA_DIR"] = self._prev
        self._tmp.cleanup()

    def _submit(self, edits, **kw):
        payload = {
            "command": "Fix add() in pkg/mod.py and verify",
            "permission_policy": "approval_required",
            "target_path": "pkg",
            "repo_edits": edits,
            "repo_verify_tests": ["pkg/test_mod.py"],
            "user_id": "dev", "user_role": "user", "data_dir": str(self.data_dir),
        }
        payload.update(kw)
        return iw.submit_intelligence_command(self.conn, payload)

    def _approve(self, run_id, role="admin", decision="approve"):
        return iw.approve_intelligence_run(self.conn, {
            "run_id": run_id, "decision": decision, "admin_id": "adm",
            "admin_email": "admin@zyrquen.local", "user_role": role, "data_dir": str(self.data_dir),
        })

    def _mod(self) -> str:
        return (self.repo / "pkg" / "mod.py").read_text(encoding="utf-8")

    def test_pending_shows_real_diff_and_writes_nothing(self) -> None:
        res = self._submit({"pkg/mod.py": FIXED})
        self.assertTrue(res["ok"], res)
        run = res["run"]
        self.assertEqual(run["status"], "PENDING_APPROVAL")
        self.assertEqual(run["pending_action"]["kind"], "repository_patch")
        diff = run["tool_activity"][-1]["output"]["diffs"]["pkg/mod.py"]
        self.assertIn("-    return a - b", diff)
        self.assertIn("+    return a + b", diff)
        self.assertEqual(self._mod(), BUGGY)

    def test_non_admin_cannot_approve(self) -> None:
        run_id = self._submit({"pkg/mod.py": FIXED})["run"]["id"]
        res = self._approve(run_id, role="user")
        self.assertFalse(res["ok"])
        self.assertEqual(self._mod(), BUGGY)

    def test_admin_approve_patches_real_file_and_passes_real_tests(self) -> None:
        run_id = self._submit({"pkg/mod.py": FIXED})["run"]["id"]
        res = self._approve(run_id)
        self.assertTrue(res["ok"], res)
        run = res["run"]
        self.assertEqual(run["status"], "PASS", run["verification"])
        self.assertTrue(run["verification"]["can_claim_success"])
        self.assertEqual(run["verification"]["unit_tests"]["status"], "PASS")
        self.assertEqual(self._mod(), FIXED)
        kinds = [e["kind"] for e in run["evidence"]]
        self.assertIn("applied_diff", kinds)
        self.assertIn("repo_verification", kinds)

    def test_failed_verification_rolls_back_repo(self) -> None:
        run_id = self._submit({"pkg/mod.py": "def add(a, b):\n    return a * b\n"})["run"]["id"]
        run = self._approve(run_id)["run"]
        self.assertEqual(run["status"], "FAIL")
        self.assertFalse(run["verification"]["can_claim_success"])
        self.assertEqual(self._mod(), BUGGY)
        self.assertIn("rollback", [e["kind"] for e in run["evidence"]])

    def test_syntax_error_is_rolled_back_without_running_tests(self) -> None:
        run_id = self._submit({"pkg/mod.py": "def add(a, b)\n    return a + b\n"})["run"]["id"]
        run = self._approve(run_id)["run"]
        self.assertEqual(run["status"], "FAIL")
        self.assertEqual(run["verification"]["ast"]["status"], "FAIL")
        self.assertEqual(run["verification"]["unit_tests"]["status"], "NOT RUN")
        self.assertEqual(self._mod(), BUGGY)

    def test_stale_patch_is_refused_and_nothing_written(self) -> None:
        run_id = self._submit({"pkg/mod.py": FIXED})["run"]["id"]
        (self.repo / "pkg" / "mod.py").write_text(BUGGY + "# edited elsewhere\n", encoding="utf-8")
        run = self._approve(run_id)["run"]
        self.assertEqual(run["status"], "BLOCKED")
        self.assertIn("STALE_PATCH", run["verification"]["blockers"][0])
        self.assertEqual(self._mod(), BUGGY + "# edited elsewhere\n")

    def test_reject_leaves_repo_untouched(self) -> None:
        run_id = self._submit({"pkg/mod.py": FIXED})["run"]["id"]
        run = self._approve(run_id, decision="reject")["run"]
        self.assertEqual(run["status"], "BLOCKED")
        self.assertEqual(self._mod(), BUGGY)

    def test_policy_and_scope_guards_fail_closed(self) -> None:
        for policy in ("read_only", "tier2_authorized"):
            res = self._submit({"pkg/mod.py": FIXED}, permission_policy=policy)
            self.assertEqual(res["status"], "BLOCKED", policy)
        for bad in ("../outside.py", "/etc/passwd", ".env", "data/x.py", "other/mod.py", "pkg/../.env"):
            res = self._submit({bad: "x = 1\n"})
            self.assertEqual(res.get("status"), "BLOCKED", bad)
        self.assertEqual(self._submit({"pkg/mod.py": FIXED}, repo_verify_tests=[])["status"], "BLOCKED")
        self.assertEqual(self._submit({"pkg/mod.py": FIXED}, repo_verify_tests=["pkg/missing.py"])["status"], "BLOCKED")
        self.assertEqual(self._submit({"pkg/mod.py": BUGGY})["status"], "BLOCKED")  # no-op patch
        self.assertEqual((self.repo / ".env").read_text(encoding="utf-8"), "SECRET=1\n")

    def test_autonomous_localized_repo_repair_via_approval_gate(self) -> None:
        (self.repo / "pkg" / "pricing.py").write_text(
            "def apply_discount(amount: float, pct: float) -> float:\n"
            "    return round(amount * (1.0 - pct), 2)\n",
            encoding="utf-8",
        )
        (self.repo / "pkg" / "checkout.py").write_text(
            "from pkg.pricing import apply_discunt\n\n"
            "def final_price(amount: float, pct: float) -> float:\n"
            "    return apply_discunt(amount, pct)\n",
            encoding="utf-8",
        )
        (self.repo / "pkg" / "test_checkout.py").write_text(
            "import unittest\n"
            "from pkg.checkout import final_price\n\n"
            "class CheckoutTest(unittest.TestCase):\n"
            "    def test_discount(self):\n"
            "        self.assertEqual(final_price(100.0, 0.2), 80.0)\n",
            encoding="utf-8",
        )

        # Submit auto-repair WITHOUT manual repo_edits: R3 localizes -> R4 synthesizes -> R5 ApprovalGate
        res = iw.submit_intelligence_command(
            self.conn,
            {
                "command": "Diagnose and repair checkout pricing failure in pkg",
                "permission_policy": "approval_required",
                "target_path": "pkg",
                "apply_repair": True,
                "repo_verify_tests": ["pkg/test_checkout.py"],
                "user_id": "dev",
                "user_role": "user",
                "data_dir": str(self.data_dir),
            },
        )
        self.assertTrue(res["ok"], res)
        run = res["run"]
        self.assertEqual(run["status"], "PENDING_APPROVAL", run)
        self.assertEqual(run["pending_action"]["kind"], "repository_patch")
        self.assertIn("pkg/checkout.py", run["pending_action"]["edits"])
        # Disk remains untouched prior to Admin ApprovalGate
        self.assertIn("apply_discunt", (self.repo / "pkg" / "checkout.py").read_text(encoding="utf-8"))

        approved = self._approve(run["id"])
        self.assertTrue(approved["ok"], approved)
        done = approved["run"]
        self.assertEqual(done["status"], "PASS", done["verification"])
        self.assertTrue(done["verification"]["can_claim_success"])
        self.assertEqual(done["verification"]["unit_tests"]["status"], "PASS")
        self.assertIn("apply_discount", (self.repo / "pkg" / "checkout.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
