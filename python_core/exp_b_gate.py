"""Exp B Tier-2 approval adapter; storage-agnostic and fail-closed."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
from typing import Any, Mapping
from apps.core.workflow.governance import ApprovalViolationError, WorkflowGovernance, WorkflowStepSpec

PROTOCOL = "zyrquen-expb-tier2-v1"
STEP_KEY = "exp_b_training_execute"
ACTION_TYPE = "training.execute"

def _sha256_file(path: str | Path) -> str:
    target = Path(path)
    if not target.is_file():
        raise ApprovalViolationError(f"Exp B artifact missing: {target}")
    h = hashlib.sha256()
    with target.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def verified_binding(*, run_id: str, checkpoint_path: str | Path, dataset_path: str | Path, config: Mapping[str, Any]) -> dict[str, Any]:
    run = str(run_id or "").strip()
    if not run:
        raise ApprovalViolationError("Exp B run_id is required.")
    cfg = json.dumps(dict(config), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    b = {"protocol": PROTOCOL, "run_id": run, "checkpoint_sha256": _sha256_file(checkpoint_path), "dataset_sha256": _sha256_file(dataset_path), "config_sha256": hashlib.sha256(cfg).hexdigest()}
    raw = json.dumps(b, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    b["binding_digest"] = hashlib.sha256(raw).hexdigest()
    return b

def _scope(binding: Mapping[str, Any]) -> str:
    keys = ("protocol", "run_id", "checkpoint_sha256", "dataset_sha256", "config_sha256")
    if any(not str(binding.get(k) or "") for k in keys):
        raise ApprovalViolationError("Exp B binding is incomplete.")
    raw = json.dumps({k: str(binding[k]) for k in keys}, sort_keys=True, separators=(",", ":")).encode()
    return "expb:" + hashlib.sha256(raw).hexdigest()

def _gov(store: Any, approval_secret: str) -> WorkflowGovernance:
    secret = str(approval_secret or "")
    if len(secret) < 16:
        raise ApprovalViolationError("Persistent approval secret unavailable or invalid; fail-closed.")
    return WorkflowGovernance(store, approval_secret=secret, require_explicit_secret=True)

def request_approval(store: Any, *, authenticated_user_id: str, binding: Mapping[str, Any], approval_secret: str, ttl_seconds: int = 3600) -> dict[str, Any]:
    actor = str(authenticated_user_id or "").strip()
    if not actor: raise ApprovalViolationError("Authenticated identity required.")
    step = WorkflowStepSpec(step_key=STEP_KEY, handler_key=STEP_KEY, tier="tier2_approval", action_type=ACTION_TYPE, description="Exp B training bound to verified artifact/config SHA-256.")
    row = _gov(store, approval_secret).ensure_pending_approval(run_id=str(binding["run_id"]), step=step, requested_by_user_id=actor, scope=_scope(binding), ttl_seconds=max(60, min(int(ttl_seconds), 86400)))
    return {"ticket_id": str(row["id"]), "status": str(row["status"]).upper(), "run_id": str(row["run_id"]), "expires_at": row["expires_at"], "binding_digest": str(binding.get("binding_digest") or "")}

def decide_approval(store: Any, *, approval_id: str, authenticated_user_id: str, configured_owner_user_id: str, authenticated_role: str, approve: bool, reason: str, approval_secret: str) -> dict[str, Any]:
    actor, owner, role = str(authenticated_user_id or "").strip(), str(configured_owner_user_id or "").strip(), str(authenticated_role or "").strip().lower()
    if not actor or not ((owner and actor == owner) or role == "admin"):
        raise ApprovalViolationError("Only configured project owner or authenticated admin may decide.")
    gov = _gov(store, approval_secret)
    row = store.get_approval(str(approval_id))
    if row is None or row.get("step_key") != STEP_KEY or row.get("action_type") != ACTION_TYPE:
        raise ApprovalViolationError("Exp B approval request not found or wrong scope.")
    decided = gov.decide_approval(str(approval_id), approve=bool(approve), approver_user_id=actor, approver_role="admin", reason=str(reason or "")[:400])
    return {"ticket_id": str(decided["id"]), "status": str(decided["status"]).upper(), "signature_present": bool(decided.get("signature_hmac")), "expires_at": decided["expires_at"]}

def verify_readonly(store: Any, *, approval_id: str, binding: Mapping[str, Any], approval_secret: str) -> dict[str, Any]:
    row = _gov(store, approval_secret).verify_approval_readonly(str(approval_id), expected_action_type=ACTION_TYPE, expected_run_id=str(binding["run_id"]), expected_step_key=STEP_KEY, expected_scope=_scope(binding))
    return {"ok": True, "status": str(row["status"]).upper(), "ticket_id": str(row["id"])}

def consume_before_optimizer(store: Any, *, approval_id: str, binding: Mapping[str, Any], approval_secret: str) -> dict[str, Any]:
    row = _gov(store, approval_secret).verify_and_consume_by_id(str(approval_id), expected_action_type=ACTION_TYPE, expected_run_id=str(binding["run_id"]), expected_step_key=STEP_KEY, expected_scope=_scope(binding))
    return {"ok": True, "status": str(row["status"]).upper(), "ticket_id": str(row["id"])}
