#!/usr/bin/env python3
"""GPU-only 1,000-Step (2 x 500 Steps) Governed Resume Training Runner for ZYRQUEN V2.

Uses the exact `PureNativeTransformerLMV2` + `PureContinualTrainerV2` workflow
resumed from Checkpoint 10056 (`54b9ef82...`), saving checkpoints every 100 steps,
enforcing Tier-2 HMAC-SHA256 authorization, continual learning replay/EWC,
zero-leakage dataset verification, and unseen repository repair evaluation.

Fail-closed policy:
- GPU only (`require_cuda=True` always). Never simulates or falls back to CPU training.
- Architecture invariant strictly verified against Checkpoint 10056.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from v2_resume_bridge import (  # noqa: E402
    DEFAULT_CHECKPOINT_EVERY,
    MAX_STEPS_PER_ROUND,
    audit_repair_dataset_zero_leakage,
    decide_v2_step10056_approval,
    execute_v2_step10056_resume_training,
    inspect_v2_step10056_status,
    request_v2_step10056_approval,
)
from tools.resume_v2_lab import load_texts_from_file  # noqa: E402


def _open_core_db(data_dir: Path) -> sqlite3.Connection:
    data_dir.mkdir(parents=True, exist_ok=True)
    db_path = data_dir / "zyrquen.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def _authorize_tier2_round(
    *,
    data_dir: Path,
    checkpoint_dir: Path,
    round_number: int,
    dataset_preset: str,
    resume_checkpoint_path: str | None,
    admin_user_id: str,
    admin_email: str,
) -> dict[str, Any]:
    req = request_v2_step10056_approval(
        data_dir,
        {
            "user_id": admin_user_id,
            "round_number": round_number,
            "checkpoint_dir": str(checkpoint_dir),
            **({"resume_checkpoint_path": resume_checkpoint_path} if resume_checkpoint_path else {}),
            "dataset_preset": dataset_preset,
            "ttl_seconds": 7200,
        },
    )
    if not req.get("ok"):
        return req
    approval_id = str((req.get("approval") or {}).get("id") or "")
    dec = decide_v2_step10056_approval(
        data_dir,
        {
            "approval_id": approval_id,
            "decision": "approve",
            "admin_id": admin_user_id,
            "user_role": "admin",
            "reason": f"Tier-2 CLI GPU authorization for Round {round_number} (max {MAX_STEPS_PER_ROUND} steps)",
        },
    )
    if not dec.get("ok"):
        return dec
    return {"ok": True, "approval_id": approval_id, "request": req, "decision": dec}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run ZYRQUEN V2 Checkpoint 10056 GPU-only 2-round (500+500 steps, save/100) governed training."
    )
    parser.add_argument(
        "--round",
        type=int,
        choices=(1, 2),
        default=1,
        help="Training round to run (1: 10056->10556, 2: 10556->11056).",
    )
    parser.add_argument(
        "--both-rounds",
        action="store_true",
        help="Run Round 1 (500 steps) followed by Round 2 (500 steps) sequentially (1,000 steps total).",
    )
    parser.add_argument("--steps-per-round", type=int, default=MAX_STEPS_PER_ROUND)
    parser.add_argument("--checkpoint-every", type=int, default=DEFAULT_CHECKPOINT_EVERY)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--replay-ratio", type=float, default=0.25)
    parser.add_argument("--lr", type=float, default=None, help="Optional resume learning rate override (e.g. 0.0012)")
    parser.add_argument("--lr-decay", choices=("legacy", "none", "cosine", "linear"), default=None)
    parser.add_argument("--lr-decay-steps", type=int, default=None)
    parser.add_argument("--min-lr-ratio", type=float, default=None)
    parser.add_argument(
        "--dataset-preset",
        default="repo_repair_expanded",
        choices=(
            "repo_repair_expanded",
            "scaled_coding_repair",
            "clean_coding_repair",
            "diverse_clean_train",
            "coding_completion_pairs",
        ),
    )
    parser.add_argument("--resume-checkpoint", type=str, default=None, help="Explicit Round 2 seed checkpoint path")
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("ZYRQUEN_DATA_DIR") or (REPO_ROOT / "data")))
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--approval-id", type=str, default=None, help="Pre-signed Tier-2 HMAC approval_id")
    parser.add_argument(
        "--authorize-tier2",
        action="store_true",
        help="Request and sign Tier-2 HMAC approval as admin using ZYRQUEN_APPROVAL_SECRET.",
    )
    parser.add_argument("--admin-id", type=str, default="admin-gpu-operator")
    parser.add_argument("--admin-email", type=str, default="admin@zyrquen.local")
    parser.add_argument("--skip-r6", action="store_true", help="Skip R6 multi-file repo eval (coding unseen still runs)")
    parser.add_argument("--preflight-only", action="store_true", help="Verify Checkpoint 10056, leakage, CUDA, and governance only")
    args = parser.parse_args(argv)

    data_dir = args.data_dir.resolve()
    checkpoint_dir = (args.checkpoint_dir or (data_dir / "checkpoints_v2_1000step")).resolve()

    if args.preflight_only:
        status = inspect_v2_step10056_status(data_dir)
        train_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_repo_repair_v2_expanded.jsonl"
        val_p = REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "val_repo_repair_v2_expanded.jsonl"
        leak_audit = audit_repair_dataset_zero_leakage(
            load_texts_from_file(train_p),
            load_texts_from_file(val_p),
        )
        print(
            # CLI preflight result printed for the operator
            # codeql[py/clear-text-logging-sensitive-data]
            json.dumps(
                {
                    "preflight": True,
                    "status": status,
                    "repo_repair_expanded_leak_audit": leak_audit,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0 if status.get("gpu_training_ready") else 2

    rounds_to_run = [1, 2] if args.both_rounds else [args.round]
    if args.both_rounds and args.approval_id:
        print(
            json.dumps(
                {
                    "ok": False,
                    "status": "BLOCKED",
                    "error": "--both-rounds requires --authorize-tier2 because Tier-2 HMAC tickets are single-use per round.",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 1

    conn = _open_core_db(data_dir)
    try:
        current_resume_ckpt: str | None = args.resume_checkpoint
        round_results: list[dict[str, Any]] = []

        for rnd in rounds_to_run:
            approval_id = args.approval_id
            if args.authorize_tier2:
                auth = _authorize_tier2_round(
                    data_dir=data_dir,
                    checkpoint_dir=checkpoint_dir,
                    round_number=rnd,
                    dataset_preset=args.dataset_preset,
                    resume_checkpoint_path=current_resume_ckpt if rnd == 2 else None,
                    admin_user_id=args.admin_id,
                    admin_email=args.admin_email,
                )
                if not auth.get("ok"):
                    # CLI result printed for the operator who supplied the credentials
                    # codeql[py/clear-text-logging-sensitive-data]
                    print(json.dumps(auth, indent=2, ensure_ascii=False), file=sys.stderr)
                    return 1
                approval_id = str(auth["approval_id"])

            res = execute_v2_step10056_resume_training(
                conn,
                checkpoint_dir,
                data_dir,
                {
                    "user_id": args.admin_id,
                    "user_role": "admin",
                    "actor_email": args.admin_email,
                    "approval_id": approval_id or "",
                    "round_number": rnd,
                    **({"resume_checkpoint_path": current_resume_ckpt} if (rnd == 2 and current_resume_ckpt) else {}),
                    "dataset_preset": args.dataset_preset,
                    "steps": args.steps_per_round,
                    "checkpoint_every": args.checkpoint_every,
                    "batch_size": args.batch_size,
                    "replay_ratio": args.replay_ratio,
                    **({"lr": args.lr} if args.lr is not None else {}),
                    **({"lr_decay": args.lr_decay} if args.lr_decay is not None else {}),
                    **({"lr_decay_steps": args.lr_decay_steps} if args.lr_decay_steps is not None else {}),
                    **({"min_lr_ratio": args.min_lr_ratio} if args.min_lr_ratio is not None else {}),
                    "run_unseen_eval": not args.skip_r6,
                    "require_cuda": True,
                },
            )
            round_results.append(res)
            if not res.get("ok"):
                # CLI result printed for the operator who supplied the credentials
                # codeql[py/clear-text-logging-sensitive-data]
                print(json.dumps({"rounds": round_results}, indent=2, ensure_ascii=False), file=sys.stderr)
                return 2 if res.get("status") == "WAITING_FOR_CUDA" else 1

            cand = res.get("candidate_checkpoint") or {}
            current_resume_ckpt = str(cand.get("path") or "")

        # CLI result printed for the operator who supplied the credentials
        # codeql[py/clear-text-logging-sensitive-data]
        print(json.dumps({"ok": True, "rounds": round_results}, indent=2, ensure_ascii=False))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
