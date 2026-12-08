"""Tests for the Tier-2 training gate (stdlib only; never runs any training)."""

from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.core.workflow import WorkflowGovernance, WorkflowStepSpec, WorkflowStore
from tools.training_gate import (
    ACTION_TYPE,
    STEP_KEY,
    TrainingNotAuthorized,
    authorize_training,
    build_training_scope,
    file_sha256,
)

SECRET = "unit-test-training-secret-0123456789"
TARGET = 130056


def _step(action_type: str = ACTION_TYPE) -> WorkflowStepSpec:
    return WorkflowStepSpec(
        step_key=STEP_KEY, handler_key="train.execute", tier="tier2_approval", action_type=action_type
    )


class GateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.ckpt = root / "ckpt.json.gz"
        self.ckpt.write_bytes(b"checkpoint-bytes")
        self.train = root / "train.jsonl"
        self.train.write_text('{"text":"a"}\n', encoding="utf-8")
        self.db = root / "gate.db"
        self.store = WorkflowStore(self.db)
        self.gov = WorkflowGovernance(self.store, approval_secret=SECRET, require_explicit_secret=True)
        self.env = {"ZYRQUEN_APPROVAL_SECRET": SECRET}
        self.scope = build_training_scope(
            checkpoint_sha256=file_sha256(self.ckpt),
            train_file_sha256=file_sha256(self.train),
            target_step=TARGET,
        )

    def _issue(self, *, scope=None, action_type=ACTION_TYPE, approve=True, ttl_seconds=3600):
        step = _step(action_type)
        run, _ = self.store.create_run(
            workflow_key="training.run", workflow_version="1", trigger_type="manual",
            trigger_payload={}, steps=[step.to_dict()], requested_by_user_id="requester",
        )
        pending = self.gov.ensure_pending_approval(
            run_id=run["id"], step=step, requested_by_user_id="requester",
            scope=scope or self.scope, ttl_seconds=ttl_seconds,
        )
        if approve:
            self.gov.decide_approval(
                pending["id"], approve=True, approver_user_id="admin-1", approver_role="admin"
            )
        return pending["id"]

    def _auth(self, approval_id, *, consume=False, env=None, target=TARGET, db=None, train=None):
        return authorize_training(
            approval_id=approval_id,
            db_path=self.db if db is None else db,
            checkpoint_path=self.ckpt,
            train_file=train or self.train,
            target_step=target,
            consume=consume,
            env=self.env if env is None else env,
        )

    def _sql(self, query, *args):
        con = sqlite3.connect(self.db)
        try:
            con.execute(query, args)
            con.commit()
        finally:
            con.close()

    # ---- refusals (each must raise, never pass) -------------------------------------------
    def test_missing_ticket_refused(self):
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(None)
        with self.assertRaises(TrainingNotAuthorized):
            self._auth("   ")

    def test_missing_or_short_secret_refused(self):
        tid = self._issue()
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, env={})
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, env={"ZYRQUEN_APPROVAL_SECRET": "short"})

    def test_wrong_secret_refused(self):
        tid = self._issue()
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, env={"ZYRQUEN_APPROVAL_SECRET": "a-different-secret-0123456789"})

    def test_missing_store_refused_and_not_created(self):
        ghost = Path(self.tmp.name) / "nope.db"
        with self.assertRaises(TrainingNotAuthorized):
            self._auth("x", db=ghost)
        self.assertFalse(ghost.exists())

    def test_unknown_ticket_refused(self):
        with self.assertRaises(TrainingNotAuthorized):
            self._auth("does-not-exist")

    def test_pending_ticket_refused(self):
        tid = self._issue(approve=False)
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)

    def test_wrong_action_type_refused(self):
        tid = self._issue(action_type="model.promote")
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)

    def test_scope_is_bound_to_target_step_train_file_and_checkpoint(self):
        tid = self._issue()
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, target=TARGET + 1)
        other_train = Path(self.tmp.name) / "other.jsonl"
        other_train.write_text('{"text":"different"}\n', encoding="utf-8")
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, train=other_train)
        self.ckpt.write_bytes(b"modified-checkpoint")
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)

    def test_wildcard_tickets_refused(self):
        for wild in ("training.run:*", "training.run:all", "*"):
            tid = self._issue(scope=wild)
            with self.assertRaises(TrainingNotAuthorized, msg=wild):
                self._auth(tid)
            with self.assertRaises(TrainingNotAuthorized, msg=wild):
                self._auth(tid, consume=True)

    def test_expired_ticket_refused(self):
        tid = self._issue()
        past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        self._sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, tid)
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)

    def test_tampered_scope_breaks_signature(self):
        tid = self._issue()
        self._sql("UPDATE workflow_approvals SET scope=? WHERE id=?", self.scope + "x", tid)
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)

    # ---- the one allowed path ------------------------------------------------------------
    def test_valid_ticket_passes_readonly_then_consumes_once(self):
        tid = self._issue()
        ro = self._auth(tid)
        self.assertEqual(ro["status"], "approved")
        self.assertEqual(self._auth(tid)["id"], tid)  # read-only check never burns the ticket
        consumed = self._auth(tid, consume=True)
        self.assertEqual(consumed["id"], tid)
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid, consume=True)  # single use
        with self.assertRaises(TrainingNotAuthorized):
            self._auth(tid)  # no longer approved after consumption


class ResumeLabIntegration(unittest.TestCase):
    """`resume_v2_lab.main` must stop with exit code 4 before any training work."""

    def test_training_without_ticket_exits_4_and_writes_nothing(self):
        try:
            from tools.resume_v2_lab import main as resume_lab_main
        except ModuleNotFoundError as exc:  # optional heavy deps missing in this environment
            self.skipTest(f"resume_v2_lab import unavailable: {exc}")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ckpt = root / "c.json.gz"
            ckpt.write_bytes(b"not-a-real-checkpoint")
            train = root / "train.jsonl"
            train.write_text('{"text":"a"}\n', encoding="utf-8")
            out_dir = root / "out"
            err = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(err):
                rc = resume_lab_main(
                    [
                        "--checkpoint", str(ckpt), "--train-file", str(train),
                        "--target-step", "999999", "--out-dir", str(out_dir),
                        "--backend", "pure",
                    ]
                )
            self.assertEqual(rc, 4)
            self.assertIn("TRAINING: NOT RUN", err.getvalue())
            self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
