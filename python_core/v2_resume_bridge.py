#!/usr/bin/env python3
"""Core Bridge for ZYRQUEN V2 PureContinualTrainerV2 (Checkpoint 10056) & Tier-2 HMAC Governance.

Enforces:
- Canonical immutable Checkpoint 10056 SHA-256 verification and reload via `tools/resume_v2_lab.py`
  (`PureContinualTrainerV2` / `PureNativeTransformerLMV2` only — no mocks, no alternate trainer).
- Strict architecture invariance (exact Step 10056 config: d_model=24, n_heads=2, n_layers=2, d_ff=48, vocab=258).
- Two-round governed training schedule: max 500 steps/round (1,000 steps total: 10056->10556->11056),
  saving an immutable SHA-256-verified checkpoint every 100 steps.
- Tier-2 HMAC-SHA256 Approval Gate via `apps.core.workflow.governance.WorkflowGovernance`
  and `apps.core.workflow.store.WorkflowStore`.
- Fail-closed CUDA hardware gate (`WAITING_FOR_CUDA` when PyTorch CUDA is unavailable).
- Zero-leakage audit (validation + regression/unseen coding tasks + R6 unseen multi-file repos)
  and Verified Improvement before/after evidence capture.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_PYTHON_CORE_DIR = Path(__file__).resolve().parent
REPO_ROOT = _PYTHON_CORE_DIR.parent
_PIPE_DIR = REPO_ROOT / "resume_10056" / "CODING_PIPELINE_V2"
for _p in (str(REPO_ROOT), str(_PYTHON_CORE_DIR), str(_PIPE_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from apps.core.workflow.governance import (  # noqa: E402
    MIN_EXPLICIT_SECRET_LEN,
    ApprovalViolationError,
    WorkflowGovernance,
    WorkflowStepSpec,
)
from apps.core.workflow.store import WorkflowStore  # noqa: E402
import coding_objective as co  # noqa: E402
import r6_unseen_eval as r6  # noqa: E402
try:
    from tools.resume_v2_lab import (  # noqa: E402
        load_texts_from_file,
        resolve_expected_sha256,
        validate_resume_training_budget,
        validate_split_text_isolation,
        verify_and_reload,
    )
except ImportError as _resume_lab_import_err:  # pragma: no cover - optional training module
    _RESUME_LAB_ERR = _resume_lab_import_err

    def _missing_resume_v2_lab(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError(
            f"Resume V2 lab module is unavailable in this environment: {_RESUME_LAB_ERR}"
        )

    load_texts_from_file = _missing_resume_v2_lab
    resolve_expected_sha256 = _missing_resume_v2_lab
    validate_resume_training_budget = _missing_resume_v2_lab
    validate_split_text_isolation = _missing_resume_v2_lab
    verify_and_reload = _missing_resume_v2_lab
import v2.run_zyrquen_v2_experiment as exp_mod  # noqa: E402
from v2.zyrquen_v2_trainer import detect_task_leakage  # noqa: E402

STEP10056_EXPECTED_SHA256 = "54b9ef82807272a996591b47d59a22bab3ee9472237a11a1631591a54f7fb71f"
STEP10056_ACTION_TYPE = "training.execute"
STEP10056_SCOPE = "checkpoint:step10056"
STEP10056_ROUND2_SCOPE = "checkpoint:step10556:round2"
STEP10056_WORKFLOW_KEY = "v2_step10056_resume_training"
STEP10056_STEP_KEY = "resume_train_step10056"

MAX_STEPS_PER_ROUND = 500
MAX_TOTAL_PLAN_STEPS = 1000
MAX_TARGET_STEP = 10056 + MAX_TOTAL_PLAN_STEPS
DEFAULT_CHECKPOINT_EVERY = 100

STEP10056_ARCH_SIGNATURE: dict[str, int] = {
    "vocab_size": 258,
    "d_model": 24,
    "n_heads": 2,
    "n_layers": 2,
    "d_ff": 48,
    "parameter_count": 24024,
}

_STEP10056_CANDIDATE_PATHS = (
    REPO_ROOT / "resume_10056" / "CHECKPOINT_10056" / "v2_exp_from10026_step10056.json.gz",
    REPO_ROOT / "checkpoints" / "v2_exp_from10026_step10056.gz",
)

_REPAIR_DATASET_PRESETS: dict[str, dict[str, str]] = {
    "repo_repair_expanded": {
        "train": "resume_10056/CANDIDATE_DATASETS/train_repo_repair_v2_expanded.jsonl",
        "val": "resume_10056/CANDIDATE_DATASETS/val_repo_repair_v2_expanded.jsonl",
    },
    "scaled_coding_repair": {
        "train": "resume_10056/CANDIDATE_DATASETS/train_scaled_coding_repair.jsonl",
        "val": "resume_10056/CANDIDATE_DATASETS/val_scaled_coding_repair.jsonl",
    },
    "clean_coding_repair": {
        "train": "resume_10056/CANDIDATE_DATASETS/train_clean_coding_repair.jsonl",
        "val": "resume_10056/CANDIDATE_DATASETS/val_clean_coding_repair.jsonl",
    },
    "diverse_clean_train": {
        "train": "resume_10056/CODING_PIPELINE_V2/diverse_clean_train.jsonl",
        "val": "resume_10056/CANDIDATE_DATASETS/val_clean_coding_repair.jsonl",
    },
    "coding_completion_pairs": {
        "train": "resume_10056/CODING_PIPELINE_V2/coding_completion_pairs.jsonl",
        "val": "resume_10056/CANDIDATE_DATASETS/val_clean_coding_repair.jsonl",
    },
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_relpath(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def resolve_step10056_checkpoint_path() -> Path | None:
    for candidate in _STEP10056_CANDIDATE_PATHS:
        if candidate.is_file():
            return candidate
    return None


def _scope_for_round(round_number: int) -> str:
    if round_number == 1:
        return STEP10056_SCOPE
    if round_number == 2:
        return STEP10056_ROUND2_SCOPE
    raise ValueError(f"Unsupported round_number={round_number}; only rounds 1 and 2 (<= 500 steps each) are permitted.")


def verify_step10056_architecture_invariant(trainer: Any) -> dict[str, int]:
    """Ensure the model matches the exact Step 10056 PureNativeTransformerLMV2 architecture."""
    if type(trainer).__name__ != "PureContinualTrainerV2":
        raise ValueError(f"Forbidden trainer class: {type(trainer).__name__} (expected PureContinualTrainerV2)")
    if type(trainer.model).__name__ != "PureNativeTransformerLMV2":
        raise ValueError(f"Forbidden model class: {type(trainer.model).__name__} (expected PureNativeTransformerLMV2)")

    cfg = trainer.model.cfg
    actual = {
        "vocab_size": int(cfg.vocab_size),
        "d_model": int(cfg.d_model),
        "n_heads": int(cfg.n_heads),
        "n_layers": int(cfg.n_layers),
        "d_ff": int(cfg.d_ff),
        "parameter_count": int(trainer.model.parameter_count()),
    }
    mismatches = {
        k: {"expected": STEP10056_ARCH_SIGNATURE[k], "actual": actual[k]}
        for k in STEP10056_ARCH_SIGNATURE
        if actual[k] != STEP10056_ARCH_SIGNATURE[k]
    }
    if mismatches:
        raise ValueError(f"Architecture mutation detected (forbidden): {mismatches}")
    return actual


def probe_cuda_and_torch() -> dict[str, Any]:
    nvidia_smi = shutil.which("nvidia-smi") is not None
    try:
        import torch  # type: ignore
    except Exception as exc:
        return {
            "torch_installed": False,
            "torch_version": None,
            "torch_cuda_version": None,
            "cuda_available": False,
            "device_count": 0,
            "gpu_name": None,
            "vram_gb": 0.0,
            "nvidia_smi_available": nvidia_smi,
            "reason": str(exc),
        }

    cuda_ok = bool(torch.cuda.is_available())
    gpu_name = None
    vram_gb = 0.0
    device_count = int(torch.cuda.device_count()) if cuda_ok else 0
    if cuda_ok and device_count > 0:
        gpu_name = str(torch.cuda.get_device_name(0))
        props = torch.cuda.get_device_properties(0)
        vram_gb = round(props.total_memory / (1024 ** 3), 2)

    return {
        "torch_installed": True,
        "torch_version": str(getattr(torch, "__version__", "")),
        "torch_cuda_version": getattr(getattr(torch, "version", None), "cuda", None),
        "cuda_available": cuda_ok,
        "device_count": device_count,
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "nvidia_smi_available": nvidia_smi,
        "reason": "ok" if cuda_ok else "torch_cuda_is_available_false",
    }


def _discover_repair_datasets() -> list[dict[str, Any]]:
    discovered: list[dict[str, Any]] = []
    for preset_id, paths in _REPAIR_DATASET_PRESETS.items():
        train_p = (REPO_ROOT / paths["train"]).resolve()
        val_p = (REPO_ROOT / paths["val"]).resolve()
        train_lines = 0
        val_lines = 0
        train_sha = None
        if train_p.is_file():
            train_lines = sum(1 for ln in train_p.read_text(encoding="utf-8").splitlines() if ln.strip())
            train_sha = _sha256_file(train_p)
        if val_p.is_file():
            val_lines = sum(1 for ln in val_p.read_text(encoding="utf-8").splitlines() if ln.strip())
        discovered.append(
            {
                "id": preset_id,
                "train_path": paths["train"],
                "val_path": paths["val"],
                "train_exists": train_p.is_file(),
                "val_exists": val_p.is_file(),
                "train_records": train_lines,
                "val_records": val_lines,
                "train_sha256": train_sha,
            }
        )
    return discovered


def _resolve_governance_db_path(data_dir: Path) -> Path:
    raw = os.environ.get("ZYRQUEN_WORKFLOW_DB_PATH", "").strip()
    if raw:
        return Path(raw).expanduser().resolve(strict=False)
    return (Path(data_dir) / "workflow_governance.db").resolve(strict=False)


def _resolve_approval_secret() -> str:
    return os.environ.get("ZYRQUEN_APPROVAL_SECRET", "").strip()


def _open_governance(data_dir: Path) -> tuple[WorkflowStore | None, WorkflowGovernance | None, dict[str, Any]]:
    secret = _resolve_approval_secret()
    db_path = _resolve_governance_db_path(data_dir)
    secret_ok = len(secret) >= MIN_EXPLICIT_SECRET_LEN
    meta: dict[str, Any] = {
        "secret_configured": secret_ok,
        "min_secret_length": MIN_EXPLICIT_SECRET_LEN,
        "workflow_db_path": str(db_path),
        "action_type": STEP10056_ACTION_TYPE,
        "scope": STEP10056_SCOPE,
        "round2_scope": STEP10056_ROUND2_SCOPE,
    }
    if not secret_ok:
        return None, None, meta
    store = WorkflowStore(db_path)
    gov = WorkflowGovernance(
        store,
        approval_secret=secret,
        require_explicit_secret=True,
    )
    return store, gov, meta


def _summarize_governance_state(data_dir: Path) -> dict[str, Any]:
    db_path = _resolve_governance_db_path(data_dir)
    secret = _resolve_approval_secret()
    secret_ok = len(secret) >= MIN_EXPLICIT_SECRET_LEN
    summary: dict[str, Any] = {
        "secret_configured": secret_ok,
        "min_secret_length": MIN_EXPLICIT_SECRET_LEN,
        "workflow_db_path": str(db_path),
        "workflow_db_exists": db_path.is_file(),
        "action_type": STEP10056_ACTION_TYPE,
        "scope": STEP10056_SCOPE,
        "round2_scope": STEP10056_ROUND2_SCOPE,
        "approvals": [],
        "recent_audit_logs": [],
    }
    if not db_path.is_file():
        return summary
    store = WorkflowStore(db_path)
    approvals = [
        {
            "id": a.get("id"),
            "run_id": a.get("run_id"),
            "step_key": a.get("step_key"),
            "action_type": a.get("action_type"),
            "scope": a.get("scope"),
            "status": a.get("status"),
            "requested_by_user_id": a.get("requested_by_user_id"),
            "approved_by_user_id": a.get("approved_by_user_id"),
            "expires_at": a.get("expires_at"),
            "consumed_at": a.get("consumed_at"),
            "reason": a.get("reason"),
            "created_at": a.get("created_at"),
        }
        for a in store.list_approvals(limit=25)
        if a.get("action_type") == STEP10056_ACTION_TYPE
        and a.get("scope") in {STEP10056_SCOPE, STEP10056_ROUND2_SCOPE}
    ]
    audits = [
        row
        for row in store.list_audit_logs(limit=25)
        if row.get("step_key") == STEP10056_STEP_KEY
    ]
    summary["approvals"] = approvals
    summary["recent_audit_logs"] = audits
    return summary


def _build_training_plan_summary() -> dict[str, Any]:
    return {
        "model_class": "PureNativeTransformerLMV2",
        "trainer_class": "PureContinualTrainerV2",
        "architecture_signature": dict(STEP10056_ARCH_SIGNATURE),
        "seed_checkpoint_step": 10056,
        "total_steps": MAX_TOTAL_PLAN_STEPS,
        "max_steps_per_round": MAX_STEPS_PER_ROUND,
        "checkpoint_every_steps": DEFAULT_CHECKPOINT_EVERY,
        "gpu_only": True,
        "tier2_authorization_required": True,
        "rounds": [
            {
                "round_number": 1,
                "start_step": 10056,
                "target_step": 10556,
                "steps": 500,
                "checkpoint_every": 100,
                "expected_saved_steps": [10156, 10256, 10356, 10456, 10556],
                "scope": STEP10056_SCOPE,
            },
            {
                "round_number": 2,
                "start_step": 10556,
                "target_step": 11056,
                "steps": 500,
                "checkpoint_every": 100,
                "expected_saved_steps": [10656, 10756, 10856, 10956, 11056],
                "scope": STEP10056_ROUND2_SCOPE,
            },
        ],
    }


def inspect_v2_step10056_status(data_dir: Path) -> dict[str, Any]:
    cuda_probe = probe_cuda_and_torch()
    ckpt_path = resolve_step10056_checkpoint_path()
    datasets = _discover_repair_datasets()
    governance = _summarize_governance_state(data_dir)
    plan = _build_training_plan_summary()

    if ckpt_path is None:
        return {
            "ok": False,
            "status": "CHECKPOINT_MISSING",
            "trainer_class": "PureContinualTrainerV2",
            "model_class": "PureNativeTransformerLMV2",
            "checkpoint": None,
            "cuda_probe": cuda_probe,
            "gpu_training_ready": False,
            "datasets": datasets,
            "governance": governance,
            "training_plan": plan,
            "error": "Checkpoint 10056 file not found in repository.",
        }

    backend = "cuda" if cuda_probe["cuda_available"] else "pure"
    device = "cuda" if cuda_probe["cuda_available"] else None
    try:
        reloaded = verify_and_reload(
            ckpt_path,
            expected_sha256=STEP10056_EXPECTED_SHA256,
            backend=backend,
            device=device,
        )
        arch = verify_step10056_architecture_invariant(reloaded["trainer"])
    except Exception as exc:
        return {
            "ok": False,
            "status": "CHECKPOINT_VERIFICATION_FAILED",
            "trainer_class": "PureContinualTrainerV2",
            "model_class": "PureNativeTransformerLMV2",
            "checkpoint": {
                "path": _safe_relpath(ckpt_path),
                "expected_sha256": STEP10056_EXPECTED_SHA256,
                "sha256_verified": False,
            },
            "cuda_probe": cuda_probe,
            "gpu_training_ready": False,
            "datasets": datasets,
            "governance": governance,
            "training_plan": plan,
            "error": str(exc),
        }

    trainer = reloaded["trainer"]
    return {
        "ok": True,
        "status": "READY_FOR_CUDA" if cuda_probe["cuda_available"] else "WAITING_FOR_CUDA",
        "trainer_class": type(trainer).__name__,
        "model_class": type(trainer.model).__name__,
        "architecture_invariant": arch,
        "checkpoint": {
            "path": _safe_relpath(ckpt_path),
            "size_bytes": reloaded["size_bytes"],
            "sha256": reloaded["sha256"],
            "expected_sha256": STEP10056_EXPECTED_SHA256,
            "sha256_verified": reloaded["sha256"] == STEP10056_EXPECTED_SHA256,
            "global_step": reloaded["global_step"],
            "parameter_count": trainer.model.parameter_count(),
            "replay_buffer_len": reloaded["replay_buffer_len"],
            "has_anchor_params": reloaded["has_anchor_params"],
            "has_importance_diag": reloaded["has_importance_diag"],
            "optimizer_resume_info": reloaded["optimizer_resume_info"],
            "active_lr": reloaded["active_lr"],
            "lr_decay_mode": reloaded["lr_decay_mode"],
            "min_lr_ratio": reloaded["min_lr_ratio"],
            "seed": reloaded["seed"],
            "python_rng_state_present": reloaded["python_rng_state_present"],
            "python_rng_state_restored": reloaded["python_rng_state_restored"],
            "torch_rng_state_present": reloaded["torch_rng_state_present"],
            "torch_rng_state_restored": reloaded["torch_rng_state_restored"],
            "backend": reloaded["backend"],
            "device": reloaded["device"],
        },
        "cuda_probe": cuda_probe,
        "gpu_training_ready": bool(cuda_probe["cuda_available"]),
        "datasets": datasets,
        "governance": governance,
        "training_plan": plan,
    }


def _resolve_round_seed_checkpoint(
    *,
    round_number: int,
    checkpoint_dir: Path,
    resume_checkpoint_path: str | None,
) -> tuple[Path, str]:
    if round_number == 1 and not resume_checkpoint_path:
        ckpt_path = resolve_step10056_checkpoint_path()
        if ckpt_path is None:
            raise FileNotFoundError("Canonical Checkpoint 10056 file not found.")
        return ckpt_path, STEP10056_EXPECTED_SHA256

    if not resume_checkpoint_path:
        raise ValueError("Round 2 requires resume_checkpoint_path pointing to the verified Round 1 (Step 10556) checkpoint.")

    raw_p = Path(resume_checkpoint_path)
    resolved = raw_p.resolve() if raw_p.is_absolute() else (REPO_ROOT / raw_p).resolve()
    allowed_roots = [Path(checkpoint_dir).resolve(), REPO_ROOT.resolve()]
    if not any(resolved.is_relative_to(root) for root in allowed_roots):
        raise ValueError("resume_checkpoint_path escapes allowed workspace roots.")
    if not resolved.is_file():
        raise FileNotFoundError(f"Resume checkpoint not found: {resolved}")

    expected_sha = resolve_expected_sha256(resolved)
    if expected_sha is None:
        raise ValueError(
            f"Resume checkpoint {resolved.name} lacks a recorded SHA-256 (.sha256 sidecar or manifest)."
        )
    actual_sha = _sha256_file(resolved)
    if actual_sha != expected_sha:
        raise ValueError(f"SHA-256 mismatch for {resolved.name}: {actual_sha} != {expected_sha}")
    return resolved, expected_sha


def request_v2_step10056_approval(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    store, gov, meta = _open_governance(data_dir)
    if store is None or gov is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_APPROVAL_SECRET_NOT_CONFIGURED",
            "error": (
                f"Blocked: ZYRQUEN_APPROVAL_SECRET (>= {MIN_EXPLICIT_SECRET_LEN} chars) "
                "must be configured before requesting Tier-2 training authorization."
            ),
            "governance": meta,
        }

    try:
        round_number = int(payload.get("round_number") or 1)
        scope = _scope_for_round(round_number)
    except (TypeError, ValueError) as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INVALID_ROUND_NUMBER",
            "error": str(exc),
        }

    checkpoint_dir_raw = str(payload.get("checkpoint_dir") or "").strip()
    checkpoint_dir = Path(checkpoint_dir_raw) if checkpoint_dir_raw else (Path(data_dir) / "checkpoints")
    resume_ckpt_arg = str(payload.get("resume_checkpoint_path") or "").strip() or None
    try:
        ckpt_path, expected_sha = _resolve_round_seed_checkpoint(
            round_number=round_number,
            checkpoint_dir=checkpoint_dir,
            resume_checkpoint_path=resume_ckpt_arg,
        )
    except Exception as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "CHECKPOINT_VERIFICATION_FAILED",
            "error": str(exc),
        }

    actual_sha = _sha256_file(ckpt_path)
    if actual_sha != expected_sha:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "CHECKPOINT_SHA256_MISMATCH",
            "error": f"Checkpoint SHA-256 mismatch: {actual_sha}",
        }

    user_id = str(payload.get("user_id") or "system")
    dataset_preset = str(payload.get("dataset_preset") or "clean_coding_repair").strip()
    if dataset_preset not in _REPAIR_DATASET_PRESETS:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INVALID_DATASET_PRESET",
            "error": f"Unsupported dataset preset: {dataset_preset}",
        }

    try:
        ttl_seconds = max(60, min(86400, int(payload.get("ttl_seconds") or 3600)))
    except (TypeError, ValueError):
        ttl_seconds = 3600

    step = WorkflowStepSpec(
        step_key=STEP10056_STEP_KEY,
        handler_key="pure_continual_trainer_v2",
        description=f"Resume PureContinualTrainerV2 Round {round_number} (max {MAX_STEPS_PER_ROUND} steps, save/{DEFAULT_CHECKPOINT_EVERY})",
        tier="tier2_approval",
        action_type=STEP10056_ACTION_TYPE,
        lane="gpu_training",
        max_attempts=1,
    )
    run, _ = store.create_run(
        workflow_key=STEP10056_WORKFLOW_KEY,
        workflow_version="v2.step10056",
        trigger_type="api",
        trigger_payload={
            "round_number": round_number,
            "checkpoint": _safe_relpath(ckpt_path),
            "checkpoint_sha256": expected_sha,
            "dataset_preset": dataset_preset,
        },
        steps=[step.to_dict()],
        requested_by_user_id=user_id,
    )
    approval = gov.ensure_pending_approval(
        run_id=run["id"],
        step=step,
        requested_by_user_id=user_id,
        scope=scope,
        ttl_seconds=ttl_seconds,
    )
    return {
        "ok": True,
        "status": "PENDING_APPROVAL",
        "round_number": round_number,
        "run_id": run["id"],
        "approval": {
            "id": approval["id"],
            "run_id": approval["run_id"],
            "step_key": approval["step_key"],
            "action_type": approval["action_type"],
            "scope": approval["scope"],
            "status": approval["status"],
            "expires_at": approval["expires_at"],
            "created_at": approval["created_at"],
        },
    }


def decide_v2_step10056_approval(data_dir: Path, payload: dict[str, Any]) -> dict[str, Any]:
    store, gov, meta = _open_governance(data_dir)
    if store is None or gov is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_APPROVAL_SECRET_NOT_CONFIGURED",
            "error": (
                f"Blocked: ZYRQUEN_APPROVAL_SECRET (>= {MIN_EXPLICIT_SECRET_LEN} chars) "
                "must be configured for Tier-2 HMAC governance."
            ),
            "governance": meta,
        }

    approval_id = str(payload.get("approval_id") or "").strip()
    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in {"approve", "reject"}:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INVALID_DECISION",
            "error": "decision must be 'approve' or 'reject'.",
        }
    user_role = str(payload.get("user_role") or "user").strip().lower()
    admin_id = str(payload.get("admin_id") or payload.get("user_id") or "system")
    reason = str(payload.get("reason") or "").strip()[:400]

    try:
        updated = gov.decide_approval(
            approval_id,
            approve=(decision == "approve"),
            approver_user_id=admin_id,
            approver_role=user_role,
            reason=reason,
        )
    except ApprovalViolationError as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "APPROVAL_VIOLATION",
            "error": str(exc),
        }

    return {
        "ok": True,
        "status": str(updated.get("status") or "").upper(),
        "approval": {
            "id": updated.get("id"),
            "run_id": updated.get("run_id"),
            "step_key": updated.get("step_key"),
            "action_type": updated.get("action_type"),
            "scope": updated.get("scope"),
            "status": updated.get("status"),
            "approved_by_user_id": updated.get("approved_by_user_id"),
            "signature_present": bool(updated.get("signature_hmac")),
            "expires_at": updated.get("expires_at"),
            "reason": updated.get("reason"),
        },
    }


def _resolve_preset_dataset_paths(preset: str) -> tuple[Path, Path]:
    if preset not in _REPAIR_DATASET_PRESETS:
        raise ValueError(f"Unsupported dataset preset: {preset}")
    spec = _REPAIR_DATASET_PRESETS[preset]
    train_p = (REPO_ROOT / spec["train"]).resolve()
    val_p = (REPO_ROOT / spec["val"]).resolve()
    allowed_root = (REPO_ROOT / "resume_10056").resolve()
    if not train_p.is_relative_to(allowed_root) or not val_p.is_relative_to(allowed_root):
        raise ValueError("Dataset path escapes resume_10056 root.")
    return train_p, val_p


def audit_repair_dataset_zero_leakage(
    train_texts: list[str],
    val_texts: list[str],
) -> dict[str, Any]:
    """Verify strict zero overlap across validation, regression/unseen coding tasks, and R6 unseen repos."""
    _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()
    validate_split_text_isolation(
        train_texts,
        {
            "validation": val_texts,
            "reg_prompts": [t.prompt for t in reg_tasks],
            "reg_refs": [t.reference_solution for t in reg_tasks],
            "unseen_prompts": [t.prompt for t in unseen_tasks],
            "unseen_refs": [t.reference_solution for t in unseen_tasks],
        },
    )
    task_leaks = detect_task_leakage(train_texts, reg_tasks + unseen_tasks)
    if task_leaks:
        raise ValueError(f"Task leakage detected in training dataset: {task_leaks}")

    r6_cases = r6.build_unseen_repo_suite()
    r6_audit = r6.audit_r6_leakage(r6_cases, train_texts)
    if not r6_audit["isolation_pass"]:
        raise ValueError(f"R6 unseen repo leakage detected: {r6_audit}")

    return {
        "isolation_pass": True,
        "train_count": len(train_texts),
        "val_count": len(val_texts),
        "reg_task_count": len(reg_tasks),
        "unseen_task_count": len(unseen_tasks),
        "r6_repo_count": len(r6_cases),
        "r6_leak_count": int(r6_audit["leak_count"]),
    }


def evaluate_v2_unseen_and_repair(
    trainer: Any,
    tokenizer: Any,
    *,
    checkpoint_path: Path | None,
    train_texts: list[str],
    val_texts: list[str],
    max_new_tokens: int = 36,
    run_r6: bool = True,
) -> dict[str, Any]:
    """Capture non-mutating validation, continual-learning regression, and unseen repository repair metrics."""
    _, _, reg_tasks, unseen_tasks = exp_mod.build_leak_free_datasets()
    val_metrics = trainer.model.evaluate_texts(tokenizer, val_texts)

    def gen_fn(prompt: str) -> str:
        return trainer.model.generate_text(tokenizer, prompt, max_new_tokens=max_new_tokens)

    def loss_fn(texts: list[str]) -> float:
        return float(trainer.model.evaluate_texts(tokenizer, texts)["loss"])

    reg_eval = co.evaluate_coding_split("regression", reg_tasks, gen_fn, loss_fn)
    unseen_eval = co.evaluate_coding_split("unseen", unseen_tasks, gen_fn, loss_fn)

    r6_summary: dict[str, Any] | None = None
    if run_r6 and checkpoint_path is not None and checkpoint_path.is_file():
        r6_report = r6.evaluate_r6_unseen_generalization(
            training_texts=train_texts,
            checkpoint_path=checkpoint_path,
            include_native_synthesis=False,
        )
        r6_summary = {
            "status": r6_report.get("status"),
            "total_repos": r6_report.get("total_repos"),
            "repairable_passed": r6_report.get("repairable_passed"),
            "repairable_total": r6_report.get("repairable_total"),
            "repairable_pass_rate": r6_report.get("repairable_pass_rate"),
            "negative_abstention_rate": r6_report.get("negative_abstention_rate"),
            "regression_break_rate": r6_report.get("regression_break_rate"),
            "localization_top1_rate": r6_report.get("localization_top1_rate"),
            "avg_contrastive_margin": r6_report.get("avg_contrastive_margin"),
            "leak_count": (r6_report.get("leak_audit") or {}).get("leak_count"),
        }

    return {
        "global_step": int(trainer.global_step),
        "val": {
            "loss": float(val_metrics["loss"]),
            "perplexity": float(val_metrics["perplexity"]),
            "accuracy": float(val_metrics["accuracy"]),
        },
        "regression_coding": {
            "total": reg_eval["total"],
            "syntax_valid_rate": reg_eval["syntax_valid_rate"],
            "exec_pass_rate": reg_eval["exec_pass_rate"],
            "avg_loss": reg_eval["avg_loss"],
        },
        "unseen_coding": {
            "total": unseen_eval["total"],
            "syntax_valid_rate": unseen_eval["syntax_valid_rate"],
            "exec_pass_rate": unseen_eval["exec_pass_rate"],
            "avg_loss": unseen_eval["avg_loss"],
        },
        "r6_unseen_repos": r6_summary,
    }


def compute_verified_improvement(pre_eval: dict[str, Any], post_eval: dict[str, Any]) -> dict[str, Any]:
    val_loss_delta = round(float(post_eval["val"]["loss"]) - float(pre_eval["val"]["loss"]), 4)
    reg_loss_delta = round(
        float(post_eval["regression_coding"]["avg_loss"]) - float(pre_eval["regression_coding"]["avg_loss"]),
        4,
    )
    unseen_loss_delta = round(
        float(post_eval["unseen_coding"]["avg_loss"]) - float(pre_eval["unseen_coding"]["avg_loss"]),
        4,
    )
    unseen_exec_delta = round(
        float(post_eval["unseen_coding"]["exec_pass_rate"]) - float(pre_eval["unseen_coding"]["exec_pass_rate"]),
        4,
    )
    unseen_syntax_delta = round(
        float(post_eval["unseen_coding"]["syntax_valid_rate"]) - float(pre_eval["unseen_coding"]["syntax_valid_rate"]),
        4,
    )
    reg_exec_delta = round(
        float(post_eval["regression_coding"]["exec_pass_rate"]) - float(pre_eval["regression_coding"]["exec_pass_rate"]),
        4,
    )

    pre_r6 = pre_eval.get("r6_unseen_repos") or {}
    post_r6 = post_eval.get("r6_unseen_repos") or {}
    r6_margin_delta = None
    if isinstance(pre_r6.get("avg_contrastive_margin"), (int, float)) and isinstance(
        post_r6.get("avg_contrastive_margin"), (int, float)
    ):
        r6_margin_delta = round(
            float(post_r6["avg_contrastive_margin"]) - float(pre_r6["avg_contrastive_margin"]),
            5,
        )

    forgetting_detected = val_loss_delta > 0.25 or reg_exec_delta < 0.0
    improvement_verified = (
        not forgetting_detected
        and (
            val_loss_delta < 0.0
            or unseen_loss_delta < 0.0
            or unseen_exec_delta > 0.0
            or unseen_syntax_delta > 0.0
            or (r6_margin_delta is not None and r6_margin_delta > 0.0)
        )
    )
    return {
        "val_loss_delta": val_loss_delta,
        "regression_loss_delta": reg_loss_delta,
        "regression_exec_delta": reg_exec_delta,
        "unseen_loss_delta": unseen_loss_delta,
        "unseen_exec_delta": unseen_exec_delta,
        "unseen_syntax_delta": unseen_syntax_delta,
        "r6_margin_delta": r6_margin_delta,
        "forgetting_detected": forgetting_detected,
        "improvement_verified": improvement_verified,
    }


def execute_v2_step10056_resume_training(
    conn: sqlite3.Connection,
    checkpoint_dir: Path,
    data_dir: Path,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Execute governed PureContinualTrainerV2 resume training (Round 1/2, max 500 steps, save/100 steps).

    Fail-closed gates in strict order:
      1. Admin RBAC + explicit ZYRQUEN_APPROVAL_SECRET
      2. Round bounds (round_number in {1, 2}, steps <= 500, target <= 11056)
      3. Valid HMAC-signed Tier-2 approval ticket (read-only verification before hardware gate)
      4. Seed checkpoint SHA-256 verification + PureContinualTrainerV2 reload + exact Step 10056 arch check
      5. Real PyTorch CUDA hardware gate (`require_cuda=True` default -> WAITING_FOR_CUDA)
      6. Zero-leakage split isolation (val + coding tasks + R6 unseen) + budget check
      7. Single-use ticket consumption -> 100-step chunked training -> checkpoint every 100 steps
      8. Unseen evaluation & Verified Improvement report persistence
    """
    user_role = str(payload.get("user_role") or "user").strip().lower()
    user_id = str(payload.get("user_id") or "system")
    actor_email = str(payload.get("actor_email") or "unknown")
    if user_role != "admin":
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "ADMIN_ROLE_REQUIRED",
            "error": "Blocked: Only administrators may execute Tier-2 V2 resume training.",
        }

    store, gov, meta = _open_governance(data_dir)
    if store is None or gov is None:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_APPROVAL_SECRET_NOT_CONFIGURED",
            "error": (
                f"Blocked: ZYRQUEN_APPROVAL_SECRET (>= {MIN_EXPLICIT_SECRET_LEN} chars) "
                "must be configured before executing Tier-2 training."
            ),
            "governance": meta,
        }

    try:
        round_number = int(payload.get("round_number") or 1)
        expected_scope = _scope_for_round(round_number)
    except (TypeError, ValueError) as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "INVALID_ROUND_NUMBER",
            "error": str(exc),
        }

    approval_id = str(payload.get("approval_id") or "").strip()
    if not approval_id:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "TIER2_AUTHORIZATION_REQUIRED",
            "error": "Blocked: Tier-2 approval_id is required to execute Checkpoint 10056 resume training.",
        }

    try:
        approved_ticket = gov.verify_approval_readonly(
            approval_id,
            expected_action_type=STEP10056_ACTION_TYPE,
            expected_scope=expected_scope,
            expected_step_key=STEP10056_STEP_KEY,
        )
    except ApprovalViolationError as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "APPROVAL_VIOLATION",
            "error": str(exc),
        }

    checkpoint_dir = Path(checkpoint_dir)
    resume_ckpt_arg = str(payload.get("resume_checkpoint_path") or "").strip() or None
    try:
        ckpt_path, expected_seed_sha = _resolve_round_seed_checkpoint(
            round_number=round_number,
            checkpoint_dir=checkpoint_dir,
            resume_checkpoint_path=resume_ckpt_arg,
        )
    except Exception as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "CHECKPOINT_VERIFICATION_FAILED",
            "error": str(exc),
        }

    cuda_probe = probe_cuda_and_torch()
    require_cuda = bool(payload.get("require_cuda", True))
    backend = "cuda" if cuda_probe["cuda_available"] else "pure"
    device = "cuda" if cuda_probe["cuda_available"] else None

    try:
        reloaded = verify_and_reload(
            ckpt_path,
            expected_sha256=expected_seed_sha,
            backend=backend,
            device=device,
        )
        arch_invariant = verify_step10056_architecture_invariant(reloaded["trainer"])
    except Exception as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "CHECKPOINT_RELOAD_FAILED",
            "error": str(exc),
        }

    trainer = reloaded["trainer"]
    tokenizer = reloaded["tokenizer"]

    if require_cuda and not cuda_probe["cuda_available"]:
        store.append_audit_log(
            run_id=approved_ticket["run_id"],
            step_key=STEP10056_STEP_KEY,
            actor_id=user_id,
            event_type="training_blocked_waiting_for_cuda",
            resource=f"checkpoint:{expected_seed_sha[:12]}",
            decision="WAITING_FOR_CUDA",
            details={
                "round_number": round_number,
                "approval_id": approval_id,
                "cuda_probe": cuda_probe,
                "trainer_class": type(trainer).__name__,
                "ticket_preserved": True,
            },
        )
        return {
            "ok": False,
            "status": "WAITING_FOR_CUDA",
            "gate_open": False,
            "reason": "CUDA_REQUIRED_NOT_AVAILABLE",
            "round_number": round_number,
            "governance_verified": True,
            "approval_ticket_consumed": False,
            "trainer_class": type(trainer).__name__,
            "model_class": type(trainer.model).__name__,
            "architecture_invariant": arch_invariant,
            "seed_checkpoint": {
                "path": _safe_relpath(ckpt_path),
                "sha256": reloaded["sha256"],
                "global_step": reloaded["global_step"],
                "optimizer_state_complete": reloaded["optimizer_resume_info"].get("optimizer_state_complete"),
            },
            "cuda_probe": cuda_probe,
            "error": (
                "WAITING FOR CUDA: Tier-2 HMAC governance and PureContinualTrainerV2 "
                "reload verified, but PyTorch CUDA GPU is not available in this container. "
                "Approval ticket was NOT consumed."
            ),
        }

    dataset_preset = str(payload.get("dataset_preset") or "scaled_coding_repair").strip()
    try:
        train_file, val_file = _resolve_preset_dataset_paths(dataset_preset)
        train_texts = load_texts_from_file(train_file)
        val_texts = load_texts_from_file(val_file)
        leak_audit = audit_repair_dataset_zero_leakage(train_texts, val_texts)

        additional_steps = int(payload.get("steps") or MAX_STEPS_PER_ROUND)
        if additional_steps <= 0 or additional_steps > MAX_STEPS_PER_ROUND:
            raise ValueError(
                f"steps={additional_steps} violates max {MAX_STEPS_PER_ROUND} steps per round guardrail."
            )
        if int(trainer.global_step) + additional_steps > MAX_TARGET_STEP:
            raise ValueError(
                f"target step {int(trainer.global_step) + additional_steps} exceeds 1,000-step cap ({MAX_TARGET_STEP})."
            )

        raw_ckpt_every = payload.get("checkpoint_every")
        if raw_ckpt_every is None:
            checkpoint_every = min(DEFAULT_CHECKPOINT_EVERY, additional_steps)
        else:
            checkpoint_every = int(raw_ckpt_every)
        if checkpoint_every <= 0 or checkpoint_every > additional_steps:
            raise ValueError(
                f"checkpoint_every={checkpoint_every} must be between 1 and steps={additional_steps}."
            )
        if additional_steps >= DEFAULT_CHECKPOINT_EVERY and checkpoint_every != DEFAULT_CHECKPOINT_EVERY:
            raise ValueError(
                f"Policy requires saving checkpoints every {DEFAULT_CHECKPOINT_EVERY} steps (got {checkpoint_every})."
            )

        batch_size = int(payload.get("batch_size") or 2)
        replay_ratio = float(payload.get("replay_ratio", 0.25))
        if replay_ratio < 0.0 or replay_ratio > 1.0:
            raise ValueError("replay_ratio must be between 0.0 and 1.0")

        lr_override = float(payload["lr"]) if payload.get("lr") is not None else None
        lr_decay_override = (
            str(payload["lr_decay"]).strip() if payload.get("lr_decay") is not None else None
        )
        lr_decay_steps_override = (
            int(payload["lr_decay_steps"])
            if payload.get("lr_decay_steps") is not None
            else (additional_steps if lr_decay_override in ("cosine", "linear") else None)
        )
        min_lr_ratio_override = (
            float(payload["min_lr_ratio"]) if payload.get("min_lr_ratio") is not None else None
        )
        if lr_override is not None and lr_override <= 0.0:
            raise ValueError(f"lr must be > 0, got {lr_override}")
        if lr_decay_override is not None and lr_decay_override not in ("legacy", "none", "cosine", "linear"):
            raise ValueError(f"Unsupported lr_decay={lr_decay_override!r}")
        if min_lr_ratio_override is not None and not (0.0 <= min_lr_ratio_override <= 1.0):
            raise ValueError(f"min_lr_ratio must be in [0, 1], got {min_lr_ratio_override}")

        max_seq = max(
            len(tokenizer.encode(t, add_eos=True))
            for t in (train_texts + val_texts + list(trainer.replay_buffer))
        )
        validate_resume_training_budget(
            parameter_count=trainer.model.parameter_count(),
            max_sequence_tokens=min(max_seq, trainer.model.cfg.max_seq_len),
            batch_size=batch_size,
            additional_steps=additional_steps,
            chunk_steps=checkpoint_every,
        )
    except Exception as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "DATASET_OR_BUDGET_VALIDATION_FAILED",
            "error": str(exc),
        }

    # Consume the single-use Tier-2 HMAC ticket immediately before executing mutating training.
    try:
        consumed = gov.verify_and_consume_by_id(
            approval_id,
            expected_action_type=STEP10056_ACTION_TYPE,
            expected_scope=expected_scope,
            expected_step_key=STEP10056_STEP_KEY,
        )
    except ApprovalViolationError as exc:
        return {
            "ok": False,
            "status": "BLOCKED",
            "reason": "APPROVAL_VIOLATION",
            "error": str(exc),
        }

    run_unseen_eval = bool(payload.get("run_unseen_eval", True))
    start_step = int(trainer.global_step)

    pre_eval = evaluate_v2_unseen_and_repair(
        trainer,
        tokenizer,
        checkpoint_path=ckpt_path,
        train_texts=train_texts,
        val_texts=val_texts,
        run_r6=run_unseen_eval,
    )

    lr_schedule_info: dict[str, Any] | None = None
    if any(
        val is not None
        for val in (lr_override, lr_decay_override, lr_decay_steps_override, min_lr_ratio_override)
    ):
        lr_schedule_info = trainer.configure_resume_lr(
            lr=lr_override,
            lr_decay=lr_decay_override,
            decay_steps=lr_decay_steps_override,
            min_lr_ratio=min_lr_ratio_override,
            start_step=start_step,
        )

    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    cand_id = f"ckpt_v2_r{round_number}_{str(uuid.uuid4())[:8]}"
    saved_checkpoints: list[dict[str, Any]] = []
    steps_done = 0
    last_train_stats: dict[str, Any] = {}
    latest_path = ckpt_path
    latest_sha = expected_seed_sha

    while steps_done < additional_steps:
        chunk = min(checkpoint_every, additional_steps - steps_done)
        t_chunk = time.time()
        chunk_stats = trainer.train_steps(
            train_texts,
            steps=chunk,
            batch_size=batch_size,
            replay_ratio=replay_ratio,
            report_every=chunk,
        )
        if trainer.model.device is not None:
            from v2.tpu_backend import accelerator_sync_step

            accelerator_sync_step(trainer.model.device, sync_cuda=True)
        steps_done += chunk
        last_train_stats = chunk_stats

        chunk_name = f"v2_r{round_number}_from{start_step}_step{trainer.global_step}_{cand_id}.json.gz"
        chunk_path = checkpoint_dir / chunk_name
        _, chunk_sha = trainer.save_checkpoint(chunk_path)
        chunk_val = trainer.model.evaluate_texts(tokenizer, val_texts)
        saved_checkpoints.append(
            {
                "global_step": int(trainer.global_step),
                "steps_in_chunk": chunk,
                "elapsed_sec": round(time.time() - t_chunk, 3),
                "train_final_loss": chunk_stats.get("final_loss"),
                "val_loss": float(chunk_val["loss"]),
                "val_perplexity": float(chunk_val["perplexity"]),
                "path": str(chunk_path),
                "sha256": chunk_sha,
            }
        )
        latest_path = chunk_path
        latest_sha = chunk_sha

    post_eval = evaluate_v2_unseen_and_repair(
        trainer,
        tokenizer,
        checkpoint_path=latest_path,
        train_texts=train_texts,
        val_texts=val_texts,
        run_r6=run_unseen_eval,
    )
    verified_improvement = compute_verified_improvement(pre_eval, post_eval)

    from intelligence_workflow import init_workflow_intelligence_schema  # noqa: E402

    init_workflow_intelligence_schema(conn)
    max_ver_row = conn.execute("SELECT COALESCE(MAX(version), 0) AS mv FROM checkpoints").fetchone()
    next_ver = int(max_ver_row["mv"] or 0) + 1
    state_row = conn.execute("SELECT * FROM native_model_state WHERE id='primary'").fetchone()
    active_ckpt_id = state_row["active_checkpoint_id"] if state_row else None

    forgetting_detected = bool(verified_improvement["forgetting_detected"])
    eval_status = "NEURAL_CANDIDATE_READY" if not forgetting_detected else "NEURAL_CANDIDATE_FORGETTING_WARN"
    retention_eval = {
        "mode": f"v2_step10056_round{round_number}",
        "round_number": round_number,
        "trainer_class": type(trainer).__name__,
        "model_class": type(trainer.model).__name__,
        "architecture_invariant": arch_invariant,
        "seed_checkpoint_sha256": expected_seed_sha,
        "candidate_checkpoint_sha256": latest_sha,
        "pre_val_loss": float(pre_eval["val"]["loss"]),
        "post_val_loss": float(post_eval["val"]["loss"]),
        "forgetting_loss_delta": verified_improvement["val_loss_delta"],
        "catastrophic_forgetting_detected": forgetting_detected,
        "verified_improvement": verified_improvement,
        "passed": not forgetting_detected,
    }
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    evidence_dir = Path(data_dir) / "v2_training_evidence"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = evidence_dir / f"v2_round{round_number}_step{trainer.global_step}_{cand_id}.json"
    evidence_payload = {
        "timestamp_utc": ts,
        "round_number": round_number,
        "approval_id": approval_id,
        "scope": expected_scope,
        "trainer_class": type(trainer).__name__,
        "model_class": type(trainer.model).__name__,
        "architecture_invariant": arch_invariant,
        "dataset_preset": dataset_preset,
        "lr_schedule": lr_schedule_info,
        "leak_audit": leak_audit,
        "seed_checkpoint": {
            "path": str(ckpt_path),
            "sha256": expected_seed_sha,
            "start_step": start_step,
        },
        "saved_checkpoints": saved_checkpoints,
        "final_checkpoint": {
            "id": cand_id,
            "path": str(latest_path),
            "sha256": latest_sha,
            "global_step": int(trainer.global_step),
        },
        "pre_evaluation": pre_eval,
        "post_evaluation": post_eval,
        "verified_improvement": verified_improvement,
    }
    evidence_path.write_text(json.dumps(evidence_payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")

    with conn:
        conn.execute(
            """
            INSERT INTO checkpoints (
                id, version, dataset_id, vocab_size, ngram_order,
                train_loss, val_loss, perplexity, eval_accuracy,
                eval_status, weights_path, created_by, created_at
            )
            VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cand_id,
                next_ver,
                None,
                int(tokenizer.vocab_size),
                float(last_train_stats.get("final_loss") or post_eval["val"]["loss"]),
                float(post_eval["val"]["loss"]),
                float(post_eval["val"].get("perplexity") or 1.0),
                float(post_eval["val"].get("accuracy") or 0.0),
                eval_status,
                str(latest_path),
                user_id,
                ts,
            ),
        )
        conn.execute(
            """
            INSERT INTO native_model_state (id, active_checkpoint_id, candidate_checkpoint_id, last_retention_eval_json, updated_by, updated_at)
            VALUES ('primary', ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                candidate_checkpoint_id = excluded.candidate_checkpoint_id,
                last_retention_eval_json = excluded.last_retention_eval_json,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (
                active_ckpt_id,
                cand_id,
                json.dumps(retention_eval, ensure_ascii=False),
                actor_email,
                ts,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (id, actor_id, actor_email, action, target, outcome, details_json, created_at)
            VALUES (?, ?, ?, 'TIER2_V2_STEP10056_RESUMED', ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                user_id,
                actor_email,
                cand_id,
                "CANDIDATE_CREATED",
                json.dumps(
                    {
                        "round_number": round_number,
                        "approval_id": approval_id,
                        "dataset_preset": dataset_preset,
                        "global_step": trainer.global_step,
                        "checkpoint_sha256": latest_sha,
                        "checkpoints_saved": len(saved_checkpoints),
                        "evidence_path": str(evidence_path),
                    }
                ),
                ts,
            ),
        )

    store.update_step(
        consumed["run_id"],
        STEP10056_STEP_KEY,
        status="COMPLETED",
        evidence={
            "round_number": round_number,
            "seed_checkpoint_sha256": expected_seed_sha,
            "candidate_checkpoint_sha256": latest_sha,
            "approval_id": approval_id,
            "evidence_path": str(evidence_path),
            "verified_improvement": verified_improvement,
        },
        output={
            "candidate_checkpoint_id": cand_id,
            "global_step": trainer.global_step,
            "checkpoints_saved": len(saved_checkpoints),
            "final_loss": last_train_stats.get("final_loss"),
        },
        finished_at=ts,
    )
    store.update_run(
        consumed["run_id"],
        status="COMPLETED",
        checkpoint_cursor={
            "round_number": round_number,
            "global_step": trainer.global_step,
            "candidate_checkpoint_id": cand_id,
            "checkpoint_path": str(latest_path),
        },
        finished_at=ts,
    )
    return {
        "ok": True,
        "status": "CANDIDATE_CREATED",
        "round_number": round_number,
        "trainer_class": type(trainer).__name__,
        "model_class": type(trainer.model).__name__,
        "architecture_invariant": arch_invariant,
        "approval_ticket_consumed": True,
        "approval_id": approval_id,
        "seed_checkpoint": {
            "path": _safe_relpath(ckpt_path),
            "sha256": expected_seed_sha,
            "start_step": start_step,
        },
        "candidate_checkpoint": {
            "id": cand_id,
            "version": next_ver,
            "path": str(latest_path),
            "sha256": latest_sha,
            "global_step": int(trainer.global_step),
            "eval_status": eval_status,
        },
        "saved_checkpoints": saved_checkpoints,
        "active_checkpoint_id": active_ckpt_id,
        "active_weights_untouched": True,
        "dataset_preset": dataset_preset,
        "lr_schedule": lr_schedule_info,
        "leak_audit": leak_audit,
        "training_stats": last_train_stats,
        "pre_evaluation": pre_eval,
        "post_evaluation": post_eval,
        "verified_improvement": verified_improvement,
        "evidence_report_path": str(evidence_path),
        "retention_evaluation": retention_eval,
    }
