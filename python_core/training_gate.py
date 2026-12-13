"""Fail-closed Tier-2 gate for training entry points.

Training may start only with a valid, approved, unexpired, HMAC-signed, single-use
`training.execute` ticket whose scope is exactly bound to the dataset SHA-256 (and
optionally a base checkpoint SHA-256). Wildcard scopes are rejected. The ticket is
consumed (single use) only after every check passes. Nothing here issues tickets.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Optional

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from apps.core.workflow import (  # noqa: E402
    ApprovalViolationError,
    WorkflowGovernance,
    WorkflowStore,
)

ACTION = "training.execute"
SECRET_ENV = "ZYRQUEN_APPROVAL_SECRET"
from python_core.approval_secret import (  # noqa: E402
    ApprovalSecretUnavailable,
    load_approval_secret,
)


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def training_scope(data_sha256: str, base_checkpoint_sha256: Optional[str] = None) -> str:
    scope = f"{ACTION}:data={data_sha256}"
    if base_checkpoint_sha256:
        scope += f":ckpt={base_checkpoint_sha256}"
    return scope


def require_training_authorization(
    *,
    approval_id: Optional[str],
    store_db: Optional[str | Path],
    data_sha256: str,
    base_checkpoint_sha256: Optional[str] = None,
    secret: Optional[str] = None,
) -> dict:
    """Return the consumed approval, or raise ApprovalViolationError (fail-closed)."""
    if not approval_id or not str(approval_id).strip():
        raise ApprovalViolationError("BLOCKED: training requires a Tier-2 training.execute approval id.")
    if not store_db or not Path(store_db).is_file():
        raise ApprovalViolationError("BLOCKED: approval store database not found.")
    try:
        sec = (secret.strip() if secret is not None else load_approval_secret())
    except ApprovalSecretUnavailable as exc:
        raise ApprovalViolationError(str(exc)) from exc
    try:
        gov = WorkflowGovernance(WorkflowStore(Path(store_db)), secret=sec, require_explicit_secret=True)
    except ValueError as exc:
        raise ApprovalViolationError(f"BLOCKED: {exc}") from exc
    expected = training_scope(data_sha256, base_checkpoint_sha256)
    row = gov.store.get_approval(str(approval_id).strip())
    if row is None:
        raise ApprovalViolationError(f"BLOCKED: approval not found: {approval_id}")
    if str(row.get("scope") or "").strip() != expected:  # exact match: no wildcard, no prefix
        raise ApprovalViolationError("BLOCKED: approval scope is not exactly bound to this dataset/checkpoint SHA-256.")
    return gov.verify_and_consume_by_id(
        str(approval_id).strip(), expected_action_type=ACTION, expected_scope=expected
    )


def gate_or_block(
    *,
    approval_id: Optional[str],
    approval_db: Optional[str | Path],
    data_path: Optional[str | Path],
    base_checkpoint_sha256: Optional[str] = None,
    secret: Optional[str] = None,
) -> Optional[int]:
    """CLI helper: return None when authorized (ticket consumed), else print BLOCKED JSON and return 2."""
    try:
        if not data_path or not Path(data_path).is_file():
            raise ApprovalViolationError(f"BLOCKED: training data file not found: {data_path}")
        require_training_authorization(
            approval_id=approval_id,
            store_db=approval_db,
            data_sha256=sha256_file(data_path),
            base_checkpoint_sha256=base_checkpoint_sha256,
            secret=secret,
        )
    except ApprovalViolationError as exc:
        print(json.dumps({"ok": False, "status": "BLOCKED", "reason": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    return None
