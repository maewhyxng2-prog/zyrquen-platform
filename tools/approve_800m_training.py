#!/usr/bin/env python3
"""Issue a one-use, SHA-bound Tier-2 approval for fresh ZYRQUEN 800M repair training.

The owner confirms the exact training dataset SHA interactively. The durable
HMAC secret is loaded from the private Drive secret file or configured secret
manager and is never printed. This approval is dataset-bound and does not authorize Native V2.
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
        description="Create and explicitly approve a one-use 800M repair-training ticket."
    )
    parser.add_argument("--dataset", required=True, help="Exact JSONL training split.")
    parser.add_argument("--base-checkpoint", required=True, help="Exact existing checkpoint to continue from; approval binds its SHA-256.")
    parser.add_argument("--approval-db", required=True, help="SQLite WorkflowStore path.")
    parser.add_argument("--ttl-seconds", type=int, default=900, help="Ticket lifetime (60..3600; default 900).")
    parser.add_argument("--confirm", default="", help="Exact owner confirmation phrase for non-interactive environments.")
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
    confirmation = f"APPROVE ZYRQUEN 800M CONTINUATION {dataset_sha[:12]} CHECKPOINT {checkpoint_sha[:12]}"

    print(json.dumps({
        "status": "AWAITING_OWNER_CONFIRMATION",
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

    typed = args.confirm.strip() if args.confirm else input("\nOwner confirmation (exact text): ").strip()
    if typed != confirmation:
        raise SystemExit("BLOCKED: owner confirmation did not match; no approval was created.")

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
        description="Continue existing ZYRQUEN 800M weights and optimizer state on the explicitly identified repair dataset and base checkpoint.",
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
    approved = governance.decide_approval(
        pending["id"],
        approve=True,
        approver_user_id=OWNER_AUDIT_ID,
        approver_role="admin",
        reason="Explicit owner confirmation of exact ZYRQUEN 800M training dataset SHA-256.",
    )
    print(json.dumps({
        "status": "APPROVED",
        "approval_id": approved["id"],
        "approval_db": str(approval_db),
        "run_id": run["id"],
        "action": approved["action_type"],
        "scope": approved["scope"],
        "dataset_sha256": dataset_sha,
        "base_checkpoint_sha256": checkpoint_sha,
        "base_checkpoint": str(base_checkpoint),
        "expires_at": approved["expires_at"],
        "single_use": True,
        "owner_confirmation": "PASS",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
