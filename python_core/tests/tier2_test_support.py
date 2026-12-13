"""Test-only helper: builds a *temporary* WorkflowStore with tickets issued by the test itself.

These tickets exist only inside a throw-away sqlite file in the test's temp dir and use a test
secret. They are never real approvals and cannot authorize anything outside the test process.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apps.core.workflow import WorkflowGovernance, WorkflowStepSpec, WorkflowStore  # noqa: E402

TEST_SECRET = "unit-test-approval-secret"
STEP = WorkflowStepSpec(step_key="execute_training", handler_key="train.execute",
                        tier="tier2_approval", action_type="training.execute")


class TicketBench:
    def __init__(self, directory: Path):
        self.db = Path(directory) / "gate.db"
        self.store = WorkflowStore(self.db)
        self.gov = WorkflowGovernance(self.store, secret=TEST_SECRET)

    def issue(self, scope: str, *, approve: bool = True) -> str:
        run, _ = self.store.create_run(workflow_key="training.run", workflow_version="1",
                                       trigger_type="manual", trigger_payload={}, steps=[STEP.to_dict()],
                                       requested_by_user_id="requester")  # fresh run: one ticket per run
        a = self.gov.ensure_pending_approval(run_id=run["id"], step=STEP, requested_by_user_id="requester",
                                             scope=scope, ttl_seconds=3600)
        if approve:
            self.gov.decide_approval(a["id"], approve=True, approver_user_id="admin-1", approver_role="admin")
        return a["id"]

    def sql(self, query: str, *args) -> None:
        import sqlite3
        con = sqlite3.connect(self.db)
        try:
            con.execute(query, args)
            con.commit()
        finally:
            con.close()
