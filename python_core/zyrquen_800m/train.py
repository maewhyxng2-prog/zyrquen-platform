"""Gated, independent trainer for ZYRQUEN 800M repair windows.

This runner never imports Native V2 checkpoints. It trains only from UTF-8 byte
repair pairs, masks prompt tokens from causal loss, requires the Tier-2
training.execute approval bound to the exact train.jsonl SHA, and requires CUDA.
It intentionally does not claim unseen/generalization evaluation: provide a
separately audited unseen split in a later evaluation workflow.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
from pathlib import Path

import torch
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_core.training_gate import gate_or_block, sha256_file
from python_core.zyrquen_800m.model import Zyrquen800M, Zyrquen800MConfig


PAD_ID = 256
EOS_ID = 257
IGNORE_ID = -100


def read_jsonl(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        raise ValueError(f"Empty dataset: {path}")
    return rows


def encode_pair(row: dict, max_seq_len: int, device: torch.device):
    prompt = row.get("input")
    target = row.get("target")
    if not isinstance(prompt, str) or not isinstance(target, str) or not target:
        raise ValueError(f"Invalid input/target pair: {row.get('task_id')}")
    p = list(prompt.encode("utf-8"))
    t = list(target.encode("utf-8"))
    ids = p + t + [EOS_ID]
    if len(ids) > max_seq_len:
        raise ValueError(f"Refusing truncation: {row.get('task_id')} has {len(ids)} tokens")
    x = torch.tensor(ids[:-1], dtype=torch.long, device=device).unsqueeze(0)
    labels = torch.tensor(ids[1:], dtype=torch.long, device=device)
    labels[: max(0, len(p) - 1)] = IGNORE_ID
    return x, labels.unsqueeze(0)


def parameter_sha256(model: torch.nn.Module) -> str:
    h = hashlib.sha256()
    for name, tensor in sorted(model.state_dict().items()):
        h.update(name.encode("utf-8"))
        h.update(tensor.detach().cpu().contiguous().numpy().tobytes())
    return h.hexdigest()


def run_epoch(
    model, rows, optimizer, device, max_seq_len, train: bool, scaler=None,
    grad_accum_steps: int = 1,
):
    """Run one epoch with bounded micro-batches and fewer optimizer updates.

    Loss is averaged per example inside each accumulation window. CUDA uses
    FP16 autocast + GradScaler; CPU is supported only for small unit tests.
    """
    if grad_accum_steps < 1:
        raise ValueError("grad_accum_steps must be >= 1")
    if train and optimizer is None:
        raise ValueError("optimizer is required for training")
    model.train(train)
    losses = []
    optimizer_updates = 0
    context = torch.enable_grad() if train else torch.no_grad()
    autocast_enabled = device.type == "cuda"
    if train:
        optimizer.zero_grad(set_to_none=True)
    with context:
        for index, row in enumerate(rows):
            x, labels = encode_pair(row, max_seq_len, device)
            group_start = (index // grad_accum_steps) * grad_accum_steps
            group_size = min(grad_accum_steps, len(rows) - group_start)
            with torch.autocast(
                device_type=device.type, dtype=torch.float16, enabled=autocast_enabled
            ):
                logits = model(x)
                loss = F.cross_entropy(
                    logits.float().reshape(-1, logits.size(-1)),
                    labels.reshape(-1),
                    ignore_index=IGNORE_ID,
                )
            if not torch.isfinite(loss):
                raise FloatingPointError("Non-finite loss; aborting without claiming a successful run")
            losses.append(loss.detach().float())
            if train:
                scaled_loss = loss / group_size
                if scaler is not None:
                    scaler.scale(scaled_loss).backward()
                else:
                    scaled_loss.backward()
                at_boundary = ((index + 1) % grad_accum_steps == 0) or (index + 1 == len(rows))
                if at_boundary:
                    if scaler is not None:
                        scaler.unscale_(optimizer)
                    torch.nn.utils.clip_grad_norm_(
                        model.parameters(), 1.0, error_if_nonfinite=True
                    )
                    if scaler is not None:
                        scaler.step(optimizer)
                        scaler.update()
                    else:
                        optimizer.step()
                    optimizer_updates += 1
                    optimizer.zero_grad(set_to_none=True)
    if not losses:
        raise ValueError("Cannot run an epoch with zero examples")
    return {
        "loss": float(torch.stack(losses).mean().cpu()),
        "optimizer_updates": optimizer_updates,
    }



def preflight_backward(model, row, device, max_seq_len: int) -> float:
    """Exercise one real batch forward/backward before consuming approval.

    This allocates gradients and runs the same autocast path as training, but
    never calls optimizer.step() and therefore never changes model weights.
    """
    model.train()
    x, labels = encode_pair(row, max_seq_len, device)
    with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=True):
        logits = model(x)
        loss = F.cross_entropy(
            logits.float().reshape(-1, logits.size(-1)),
            labels.reshape(-1),
            ignore_index=IGNORE_ID,
        )
    if not torch.isfinite(loss):
        raise FloatingPointError("PREFLIGHT_FAILED: non-finite loss")
    loss.backward()
    grad_norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
    model.zero_grad(set_to_none=True)
    del x, labels, logits, loss, grad_norm
    torch.cuda.synchronize()
    torch.cuda.empty_cache()
    return 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", required=True)
    ap.add_argument("--resume-checkpoint", required=True, help="Existing ZYRQUEN 800M checkpoint; never starts from random weights.")
    ap.add_argument("--validation", required=True)
    ap.add_argument("--approval-id", required=True)
    ap.add_argument("--approval-db", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--max-train-examples", type=int, default=0, help="Optional deterministic pilot cap; 0 uses the full train split.")
    ap.add_argument("--grad-accum-steps", type=int, default=8, help="Number of one-example micro-batches per optimizer update.")
    ap.add_argument("--max-seq-len", type=int, default=2048)
    ap.add_argument("--learning-rate", type=float, default=1e-5)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    train_path = Path(args.train).resolve()
    val_path = Path(args.validation).resolve()
    out_dir = Path(args.output_dir).resolve()
    if not train_path.is_file() or not val_path.is_file():
        raise FileNotFoundError("Train and validation JSONL files are required")
    existing_checkpoint_dir = out_dir / "checkpoints"
    if existing_checkpoint_dir.exists() and any(existing_checkpoint_dir.iterdir()):
        raise FileExistsError(
            "Refusing to overwrite existing recovery snapshots; use a fresh output-dir."
        )
    if args.epochs < 1 or args.max_seq_len < 2 or args.max_seq_len > 2048 or args.max_train_examples < 0 or args.grad_accum_steps < 1:
        raise ValueError("Invalid epochs, max_seq_len, or max_train_examples")
    if not torch.cuda.is_available():
        raise RuntimeError("BLOCKED: CUDA GPU is required; CPU fallback is disabled")

    resume_path = Path(args.resume_checkpoint).resolve()
    if not resume_path.is_file():
        raise FileNotFoundError(f"Required resume checkpoint not found: {resume_path}")
    base_checkpoint_sha = sha256_file(resume_path)
    base = torch.load(resume_path, map_location="cpu", weights_only=False)
    if base.get("format") != "zyrquen.800m.repair_checkpoint.v1":
        raise ValueError("Unsupported checkpoint format; refusing to guess or reset weights")
    if "model_state_dict" not in base or "optimizer_state_dict" not in base or "config" not in base:
        raise ValueError("Checkpoint lacks model/optimizer/config state; refusing non-continuation training")

    cfg = Zyrquen800MConfig(**base["config"])
    if args.max_seq_len > cfg.max_seq_len:
        raise ValueError("Sequence length exceeds checkpoint model configuration")

    train_sha = sha256_file(train_path)
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.manual_seed_all(args.seed)
    train_rows = read_jsonl(train_path)
    train_examples_available = len(train_rows)
    if args.max_train_examples:
        train_rows = train_rows[:args.max_train_examples]
    val_rows = read_jsonl(val_path)
    if not train_rows:
        raise ValueError("Training split is empty")
    for row in train_rows + val_rows:
        encode_pair(row, args.max_seq_len, torch.device("cuda"))

    device = torch.device("cuda")
    model = Zyrquen800M(cfg).to(device=device, dtype=torch.float32)
    model.load_state_dict(base["model_state_dict"], strict=True)
    model.gradient_checkpointing = True
    params = model.parameter_count()
    if params != int(base.get("parameter_count", params)):
        raise ValueError("Checkpoint parameter count mismatch")
    preflight_backward(model, train_rows[0], device, args.max_seq_len)
    print(json.dumps({"status": "GPU_RESUME_PREFLIGHT_PASSED", "parameter_count": params, "base_checkpoint_sha256": base_checkpoint_sha, "optimizer_step": False}), flush=True)
    before_sha = parameter_sha256(model)

    gate_code = gate_or_block(
        approval_id=args.approval_id,
        approval_db=args.approval_db,
        data_path=train_path,
        base_checkpoint_sha256=base_checkpoint_sha,
    )
    if gate_code is not None:
        raise SystemExit(gate_code)

    optimizer = torch.optim.SGD(model.parameters(), lr=args.learning_rate, momentum=0.9)
    optimizer.load_state_dict(base["optimizer_state_dict"])
    scaler = torch.amp.GradScaler("cuda")
    if base.get("scaler_state_dict"):
        scaler.load_state_dict(base["scaler_state_dict"])
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_dir = out_dir / "checkpoints"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    history = []
    total_optimizer_updates = int(base.get("optimizer_step_count", 0))
    torch.cuda.reset_peak_memory_stats()
    for epoch in range(1, args.epochs + 1):
        order = list(range(len(train_rows)))
        random.shuffle(order)
        shuffled = [train_rows[i] for i in order]
        train_metrics = run_epoch(
            model, shuffled, optimizer, device, args.max_seq_len, True,
            scaler=scaler, grad_accum_steps=args.grad_accum_steps,
        )
        val_metrics = run_epoch(model, val_rows, None, device, args.max_seq_len, False)
        total_optimizer_updates += train_metrics["optimizer_updates"]
        completed_epoch = int(base.get("epoch", 0)) + epoch
        history.append({
            "epoch": completed_epoch,
            "train_loss": train_metrics["loss"],
            "validation_loss": val_metrics["loss"],
            "optimizer_updates": train_metrics["optimizer_updates"],
            "grad_accum_steps": args.grad_accum_steps,
        })

        # Each completed epoch gets a new immutable recovery checkpoint.
        checkpoint_path = checkpoint_dir / f"epoch_{completed_epoch:04d}.pt"
        checkpoint_tmp = checkpoint_path.with_suffix(".pt.tmp")
        payload = {
            "format": "zyrquen.800m.repair_checkpoint.v1",
            "model_state_dict": model.state_dict(),
            "config": model.cfg.__dict__,
            "optimizer_state_dict": optimizer.state_dict(),
            "scaler_state_dict": scaler.state_dict(),
            "epoch": completed_epoch,
            "optimizer_step_count": total_optimizer_updates,
            "train_sha256": train_sha,
            "validation_sha256": sha256_file(val_path),
            "initial_parameter_sha256": before_sha,
            "final_parameter_sha256": parameter_sha256(model),
            "base_checkpoint_epoch": base.get("epoch"),
            "history": history,
            "parameter_count": params,
            "seed": args.seed,
            "base_checkpoint_sha256": base_checkpoint_sha,
            "base_checkpoint_path": str(resume_path),
            "python_rng_state": random.getstate(),
            "torch_rng_state": torch.get_rng_state(),
            "cuda_rng_state_all": torch.cuda.get_rng_state_all(),
            "grad_accum_steps": args.grad_accum_steps,
        }
        torch.save(payload, checkpoint_tmp)
        with checkpoint_tmp.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(checkpoint_tmp, checkpoint_path)
        checkpoint_sha = sha256_file(checkpoint_path)
        manifest = {
            "format": "zyrquen.800m.epoch_checkpoint_manifest.v1",
            "epoch": completed_epoch,
            "path": str(checkpoint_path),
            "size_bytes": checkpoint_path.stat().st_size,
            "sha256": checkpoint_sha,
            "base_checkpoint_sha256": base_checkpoint_sha,
            "train_sha256": train_sha,
            "validation_sha256": sha256_file(val_path),
        }
        manifest_path = checkpoint_path.with_suffix(".manifest.json")
        manifest_tmp = manifest_path.with_suffix(".json.tmp")
        manifest_tmp.write_text(json.dumps(manifest, indent=2) + "\\n", encoding="utf-8")
        with manifest_tmp.open("rb") as handle:
            os.fsync(handle.fileno())
        os.replace(manifest_tmp, manifest_path)
        memory = {
            "allocated_gib": round(torch.cuda.memory_allocated() / (1024 ** 3), 3),
            "reserved_gib": round(torch.cuda.memory_reserved() / (1024 ** 3), 3),
            "peak_allocated_gib": round(torch.cuda.max_memory_allocated() / (1024 ** 3), 3),
            "peak_reserved_gib": round(torch.cuda.max_memory_reserved() / (1024 ** 3), 3),
        }
        history[-1]["checkpoint_sha256"] = checkpoint_sha
        history[-1]["memory"] = memory
        print(json.dumps(history[-1], ensure_ascii=False), flush=True)

    after_sha = parameter_sha256(model)
    if before_sha == after_sha:
        raise RuntimeError("NO_WEIGHT_CHANGE: optimizer ran but parameter SHA did not change")

    checkpoint_path = checkpoint_dir / f"epoch_{int(base.get('epoch', 0)) + args.epochs:04d}.pt"
    report = {
        "format": "zyrquen.800m.real_training_report.v1",
        "status": "TRAINED",
        "training_executed": True,
        "architecture": "ZYRQUEN_800M_INDEPENDENT",
        "parameter_count": params,
        "device": torch.cuda.get_device_name(0),
        "train_examples": len(train_rows),
        "train_examples_available": train_examples_available,
        "max_train_examples": args.max_train_examples,
        "validation_examples": len(val_rows),
        "train_sha256": train_sha,
        "validation_sha256": sha256_file(val_path),
        "initial_parameter_sha256": before_sha,
        "final_parameter_sha256": after_sha,
        "weights_changed": before_sha != after_sha,
        "base_checkpoint_sha256": base_checkpoint_sha,
        "base_checkpoint_epoch": base.get("epoch"),
        "completed_epoch": int(base.get("epoch", 0)) + args.epochs,
        "optimizer_step_count": total_optimizer_updates,
        "grad_accum_steps": args.grad_accum_steps,
        "checkpoint": str(checkpoint_path),
        "checkpoint_sha256": sha256_file(checkpoint_path),
        "history": history,
        "memory": {
            "allocated_gib": round(torch.cuda.memory_allocated() / (1024 ** 3), 3),
            "reserved_gib": round(torch.cuda.memory_reserved() / (1024 ** 3), 3),
            "peak_allocated_gib": round(torch.cuda.max_memory_allocated() / (1024 ** 3), 3),
            "peak_reserved_gib": round(torch.cuda.max_memory_reserved() / (1024 ** 3), 3),
        },
        "unseen_evaluation": "NOT_RUN_NO_UNSEEN_SPLIT",
    }
    report_path = out_dir / "training_report.json"
    report_tmp = report_path.with_suffix(report_path.suffix + ".tmp")
    report_tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    with report_tmp.open("rb") as handle:
        os.fsync(handle.fileno())
    os.replace(report_tmp, report_path)
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
