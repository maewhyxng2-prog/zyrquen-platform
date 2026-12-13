"""Tier-2 training gate: no valid single-use scoped HMAC ticket -> training must not start."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parent.parent
for p in (CORE, CORE.parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import real_only_trainer as rot  # noqa: E402
import training_gate as tg  # noqa: E402
from apps.core.workflow import ApprovalViolationError, WorkflowGovernance, WorkflowStepSpec, WorkflowStore  # noqa: E402

SECRET = "unit-test-approval-secret"
STEP = WorkflowStepSpec(step_key="execute_training", handler_key="train.execute",
                        tier="tier2_approval", action_type="training.execute")


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.db = self.dir / "gate.db"
        self.store = WorkflowStore(self.db)
        self.gov = WorkflowGovernance(self.store, secret=SECRET)
        run, _ = self.store.create_run(workflow_key="training.run", workflow_version="1", trigger_type="manual",
                                       trigger_payload={}, steps=[STEP.to_dict()], requested_by_user_id="r")
        self.run_id = run["id"]
        self.data = self.dir / "data.jsonl"
        self.data.write_text('{"code": "x=1", "label": 0}\n', encoding="utf-8")
        self.sha = tg.sha256_file(self.data)

    def ticket(self, scope, approve=True):
        a = self.gov.ensure_pending_approval(run_id=self.run_id, step=STEP, requested_by_user_id="r",
                                             scope=scope, ttl_seconds=3600)
        if approve:
            self.gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        return a["id"]

    def call(self, aid, sha=None):
        return tg.require_training_authorization(approval_id=aid, store_db=self.db,
                                                 data_sha256=sha or self.sha, secret=SECRET)

    def test_missing_id_blocked(self):
        for aid in (None, "", "  "):
            with self.assertRaises(ApprovalViolationError):
                self.call(aid)

    def test_missing_db_blocked(self):
        with self.assertRaises(ApprovalViolationError):
            tg.require_training_authorization(approval_id="x", store_db=self.dir / "none.db",
                                              data_sha256=self.sha, secret=SECRET)

    def test_short_secret_blocked(self):
        aid = self.ticket(tg.training_scope(self.sha))
        with self.assertRaises(ApprovalViolationError):
            tg.require_training_authorization(approval_id=aid, store_db=self.db,
                                              data_sha256=self.sha, secret="short")

    def test_pending_blocked(self):
        with self.assertRaises(ApprovalViolationError):
            self.call(self.ticket(tg.training_scope(self.sha), approve=False))

    def test_wildcard_and_wrong_scope_blocked(self):
        for scope in ("*", "training.execute:*", "training.execute:all", "training.execute:data=" + "0" * 64):
            with self.assertRaises(ApprovalViolationError, msg=scope):
                self.call(self.ticket(scope))

    def test_valid_ticket_is_single_use(self):
        aid = self.ticket(tg.training_scope(self.sha))
        self.assertEqual(self.call(aid)["id"], aid)
        with self.assertRaises(ApprovalViolationError):
            self.call(aid)

    def test_cli_blocked_without_ticket_and_does_not_train(self):
        out = self.dir / "out"
        with mock.patch.object(rot, "run_real_only_training") as m:
            rc = rot.main(["--data", str(self.data), "--out", str(out)])
        self.assertEqual(rc, 2)
        m.assert_not_called()
        self.assertFalse(out.exists())

    def test_cli_runs_only_with_valid_ticket(self):
        aid = self.ticket(tg.training_scope(self.sha))
        argv = ["--data", str(self.data), "--out", str(self.dir / "out"),
                "--approval-id", aid, "--approval-db", str(self.db)]
        with mock.patch.dict("os.environ", {tg.SECRET_ENV: SECRET}), \
                mock.patch.object(rot, "run_real_only_training", return_value={"ok": True}) as m:
            self.assertEqual(rot.main(argv), 0)
            m.assert_called_once()
            m.reset_mock()
            self.assertEqual(rot.main(argv), 2)  # ticket already consumed
            m.assert_not_called()


if __name__ == "__main__":
    unittest.main()
