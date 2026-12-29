"""Reproducible, hardware-gated training runner for background Native Model development."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from checkpoint_manager import save_checkpoint, verify_checkpoint
from dataset_validator import validate_dataset_file
from evidence_manager import canonical_json, detect_runtime, sha256_bytes, utc_now, write_and_verify_json


def load_config(config_path: Path) -> tuple[dict[str, Any], str]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise ValueError("CONFIG_MUST_BE_OBJECT")
    if config.get("background_only") is not True or config.get("production_integration") is not False:
        raise ValueError("CONFIG_MUST_BE_BACKGROUND_ONLY_AND_NON_PRODUCTION")
    config_sha = sha256_bytes(canonical_json(config).encode("utf-8"))
    return config, config_sha


def resolve_precision(requested: str, runtime: dict[str, Any]) -> str:
    req = requested.strip().lower()
    if req in ("auto", "bf16_if_supported"):
        if runtime.get("cuda_available") and runtime.get("bf16_supported"):
            return "bf16"
        if runtime.get("cuda_available") and runtime.get("fp16_supported"):
            return "fp16"
        return "fp32"
    if req == "bf16" and not (runtime.get("cuda_available") and runtime.get("bf16_supported")):
        return "blocked:bf16_not_supported"
    if req == "fp16" and not (runtime.get("cuda_available") and runtime.get("fp16_supported")):
        return "blocked:fp16_not_supported"
    return req


def compute_cosine_lr(step: int, *, base_lr: float, min_lr: float, warmup_steps: int, max_steps: int) -> float:
    if max_steps <= 0:
        return min_lr
    if warmup_steps > 0 and step < warmup_steps:
        return base_lr * float(step + 1) / float(warmup_steps)
    progress = min(1.0, max(0.0, float(step - warmup_steps) / float(max(1, max_steps - warmup_steps))))
    cosine = 0.5 * (1.0 + math.cos(math.pi * progress))
    return min_lr + (base_lr - min_lr) * cosine


def check_training_readiness(
    config_path: Path,
    *,
    dataset_path: Path | None = None,
    resume_checkpoint: Path | None = None,
    require_gpu: bool = True,
    runtime_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    config, config_sha = load_config(config_path)
    runtime = runtime_override if runtime_override is not None else detect_runtime()
    training_cfg = config.get("training") or {}
    blockers: list[str] = []

    precision = resolve_precision(str(training_cfg.get("precision", "auto")), runtime)
    if precision.startswith("blocked:"):
        blockers.append(precision)

    packages = runtime.get("packages") or {}
    if not packages.get("torch"):
        blockers.append("MISSING_PACKAGE:torch")
    if require_gpu and not runtime.get("cuda_available"):
        blockers.append("GPU_CUDA_UNAVAILABLE")

    dataset_check: dict[str, Any] | None = None
    if dataset_path is None:
        blockers.append("VERIFIED_DATASET_NOT_PROVIDED")
    else:
        dataset_check = validate_dataset_file(dataset_path)
        if dataset_check.get("status") != "PASS":
            blockers.append("DATASET_VALIDATION_FAILED")

    ckpt_check: dict[str, Any] | None = None
    if resume_checkpoint is not None:
        ckpt_check = verify_checkpoint(resume_checkpoint, expected_config=config)
        if ckpt_check.get("status") != "PASS":
            blockers.append("RESUME_CHECKPOINT_INCOMPATIBLE_OR_CORRUPT")

    micro = int(training_cfg.get("micro_batch_size", 1))
    grad_accum = int(training_cfg.get("gradient_accumulation_steps", 1))
    status = "PREPARED" if not blockers else "BLOCKED"
    return {
        "status": status,
        "timestamp": utc_now(),
        "model_id": config.get("model_id"),
        "compatibility_family": config.get("compatibility_family"),
        "config_path": str(config_path),
        "config_sha256": config_sha,
        "seed": int(training_cfg.get("seed", 42)),
        "effective_batch_size": micro * grad_accum,
        "resolved_precision": precision,
        "gpu_training_executed": False,
        "runtime": runtime,
        "dataset_check": dataset_check,
        "resume_checkpoint_check": {k: v for k, v in ckpt_check.items() if k != "metadata"} if ckpt_check else None,
        "blockers": blockers,
    }


def run_cpu_contract_dry_run(
    config_path: Path,
    *,
    dataset_path: Path,
    output_dir: Path,
    steps: int = 2,
    resume_checkpoint: Path | None = None,
) -> dict[str, Any]:
    """Verify config hashing, scheduler/optimizer state serialization, resume contract, and logging on CPU.

    NOTE: Does NOT train neural weights and emits NO fabricated loss curves.
    """
    config, config_sha = load_config(config_path)
    dataset_check = validate_dataset_file(dataset_path)
    if dataset_check.get("status") != "PASS":
        return {
            "status": "BLOCKED",
            "mode": "cpu_contract_dry_run",
            "gpu_training_executed": False,
            "blockers": ["DATASET_VALIDATION_FAILED"],
            "dataset_check": dataset_check,
        }

    start_step = 0
    if resume_checkpoint is not None:
        ckpt = verify_checkpoint(resume_checkpoint, expected_config=config)
        if ckpt.get("status") != "PASS":
            return {
                "status": "BLOCKED",
                "mode": "cpu_contract_dry_run",
                "gpu_training_executed": False,
                "blockers": ["RESUME_CHECKPOINT_INCOMPATIBLE_OR_CORRUPT"],
                "errors": ckpt.get("errors", []),
            }
        start_step = int(ckpt.get("step") or 0)

    training_cfg = config.get("training") or {}
    base_lr = float(training_cfg.get("learning_rate", 1e-4))
    min_lr = float(training_cfg.get("min_learning_rate", 1e-5))
    warmup_steps = int(training_cfg.get("warmup_steps", 0))
    max_steps = int(training_cfg.get("max_steps", 1))
    runtime = detect_runtime()
    precision = resolve_precision(str(training_cfg.get("precision", "auto")), runtime)

    output_dir.mkdir(parents=True, exist_ok=True)
    log_path = output_dir / "contract_events.jsonl"
    events: list[dict[str, Any]] = []
    for offset in range(steps):
        current_step = start_step + offset + 1
        lr = compute_cosine_lr(current_step, base_lr=base_lr, min_lr=min_lr, warmup_steps=warmup_steps, max_steps=max_steps)
        event = {
            "timestamp": utc_now(),
            "step": current_step,
            "learning_rate": lr,
            "precision": precision,
            "is_real_training": False,
            "train_loss": None,
            "val_loss": None,
        }
        events.append(event)

    with log_path.open("a", encoding="utf-8") as handle:
        for ev in events:
            handle.write(json.dumps(ev, sort_keys=True) + "\n")

    final_step = start_step + steps
    ckpt_dir = output_dir / "checkpoints"
    ckpt_info = save_checkpoint(
        ckpt_dir,
        f"contract_step_{final_step:06d}",
        config=config,
        step=final_step,
        weights_bytes=f"CONTRACT_ONLY_NO_TRAINED_WEIGHTS:{config_sha}:{final_step}".encode("utf-8"),
        optimizer_state={"optimizer": training_cfg.get("optimizer"), "step": final_step, "is_real_training": False},
        scheduler_state={"scheduler": training_cfg.get("lr_scheduler"), "step": final_step, "lr": events[-1]["learning_rate"] if events else base_lr},
        metrics={"is_real_training": False},
    )

    summary = {
        "status": "PREPARED",
        "mode": "cpu_contract_dry_run",
        "timestamp": utc_now(),
        "model_id": config.get("model_id"),
        "config_sha256": config_sha,
        "resumed_from_step": start_step,
        "final_step": final_step,
        "precision": precision,
        "gpu_training_executed": False,
        "is_real_training": False,
        "log_path": str(log_path),
        "checkpoint": {k: v for k, v in ckpt_info.items() if k != "metadata"},
    }
    write_and_verify_json(output_dir / "contract_summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Hardware-gated ZYRQUEN training runner")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=False)
    parser.add_argument("--resume", type=Path, required=False)
    parser.add_argument("--output-dir", type=Path, required=False)
    parser.add_argument("--dry-run-contract", action="store_true", help="Run CPU contract check only (no model training)")
    parser.add_argument("--steps", type=int, default=2)
    args = parser.parse_args()

    if args.dry_run_contract:
        if not args.dataset or not args.output_dir:
            parser.error("--dry-run-contract requires --dataset and --output-dir")
        result = run_cpu_contract_dry_run(
            args.config,
            dataset_path=args.dataset,
            output_dir=args.output_dir,
            steps=args.steps,
            resume_checkpoint=args.resume,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "PREPARED" else 1

    readiness = check_training_readiness(args.config, dataset_path=args.dataset, resume_checkpoint=args.resume)
    if args.output_dir:
        write_and_verify_json(args.output_dir / "training_readiness_check.json", readiness)
    print(json.dumps(readiness, ensure_ascii=False, indent=2))
    return 0 if readiness["status"] == "PREPARED" else 2


if __name__ == "__main__":
    raise SystemExit(main())
