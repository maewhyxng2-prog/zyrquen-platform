"""Tier-2 gate on run_step6600_continual_training: no valid scoped single-use ticket -> nothing is loaded/written."""
from __future__ import annotations

import io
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
from checkpoint_hash import compute_file_sha256  # noqa: E402
from tests.test_corpus_dry_run_audit import _write_synthetic_corpus_dir  # noqa: E402
from tests.tier2_test_support import TEST_SECRET, TicketBench  # noqa: E402
from training_gate import training_scope  # noqa: E402
from v2 import run_step6600_continual_training as s66  # noqa: E402
from v2.zyrquen_v2_pure import PureContinualTrainerV2, PureNativeTransformerLMV2, PureZyrquenV2Config  # noqa: E402
from v2.zyrquen_v2_trainer import ByteTokenizer  # noqa: E402

P1 = ["def p1_step_a(x):\n    return x + 11\n", "def p1_step_b(x):\n    return x * 4\n"]
P2 = ["def p2_step_c(x):\n    return x - 7\n", "def p2_step_d(x):\n    return x // 3\n"]


class Step6600GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.cdir = self.dir / "corpus"
        self.cdir.mkdir()
        self.h = _write_synthetic_corpus_dir(self.cdir, P1, P2)
        tok = ByteTokenizer()
        cfg = PureZyrquenV2Config(vocab_size=tok.vocab_size, d_model=16, n_heads=2, n_layers=1, d_ff=32,
                                  base_seq_len=64, max_seq_len=256, seed=42)
        tr = PureContinualTrainerV2(model=PureNativeTransformerLMV2(cfg), tokenizer=tok, lr=0.015,
                                    total_decay_steps=100, replay_capacity=128, consolidation_lambda=0.02, seed=42)
        tr.train_steps(["def seed_fn(x):\n    return x + 1\n"], steps=2, batch_size=2, replay_ratio=0.0)
        tr.snapshot_consolidation_state(["def seed_fn(x):\n    return x + 1\n"])
        tr.global_step = 6600
        self.ckpt, self.ckpt_sha = tr.save_checkpoint(self.dir / "seed_step6600.json.gz")
        self.bench = TicketBench(self.dir)
        self.runs = self.dir / "runs"

    def scope(self, data=None, ckpt=None):
        return training_scope(data or self.h["comb"], ckpt or self.ckpt_sha)

    def train(self, aid=None, secret=TEST_SECRET, db="default"):
        return s66.run_step6600_continual_training(
            checkpoint_path=self.ckpt, expected_checkpoint_sha256=self.ckpt_sha, corpus_dir=self.cdir,
            output_root=self.runs, steps=2, checkpoint_every=2, batch_size=2, backend="pure",
            expected_p1_count=2, expected_p2_count=2, expected_p1_sha256=self.h["p1"],
            expected_p2_sha256=self.h["p2"], expected_combined_sha256=self.h["comb"],
            approval_id=aid, approval_db=self.bench.db if db == "default" else db, approval_secret=secret)

    def assert_blocked(self, *a, **k):
        with mock.patch.object(s66.PureContinualTrainerV2, "load_checkpoint") as lc:
            with self.assertRaises(ApprovalViolationError):
                self.train(*a, **k)
            lc.assert_not_called()  # checkpoint is not even loaded
        self.assertFalse(self.runs.exists())
        self.assertEqual(compute_file_sha256(self.ckpt), self.ckpt_sha)

    def test_no_ticket(self):
        self.assert_blocked(None)

    def test_no_secret_or_store(self):
        aid = self.bench.issue(self.scope())
        self.assert_blocked(aid, secret="")
        self.assert_blocked(aid, db=self.dir / "none.db")

    def test_pending_and_forged(self):
        self.assert_blocked(self.bench.issue(self.scope(), approve=False))
        forged = self.bench.issue(self.scope())
        self.bench.sql("UPDATE workflow_approvals SET signature_hmac=? WHERE id=?", "0" * 64, forged)
        self.assert_blocked(forged)

    def test_data_sha_checkpoint_sha_and_wildcard_mismatch(self):
        for scope in (self.scope(data="0" * 64), self.scope(ckpt="0" * 64), training_scope(self.h["comb"]),
                      "training.execute:*", "*"):
            self.assert_blocked(self.bench.issue(scope))

    def test_expired(self):
        aid = self.bench.issue(self.scope())
        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        self.bench.sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, aid)
        self.assert_blocked(aid)

    def test_valid_once_then_replay_blocked(self):
        aid = self.bench.issue(self.scope())
        res = self.train(aid)
        self.assertTrue(Path(res["checkpoints"]["final"]["path"]).is_file())
        self.assertEqual(compute_file_sha256(self.ckpt), self.ckpt_sha)  # source untouched
        before = sorted(p.name for p in self.runs.iterdir())
        with mock.patch.object(s66.PureContinualTrainerV2, "load_checkpoint") as lc:
            with self.assertRaises(ApprovalViolationError):
                self.train(aid)  # replay
            lc.assert_not_called()
        self.assertEqual(before, sorted(p.name for p in self.runs.iterdir()))

    def test_cli_blocked_without_ticket_and_verify_only_needs_none(self):
        base = ["--checkpoint", str(self.ckpt), "--expected-sha256", self.ckpt_sha,
                "--corpus-dir", str(self.cdir), "--output-root", str(self.runs), "--backend", "pure"]
        # The CLI uses the locked real-corpus hashes, so route main() to our synthetic corpus hashes
        # via the function's expected_* parameters; the gate itself is what is under test.
        real_fn = s66.run_step6600_continual_training

        def with_test_hashes(**kw):
            kw.update(expected_p1_count=2, expected_p2_count=2, expected_p1_sha256=self.h["p1"],
                      expected_p2_sha256=self.h["p2"], expected_combined_sha256=self.h["comb"])
            return real_fn(**kw)

        buf = io.StringIO()
        with mock.patch.object(s66, "run_step6600_continual_training", side_effect=with_test_hashes), \
                mock.patch.object(s66.PureContinualTrainerV2, "load_checkpoint") as lc, redirect_stdout(buf):
            rc = s66.main(base + ["--steps", "2"])
        self.assertEqual(rc, 2)
        self.assertIn("BLOCKED", buf.getvalue())
        lc.assert_not_called()
        self.assertFalse(self.runs.exists())
        with redirect_stdout(io.StringIO()):
            rc_v = s66.main(base + ["--verify-only", "--allow-unverified-sha256"])
        self.assertIn(rc_v, (0, 2))  # verify-only never reaches the training gate
        self.assertFalse(self.runs.exists())


if __name__ == "__main__":
    unittest.main()
