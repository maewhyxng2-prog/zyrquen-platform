"""Exp B approval adapter tests use an isolated temporary SQLite database."""
import tempfile
import unittest
from pathlib import Path

from apps.core.workflow.governance import ApprovalViolationError, WorkflowStepSpec
from apps.core.workflow.store import WorkflowStore
from python_core.exp_b_gate import (
    consume_before_optimizer,
    decide_approval,
    request_approval,
    verified_binding,
    verify_readonly,
)

TEST_SECRET = "exp-b-unit-test-secret-with-32-bytes"


class ExpBGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = WorkflowStore(self.root / "workflow.db")
        self.secret = TEST_SECRET
        self.checkpoint = self.root / "base.ckpt"
        self.dataset = self.root / "dataset.json"
        self.checkpoint.write_bytes(b"base-checkpoint")
        self.dataset.write_bytes(b'{"train":["a"],"val":["b"],"test":["c"]}')
        step = WorkflowStepSpec(
            step_key="exp_b_training_execute",
            handler_key="exp_b_training_execute",
            tier="tier2_approval",
            action_type="training.execute",
            lane="governance",
            max_attempts=1,
        )
        run, created = self.store.create_run(
            workflow_key="zyrquen.exp_b.training",
            workflow_version="1.0.0",
            trigger_type="manual",
            trigger_payload={},
            steps=[step.to_dict()],
            requested_by_user_id="requester-1",
        )
        self.assertTrue(created)
        self.run_id = run["id"]
        self.binding = verified_binding(
            run_id=self.run_id,
            checkpoint_path=self.checkpoint,
            dataset_path=self.dataset,
            config={"epochs": 2, "seed": 42},
        )
        self.ticket = request_approval(
            self.store,
            authenticated_user_id="requester-1",
            binding=self.binding,
            approval_secret=self.secret,
        )["ticket_id"]

    def test_owner_approval_and_single_use_optimizer_consume(self):
        decision = decide_approval(
            self.store,
            approval_id=self.ticket,
            authenticated_user_id="owner-1",
            configured_owner_user_id="owner-1",
            authenticated_role="user",
            approve=True,
            reason="approved for test",
            approval_secret=self.secret,
        )
        self.assertEqual(decision["status"], "APPROVED")
        verified = verify_readonly(
            self.store, approval_id=self.ticket, binding=self.binding,
            approval_secret=self.secret,
        )
        self.assertTrue(verified["ok"])
        consumed = consume_before_optimizer(
            self.store, approval_id=self.ticket, binding=self.binding,
            approval_secret=self.secret,
        )
        self.assertTrue(consumed["ok"])
        with self.assertRaises(ApprovalViolationError):
            consume_before_optimizer(
                self.store, approval_id=self.ticket, binding=self.binding,
                approval_secret=self.secret,
            )

    def test_artifact_change_breaks_scope(self):
        decide_approval(
            self.store, approval_id=self.ticket, authenticated_user_id="owner-1",
            configured_owner_user_id="owner-1", authenticated_role="user",
            approve=True, reason="test", approval_secret=self.secret,
        )
        self.dataset.write_bytes(b'{"train":["tampered"],"val":["b"],"test":["c"]}')
        changed = verified_binding(
            run_id=self.run_id,
            checkpoint_path=self.checkpoint,
            dataset_path=self.dataset,
            config={"epochs": 2, "seed": 42},
        )
        with self.assertRaises(ApprovalViolationError):
            verify_readonly(
                self.store, approval_id=self.ticket, binding=changed,
                approval_secret=self.secret,
            )

    def test_missing_secret_fails_closed(self):
        with self.assertRaises(ApprovalViolationError):
            verify_readonly(
                self.store, approval_id=self.ticket, binding=self.binding,
                approval_secret="",
            )


if __name__ == "__main__":
    unittest.main()
