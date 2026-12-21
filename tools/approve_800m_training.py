#!/usr/bin/env python3
"""Create a pending, SHA-bound Tier-2 request for ZYRQUEN 800M continuation.

This command NEVER approves its own request. A separately authenticated owner or
administrator must approve the pending request through a trusted server-side
approval path before the training gate can consume it.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.core.workflow import WorkflowGovernance, WorkflowStore
from apps.core.workflow.governance import WorkflowStepSpec
from python_core.approval_secret import ApprovalSecretUnavailable, load_approval_secret
from python_core.training_gate import ACTION, sha256_file, training_scope

OWNER_AUDIT_ID = "github:maewhyxng2-prog"
WORKFLOW_KEY = "zyrquen.800m.repair.training"
STEP_KEY = "zyrquen_800m_repair_training"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a pending 800M repair-training request; this command cannot approve it."
    )
    parser.add_argument("--dataset", required=True, help="Exact JSONL training split.")
    parser.add_argument("--base-checkpoint", required=True, help="Exact existing checkpoint to continue from.")
    parser.add_argument("--approval-db", required=True, help="SQLite WorkflowStore path.")
    parser.add_argument("--ttl-seconds", type=int, default=900, help="Request lifetime (60..3600; default 900).")
    parser.add_argument("--confirm", default="", help="Exact owner request phrase for non-interactive environments.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dataset = Path(args.dataset).expanduser().resolve()
    approval_db = Path(args.approval_db).expanduser().resolve()
    base_checkpoint = Path(args.base_checkpoint).expanduser().resolve()

    if not dataset.is_file():
        raise SystemExit(f"BLOCKED: dataset not found: {dataset}")
    if not base_checkpoint.is_file():
        raise SystemExit(f"BLOCKED: base checkpoint not found: {base_checkpoint}")
    if not 60 <= args.ttl_seconds <= 3600:
        raise SystemExit("BLOCKED: ttl-seconds must be between 60 and 3600.")

    try:
        secret = load_approval_secret()
    except ApprovalSecretUnavailable as exc:
        raise SystemExit(str(exc)) from exc

    dataset_sha = sha256_file(dataset)
    checkpoint_sha = sha256_file(base_checkpoint)
    scope = training_scope(dataset_sha, checkpoint_sha)
    confirmation = f"REQUEST ZYRQUEN 800M CONTINUATION {dataset_sha[:12]} CHECKPOINT {checkpoint_sha[:12]}"

    print(json.dumps({
        "status": "AWAITING_OWNER_REQUEST_CONFIRMATION",
        "workflow": WORKFLOW_KEY,
        "action": ACTION,
        "dataset": str(dataset),
        "dataset_sha256": dataset_sha,
        "base_checkpoint": str(base_checkpoint),
        "base_checkpoint_sha256": checkpoint_sha,
        "approval_scope": scope,
        "expires_in_seconds": args.ttl_seconds,
        "required_confirmation": confirmation,
    }, ensure_ascii=False, indent=2), flush=True)

    typed = args.confirm.strip() if args.confirm else input("\nOwner request confirmation (exact text): ").strip()
    if typed != confirmation:
        raise SystemExit("BLOCKED: owner request confirmation did not match; no request was created.")

    store = WorkflowStore(approval_db)
    governance = WorkflowGovernance(store, secret=secret, require_explicit_secret=True)
    run_id = str(uuid.uuid4())
    run, created = store.create_run(
        workflow_key=WORKFLOW_KEY,
        workflow_version="1",
        trigger_type="manual",
        trigger_payload={
            "action": ACTION,
            "architecture": "ZYRQUEN_800M_INDEPENDENT",
            "dataset_sha256": dataset_sha,
            "base_checkpoint_sha256": checkpoint_sha,
            "base_checkpoint": str(base_checkpoint),
            "approval_scope": scope,
        },
        steps=[{
            "step_key": STEP_KEY,
            "depends_on": [],
            "lane": "compute_heavy",
            "max_attempts": 1,
        }],
        requested_by_user_id=OWNER_AUDIT_ID,
        trigger_dedup_key=f"zyrquen-800m-continuation:{dataset_sha}:{checkpoint_sha}:{run_id}",
    )
    if not created:
        raise SystemExit("BLOCKED: unexpected duplicate approval run.")

    step = WorkflowStepSpec(
        step_key=STEP_KEY,
        handler_key=ACTION,
        description="Request continuation of the exact ZYRQUEN 800M checkpoint on the SHA-identified real-repair dataset.",
        tier="tier2_approval",
        action_type=ACTION,
        lane="compute_heavy",
        max_attempts=1,
    )
    pending = governance.ensure_pending_approval(
        run_id=run["id"],
        step=step,
        requested_by_user_id=OWNER_AUDIT_ID,
        scope=scope,
        ttl_seconds=args.ttl_seconds,
    )
    print(json.dumps({
        "status": "PENDING_APPROVAL",
        "approval_id": pending["id"],
        "approval_db": str(approval_db),
        "run_id": run["id"],
        "action": pending["action_type"],
        "scope": pending["scope"],
        "dataset_sha256": dataset_sha,
        "base_checkpoint_sha256": checkpoint_sha,
        "base_checkpoint": str(base_checkpoint),
        "expires_at": pending["expires_at"],
        "single_use": True,
        "request_confirmation": "PASS",
        "self_approval": "DISABLED",
        "training_authorized": False,
        "training_started": False,
        "next_required_step": "A separately authenticated owner/admin must approve this pending request. This command does not grant approval.",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
