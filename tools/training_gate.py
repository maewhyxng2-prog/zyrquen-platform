"""Tier-2 approval gate for model training (fail-closed, stdlib only).

Training that writes new checkpoints is a Tier-2 action (`training.execute`). This module
refuses to let a training run start unless a valid, admin-approved, HMAC-signed, unexpired,
unconsumed ticket is bound to the *exact* run being launched:

    scope = training.run:ckpt=<sha256[:16]>:train=<sha256[:16]>:target=<step>

Rules enforced here (on top of `WorkflowGovernance`):
  * the approval secret must come from the environment (>= 16 chars); no random fallback
  * the approval store must already exist (a missing store is never auto-created)
  * the ticket scope must equal the run scope exactly; wildcard tickets are refused
  * the ticket is checked read-only first (fail fast) and consumed (single use) only right
    before the first training step
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Mapping, Optional

from apps.core.workflow import WorkflowGovernance, WorkflowStore

ACTION_TYPE = "training.execute"
STEP_KEY = "execute_training"
SCOPE_PREFIX = "training.run:"
SECRET_ENV = "ZYRQUEN_APPROVAL_SECRET"
ID_ENV = "ZYRQUEN_APPROVAL_ID"
DB_ENV = "ZYRQUEN_APPROVAL_DB"
EXIT_CODE_NOT_AUTHORIZED = 4


class TrainingNotAuthorized(PermissionError):
    """Raised when a training run has no valid Tier-2 authorization."""


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_training_scope(*, checkpoint_sha256: str, train_file_sha256: str, target_step: int) -> str:
    return (
        f"{SCOPE_PREFIX}ckpt={str(checkpoint_sha256)[:16]}"
        f":train={str(train_file_sha256)[:16]}:target={int(target_step)}"
    )


def add_gate_arguments(parser: Any) -> None:
    parser.add_argument(
        "--approval-id",
        default=None,
        help=f"Tier-2 approval ticket id for this exact run (or env {ID_ENV})",
    )
    parser.add_argument(
        "--approval-db",
        type=Path,
        default=None,
        help=f"Path to the existing approval store sqlite file (or env {DB_ENV})",
    )


def training_requested(args: Any) -> bool:
    return bool(
        not getattr(args, "verify_only", False)
        and getattr(args, "train_file", None) is not None
        and getattr(args, "target_step", None) is not None
    )


def authorize_training(
    *,
    approval_id: Optional[str],
    db_path: Optional[Path],
    checkpoint_path: Path,
    train_file: Path,
    target_step: int,
    consume: bool,
    env: Optional[Mapping[str, str]] = None,
) -> dict[str, Any]:
    """Return the approval row if (and only if) this exact run is authorized."""
    environ = os.environ if env is None else env
    ticket = str(approval_id or environ.get(ID_ENV) or "").strip()
    if not ticket:
        raise TrainingNotAuthorized(
            f"Tier-2 approval ticket required: pass --approval-id (or set {ID_ENV})."
        )
    secret = str(environ.get(SECRET_ENV) or "").strip()
    raw_db = db_path if db_path is not None else environ.get(DB_ENV)
    if not raw_db:
        raise TrainingNotAuthorized(f"Approval store required: pass --approval-db (or set {DB_ENV}).")
    db = Path(raw_db)
    if not db.is_file():
        raise TrainingNotAuthorized(f"Approval store not found: {db}")
    for label, path in (("checkpoint", checkpoint_path), ("train file", train_file)):
        if not Path(path).is_file():
            raise TrainingNotAuthorized(f"Cannot bind approval: {label} not found: {path}")

    try:
        governance = WorkflowGovernance(
            WorkflowStore(db), approval_secret=secret, require_explicit_secret=True
        )
    except ValueError as exc:
        raise TrainingNotAuthorized(f"{exc} (set {SECRET_ENV})") from exc

    scope = build_training_scope(
        checkpoint_sha256=file_sha256(Path(checkpoint_path)),
        train_file_sha256=file_sha256(Path(train_file)),
        target_step=target_step,
    )
    try:
        approval = governance.verify_approval_readonly(
            ticket,
            expected_action_type=ACTION_TYPE,
            expected_step_key=STEP_KEY,
            expected_scope=scope,
        )
        if str(approval.get("scope") or "").strip() != scope:
            raise TrainingNotAuthorized(
                f"Approval {ticket} scope {approval.get('scope')!r} is not exactly {scope!r}; "
                "wildcard or mismatched tickets cannot authorize training."
            )
        if consume:
            return governance.verify_and_consume_by_id(
                ticket,
                expected_action_type=ACTION_TYPE,
                expected_step_key=STEP_KEY,
                expected_scope=scope,
            )
        return approval
    except TrainingNotAuthorized:
        raise
    except PermissionError as exc:
        raise TrainingNotAuthorized(str(exc)) from exc
