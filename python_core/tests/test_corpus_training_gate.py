"""Tier-2 gate on run_repo_corpus_training: no valid scoped single-use ticket -> nothing is written."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

PYTHON_CORE_DIR = Path(__file__).resolve().parent.parent
if str(PYTHON_CORE_DIR) not in sys.path:
    sys.path.insert(0, str(PYTHON_CORE_DIR))

from apps.core.workflow import ApprovalViolationError  # noqa: E402
from tests.test_corpus_dry_run_audit import _write_synthetic_corpus_dir  # noqa: E402
from tests.tier2_test_support import TEST_SECRET, TicketBench  # noqa: E402
from training_gate import SECRET_ENV, training_scope  # noqa: E402
from v2 import run_repo_corpus_training as rct  # noqa: E402

P1 = ["def p1_plus_two(x):\n    return x + 2\n", "def p1_times_three(x):\n    return x * 3\n"]
P2 = ["def p2_minus_five(x):\n    return x - 5\n", "def p2_half(x):\n    return x // 2\n"]


class CorpusGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.cdir = self.dir / "corpus"
        self.cdir.mkdir()
        self.h = _write_synthetic_corpus_dir(self.cdir, P1, P2)
        self.bench = TicketBench(self.dir)
        self.runs = self.dir / "runs"

    def run_train(self, approval_id=None, db="default", secret=TEST_SECRET):
        return rct.run_repo_corpus_training(
            corpus_dir=self.cdir, output_root=self.runs, seeds=(42,), steps_p1=2, steps_p2=2,
            checkpoint_every=2, batch_size=2, backend="pure", expected_p1_count=2, expected_p2_count=2,
            expected_p1_sha256=self.h["p1"], expected_p2_sha256=self.h["p2"],
            expected_combined_sha256=self.h["comb"], approval_id=approval_id,
            approval_db=self.bench.db if db == "default" else db, approval_secret=secret)

    def assert_blocked_and_nothing_written(self, *a, **k):
        with mock.patch.object(rct, "_run_single_seed_pure") as m:
            with self.assertRaises(ApprovalViolationError):
                self.run_train(*a, **k)
            m.assert_not_called()
        self.assertFalse(self.runs.exists())

    def test_no_ticket(self):
        self.assert_blocked_and_nothing_written(approval_id=None)

    def test_no_secret(self):
        aid = self.bench.issue(training_scope(self.h["comb"]))
        self.assert_blocked_and_nothing_written(approval_id=aid, secret="")

    def test_missing_store(self):
        self.assert_blocked_and_nothing_written(approval_id="x", db=self.dir / "none.db")

    def test_pending_ticket(self):
        aid = self.bench.issue(training_scope(self.h["comb"]), approve=False)
        self.assert_blocked_and_nothing_written(approval_id=aid)

    def test_forged_ticket(self):
        aid = self.bench.issue(training_scope(self.h["comb"]))
        self.bench.sql("UPDATE workflow_approvals SET signature_hmac=? WHERE id=?", "0" * 64, aid)
        self.assert_blocked_and_nothing_written(approval_id=aid)

    def test_sha_mismatch_and_wildcard(self):
        for scope in (training_scope("0" * 64), "training.execute:*", "*"):
            self.assert_blocked_and_nothing_written(approval_id=self.bench.issue(scope))

    def test_expired_ticket(self):
        aid = self.bench.issue(training_scope(self.h["comb"]))
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.bench.sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, aid)
        self.assert_blocked_and_nothing_written(approval_id=aid)

    def test_valid_ticket_runs_once_then_replay_is_blocked(self):
        aid = self.bench.issue(training_scope(self.h["comb"]))
        res = self.run_train(approval_id=aid)
        self.assertTrue(Path(res["manifest_path"]).is_file())
        before = sorted(p.name for p in self.runs.iterdir())
        with mock.patch.object(rct, "_run_single_seed_pure") as m:
            with self.assertRaises(ApprovalViolationError):
                self.run_train(approval_id=aid)  # replay
            m.assert_not_called()
        self.assertEqual(before, sorted(p.name for p in self.runs.iterdir()))

    def test_cli_blocked_without_ticket(self):
        buf = io.StringIO()
        with mock.patch.object(rct, "run_repo_corpus_training", wraps=rct.run_repo_corpus_training), \
                mock.patch.object(rct, "_run_single_seed_pure") as m, redirect_stdout(buf):
            rc = rct.main(["--corpus-dir", str(self.cdir), "--output-root", str(self.runs), "--seeds", "42"])
        self.assertEqual(rc, 2)
        m.assert_not_called()
        self.assertFalse(self.runs.exists())


if __name__ == "__main__":
    unittest.main()
