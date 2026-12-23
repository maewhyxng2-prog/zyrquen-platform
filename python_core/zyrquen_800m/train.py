"""Independent trainer for ZYRQUEN 800M repair windows.

This runner never imports Native V2 checkpoints. It trains only from UTF-8 byte
repair pairs, masks prompt tokens from causal loss, resumes from a verified
native checkpoint, and requires CUDA. Training authorization is owner-approved
outside this runner; no Tier-2 ticket is required.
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

from python_core.zyrquen_800m.model import Zyrquen800M, Zyrquen800MConfig


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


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


def run_epoch(model, rows, optimizer, device, max_seq_len, train: bool, scaler=None):
    model.train(train)
    losses = []
    context = torch.enable_grad() if train else torch.no_grad()
    with context:
        for row in rows:
            x, labels = encode_pair(row, max_seq_len, device)
            if train:
                optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=True):
                logits = model(x)
                loss = F.cross_entropy(
                    logits.float().reshape(-1, logits.size(-1)),
                    labels.reshape(-1),
                    ignore_index=IGNORE_ID,
                )
            if not torch.isfinite(loss):
                raise FloatingPointError("Non-finite loss; aborting without claiming a successful run")
            if train:
                if scaler is None:
                    raise RuntimeError("FP16 training requires CUDA GradScaler")
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                grads_finite = all(
                    torch.isfinite(parameter.grad).all().item()
                    for parameter in model.parameters()
                    if parameter.grad is not None
                )
                if not grads_finite:
                    # GradScaler records inf/nan during unscale_; step() skips
                    # the optimizer update and update() lowers the scale.
                    scaler.step(optimizer)
                    scaler.update()
                    continue
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
                scaler.step(optimizer)
                scaler.update()
            losses.append(float(loss.detach().cpu()))
    return sum(losses) / len(losses)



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



def capture_rng_state() -> dict:
    return {
        "python": random.getstate(),
        "torch_cpu": torch.get_rng_state(),
        "torch_cuda": torch.cuda.get_rng_state_all(),
    }


def restore_rng_state(state: dict) -> None:
    random.setstate(state["python"])
    torch.set_rng_state(state["torch_cpu"])
    if torch.cuda.is_available() and state.get("torch_cuda"):
        torch.cuda.set_rng_state_all(state["torch_cuda"])


def checkpoint_payload(model, optimizer, scaler, *, epoch_completed: int,
                       train_sha: str, validation_sha: str, before_sha: str,
                       base_checkpoint_sha: str, resume_state: dict | None,
                       history: list[dict], params: int, seed: int,
                       optimizer_steps: int, resume_path: Path) -> dict:
    return {
        "format": "zyrquen.800m.repair_checkpoint.v1",
        "model_state_dict": model.state_dict(),
        "config": model.cfg.__dict__,
        "optimizer_state_dict": optimizer.state_dict(),
        "scaler_state_dict": scaler.state_dict(),
        "epoch": epoch_completed,
        "train_sha256": train_sha,
        "validation_sha256": validation_sha,
        "initial_parameter_sha256": before_sha,
        "final_parameter_sha256": parameter_sha256(model) if resume_state is None else None,
        "history": history,
        "parameter_count": params,
        "optimizer_steps": optimizer_steps,
        "seed": seed,
        "base_checkpoint_sha256": base_checkpoint_sha,
        "base_checkpoint_path": str(resume_path),
        "resume_state": resume_state,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", required=True)
    ap.add_argument("--resume-checkpoint", required=True, help="Existing ZYRQUEN 800M checkpoint; never starts from random weights.")
    ap.add_argument("--validation", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--max-train-examples", type=int, default=0, help="Optional deterministic pilot cap; 0 uses the full train split.")
    ap.add_argument("--max-seq-len", type=int, default=2048)
    ap.add_argument("--learning-rate", type=float, default=1e-5)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--checkpoint-every-steps", type=int, default=500, help="Atomic mid-epoch recovery interval; 0 disables step snapshots")
    ap.add_argument("--backup-dir", default=None, help="Optional mounted Drive recovery directory; each snapshot is copied and SHA-verified")
    ap.add_argument("--run-id", default=None, help="Unique recovery run label; defaults to UTC timestamp")
    args = ap.parse_args()

    train_path = Path(args.train).resolve()
    val_path = Path(args.validation).resolve()
    out_dir = Path(args.output_dir).resolve()
    if not train_path.is_file() or not val_path.is_file():
        raise FileNotFoundError("Train and validation JSONL files are required")
    if args.epochs < 1 or args.max_seq_len < 2 or args.max_seq_len > 2048 or args.max_train_examples < 0 or args.checkpoint_every_steps < 0:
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
    validation_sha = sha256_file(val_path)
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
    from python_core.zyrquen_800m.checkpoint_io import atomic_copy_verified, atomic_torch_save, atomic_write_json
    import time
    run_id = args.run_id or time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup_run_dir = Path(args.backup_dir).resolve() / run_id if args.backup_dir else None
    if backup_run_dir:
        backup_run_dir.mkdir(parents=True, exist_ok=True)

    optimizer = torch.optim.SGD(model.parameters(), lr=args.learning_rate, momentum=0.9)
    optimizer.load_state_dict(base["optimizer_state_dict"])
    scaler = torch.amp.GradScaler("cuda")
    if base.get("scaler_state_dict"):
        scaler.load_state_dict(base["scaler_state_dict"])
    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = out_dir / "zyrquen_800m_repair.pt"
    report_path = out_dir / "training_report.json"
    history = list(base.get("history") or [])
    resume_state = base.get("resume_state")
    completed_epoch = int(base.get("epoch", 0))
    start_epoch_index = completed_epoch
    start_cursor = 0
    order = None
    optimizer_steps = int(base.get("optimizer_steps", 0))
    resumed_loss_sum = 0.0
    resumed_loss_count = 0

    if resume_state:
        if resume_state.get("train_sha256") != train_sha or resume_state.get("validation_sha256") != validation_sha:
            raise ValueError("RESUME_DATA_SHA_MISMATCH: refusing to continue with different datasets")
        start_epoch_index = int(resume_state["epoch_index"])
        start_cursor = int(resume_state["next_row_cursor"])
        order = list(resume_state["shuffled_indices"])
        if sorted(order) != list(range(len(train_rows))):
            raise ValueError("RESUME_ORDER_INVALID: saved row order does not match training split")
        if not 0 <= start_cursor <= len(order):
            raise ValueError("RESUME_CURSOR_INVALID")
        optimizer_steps = int(resume_state.get("optimizer_steps", optimizer_steps))
        resumed_loss_sum = float(resume_state.get("epoch_loss_sum", 0.0))
        resumed_loss_count = int(resume_state.get("epoch_loss_count", 0))
        restore_rng_state(resume_state["rng_state"])
        print(json.dumps({"status":"MID_EPOCH_RESUME_READY","epoch_index":start_epoch_index,
                          "next_row_cursor":start_cursor,"optimizer_steps":optimizer_steps}), flush=True)

    before_sha = (base.get("initial_parameter_sha256") or parameter_sha256(model)) if resume_state else parameter_sha256(model)
    final_epoch = completed_epoch
    for epoch_offset in range(args.epochs):
        epoch_index = start_epoch_index if epoch_offset == 0 and resume_state else completed_epoch + epoch_offset
        if epoch_offset == 0 and resume_state:
            epoch_order = order
            cursor = start_cursor
        else:
            epoch_order = list(range(len(train_rows)))
            random.shuffle(epoch_order)
            cursor = 0

        model.train()
        epoch_loss_sum = resumed_loss_sum if epoch_offset == 0 and resume_state else 0.0
        epoch_loss_count = resumed_loss_count if epoch_offset == 0 and resume_state else 0
        for position in range(cursor, len(epoch_order)):
            row = train_rows[epoch_order[position]]
            x, labels = encode_pair(row, args.max_seq_len, device)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type="cuda", dtype=torch.float16, enabled=True):
                logits = model(x)
                loss = F.cross_entropy(
                    logits.float().reshape(-1, logits.size(-1)),
                    labels.reshape(-1),
                    ignore_index=IGNORE_ID,
                )
            if not torch.isfinite(loss):
                raise FloatingPointError("Non-finite loss; aborting without claiming a successful run")
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            grads_finite = all(
                torch.isfinite(parameter.grad).all().item()
                for parameter in model.parameters() if parameter.grad is not None
            )
            if grads_finite:
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
                scaler.step(optimizer)
                optimizer_steps += 1
                epoch_loss_sum += float(loss.detach().cpu())
                epoch_loss_count += 1
            else:
                # GradScaler skips the optimizer update and reduces its scale.
                scaler.step(optimizer)
            scaler.update()

            next_cursor = position + 1
            if args.checkpoint_every_steps and optimizer_steps and optimizer_steps % args.checkpoint_every_steps == 0 and grads_finite:
                state = {
                    "epoch_index": epoch_index,
                    "next_row_cursor": next_cursor,
                    "shuffled_indices": epoch_order,
                    "optimizer_steps": optimizer_steps,
                    "epoch_loss_sum": epoch_loss_sum,
                    "epoch_loss_count": epoch_loss_count,
                    "train_sha256": train_sha,
                    "validation_sha256": validation_sha,
                    "rng_state": capture_rng_state(),
                    "run_initial_parameter_sha256": before_sha,
                }
                payload = checkpoint_payload(
                    model, optimizer, scaler, epoch_completed=epoch_index,
                    train_sha=train_sha, validation_sha=validation_sha,
                    before_sha=before_sha, base_checkpoint_sha=base_checkpoint_sha,
                    resume_state=state, history=history, params=params, seed=args.seed,
                    optimizer_steps=optimizer_steps, resume_path=resume_path,
                )
                saved = atomic_torch_save(payload, checkpoint_path)
                drive_backup = None
                if backup_run_dir:
                    snapshot_name = f"zyrquen_800m_epoch_{epoch_index + 1:04d}_step_{optimizer_steps:08d}.pt"
                    drive_backup = atomic_copy_verified(checkpoint_path, backup_run_dir / snapshot_name)
                atomic_write_json({
                    "status":"CHECKPOINT_SAVED", "kind":"MID_EPOCH",
                    "epoch_index":epoch_index, "next_row_cursor":next_cursor,
                    "optimizer_steps":optimizer_steps, "checkpoint":saved,
                    "drive_backup":drive_backup or {"status":"NOT_CONFIGURED"},
                    "train_sha256":train_sha, "validation_sha256":validation_sha,
                }, out_dir / "recovery_manifest.json")
                if backup_run_dir:
                    atomic_write_json({"status":"BACKED_UP_VERIFIED","run_id":run_id,
                                       "snapshot":drive_backup,"epoch_index":epoch_index,
                                       "next_row_cursor":next_cursor,"optimizer_steps":optimizer_steps},
                                      backup_run_dir / "recovery_manifest.json")
                print(json.dumps({"status":"MID_EPOCH_CHECKPOINT_SAVED", **saved,
                                  "epoch_index":epoch_index,"next_row_cursor":next_cursor,
                                  "optimizer_steps":optimizer_steps}), flush=True)

        if epoch_loss_count == 0:
            raise RuntimeError("NO_VALID_OPTIMIZER_STEPS: refusing to mark an epoch trained")
        train_loss = epoch_loss_sum / epoch_loss_count
        val_loss = run_epoch(model, val_rows, None, device, args.max_seq_len, False)
        history.append({"epoch": epoch_index + 1, "train_loss": train_loss, "validation_loss": val_loss,
                        "optimizer_steps": optimizer_steps})
        final_epoch = epoch_index + 1
        print(json.dumps(history[-1], ensure_ascii=False), flush=True)
        payload = checkpoint_payload(
            model, optimizer, scaler, epoch_completed=final_epoch,
            train_sha=train_sha, validation_sha=validation_sha,
            before_sha=before_sha, base_checkpoint_sha=base_checkpoint_sha,
            resume_state=None, history=history, params=params, seed=args.seed,
            optimizer_steps=optimizer_steps, resume_path=resume_path,
        )
        saved = atomic_torch_save(payload, checkpoint_path)
        drive_backup = None
        if backup_run_dir:
            snapshot_name = f"zyrquen_800m_epoch_{final_epoch:04d}_final.pt"
            drive_backup = atomic_copy_verified(checkpoint_path, backup_run_dir / snapshot_name)
        report = {
            "format":"zyrquen.800m.real_training_report.v1",
            "status":"TRAINED", "training_executed":True,
            "authorization_mode":"OWNER_AUTHORIZED_TIER2_GATE_REMOVAL",
            "tier2_gate_enforced":False, "architecture":"ZYRQUEN_800M_INDEPENDENT",
            "parameter_count":params, "device":torch.cuda.get_device_name(0),
            "train_examples":len(train_rows), "train_examples_available":train_examples_available,
            "max_train_examples":args.max_train_examples, "validation_examples":len(val_rows),
            "train_sha256":train_sha, "validation_sha256":validation_sha,
            "initial_parameter_sha256":before_sha,
            "final_parameter_sha256":payload["final_parameter_sha256"],
            "weights_changed":before_sha != payload["final_parameter_sha256"],
            "base_checkpoint_sha256":base_checkpoint_sha, "base_checkpoint_epoch":base.get("epoch"),
            "completed_epoch":final_epoch, "checkpoint":saved["path"],
            "checkpoint_sha256":saved["sha256"], "checkpoint_size_bytes":saved["size_bytes"],
            "optimizer_steps":optimizer_steps, "checkpoint_interval_steps":args.checkpoint_every_steps,
            "drive_backup":drive_backup or {"status":"NOT_CONFIGURED"}, "recovery_run_id":run_id,
            "history":history, "unseen_evaluation":"NOT_RUN_NO_UNSEEN_SPLIT",
        }
        report_saved = atomic_write_json(report, report_path)
        drive_report_backup = None
        if backup_run_dir:
            drive_report_backup = atomic_copy_verified(
                report_path, backup_run_dir / f"training_report_epoch_{final_epoch:04d}.json"
            )
        atomic_write_json({
            "status":"EPOCH_CHECKPOINT_SAVED","completed_epoch":final_epoch,
            "checkpoint":saved,"drive_backup":drive_backup or {"status":"NOT_CONFIGURED"},
            "report":report_saved,"drive_report_backup":drive_report_backup or {"status":"NOT_CONFIGURED"},
            "report_path":str(report_path),
            "report_sha256":__import__("hashlib").sha256(report_path.read_bytes()).hexdigest(),
            "train_sha256":train_sha,"validation_sha256":validation_sha,
        }, out_dir / "recovery_manifest.json")
        print(json.dumps({"status":"EPOCH_CHECKPOINT_SAVED",**saved,"drive_backup":drive_backup or {"status":"NOT_CONFIGURED"},"drive_report_backup":drive_report_backup or {"status":"NOT_CONFIGURED"},"completed_epoch":final_epoch}),flush=True)
        resume_state = None
        start_cursor = 0
        resumed_loss_sum = 0.0
        resumed_loss_count = 0

    after_sha = parameter_sha256(model)
    if before_sha == after_sha:
        raise RuntimeError("NO_WEIGHT_CHANGE: optimizer ran but parameter SHA did not change")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    report["final_parameter_sha256"] = after_sha
    report["weights_changed"] = before_sha != after_sha
    atomic_write_json(report, report_path)
    print(json.dumps(report, indent=2, ensure_ascii=False))



if __name__ == "__main__":
    main()
