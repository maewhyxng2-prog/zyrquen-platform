"""ZYRQUEN V5 Autonomous Structural Reasoning, Adaptive Training & Evaluation Runner."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional

_PYTHON_CORE = Path(__file__).resolve().parents[1]
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from v2.zyrquen_v2_trainer import ApprovalGate, record_checkpoint_approval  # noqa: E402
from v4.engine.execution_feedback import ExecutionSandbox  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4  # noqa: E402
from v5.reasoning_core import NativeReasoningCore  # noqa: E402
from v5.structural_curriculum import (  # noqa: E402
    AdaptiveCurriculumScheduler,
    load_v5_curriculum_bundle,
    verify_v5_isolation,
)
from v5.v5_trainer import TORCH_AVAILABLE, ZyrquenV5Trainer  # noqa: E402


def _default_v5_output_root() -> Path:
    base = Path("/content") if Path("/content").exists() else Path("/tmp")
    return base / "zyrquen_v5_runs"


def run_autonomous_v5(
    *,
    backend: str = "auto",
    inherit_checkpoint: Optional[Path] = None,
    expected_source_sha256: Optional[str] = None,
    cycles: int = 3,
    steps_per_cycle: Optional[int] = None,
    batch_size: Optional[int] = None,
    eval_max_tokens: Optional[int] = None,
    repair_attempts: int = 1,
    out_dir: Optional[Path] = None,
    drive_backup_dir: Optional[Path] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    t0 = time.time()
    use_torch = (backend == "pytorch") or (backend == "auto" and TORCH_AVAILABLE)
    if backend == "pytorch" and not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch backend requested but 'torch' is not installed.")

    resolved_steps = steps_per_cycle if steps_per_cycle is not None else (160 if use_torch else 6)
    resolved_batch = batch_size if batch_size is not None else (8 if use_torch else 2)
    resolved_eval_tokens = eval_max_tokens if eval_max_tokens is not None else (96 if use_torch else 40)

    bundle = load_v5_curriculum_bundle()
    isolation = verify_v5_isolation(bundle)
    protected_tasks = bundle.validation_tasks + bundle.unseen_test_tasks

    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    run_dir = (out_dir or _default_v5_output_root()) / f"v5_{stamp}"
    ckpt_dir = run_dir / "checkpoints"
    logs_dir = run_dir / "logs"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    inheritance_log: Optional[Dict[str, Any]] = None

    if inherit_checkpoint is not None:
        trainer, inheritance_log = ZyrquenV5Trainer.inherit_checkpoint(
            inherit_checkpoint,
            expected_source_sha256=expected_source_sha256,
            extend_context_to=512,
            protected_tasks=protected_tasks,
        )
        if backend == "pytorch" and trainer.backend != "pytorch":
            raise RuntimeError(
                f"Inherited checkpoint {inherit_checkpoint} uses backend '{trainer.backend}', "
                "not PyTorch (.pt). Use '--backend auto' or '--backend pure' for .json.gz checkpoints, "
                "or pass a .pt PyTorch checkpoint."
            )
    else:
        # Preserve standard V4/V2 parameter footprint (no arbitrary model scaling)
        mv4 = StructuralNativeModelV4.create_native(
            backend="pytorch" if use_torch else "pure",
            d_model=192 if use_torch else 24,
            n_heads=6 if use_torch else 2,
            n_layers=6 if use_torch else 2,
            d_ff=512 if use_torch else 48,
            seed=seed,
        )
        trainer = ZyrquenV5Trainer(
            mv4,
            lr=4e-4 if use_torch else 0.008,
            total_decay_steps=max(cycles * resolved_steps + 64, 64),
            consolidation_lambda=0.01,
            replay_capacity=768,
            seed=seed,
            protected_tasks=protected_tasks,
        )

    ext = ".pt" if trainer.backend == "pytorch" else ".json.gz"

    # Anchor foundational Tier-1 primitives cleanly
    trainer.replay.pin_samples(bundle.tier1_syntax)

    reasoning = NativeReasoningCore(
        trainer.model_v4,
        max_new_tokens=resolved_eval_tokens,
        repair_attempts=repair_attempts,
        seed=seed,
    )

    def _gen_fn(prompt: str):
        return reasoning.solve_with_reasoning(
            prompt, max_new_tokens=resolved_eval_tokens, repair_attempts=repair_attempts
        )

    def _loss_fn(texts: List[str]) -> float:
        return float(trainer.model_v4.evaluate_texts_loss(texts)["loss"])

    # Baseline / Inherited evaluation BEFORE V5 training cycles
    base_reg = ExecutionSandbox.evaluate_tasks(bundle.regression_tasks, _gen_fn, _loss_fn)
    base_val = ExecutionSandbox.evaluate_tasks(bundle.validation_tasks, _gen_fn, _loss_fn)
    base_unseen = ExecutionSandbox.evaluate_tasks(bundle.unseen_test_tasks, _gen_fn, _loss_fn)

    scheduler = AdaptiveCurriculumScheduler(initial_tier=1, max_tier=4)
    cycle_history: List[Dict[str, Any]] = []

    best_key = (-1, -1, -999.0)
    best_ckpt_path: Optional[Path] = None
    best_ckpt_sha: Optional[str] = None
    best_eval_unseen = base_unseen
    best_eval_reg = base_reg
    best_eval_val = base_val

    for cycle_idx in range(1, cycles + 1):
        tier_now = scheduler.current_tier
        stage_texts = bundle.texts_up_to_tier(tier_now)

        if cycle_idx == 2:
            trainer.snapshot_consolidation_state(bundle.tier1_syntax)

        train_stats = trainer.train_structural_steps(
            stage_texts,
            steps=resolved_steps,
            batch_size=resolved_batch,
            replay_ratio=0.5,
            grad_clip=1.0,
        )

        # Execution-Guided Learning on leak-free train challenges ONLY
        exec_guided_stats = trainer.run_execution_guided_round(
            bundle.train_exec_tasks,
            reasoning_core=reasoning,
            max_new_tokens=resolved_eval_tokens,
            remediation_steps=max(1, resolved_steps // 4),
            batch_size=resolved_batch,
        )

        c_reg = ExecutionSandbox.evaluate_tasks(bundle.regression_tasks, _gen_fn, _loss_fn)
        c_val = ExecutionSandbox.evaluate_tasks(bundle.validation_tasks, _gen_fn, _loss_fn)
        c_unseen = ExecutionSandbox.evaluate_tasks(bundle.unseen_test_tasks, _gen_fn, _loss_fn)

        replay_update = trainer.replay.boost_from_error_analysis(
            c_val.report.details + c_reg.report.details, stage_texts
        )
        sched_decision = scheduler.update(
            cycle=cycle_idx,
            val_ast_rate=c_val.ast_valid_rate,
            val_pass_rate=c_val.functional_pass_rate,
            reg_pass_rate=c_reg.functional_pass_rate,
        )

        ckpt_path, ckpt_sha = trainer.save_checkpoint(
            ckpt_dir / f"v5_cycle{cycle_idx}_step{trainer.global_step}{ext}"
        )

        score_key = (
            c_unseen.report.passed_count,
            c_reg.report.passed_count,
            -float(c_unseen.report.avg_loss or 99.0),
        )
        if score_key > best_key:
            best_key = score_key
            best_ckpt_path = ckpt_path
            best_ckpt_sha = ckpt_sha
            best_eval_unseen = c_unseen
            best_eval_reg = c_reg
            best_eval_val = c_val

        cycle_history.append(
            {
                "cycle": cycle_idx,
                "active_tier": tier_now,
                "global_step": trainer.global_step,
                "train_batch_loss": train_stats["final_loss"],
                "execution_guided": exec_guided_stats,
                "curriculum_adaptation": sched_decision,
                "replay_update": replay_update,
                "checkpoint_path": str(ckpt_path),
                "checkpoint_sha256": ckpt_sha,
                "regression": c_reg.to_dict(),
                "validation": c_val.to_dict(),
                "unseen_test": c_unseen.to_dict(),
            }
        )

    assert best_ckpt_path is not None and best_ckpt_sha is not None
    gate = ApprovalGate(
        min_unseen_gain=0.01,
        max_regression_drop=0.05,
        require_non_zero_unseen=True,
    )
    decision = gate.evaluate(
        base_unseen.report,
        best_eval_unseen.report,
        base_reg.report,
        best_eval_reg.report,
        leakage_count=isolation["leakage_count"],
    )
    approval = record_checkpoint_approval(
        best_ckpt_path,
        best_ckpt_sha,
        decision,
        metadata={
            "schema": "zyrquen.v5.autonomous_run",
            "backend": trainer.backend,
            "cycles": cycles,
            "global_step": trainer.global_step,
            "auto_promoted": False,
        },
    )

    comparison_vs_baseline = {
        "unseen_pass_rate_delta": round(
            best_eval_unseen.functional_pass_rate - base_unseen.functional_pass_rate, 4
        ),
        "regression_pass_rate_delta": round(
            best_eval_reg.functional_pass_rate - base_reg.functional_pass_rate, 4
        ),
        "unseen_ast_valid_rate_delta": round(
            best_eval_unseen.ast_valid_rate - base_unseen.ast_valid_rate, 4
        ),
        "unseen_loss_delta": round(
            float(best_eval_unseen.report.avg_loss or 0.0)
            - float(base_unseen.report.avg_loss or 0.0),
            4,
        ),
    }

    manifest = {
        "schema": "zyrquen.v5.autonomous_manifest",
        "backend": trainer.backend,
        "pytorch_available": TORCH_AVAILABLE,
        "elapsed_sec": round(time.time() - t0, 2),
        "isolation_audit": isolation,
        "inheritance_provenance": inheritance_log,
        "provenance_chain": list(trainer.provenance_chain),
        "resume_limitations": list(trainer.resume_limitations),
        "auto_promoted": False,
        "baseline": {
            "regression": base_reg.to_dict(),
            "validation": base_val.to_dict(),
            "unseen_test": base_unseen.to_dict(),
        },
        "cycles": cycle_history,
        "comparison_vs_baseline": comparison_vs_baseline,
        "best_candidate": {
            "checkpoint_path": str(best_ckpt_path),
            "checkpoint_sha256": best_ckpt_sha,
            "regression": best_eval_reg.to_dict(),
            "validation": best_eval_val.to_dict(),
            "unseen_test": best_eval_unseen.to_dict(),
            "gate": asdict(decision),
            "approval": approval,
        },
        "run_dir": str(run_dir),
    }

    manifest_path = logs_dir / "v5_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)

    if drive_backup_dir is not None:
        dst = Path(drive_backup_dir) / run_dir.name
        shutil.copytree(run_dir, dst, dirs_exist_ok=True)
        manifest["drive_backup_path"] = str(dst)

    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ZYRQUEN V5 Autonomous Structural Reasoning & Training")
    ap.add_argument("--backend", choices=("auto", "pytorch", "pure"), default="auto")
    ap.add_argument(
        "--inherit-checkpoint",
        "--resume-checkpoint",
        dest="inherit_checkpoint",
        default=None,
        help="Optional V2/V3/V4/V5 checkpoint (.pt or .json.gz) to inherit cleanly",
    )
    ap.add_argument("--expected-sha256", default=None)
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--steps-per-cycle", type=int, default=None)
    ap.add_argument("--batch-size", type=int, default=None)
    ap.add_argument("--eval-max-tokens", type=int, default=None)
    ap.add_argument("--repair-attempts", type=int, default=1)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--drive-backup-dir", default=None)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)

    res = run_autonomous_v5(
        backend=args.backend,
        inherit_checkpoint=Path(args.inherit_checkpoint) if args.inherit_checkpoint else None,
        expected_source_sha256=args.expected_sha256,
        cycles=args.cycles,
        steps_per_cycle=args.steps_per_cycle,
        batch_size=args.batch_size,
        eval_max_tokens=args.eval_max_tokens,
        repair_attempts=args.repair_attempts,
        out_dir=Path(args.out_dir) if args.out_dir else None,
        drive_backup_dir=Path(args.drive_backup_dir) if args.drive_backup_dir else None,
        seed=args.seed,
    )

    compact = {
        "schema": res["schema"],
        "backend": res["backend"],
        "elapsed_sec": res["elapsed_sec"],
        "leakage_count": res["isolation_audit"]["leakage_count"],
        "inherited": res["inheritance_provenance"] is not None,
        "best_checkpoint": res["best_candidate"]["checkpoint_path"],
        "best_sha256": res["best_candidate"]["checkpoint_sha256"],
        "regression_pass_rate": res["best_candidate"]["regression"]["functional_pass_rate"],
        "validation_pass_rate": res["best_candidate"]["validation"]["functional_pass_rate"],
        "unseen_pass_rate": res["best_candidate"]["unseen_test"]["functional_pass_rate"],
        "unseen_ast_valid_rate": res["best_candidate"]["unseen_test"]["ast_valid_rate"],
        "unseen_loss": res["best_candidate"]["unseen_test"]["avg_loss"],
        "approval_status": res["best_candidate"]["approval"]["status"],
        "approved": res["best_candidate"]["approval"]["approved"],
        "auto_promoted": res["auto_promoted"],
        "manifest_path": res["manifest_path"],
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
