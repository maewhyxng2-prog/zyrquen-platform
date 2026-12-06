"""Tier-2 approval gate core: HMAC-signed, scoped, expiring, single-use tickets (stdlib only)."""
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.core.workflow import (
    TIER2_GATED_ACTIONS,
    ApprovalViolationError,
    WorkflowGovernance,
    WorkflowStepSpec,
    WorkflowStore,
)

SECRET = "unit-test-approval-secret"
STEP = WorkflowStepSpec(
    step_key="execute_training",
    handler_key="train.execute",
    tier="tier2_approval",
    action_type="training.execute",
)
SCOPE = "training.run:execute_training"


class GateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "gate.db"
        self.store = WorkflowStore(self.db)
        self.gov = WorkflowGovernance(self.store, secret=SECRET)
        run, _ = self.store.create_run(
            workflow_key="training.run", workflow_version="1", trigger_type="manual",
            trigger_payload={}, steps=[STEP.to_dict()], requested_by_user_id="requester",
        )
        self.run_id = run["id"]

    def pending(self, ttl_seconds=3600):
        return self.gov.ensure_pending_approval(
            run_id=self.run_id, step=STEP, requested_by_user_id="requester",
            scope=SCOPE, ttl_seconds=ttl_seconds)

    def approved(self):
        a = self.pending()
        self.gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        return a["id"]

    def sql(self, query, *args):
        con = sqlite3.connect(self.db)
        try:
            con.execute(query, args)
            con.commit()
        finally:
            con.close()


class TestIssueAndConsume(GateCase):
    def test_training_is_a_gated_action(self):
        self.assertIn("training.execute", TIER2_GATED_ACTIONS)

    def test_pending_ticket_is_not_usable(self):
        a = self.pending()
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(a["id"], expected_action_type="training.execute")

    def test_non_admin_cannot_approve(self):
        a = self.pending()
        for role in ("user", "", "operator", "ADMINISTRATOR"):
            with self.assertRaises(ApprovalViolationError):
                self.gov.decide_approval(a["id"], approve=True, approver_user_id="x", approver_role=role)
        self.assertEqual(self.store.get_approval(a["id"])["status"], "pending")

    def test_approved_ticket_verifies_then_is_single_use(self):
        aid = self.approved()
        got = self.gov.verify_and_consume_by_id(aid, expected_action_type="training.execute", expected_scope=SCOPE)
        self.assertEqual(got["status"], "consumed")
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(aid, expected_action_type="training.execute", expected_scope=SCOPE)

    def test_rejected_ticket_is_not_usable_and_cannot_be_redecided(self):
        a = self.pending()
        self.gov.decide_approval(a["id"], approve=False, approver_user_id="admin-1", approver_role="admin")
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(a["id"])
        with self.assertRaises(ApprovalViolationError):
            self.gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")

    def test_missing_or_empty_ticket_id_is_refused(self):
        for bad in ("", "   ", "does-not-exist"):
            with self.assertRaises(ApprovalViolationError):
                self.gov.verify_and_consume_by_id(bad)


class TestBinding(GateCase):
    def test_wrong_action_scope_run_or_step_is_refused(self):
        aid = self.approved()
        cases = [
            dict(expected_action_type="deploy.production"),
            dict(expected_scope="other.run:other_step"),
            dict(expected_run_id="another-run"),
            dict(expected_step_key="another_step"),
        ]
        for kw in cases:
            with self.assertRaises(ApprovalViolationError, msg=str(kw)):
                self.gov.verify_approval_readonly(aid, **kw)
        self.assertEqual(self.store.get_approval(aid)["status"], "approved")  # still unconsumed


