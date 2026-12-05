"""FastAPI routers exposing Central Native Workflow Engine and Model Registry Lifecycle APIs."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response

from apps.api.models import User
from apps.api.routers.admin import require_admin
from apps.api.security import get_current_user
from apps.api.workflow_schemas import (
    ApprovalDecisionRequest,
    ModelPromoteRequest,
    ModelRollbackRequest,
    ModelStageRequest,
    TriggerWorkflowRequest,
)
from apps.core.native.closure_audit import build_v10_closure_audit
from apps.core.native.registry import ModelRegistry, RegistryError
from apps.core.runtime import runtime
from apps.core.workflow import (
    ApprovalViolationError,
    CentralWorkflowOrchestrator,
    WorkflowValidationError,
    create_default_orchestrator,
)
from apps.core.workflow.audit import redact_dict
from apps.core.workflow.governance_diagnostics import (
    approval_secret_fingerprint,
    inspect_workflow_db_readonly,
    workflow_db_path_fingerprint,
)

router = APIRouter(tags=["Workflows & Model Registry"])

_ENGINE: CentralWorkflowOrchestrator | None = None


def get_workflow_engine() -> CentralWorkflowOrchestrator:
    global _ENGINE
    if _ENGINE is None:
        v10d_enabled = os.getenv("ZYRQUEN_V10D_APPROVAL_ENABLED", "0").strip() == "1"
        if v10d_enabled:
            if not os.getenv("ZYRQUEN_WORKFLOW_DB_PATH", "").strip():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="V10-D approval requires an explicitly shared ZYRQUEN_WORKFLOW_DB_PATH.",
                )
            if not os.getenv("ZYRQUEN_APPROVAL_SECRET", "").strip():
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="V10-D approval requires a configured shared ZYRQUEN_APPROVAL_SECRET.",
                )
        _ENGINE = create_default_orchestrator()
        if v10d_enabled:
            # Register the exact closure workflow and its real handlers in the
            # authenticated API process so an admin decision can safely resume it.
            from tools.close_v10d import _register_v10d_closure_workflow

            _register_v10d_closure_workflow(_ENGINE)
    return _ENGINE



@router.get("/v1/workflows/governance/diagnostics")
def get_workflow_governance_diagnostics(
    _: User = Depends(require_admin),
):
    """Read-only live API/Runner governance comparison; never exposes the HMAC secret."""
    engine = get_workflow_engine()
    configured_db = os.getenv("ZYRQUEN_WORKFLOW_DB_PATH", "").strip()
    configured_secret = os.getenv("ZYRQUEN_APPROVAL_SECRET", "").strip()
    v10d_enabled = os.getenv("ZYRQUEN_V10D_APPROVAL_ENABLED", "0").strip() == "1"

    engine_db = Path(engine.store.db_path).expanduser().resolve(strict=False)
    configured_db_path = Path(configured_db).expanduser().resolve(strict=False) if configured_db else None
    db_matches = bool(configured_db_path and configured_db_path == engine_db)
    db_report = inspect_workflow_db_readonly(engine_db)

    workflow_registered = False
    required_handlers_registered = False
    workflow_contract: dict[str, object] = {}
    try:
        definition = engine.registry.get("training.v10d_closure_run", "1.0.0")
        workflow_registered = True
        steps = {step.step_key: step for step in definition.steps}
        training_step = steps.get("execute_v10d_training")
        audit_step = steps.get("v10_data_audit")
        workflow_contract = {
            "default_tier": definition.default_tier,
            "training_action_type": training_step.action_type if training_step else None,
            "training_tier": training_step.tier if training_step else None,
            "training_handler_key": training_step.handler_key if training_step else None,
            "audit_action_type": audit_step.action_type if audit_step else None,
            "audit_handler_key": audit_step.handler_key if audit_step else None,
        }
        engine.registry.get_handler("v10d.data_audit")
        engine.registry.get_handler("v10d.train_execute")
        required_handlers_registered = bool(
            training_step
            and audit_step
            and training_step.action_type == "training.execute"
            and training_step.tier == "tier2_approval"
            and training_step.handler_key == "v10d.train_execute"
            and audit_step.handler_key == "v10d.data_audit"
        )
        required_handlers_registered = bool(training_step and audit_step)
    except Exception:
        workflow_registered = False
        required_handlers_registered = False

    service_status = engine.get_service_status()
    checks = {
        "v10d_approval_enabled": v10d_enabled,
        "shared_workflow_db_configured": bool(configured_db),
        "api_db_matches_configured_path": db_matches,
        "workflow_db_readable_and_schema_valid": bool(db_report.get("required_tables_present")),
        "shared_approval_secret_configured": bool(configured_secret),
        "workflow_definition_registered": workflow_registered,
        "required_handlers_registered": required_handlers_registered,
        "workflow_engine_started": bool(service_status.get("started")),
    }
    return {
        "schema": "zyrquen.v10d.live_governance_diagnostics.v1",
        "overall_status": "PASS" if all(checks.values()) else "BLOCKED",
        "read_only": True,
        "checks": checks,
        "api_process": {
            "pid": os.getpid(),
            "workflow_db_path_sha256": workflow_db_path_fingerprint(engine_db),
            "workflow_db_file_identity": db_report.get("file_identity"),
            "approval_secret_fingerprint": approval_secret_fingerprint(configured_secret),
            "workflow_db": db_report,
            "workflow_contract": workflow_contract,
            "service": service_status,
        },
    }


def _get_model_registry() -> tuple[ModelRegistry | None, str]:
    root = os.getenv("ZYRQUEN_MODEL_REGISTRY_ROOT", "").strip()
    if not root:
        return None, "ZYRQUEN_MODEL_REGISTRY_ROOT is not configured"
    path = Path(root)
    if not path.exists():
        return None, f"Model registry root does not exist: {path}"
    return ModelRegistry(path), str(path)


@router.get("/v1/v10/closure-audit")
def get_v10_closure_audit(
    _: User = Depends(get_current_user),
):
    """Return real-time V10 integration contract & closure gate verification status. Requires authentication."""
    return build_v10_closure_audit(runtime_health=runtime.get_health_status())


@router.get("/v1/workflows/definitions")
def list_workflow_definitions(
    group_name: str | None = Query(default=None),
    _: User = Depends(get_current_user),
):
    engine = get_workflow_engine()
    items = engine.registry.list_definitions(group_name=group_name)
    return {
        "items": [
            {
                "workflow_key": d.workflow_key,
                "version": d.version,
                "group_name": d.group_name,
                "title": d.title,
                "description": d.description,
                "default_tier": d.default_tier,
                "schedule_interval_sec": d.schedule_interval_sec,
                "event_triggers": list(d.event_triggers),
                "steps": [s.to_dict() for s in d.steps],
            }
            for d in items
        ],
        "scheduler_active": engine.scheduler.is_running(),
    }


@router.get("/v1/workflows/runs")
def list_workflow_runs(
    status_filter: str | None = Query(default=None, alias="status"),
    workflow_key: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
):
    engine = get_workflow_engine()
    runs = engine.store.list_runs(status=status_filter, workflow_key=workflow_key, limit=limit)
    if current_user.role != "admin":
        user_id = str(current_user.id)
        runs = [r for r in runs if r.get("requested_by_user_id") == user_id]
    return {"items": redact_dict(runs)}


@router.get("/v1/workflows/runs/{run_id}")
def get_workflow_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
):
    engine = get_workflow_engine()
    run = engine.store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")
    if current_user.role != "admin" and run.get("requested_by_user_id") != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    return redact_dict(run)


@router.post("/v1/workflows/runs", status_code=status.HTTP_202_ACCEPTED)
def trigger_workflow_run(
    body: TriggerWorkflowRequest,
    current_user: User = Depends(get_current_user),
):
    engine = get_workflow_engine()
    try:
        run = engine.trigger_workflow(
            body.workflow_key,
            version=body.version,
            trigger_type="manual",
            payload=body.payload,
            requested_by_user_id=str(current_user.id),
            actor_id=current_user.email,
            dedup_key=body.dedup_key,
            execute_async=body.execute_async,
        )
        return redact_dict(run)
    except WorkflowValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/v1/workflows/runs/{run_id}/cancel")
def cancel_workflow_run(
    run_id: str,
    current_user: User = Depends(get_current_user),
):
    engine = get_workflow_engine()
    existing = engine.store.get_run(run_id)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow run not found")
    if current_user.role != "admin" and existing.get("requested_by_user_id") != str(current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden")
    cancelled = engine.cancel_run(run_id, actor_id=current_user.email)
    return redact_dict(cancelled)


@router.get("/v1/workflows/approvals")
def list_workflow_approvals(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    _: User = Depends(require_admin),
):
    engine = get_workflow_engine()
    items = engine.store.list_approvals(status=status_filter, limit=limit)
    # Never expose internal HMAC signature over REST responses
    sanitized = [{k: v for k, v in item.items() if k != "signature_hmac"} for item in items]
    return {"items": sanitized}


@router.post("/v1/workflows/approvals/{approval_id}/decision")
def decide_workflow_approval(
    approval_id: str,
    body: ApprovalDecisionRequest,
    current_user: User = Depends(require_admin),
):
    engine = get_workflow_engine()
    try:
        approval = engine.store.get_approval(approval_id)
        if approval is None:
            raise ApprovalViolationError(f"Approval request not found: {approval_id}")
        run = engine.decide_approval_and_resume(
            approval_id,
            approve=body.approve,
            approver_user_id=str(current_user.id),
            approver_role=current_user.role,
            reason=body.reason,
            execute_async=bool(body.approve and approval.get("action_type") == "training.execute"),
        )
        return redact_dict(run)
    except ApprovalViolationError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/v1/workflows/audit-logs")
def list_workflow_audit_logs(
    run_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_admin),
):
    engine = get_workflow_engine()
    return {"items": redact_dict(engine.store.list_audit_logs(run_id=run_id, limit=limit))}


_ACTIVE_ORCHESTRATION_STATUSES = {
    "PENDING",
    "RUNNING",
    "VERIFYING",
    "WAITING_APPROVAL",
    "WAITING_RESOURCE",
}
_SAFE_WORKFLOW_LOG_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")


def _log_level_for_status(status_value: str | None, decision_value: str | None = None) -> str:
    combined = f"{status_value or ''} {decision_value or ''}".upper()
    if any(tok in combined for tok in ("FAILED", "ERROR", "DENY", "REJECTED", "VIOLATION")):
        return "ERROR"
    if any(tok in combined for tok in ("BLOCKED", "WAITING", "WARN", "RETRY", "CANCEL")):
        return "WARN"
    return "INFO"


@router.get("/v1/workflows/logs")
def list_workflow_execution_logs(
    run_id: str | None = Query(default=None),
    active_only: bool = Query(default=True),
    limit: int = Query(default=100, ge=1, le=500),
    level: str | None = Query(default=None),
    search: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
):
    """Return structured execution logs for active (or filtered) workflow orchestration jobs."""
    from apps.core.workflow.models import utc_now_iso

    normalized_run_id = run_id.strip() if isinstance(run_id, str) and run_id.strip() else None
    if normalized_run_id and not _SAFE_WORKFLOW_LOG_RUN_ID_RE.match(normalized_run_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid workflow run_id identifier.",
        )

    normalized_level = level.strip().upper() if isinstance(level, str) and level.strip() else None
    if normalized_level and normalized_level not in {"ALL", "INFO", "WARN", "ERROR"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid workflow log level.",
        )
    normalized_search = search.strip().lower()[:160] if isinstance(search, str) and search.strip() else None

    engine = get_workflow_engine()
    is_admin = current_user.role == "admin"
    current_uid = str(current_user.id)

    all_runs = engine.store.list_runs(limit=100)
    accessible_runs = (
        all_runs
        if is_admin
        else [r for r in all_runs if r.get("requested_by_user_id") == current_uid]
    )
    active_runs = [r for r in accessible_runs if r.get("status") in _ACTIVE_ORCHESTRATION_STATUSES]

    if normalized_run_id:
        requested_run = engine.store.get_run(normalized_run_id)
        if requested_run is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Workflow run not found",
            )
        if not is_admin and requested_run.get("requested_by_user_id") != current_uid:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Forbidden",
            )
        target_runs = [requested_run]
        run_by_id = {str(requested_run.get("id")): requested_run}
    elif active_only:
        target_runs = active_runs
        run_by_id = {str(r.get("id")): r for r in accessible_runs if r.get("id")}
    else:
        target_runs = accessible_runs[:25]
        run_by_id = {str(r.get("id")): r for r in accessible_runs if r.get("id")}

    target_run_ids = {str(r.get("id")) for r in target_runs if r.get("id")}
    entries: list[dict[str, object]] = []

    if target_run_ids:
        if normalized_run_id:
            raw_audits = engine.store.list_audit_logs(run_id=normalized_run_id, limit=limit)
        else:
            raw_audits = engine.store.list_audit_logs(limit=min(500, limit * 3))
    else:
        raw_audits = []

    for audit in raw_audits:
        audit_run_id = audit.get("run_id")
        if not audit_run_id or str(audit_run_id) not in target_run_ids:
            continue

        run_obj = run_by_id.get(str(audit_run_id), {})
        details = audit.get("details") if isinstance(audit.get("details"), dict) else {}
        decision = str(audit.get("decision") or "")
        event_type = str(audit.get("event_type") or "workflow.event")
        step_key = audit.get("step_key")
        message = (
            str(details.get("message") or details.get("summary") or details.get("reason") or "").strip()
            or f"{event_type} ({decision})"
        )
        entries.append(
            {
                "id": f"audit:{audit.get('id')}",
                "run_id": audit_run_id,
                "workflow_key": run_obj.get("workflow_key") or audit.get("resource"),
                "step_key": step_key,
                "level": _log_level_for_status(run_obj.get("status"), decision),
                "event_type": event_type,
                "status": run_obj.get("status") or decision,
                "actor_id": audit.get("actor_id"),
                "message": message,
                "details": details,
                "timestamp": audit.get("created_at"),
            }
        )

    for run_obj in target_runs:
        rid = str(run_obj.get("id") or "")
        wf_key = run_obj.get("workflow_key")
        for step in run_obj.get("steps") or []:
            step_ts = step.get("finished_at") or step.get("started_at") or run_obj.get("started_at") or run_obj.get("created_at")
            evidence = step.get("evidence") if isinstance(step.get("evidence"), dict) else {}
            output = step.get("output") if isinstance(step.get("output"), dict) else {}
            step_status = str(step.get("status") or "PENDING")
            summary_msg = str(evidence.get("summary") or "").strip()
            if not summary_msg:
                summary_msg = f"Step {step.get('step_key')} is {step_status} (attempt {step.get('attempt', 0)})"
            entries.append(
                {
                    "id": f"step:{rid}:{step.get('step_key')}:{step_status}:{step.get('attempt', 0)}",
                    "run_id": rid,
                    "workflow_key": wf_key,
                    "step_key": step.get("step_key"),
                    "level": _log_level_for_status(step_status, evidence.get("verdict")),
                    "event_type": f"step.{step_status.lower()}",
                    "status": step_status,
                    "actor_id": run_obj.get("requested_by_user_id") or "orchestrator",
                    "message": summary_msg,
                    "details": {
                        "lane": step.get("lane"),
                        "attempt": step.get("attempt"),
                        "verdict": evidence.get("verdict"),
                        "output": output,
                    },
                    "timestamp": step_ts,
                }
            )

    if normalized_level and normalized_level != "ALL":
        entries = [item for item in entries if item.get("level") == normalized_level]
    if normalized_search:
        entries = [
            item
            for item in entries
            if normalized_search
            in " ".join(
                str(item.get(field) or "")
                for field in ("workflow_key", "run_id", "step_key", "event_type", "status", "message", "actor_id")
            ).lower()
        ]

    entries.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
    return redact_dict(
        {
            "items": entries[:limit],
            "active_runs": [
                {
                    "id": r.get("id"),
                    "workflow_key": r.get("workflow_key"),
                    "workflow_version": r.get("workflow_version"),
                    "status": r.get("status"),
                    "started_at": r.get("started_at") or r.get("created_at"),
                }
                for r in active_runs
            ],
            "active_only": active_only,
            "polled_at": utc_now_iso(),
        }
    )


_BASELINE_POLICY = {
    "v7": {"status": "Baseline", "note": "Preserved legacy baseline"},
    "v8": {"status": "CLOSED / FROZEN", "note": "Immutable frozen reference"},
    "v9": {"status": "Development", "note": "Experimental candidate track"},
}


@router.get("/v1/models/registry")
def list_model_registry(
    _: User = Depends(get_current_user),
):
    registry, info = _get_model_registry()
    if registry is None:
        return {
            "configured": False,
            "detail": info,
            "active_version": None,
            "registered_count": 0,
            "baseline_policy": _BASELINE_POLICY,
            "versions": [],
        }
    try:
        versions = registry.list_versions()
        enriched = []
        for rec in versions:
            compat = registry.check_compatibility(rec["version"])
            enriched.append({**rec, "compatibility": compat})
        return {
            "configured": True,
            "root": info,
            "active_version": registry.active_version(),
            "registered_count": len(enriched),
            "baseline_policy": _BASELINE_POLICY,
            "versions": enriched,
        }
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@router.get("/v1/models/registry/compare")
def compare_model_versions(
    base: str = Query(..., min_length=1, max_length=64),
    candidate: str = Query(..., min_length=1, max_length=64),
    _: User = Depends(get_current_user),
):
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    try:
        return registry.compare_versions(base, candidate)
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/v1/models/registry/{version}/lineage")
def get_model_lineage(
    version: str,
    _: User = Depends(get_current_user),
):
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    try:
        return {
            "record": registry.get(version),
            "lineage": registry.get_lineage(version),
            "compatibility": registry.check_compatibility(version),
        }
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


_SAFE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


def _read_confined_text(candidate: Path, root: Path) -> str | None:
    try:
        if candidate.is_symlink():
            return None
        resolved_root = root.resolve()
        resolved = candidate.resolve()
        if not resolved.is_relative_to(resolved_root) or not resolved.is_file():
            return None
        return resolved.read_text(encoding="utf-8")
    except OSError:
        return None


def _run_model_checkpoint_verification(version: str) -> dict:
    if not _SAFE_VERSION_RE.match(version):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid model version identifier.",
        )
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    try:
        integrity = registry.verify_checkpoint_integrity(version)
        compat = registry.check_compatibility(version)
        return {**integrity, "compatibility": compat}
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/v1/models/registry/{version}/verify")
def get_model_checkpoint_verification(
    version: str,
    _: User = Depends(get_current_user),
):
    return _run_model_checkpoint_verification(version)


@router.post("/v1/models/registry/{version}/verify")
def verify_model_checkpoint(
    version: str,
    _: User = Depends(get_current_user),
):
    return _run_model_checkpoint_verification(version)


@router.get("/v1/models/registry/{version}/artifacts/manifest")
def download_model_manifest(
    version: str,
    _: User = Depends(get_current_user),
):
    if not _SAFE_VERSION_RE.match(version):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid model version identifier.")
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    try:
        record = registry.get(version)
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    dataset_manifest: dict | None = None
    ds_rel = (record.get("dataset") or {}).get("path") if isinstance(record, dict) else None
    if isinstance(ds_rel, str) and ds_rel:
        raw_manifest = _read_confined_text(registry.root / ds_rel, registry.root)
        if raw_manifest:
            try:
                parsed = json.loads(raw_manifest)
                if isinstance(parsed, dict):
                    dataset_manifest = parsed
            except json.JSONDecodeError:
                dataset_manifest = None

    manifest_doc = {
        "schema": "zyrquen.model-artifact-manifest.v1",
        "version": version,
        "registry_record": record,
        "dataset_manifest": dataset_manifest,
    }
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", version)
    return Response(
        content=json.dumps(manifest_doc, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}-manifest.json"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/v1/models/registry/{version}/artifacts/logs")
def download_model_training_logs(
    version: str,
    _: User = Depends(get_current_user),
):
    if not _SAFE_VERSION_RE.match(version):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid model version identifier.")
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    try:
        record = registry.get(version)
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    raw_logs: str | None = None
    artifact_dir = registry.root / "artifacts" / version
    for fname in ("metrics.jsonl", "training_logs.jsonl", "training.log"):
        candidate_text = _read_confined_text(artifact_dir / fname, registry.root)
        if candidate_text and candidate_text.strip():
            raw_logs = candidate_text
            break

    if raw_logs is None:
        lineage = record.get("workflow_lineage") if isinstance(record, dict) else None
        run_id = lineage.get("training_run_id") if isinstance(lineage, dict) else None
        if isinstance(run_id, str) and _SAFE_RUN_ID_RE.match(run_id):
            training_root = Path(os.getenv("ZYRQUEN_TRAINING_ROOT", "/data/training"))
            candidate_text = _read_confined_text(training_root / run_id / "metrics.jsonl", training_root)
            if candidate_text and candidate_text.strip():
                raw_logs = candidate_text

    if raw_logs is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No raw training logs recorded for model version {version}.",
        )

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", version)
    return Response(
        content=raw_logs if raw_logs.endswith("\n") else raw_logs + "\n",
        media_type="application/x-ndjson; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}-training-logs.jsonl"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.post("/v1/models/registry/{version}/stage")
def stage_model_version(
    version: str,
    body: ModelStageRequest,
    current_user: User = Depends(require_admin),
):
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    engine = get_workflow_engine()
    try:
        return engine.stage_model_with_approval(
            registry,
            version,
            approval_id=body.approval_id,
            actor_id=current_user.email,
            reason=body.reason,
        )
    except ApprovalViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tier-2 stage approval rejected: {exc}",
        ) from exc
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/v1/models/registry/{version}/promote")
def promote_model_version(
    version: str,
    body: ModelPromoteRequest,
    current_user: User = Depends(require_admin),
):
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    engine = get_workflow_engine()
    try:
        return engine.promote_model_with_approval(
            registry,
            version,
            approval_id=body.approval_id,
            actor_id=current_user.email,
        )
    except ApprovalViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tier-2 promote approval rejected: {exc}",
        ) from exc
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/v1/models/registry/rollback")
def rollback_model_version(
    body: ModelRollbackRequest,
    current_user: User = Depends(require_admin),
):
    registry, info = _get_model_registry()
    if registry is None:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=info)
    engine = get_workflow_engine()
    try:
        return engine.rollback_model_with_approval(
            registry,
            to_version=body.to_version,
            approval_id=body.approval_id,
            actor_id=current_user.email,
        )
    except ApprovalViolationError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tier-2 rollback approval rejected: {exc}",
        ) from exc
    except RegistryError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
