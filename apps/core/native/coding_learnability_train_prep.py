"""Learnability training preparation, GPU preflight, SFT audit, and Tier-2 gate.

Supports two execution modes:
1. Preflight & readiness verification (runs anywhere, including CPU-only hosts):
   - Checks real CUDA GPU availability (CPU fallback strictly disabled).
   - Verifies persisted dataset integrity, SHA-256 manifest, AST/exec/token rules.
   - Trains ZyrquenTokenizer strictly on `train` split only and computes exact
     parameter count for d_model=128, n_layers=4, n_heads=4, d_ff=352 (<= 5M).
   - Verifies SFT target-only `-100` masking alignment & split isolation.
   - Checks Tier-2 single-use HMAC approval via WorkflowGovernance.
   - Stops before any optimizer call or checkpoint write if GPU or Tier-2 is blocked.
2. Gated Colab GPU execution (`run_gated_learnability_training`):
   - Runs all preflight checks + baseline generation before optimization.
   - Consumes the single-use Tier-2 HMAC ticket only right before optimizer launch.
   - Saves checkpoints and metrics strictly into a fresh, non-legacy output folder.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import random
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Sequence

from apps.core.native.coding_learnability_dataset import (
    DEFAULT_VOCAB_SIZE,
    MAX_TOKEN_LENGTH,
    TARGET_COUNTS,
    execute_candidates_isolated,
    validate_persisted_dataset,
)
from apps.core.native.config import MAX_V10_PARAMETERS, ZyrquenConfig
from apps.core.native.sft import (
    IGNORE_INDEX,
    SFT_FORMAT_VERSION,
    SFT_SEP,
    encode_sft_pair,
    encode_sft_prompt,
    extract_entities,
)
from apps.core.native.tokenizer import SCHEMA_V2, ZyrquenTokenizer
from apps.core.native.train import TrainConfig, lr_at
from apps.core.workflow.governance import ApprovalViolationError, WorkflowGovernance
from apps.core.workflow.store import WorkflowStore

CODING_MODEL_SPEC = {
    "d_model": 128,
    "n_layers": 4,
    "n_heads": 4,
    "d_ff": 352,
    "max_seq_len": 256,
    "tie_embeddings": True,
    "vocab_size_target": DEFAULT_VOCAB_SIZE,
}

LEGACY_FORBIDDEN_RESUME_MARKERS: tuple[str, ...] = (
    "step10000",
    "step10026",
    "step10056",
    "step11000",
    "step6600",
    "step6605",
    "step6610",
    "step4750",
    "v2_teacher_transfer",
    "checkpoint_v2",
    "zyrquen_backup",
    "backup_step",
)

DEFAULT_COLAB_DRIVE_OUTPUT_ROOT = "/content/drive/MyDrive/ZYRQUEN_LEARNABILITY_RUNS"


class LegacyResumeForbiddenError(ValueError):
    """Raised when any attempt is made to resume from legacy/old V2 checkpoints."""


class CpuTrainingForbiddenError(RuntimeError):
    """Raised when GPU preflight fails and CPU fallback is forbidden."""


@dataclass(frozen=True)
class LearnabilityTrainSpec:
    block_size: int = 256
    batch_size: int = 16
    grad_accum_steps: int = 2
    max_steps: int = 400
    warmup_steps: int = 40
    lr: float = 5e-4
    min_lr: float = 5e-5
    weight_decay: float = 0.01
    eval_interval: int = 50
    eval_batches: int = 10
    checkpoint_interval: int = 100
    log_interval: int = 10
    seed: int = 20261202
    allow_cpu_fallback: bool = False
    fresh_init_only: bool = True

    def to_train_config(self) -> TrainConfig:
        return TrainConfig(
            block_size=self.block_size,
            batch_size=self.batch_size,
            grad_accum_steps=self.grad_accum_steps,
            max_steps=self.max_steps,
            warmup_steps=self.warmup_steps,
            lr=self.lr,
            min_lr=self.min_lr,
            weight_decay=self.weight_decay,
            eval_interval=self.eval_interval,
            eval_batches=self.eval_batches,
            checkpoint_interval=self.checkpoint_interval,
            log_interval=self.log_interval,
            device="cuda",
            use_paid_gpu=True,
            max_parameters=MAX_V10_PARAMETERS,
            seed=self.seed,
        )


def assert_no_legacy_resume(resume_from: str | Path | None) -> None:
    """Reject any checkpoint resume path; only fresh initialization is allowed."""
    if resume_from is None or str(resume_from).strip() == "":
        return
    raw = str(resume_from).strip()
    lower = raw.lower()
    for marker in LEGACY_FORBIDDEN_RESUME_MARKERS:
        if marker in lower:
            raise LegacyResumeForbiddenError(
                f"Legacy checkpoint resume forbidden ({marker!r} matched in {raw!r}); "
                "fresh initialization is required."
            )
    raise LegacyResumeForbiddenError(
        f"Checkpoint resume forbidden ({raw!r}); fresh initialization is required."
    )


def run_gpu_preflight(*, allow_cpu_fallback: bool = False) -> dict[str, Any]:
    """Inspect real PyTorch + CUDA GPU availability without falling back to CPU."""
    if allow_cpu_fallback:
        raise ValueError("CPU fallback must be disabled (allow_cpu_fallback=False) for GPU training.")

    has_torch = importlib.util.find_spec("torch") is not None
    if not has_torch:
        return {
            "status": "BLOCKED_NO_GPU",
            "can_train": False,
            "cpu_fallback_disabled": True,
            "torch_installed": False,
            "torch_version": None,
            "cuda_version": None,
            "cuda_available": False,
            "device_count": 0,
            "gpu_name": None,
            "vram_total_bytes": 0,
            "vram_free_bytes": 0,
            "vram_total_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_tensor_check_passed": False,
            "reason": "PyTorch (torch) is not installed in this runtime environment.",
        }

    import torch  # type: ignore

    cuda_avail = bool(torch.cuda.is_available())
    torch_ver = getattr(torch, "__version__", None)
    cuda_ver = getattr(getattr(torch, "version", None), "cuda", None)
    if not cuda_avail:
        return {
            "status": "BLOCKED_NO_GPU",
            "can_train": False,
            "cpu_fallback_disabled": True,
            "torch_installed": True,
            "torch_version": torch_ver,
            "cuda_version": cuda_ver,
            "cuda_available": False,
            "device_count": 0,
            "gpu_name": None,
            "vram_total_bytes": 0,
            "vram_free_bytes": 0,
            "vram_total_gb": 0.0,
            "vram_free_gb": 0.0,
            "cuda_tensor_check_passed": False,
            "reason": "torch.cuda.is_available() is False and CPU fallback is disabled.",
        }

    device_count = int(torch.cuda.device_count())
    props = torch.cuda.get_device_properties(0)
    gpu_name = str(props.name)
    total_vram = int(props.total_memory)
    try:
        free_vram, _ = torch.cuda.mem_get_info(0)
        free_vram = int(free_vram)
    except Exception:
        free_vram = total_vram

    tensor_ok = False
    tensor_err: str | None = None
    try:
        probe = torch.zeros((4, 4), dtype=torch.float32, device="cuda:0")
        tensor_ok = bool((probe + 1.0).sum().item() == 16.0)
        del probe
        torch.cuda.synchronize()
    except Exception as exc:  # pragma: no cover - GPU runtime error path
        tensor_err = f"{type(exc).__name__}: {exc}"

    return {
        "status": "GPU_READY" if tensor_ok else "BLOCKED_NO_GPU",
        "can_train": tensor_ok,
        "cpu_fallback_disabled": True,
        "torch_installed": True,
        "torch_version": torch_ver,
        "cuda_version": cuda_ver,
        "cuda_available": True,
        "device_count": device_count,
        "gpu_name": gpu_name,
        "compute_capability": f"{props.major}.{props.minor}",
        "vram_total_bytes": total_vram,
        "vram_free_bytes": free_vram,
        "vram_total_gb": round(total_vram / (1024**3), 3),
        "vram_free_gb": round(free_vram / (1024**3), 3),
        "cuda_tensor_check_passed": tensor_ok,
        "reason": tensor_err,
    }


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def verify_learnability_dataset(
    dataset_dir: str | Path,
    *,
    vocab_size: int = DEFAULT_VOCAB_SIZE,
    max_seq_len: int = MAX_TOKEN_LENGTH,
) -> dict[str, Any]:
    """Verify persisted dataset integrity, SFT target-only alignment, and train-only tokenizer."""
    ds_path = Path(dataset_dir)
    if not ds_path.is_dir():
        return {
            "status": "BLOCKED_DATASET_MISSING",
            "dataset_dir": str(ds_path),
            "reason": f"Dataset directory not found: {ds_path}",
        }

    validation = validate_persisted_dataset(ds_path)
    if validation.get("status") != "PASS":
        return {
            "status": "BLOCKED_DATASET_INVALID",
            "dataset_dir": str(ds_path),
            "validation": validation,
            "reason": "Persisted dataset validation failed.",
        }

    manifest_path = ds_path / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

    splits: dict[str, list[dict[str, Any]]] = {
        "train": _load_jsonl(ds_path / "train.jsonl"),
        "val": _load_jsonl(ds_path / "val.jsonl"),
        "unseen": _load_jsonl(ds_path / "unseen.jsonl"),
    }

    for sp, expected_n in TARGET_COUNTS.items():
        if len(splits[sp]) != expected_n:
            return {
                "status": "BLOCKED_DATASET_INVALID",
                "dataset_dir": str(ds_path),
                "reason": f"Split {sp!r} count {len(splits[sp])} != expected {expected_n}.",
            }

    # Train tokenizer strictly on train split only (never val/unseen).
    train_corpus = [f"{r['input']}{SFT_SEP}{r['target']}" for r in splits["train"]]
    tokenizer = ZyrquenTokenizer.train(
        train_corpus,
        vocab_size=vocab_size,
        version="1.0.0",
        schema=SCHEMA_V2,
    )
    val_unseen_entities = {
        ent
        for sp in ("val", "unseen")
        for row in splits[sp]
        for ent in extract_entities(f"{row['input']}\n{row['target']}")
    }
    leaked_entities = tokenizer.find_entity_leakage(val_unseen_entities)
    if leaked_entities:
        return {
            "status": "BLOCKED_DATASET_LEAKAGE",
            "dataset_dir": str(ds_path),
            "reason": f"Tokenizer entity leakage detected: {leaked_entities[:5]}",
        }

    # Verify SFT alignment fix and target-only loss masking (-100 on prompt prefix).
    sft_pairs: dict[str, list[tuple[list[int], list[int]]]] = {}
    alignment_stats: dict[str, dict[str, Any]] = {}
    for sp, rows in splits.items():
        pairs: list[tuple[list[int], list[int]]] = []
        prompt_masked_ok = 0
        target_eos_ok = 0
        max_len_seen = 0
        for row in rows:
            prompt = str(row["input"])
            target = str(row["target"])
            prefix_ids = encode_sft_prompt(tokenizer, prompt, sep=SFT_SEP)
            x, y = encode_sft_pair(
                tokenizer,
                prompt,
                target,
                max_seq_len=max_seq_len,
                sep=SFT_SEP,
                ignore_index=IGNORE_INDEX,
            )
            if len(x) != len(y) or len(x) > max_seq_len:
                return {
                    "status": "BLOCKED_SFT_ALIGNMENT",
                    "reason": f"Invalid sequence length in {sp}: len(x)={len(x)}, len(y)={len(y)}",
                }
            prefix_mask_len = len(prefix_ids) - 1
            if not all(lbl == IGNORE_INDEX for lbl in y[:prefix_mask_len]):
                return {
                    "status": "BLOCKED_SFT_ALIGNMENT",
                    "reason": f"Prompt tokens not masked with -100 in {sp}",
                }
            target_labels = y[prefix_mask_len:]
            if not target_labels or any(lbl == IGNORE_INDEX for lbl in target_labels):
                return {
                    "status": "BLOCKED_SFT_ALIGNMENT",
                    "reason": f"Target tokens unexpectedly masked in {sp}",
                }
            if target_labels[-1] != tokenizer.eos_id:
                return {
                    "status": "BLOCKED_SFT_ALIGNMENT",
                    "reason": f"Final SFT label is not eos_id in {sp}",
                }
            prompt_masked_ok += 1
            target_eos_ok += 1
            max_len_seen = max(max_len_seen, len(x))
            pairs.append((x, y))
        sft_pairs[sp] = pairs
        alignment_stats[sp] = {
            "count": len(pairs),
            "max_seq_len_observed": max_len_seen,
            "prompt_prefix_masked_count": prompt_masked_ok,
            "target_eos_aligned_count": target_eos_ok,
            "target_only_loss_verified": True,
        }

    return {
        "status": "PASS",
        "dataset_dir": str(ds_path),
        "dataset_name": manifest.get("dataset"),
        "dataset_content_sha256": manifest.get("content_sha256"),
        "manifest_sha256": manifest_sha256,
        "split_counts": {k: len(v) for k, v in splits.items()},
        "split_sha256": {
            k: manifest["splits"][k]["sha256"] for k in ("train", "val", "unseen")
        },
        "tokenizer_schema": tokenizer.schema,
        "tokenizer_vocab_size": tokenizer.vocab_size,
        "tokenizer_fingerprint_sha256": tokenizer.fingerprint(),
        "sft_format_version": SFT_FORMAT_VERSION,
        "sft_alignment": alignment_stats,
        "leakage_count": validation["audit"]["acceptance"]["leakage_count"],
        "duplicate_count": validation["audit"]["acceptance"]["duplicate_count"],
        "missing_support_files": validation["audit"]["acceptance"]["missing_support_files"],
        "ast_validation_failures": validation["audit"]["acceptance"]["ast_validation_failures"],
        "token_limit_failures": validation["audit"]["acceptance"]["token_limit_failures"],
        "exec_failures": validation["exec_failures"],
        "_tokenizer": tokenizer,
        "_splits": splits,
        "_sft_pairs": sft_pairs,
    }


def prepare_coding_model_config(
    vocab_size: int,
    *,
    resume_from: str | Path | None = None,
    max_parameters: int = MAX_V10_PARAMETERS,
) -> dict[str, Any]:
    """Build ZyrquenConfig (d_model=128, 4 layers, 4 heads, d_ff=352) & verify param budget."""
    assert_no_legacy_resume(resume_from)
    cfg = ZyrquenConfig(
        vocab_size=int(vocab_size),
        max_seq_len=int(CODING_MODEL_SPEC["max_seq_len"]),
        n_layers=int(CODING_MODEL_SPEC["n_layers"]),
        n_heads=int(CODING_MODEL_SPEC["n_heads"]),
        d_model=int(CODING_MODEL_SPEC["d_model"]),
        d_ff=int(CODING_MODEL_SPEC["d_ff"]),
        tie_embeddings=bool(CODING_MODEL_SPEC["tie_embeddings"]),
    )
    estimated_params = cfg.validate_parameter_budget(max_parameters=max_parameters)

    actual_torch_params: int | None = None
    if importlib.util.find_spec("torch") is not None:
        from apps.core.native.model import ZyrquenModel

        model = ZyrquenModel(cfg)
        actual_torch_params = int(model.num_parameters())
        if actual_torch_params > max_parameters:
            raise ValueError(
                f"Actual PyTorch parameter count {actual_torch_params} exceeds {max_parameters}"
            )

    return {
        "model_config": cfg.to_dict(),
        "estimated_num_parameters": estimated_params,
        "actual_torch_parameters": actual_torch_params,
        "max_parameters_limit": max_parameters,
        "within_5m_budget": estimated_params <= max_parameters,
        "fresh_init_only": True,
        "legacy_resume_blocked": True,
    }


def verify_tier2_governance_gate(
    *,
    db_path: str | Path | None = None,
    approval_id: str | None = None,
    run_id: str | None = None,
    step_key: str = "learnability_gpu_train",
    expected_action_type: str = "training.execute",
    expected_scope: str = "learnability:missing_return_v1",
    approval_secret: str | None = None,
    consume: bool = False,
) -> dict[str, Any]:
    """Verify real Tier-2 single-use HMAC ticket via WorkflowGovernance (no self-approval/bypass)."""
    clean_approval_id = str(approval_id or os.getenv("ZYRQUEN_TIER2_APPROVAL_ID") or "").strip()
    clean_secret = (
        approval_secret
        if approval_secret is not None
        else os.getenv("ZYRQUEN_APPROVAL_SECRET")
    )
    clean_secret = (clean_secret or "").strip()

    if not clean_approval_id or not clean_secret or db_path is None:
        missing = []
        if not clean_approval_id:
            missing.append("approval_id")
        if not clean_secret:
            missing.append("approval_secret")
        if db_path is None:
            missing.append("workflow_db_path")
        return {
            "status": "BLOCKED_TIER2",
            "approved": False,
            "consumed": False,
            "can_start_optimizer": False,
            "action_type": expected_action_type,
            "scope": expected_scope,
            "run_id": run_id,
            "step_key": step_key,
            "reason": f"Missing required Tier-2 HMAC credentials: {', '.join(missing)}",
        }

    store = WorkflowStore(db_path)
    gov = WorkflowGovernance(store, approval_secret=clean_secret)
    try:
        raw_record = store.get_approval(clean_approval_id)
        if raw_record is not None:
            req_by = str(raw_record.get("requested_by_user_id") or "").strip()
            app_by = str(raw_record.get("approved_by_user_id") or "").strip()
            if req_by and app_by and req_by == app_by:
                raise ApprovalViolationError(
                    f"Self-approval rejected: requester and approver are both {app_by!r}."
                )
            if not app_by:
                raise ApprovalViolationError("Authenticated admin approver_user_id is missing.")

        if consume:
            ticket = gov.verify_and_consume_by_id(
                clean_approval_id,
                expected_action_type=expected_action_type,
                expected_scope=expected_scope,
                expected_run_id=run_id,
                expected_step_key=step_key,
            )
        else:
            ticket = gov.verify_approval_readonly(
                clean_approval_id,
                expected_action_type=expected_action_type,
                expected_scope=expected_scope,
                expected_run_id=run_id,
                expected_step_key=step_key,
            )
            if ticket.get("consumed_at"):
                raise ApprovalViolationError(
                    f"Approval {clean_approval_id} was already consumed at {ticket['consumed_at']}."
                )

        return {
            "status": "TIER2_APPROVED" if not consume else "TIER2_CONSUMED",
            "approved": True,
            "consumed": bool(consume),
            "can_start_optimizer": True,
            "approval_id": ticket["id"],
            "run_id": ticket["run_id"],
            "step_key": ticket["step_key"],
            "action_type": ticket["action_type"],
            "scope": ticket["scope"],
            "approved_by_user_id": ticket.get("approved_by_user_id"),
            "expires_at": ticket.get("expires_at"),
            "consumed_at": ticket.get("consumed_at"),
        }
    except ApprovalViolationError as exc:
        return {
            "status": "BLOCKED_TIER2",
            "approved": False,
            "consumed": False,
            "can_start_optimizer": False,
            "approval_id": clean_approval_id,
            "action_type": expected_action_type,
            "scope": expected_scope,
            "run_id": run_id,
            "step_key": step_key,
            "reason": str(exc),
        }


def prepare_colab_output_plan(
    run_id: str,
    *,
    output_root: str | Path = DEFAULT_COLAB_DRIVE_OUTPUT_ROOT,
) -> dict[str, Any]:
    """Build fresh non-overwriting output layout for Google Drive / Colab GPU training."""
    root = Path(output_root)
    lower_root = str(root).lower()
    for marker in LEGACY_FORBIDDEN_RESUME_MARKERS:
        if marker in lower_root:
            raise LegacyResumeForbiddenError(
                f"Output directory {str(root)!r} overlaps protected legacy path marker {marker!r}."
            )
    run_dir = root / run_id
    return {
        "output_root": str(root),
        "run_output_dir": str(run_dir),
        "checkpoints_dir": str(run_dir / "checkpoints"),
        "metrics_log_path": str(run_dir / "training_metrics.jsonl"),
        "baseline_eval_path": str(run_dir / "baseline_eval.json"),
        "final_eval_path": str(run_dir / "final_eval.json"),
        "overwrite_existing_checkpoints": False,
        "tracked_metrics": [
            "step",
            "train_loss",
            "val_loss",
            "grad_norm",
            "param_delta_l2",
            "learning_rate",
            "exact_match",
            "functional_pass_rate",
            "output_diversity",
        ],
    }


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z0-9_]*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    return cleaned.strip()


def evaluate_coding_generations(
    rows: Sequence[dict[str, Any]],
    predictions: Sequence[str],
    *,
    timeout_s: float = 2.0,
) -> dict[str, Any]:
    """Measure exact_match, isolated functional_pass_rate, and output_diversity."""
    if len(rows) != len(predictions):
        raise ValueError("rows and predictions lengths must match")
    n = len(rows)
    if n == 0:
        return {
            "count": 0,
            "exact_match": 0.0,
            "functional_pass_rate": 0.0,
            "output_diversity": 0.0,
            "non_empty_rate": 0.0,
        }

    exact = 0
    func_pass = 0
    non_empty = 0
    unique_outputs: set[str] = set()
    batch_items: list[dict[str, Any]] = []
    for idx, (row, pred) in enumerate(zip(rows, predictions)):
        pred_clean = _strip_code_fences(pred)
        gold_clean = str(row["fixed_code"]).strip()
        if pred_clean:
            non_empty += 1
            unique_outputs.add(pred_clean)
            batch_items.append(
                {
                    "id": f"eval_{idx}",
                    "buggy_code": str(row.get("buggy_code") or pred_clean),
                    "fixed_code": pred_clean,
                    "test_code": str(row["test_code"]),
                    "support_files": dict(row.get("support_files") or {}),
                }
            )
        if pred_clean == gold_clean:
            exact += 1

    exec_results = (
        execute_candidates_isolated(batch_items, subprocess_timeout_sec=max(10, int(timeout_s * 15)))
        if batch_items
        else {}
    )
    func_pass = sum(1 for item in exec_results.values() if item.get("fixed", {}).get("passed"))

    return {
        "count": n,
        "exact_match": round(exact / n, 6),
        "functional_pass_rate": round(func_pass / n, 6),
        "output_diversity": round(len(unique_outputs) / n, 6),
        "unique_outputs": len(unique_outputs),
        "non_empty_rate": round(non_empty / n, 6),
    }


def run_learnability_readiness(
    *,
    dataset_dir: str | Path,
    run_id: str = "learnability_missing_return_v1_run",
    workflow_db_path: str | Path | None = None,
    approval_id: str | None = None,
    approval_secret: str | None = None,
    output_root: str | Path = DEFAULT_COLAB_DRIVE_OUTPUT_ROOT,
    resume_from: str | Path | None = None,
    train_spec: LearnabilityTrainSpec | None = None,
) -> dict[str, Any]:
    """Run full preflight & readiness without calling optimizer or modifying checkpoints."""
    assert_no_legacy_resume(resume_from)
    spec = train_spec or LearnabilityTrainSpec()
    train_cfg = spec.to_train_config()

    gpu_report = run_gpu_preflight(allow_cpu_fallback=spec.allow_cpu_fallback)
    ds_raw = verify_learnability_dataset(
        dataset_dir,
        vocab_size=DEFAULT_VOCAB_SIZE,
        max_seq_len=MAX_TOKEN_LENGTH,
    )

    if ds_raw.get("status") != "PASS":
        model_report = prepare_coding_model_config(DEFAULT_VOCAB_SIZE, resume_from=resume_from)
        ds_report = ds_raw
    else:
        tokenizer = ds_raw.pop("_tokenizer")
        ds_raw.pop("_splits", None)
        ds_raw.pop("_sft_pairs", None)
        ds_report = ds_raw
        model_report = prepare_coding_model_config(
            tokenizer.vocab_size,
            resume_from=resume_from,
        )

    gate_report = verify_tier2_governance_gate(
        db_path=workflow_db_path,
        approval_id=approval_id,
        run_id=run_id,
        approval_secret=approval_secret,
        consume=False,
    )
    output_plan = prepare_colab_output_plan(run_id, output_root=output_root)

    if gpu_report["status"] != "GPU_READY":
        overall_status = "BLOCKED_NO_GPU"
    elif ds_report.get("status") != "PASS":
        overall_status = str(ds_report.get("status"))
    elif not gate_report["approved"]:
        overall_status = "BLOCKED_TIER2"
    else:
        overall_status = "READY_FOR_GATED_GPU_TRAINING"

    return {
        "checked_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "overall_status": overall_status,
        "optimizer_started": False,
        "checkpoint_written": False,
        "gpu_preflight": gpu_report,
        "dataset_verification": ds_report,
        "model_preparation": model_report,
        "training_config": train_cfg.to_dict(),
        "governance_gate": gate_report,
        "output_plan": output_plan,
    }


def _generate_split_predictions(
    torch_mod: Any,
    model: Any,
    tokenizer: ZyrquenTokenizer,
    rows: Sequence[dict[str, Any]],
    *,
    device: str,
    max_new_tokens: int = 96,
) -> list[str]:
    model.eval()
    preds: list[str] = []
    eos_id = int(tokenizer.eos_id)
    with torch_mod.no_grad():
        for row in rows:
            prompt_ids = encode_sft_prompt(tokenizer, str(row["input"]), sep=SFT_SEP)
            max_prompt = max(1, model.cfg.max_seq_len - max_new_tokens)
            prompt_ids = prompt_ids[-max_prompt:]
            inp = torch_mod.tensor([prompt_ids], dtype=torch_mod.long, device=device)
            out_ids = model.generate(inp, max_new_tokens=max_new_tokens, temperature=0.0)
            gen_tokens = out_ids[0, len(prompt_ids) :].tolist()
            if eos_id in gen_tokens:
                gen_tokens = gen_tokens[: gen_tokens.index(eos_id)]
            preds.append(tokenizer.decode(gen_tokens))
    return preds


def run_gated_learnability_training(
    *,
    dataset_dir: str | Path,
    run_id: str,
    workflow_db_path: str | Path,
    approval_id: str,
    approval_secret: str,
    output_root: str | Path = DEFAULT_COLAB_DRIVE_OUTPUT_ROOT,
    resume_from: str | Path | None = None,
    train_spec: LearnabilityTrainSpec | None = None,
    baseline_eval_limit: int = 50,
) -> dict[str, Any]:
    """Execute Colab GPU learnability training ONLY after GPU + Dataset + Tier-2 HMAC pass."""
    assert_no_legacy_resume(resume_from)
    spec = train_spec or LearnabilityTrainSpec()
    train_cfg = spec.to_train_config()

    gpu_report = run_gpu_preflight(allow_cpu_fallback=spec.allow_cpu_fallback)
    if not gpu_report["can_train"]:
        return {
            "overall_status": "BLOCKED_NO_GPU",
            "optimizer_started": False,
            "gpu_preflight": gpu_report,
        }

    ds_raw = verify_learnability_dataset(dataset_dir)
    if ds_raw.get("status") != "PASS":
        return {
            "overall_status": str(ds_raw.get("status")),
            "optimizer_started": False,
            "gpu_preflight": gpu_report,
            "dataset_verification": ds_raw,
        }

    tokenizer: ZyrquenTokenizer = ds_raw.pop("_tokenizer")
    splits: dict[str, list[dict[str, Any]]] = ds_raw.pop("_splits")
    sft_pairs: dict[str, list[tuple[list[int], list[int]]]] = ds_raw.pop("_sft_pairs")

    model_report = prepare_coding_model_config(tokenizer.vocab_size, resume_from=resume_from)
    output_plan = prepare_colab_output_plan(run_id, output_root=output_root)

    # First check read-only before consuming single-use HMAC ticket.
    gate_precheck = verify_tier2_governance_gate(
        db_path=workflow_db_path,
        approval_id=approval_id,
        run_id=run_id,
        approval_secret=approval_secret,
        consume=False,
    )
    if not gate_precheck["approved"]:
        return {
            "overall_status": "BLOCKED_TIER2",
            "optimizer_started": False,
            "gpu_preflight": gpu_report,
            "dataset_verification": ds_raw,
            "model_preparation": model_report,
            "governance_gate": gate_precheck,
            "output_plan": output_plan,
        }

    import torch  # type: ignore
    from apps.core.native.model import ZyrquenModel
    from apps.core.native.train import _sample_sft_batch
    from apps.core.training_infrastructure.recovery.checkpoint_recovery import CheckpointManager

    torch.manual_seed(train_cfg.seed)
    torch.cuda.manual_seed_all(train_cfg.seed)
    rng = random.Random(train_cfg.seed)

    cfg = ZyrquenConfig.from_dict(model_report["model_config"])
    model = ZyrquenModel(cfg).to("cuda")

    # Baseline evaluation before any optimizer step.
    val_subset = splits["val"][:baseline_eval_limit]
    unseen_subset = splits["unseen"][:baseline_eval_limit]
    baseline_val_preds = _generate_split_predictions(
        torch, model, tokenizer, val_subset, device="cuda"
    )
    baseline_unseen_preds = _generate_split_predictions(
        torch, model, tokenizer, unseen_subset, device="cuda"
    )
    baseline_metrics = {
        "val": evaluate_coding_generations(val_subset, baseline_val_preds),
        "unseen": evaluate_coding_generations(unseen_subset, baseline_unseen_preds),
    }

    # Consume single-use Tier-2 HMAC immediately before optimizer initialization.
    gate_consumed = verify_tier2_governance_gate(
        db_path=workflow_db_path,
        approval_id=approval_id,
        run_id=run_id,
        approval_secret=approval_secret,
        consume=True,
    )
    if not gate_consumed["approved"]:
        return {
            "overall_status": "BLOCKED_TIER2",
            "optimizer_started": False,
            "baseline_metrics": baseline_metrics,
            "governance_gate": gate_consumed,
        }

    run_dir = Path(output_plan["run_output_dir"])
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / "baseline_eval.json").write_text(
        json.dumps(baseline_metrics, indent=2), encoding="utf-8"
    )
    checkpoints = CheckpointManager(Path(output_plan["checkpoints_dir"]))
    log_path = Path(output_plan["metrics_log_path"])

    init_vec = torch.cat([p.detach().float().view(-1).cpu() for p in model.parameters()])
    optimizer = torch.optim.AdamW(
        model.parameters(), lr=lr_at(0, train_cfg), weight_decay=train_cfg.weight_decay
    )

    train_pairs = sft_pairs["train"]
    val_pairs = sft_pairs["val"]
    best_val_loss = float("inf")
    stopped_reason: str | None = None

    def _eval_sft_val_loss() -> float:
        was_training = model.training
        model.eval()
        losses: list[float] = []
        with torch.no_grad():
            for _ in range(max(1, int(train_cfg.eval_batches))):
                vx, vy = _sample_sft_batch(
                    val_pairs, train_cfg.batch_size, train_cfg.block_size, tokenizer.pad_id, rng
                )
                vx_t = torch.tensor(vx, dtype=torch.long, device="cuda")
                vy_t = torch.tensor(vy, dtype=torch.long, device="cuda")
                _, vloss = model(vx_t, vy_t)
                losses.append(float(vloss.item()))
        if was_training:
            model.train()
        return sum(losses) / max(1, len(losses))

    for step in range(1, train_cfg.max_steps + 1):
        model.train()
        cur_lr = lr_at(step - 1, train_cfg)
        for grp in optimizer.param_groups:
            grp["lr"] = cur_lr
        optimizer.zero_grad(set_to_none=True)
        total_loss = 0.0
        for _ in range(train_cfg.grad_accum_steps):
            xb, yb = _sample_sft_batch(
                train_pairs, train_cfg.batch_size, train_cfg.block_size, tokenizer.pad_id, rng
            )
            x_t = torch.tensor(xb, dtype=torch.long, device="cuda")
            y_t = torch.tensor(yb, dtype=torch.long, device="cuda")
            _, loss = model(x_t, y_t)
            loss_val = float(loss.item())
            if train_cfg.grad_accum_steps > 1:
                loss = loss / float(train_cfg.grad_accum_steps)
            loss.backward()
            total_loss += loss_val / float(train_cfg.grad_accum_steps)

        if not math.isfinite(total_loss):
            stopped_reason = "loss_diverged"
            break

        grad_norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0).item())
        optimizer.step()

        cur_vec = torch.cat([p.detach().float().view(-1).cpu() for p in model.parameters()])
        param_delta_l2 = float(torch.norm(cur_vec - init_vec).item())

        val_loss: float | None = None
        if step % train_cfg.eval_interval == 0 or step == train_cfg.max_steps:
            val_loss = _eval_sft_val_loss()
            if val_loss < best_val_loss:
                best_val_loss = val_loss
                checkpoints.save(
                    step,
                    {
                        "step": step,
                        "model": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                        "optimizer": optimizer.state_dict(),
                        "model_config": cfg.to_dict(),
                        "config": train_cfg.to_dict(),
                        "tokenizer_sha256": ds_raw["tokenizer_fingerprint_sha256"],
                        "dataset_content_sha256": ds_raw["dataset_content_sha256"],
                        "val_loss": val_loss,
                    },
                )

        if step % train_cfg.log_interval == 0 or step == train_cfg.max_steps:
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(
                    json.dumps(
                        {
                            "step": step,
                            "train_loss": round(total_loss, 6),
                            "val_loss": round(val_loss, 6) if val_loss is not None else None,
                            "grad_norm": round(grad_norm, 6),
                            "param_delta_l2": round(param_delta_l2, 6),
                            "learning_rate": cur_lr,
                        }
                    )
                    + "\n"
                )

    final_val_preds = _generate_split_predictions(
        torch, model, tokenizer, val_subset, device="cuda"
    )
    final_unseen_preds = _generate_split_predictions(
        torch, model, tokenizer, unseen_subset, device="cuda"
    )
    final_metrics = {
        "val": evaluate_coding_generations(val_subset, final_val_preds),
        "unseen": evaluate_coding_generations(unseen_subset, final_unseen_preds),
    }
    (run_dir / "final_eval.json").write_text(
        json.dumps(final_metrics, indent=2), encoding="utf-8"
    )

    return {
        "overall_status": "COMPLETED" if stopped_reason is None else stopped_reason,
        "optimizer_started": True,
        "gpu_preflight": gpu_report,
        "dataset_verification": ds_raw,
        "model_preparation": model_report,
        "governance_gate": gate_consumed,
        "output_plan": output_plan,
        "baseline_metrics": baseline_metrics,
        "final_metrics": final_metrics,
        "best_val_loss": best_val_loss,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="ZYRQUEN Coding Learnability Training Preflight & Readiness Check"
    )
    parser.add_argument(
        "--dataset-dir",
        default="data/coding_learnability_v1",
        help="Verified learnability dataset directory",
    )
    parser.add_argument("--run-id", default="learnability_missing_return_v1_run")
    parser.add_argument("--workflow-db", default=None)
    parser.add_argument("--approval-id", default=None)
    parser.add_argument("--output-root", default=DEFAULT_COLAB_DRIVE_OUTPUT_ROOT)
    parser.add_argument("--resume-from", default=None)
    args = parser.parse_args(list(argv) if argv is not None else None)

    report = run_learnability_readiness(
        dataset_dir=args.dataset_dir,
        run_id=args.run_id,
        workflow_db_path=args.workflow_db,
        approval_id=args.approval_id,
        output_root=args.output_root,
        resume_from=args.resume_from,
    )
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