class TestHmac(GateCase):
    def test_wrong_secret_is_refused(self):
        aid = self.approved()
        other = WorkflowGovernance(WorkflowStore(self.db), secret="a-different-secret")
        with self.assertRaises(ApprovalViolationError):
            other.verify_and_consume_by_id(aid, expected_action_type="training.execute")

    def test_same_secret_in_second_store_instance_works_once(self):
        aid = self.approved()
        runner = WorkflowGovernance(WorkflowStore(self.db), secret=SECRET)
        runner.verify_and_consume_by_id(aid, expected_action_type="training.execute")
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(aid, expected_action_type="training.execute")

    def test_tampering_with_stored_ticket_fields_is_detected(self):
        for column, value in (("scope", "*"), ("action_type", "deploy.production"),
                              ("step_key", "other"), ("run_id", "other-run")):
            self.tearDown_db()
            aid = self.approved()
            self.sql(f"UPDATE workflow_approvals SET {column} = ? WHERE id = ?", value, aid)
            with self.assertRaises(ApprovalViolationError, msg=column):
                self.gov.verify_approval_readonly(aid)

    def test_forged_status_without_signature_is_refused(self):
        a = self.pending()
        self.sql("UPDATE workflow_approvals SET status='approved' WHERE id=?", a["id"])
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(a["id"])

    def test_garbage_signature_is_refused(self):
        aid = self.approved()
        self.sql("UPDATE workflow_approvals SET signature_hmac=? WHERE id=?", "0" * 64, aid)
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(aid)

    def test_no_explicit_secret_ticket_cannot_be_verified_by_another_instance(self):
        g1 = WorkflowGovernance(self.store)  # random per-instance secret
        g2 = WorkflowGovernance(WorkflowStore(self.db))
        a = g1.ensure_pending_approval(run_id=self.run_id, step=STEP, scope=SCOPE)
        g1.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        with self.assertRaises(ApprovalViolationError):
            g2.verify_and_consume_by_id(a["id"])

    def tearDown_db(self):
        self.sql("DELETE FROM workflow_approvals")


class TestExpiry(GateCase):
    def test_ttl_has_a_60_second_floor(self):
        a = self.pending(ttl_seconds=-500)
        left = (datetime.fromisoformat(a["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
        self.assertGreater(left, 30)

    def test_expired_ticket_cannot_be_decided(self):
        a = self.pending()
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, a["id"])
        with self.assertRaises(ApprovalViolationError):
            self.gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")

    def test_ticket_that_expires_after_approval_is_refused(self):
        aid = self.approved()
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.sql("UPDATE workflow_approvals SET expires_at=? WHERE id=?", past, aid)
        with self.assertRaises(ApprovalViolationError):
            self.gov.verify_and_consume_by_id(aid)


    def test_expired_ticket_with_valid_signature_is_refused(self):
        """Isolates the expiry check: the HMAC is re-signed for the past expiry, so only expiry can refuse it."""
        aid = self.approved()
        ticket = self.store.get_approval(aid)
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        sig = self.gov._compute_signature(
            approval_id=ticket["id"], run_id=ticket["run_id"], step_key=ticket["step_key"],
            action_type=ticket["action_type"], scope=ticket["scope"], expires_at=past)
        self.sql("UPDATE workflow_approvals SET expires_at=?, signature_hmac=? WHERE id=?", past, sig, aid)
        with self.assertRaises(ApprovalViolationError) as ctx:
            self.gov.verify_and_consume_by_id(aid)
        self.assertIn("expired", str(ctx.exception))


class TestRequireExplicitSecret(GateCase):
    def test_missing_or_blank_secret_is_refused_when_required(self):
        for bad in (None, "", "   "):
            with self.assertRaises(ValueError, msg=repr(bad)):
                WorkflowGovernance(self.store, secret=bad, require_explicit_secret=True)

    def test_short_secret_is_refused_when_required(self):
        with self.assertRaises(ValueError):
            WorkflowGovernance(self.store, secret="short", require_explicit_secret=True)

    def test_approval_secret_alias_is_checked_too(self):
        with self.assertRaises(ValueError):
            WorkflowGovernance(self.store, approval_secret="x", require_explicit_secret=True)
        WorkflowGovernance(self.store, approval_secret=SECRET, require_explicit_secret=True)

    def test_strict_instance_signs_and_verifies(self):
        gov = WorkflowGovernance(self.store, secret=SECRET, require_explicit_secret=True)
        a = gov.ensure_pending_approval(run_id=self.run_id, step=STEP, scope=SCOPE)
        gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        got = gov.verify_and_consume_by_id(a["id"], expected_action_type="training.execute", expected_scope=SCOPE)
        self.assertEqual(got["status"], "consumed")


if __name__ == "__main__":
    unittest.main()
