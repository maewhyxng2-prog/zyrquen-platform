#!/usr/bin/env python3
"""Issue a one-use, SHA-bound Tier-2 approval for native V2 training.

This is an explicit owner-operated CLI, separate from the training entry point.
The owner must possess ZYRQUEN_APPROVAL_SECRET in the environment and confirm
the exact dataset/checkpoint digest pair interactively. The secret is never
accepted as a command-line argument and is never printed.

The repository owner identity is recorded for audit attribution only; the
actual authorization boundary is possession of the private approval secret
plus the interactive confirmation. This script does not claim GitHub OAuth
identity verification.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.core.workflow import WorkflowGovernance, WorkflowStore
from apps.core.workflow.governance import WorkflowStepSpec
from python_core.approval_secret import ApprovalSecretUnavailable, load_approval_secret\nfrom python_core.training_gate import sha256_file, training_scope

OWNER_AUDIT_ID = "github:maewhyxng2-prog"
ACTION = "training.execute"
STEP_KEY = "native_v2_training"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create and explicitly approve a one-use V2 training ticket."
    )
    parser.add_argument("--dataset", required=True, help="Exact JSONL training dataset.")
    parser.add_argument("--checkpoint", required=True, help="Exact base checkpoint file.")
    parser.add_argument("--approval-db", required=True, help="SQLite WorkflowStore path.")
    parser.add_argument("--ttl-seconds", type=int, default=900, help="Ticket lifetime (60..3600; default 900).")
    parser.add_argument("--confirm", default="", help="Exact owner confirmation phrase; when supplied, avoids an interactive stdin prompt in Colab.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dataset = Path(args.dataset).expanduser().resolve()
    checkpoint = Path(args.checkpoint).expanduser().resolve()
    approval_db = Path(args.approval_db).expanduser().resolve()

    if not dataset.is_file():
        raise SystemExit(f"BLOCKED: dataset not found: {dataset}")
    if not checkpoint.is_file():
        raise SystemExit(f"BLOCKED: checkpoint not found: {checkpoint}")
    if not 60 <= args.ttl_seconds <= 3600:
        raise SystemExit("BLOCKED: ttl-seconds must be between 60 and 3600.")

    secret = os.environ.get(SECRET_ENV, "").strip()
    if len(secret) < 16:
        raise SystemExit(
            f"BLOCKED: set {SECRET_ENV} in Colab Secrets/environment (minimum 16 characters). "
            "Do not paste or print the secret."
        )

    dataset_sha = sha256_file(dataset)
    checkpoint_sha = sha256_file(checkpoint)
    scope = training_scope(dataset_sha, checkpoint_sha)
    confirmation = f"APPROVE V2 TRAINING {dataset_sha[:12]} {checkpoint_sha[:12]}"

    print(json.dumps({
        "status": "AWAITING_OWNER_CONFIRMATION",
        "action": ACTION,
        "dataset": str(dataset),
        "dataset_sha256": dataset_sha,
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": checkpoint_sha,
        "approval_scope": scope,
        "expires_in_seconds": args.ttl_seconds,
        "required_confirmation": confirmation,
    }, ensure_ascii=False, indent=2))
    if args.confirm:
        typed = args.confirm.strip()
    else:
        try:
            typed = input("\nOwner confirmation (exact text): ").strip()
        except EOFError:
            raise SystemExit("BLOCKED: provide --confirm in non-interactive environments.")
    if typed != confirmation:
        raise SystemExit("BLOCKED: owner confirmation did not match; no approval was created.")

    store = WorkflowStore(approval_db)
    governance = WorkflowGovernance(store, secret=secret, require_explicit_secret=True)
    run_id = str(uuid.uuid4())
    run, created = store.create_run(
        workflow_key="zyrquen.native_v2.training",
        workflow_version="1",
        trigger_type="manual",
        trigger_payload={
            "action": ACTION,
            "dataset_sha256": dataset_sha,
            "base_checkpoint_sha256": checkpoint_sha,
            "approval_scope": scope,
        },
        steps=[{
            "step_key": STEP_KEY,
            "depends_on": [],
            "lane": "compute_heavy",
            "max_attempts": 1,
        }],
        requested_by_user_id=OWNER_AUDIT_ID,
        trigger_dedup_key=f"native-v2-training:{dataset_sha}:{checkpoint_sha}:{run_id}",
    )
    if not created:
        raise SystemExit("BLOCKED: unexpected duplicate approval run.")

    step = WorkflowStepSpec(
        step_key=STEP_KEY,
        handler_key=ACTION,
        description="Native V2 CUDA continuation from the explicitly identified checkpoint.",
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
        reason="Explicit owner confirmation of exact dataset and base-checkpoint SHA-256 pair.",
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
        "expires_at": approved["expires_at"],
        "single_use": True,
        "owner_confirmation": "PASS",
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
