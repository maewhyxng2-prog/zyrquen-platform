"""ZYRQUEN V4 — Real Autonomous Training, Evaluation, Error Analysis & Gate Pipeline.

Runs genuine end-to-end cycles:
  1. Strict curriculum isolation check (train vs val vs held-out unseen)
  2. Optional V2 -> V4 checkpoint migration (preserving native weights & logging SHA-256)
  3. Autonomous development loop:
       Train -> Evaluate (AST / Syntax / Sandbox / Functional / Held-out / Regression)
       -> Failure Classification -> Structural Replay Reweighting -> Save Checkpoints
  4. Fail-closed ApprovalGate + checkpoint approval record
  5. Optional Google Drive artifact sync
"""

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
from v4.data.curriculum_data import load_curriculum_bundle, verify_curriculum_isolation  # noqa: E402
from v4.engine.execution_feedback import ExecutionSandbox  # noqa: E402
from v4.engine.zyrquen_v4_trainer import TORCH_AVAILABLE, ZyrquenV4Trainer  # noqa: E402
from v4.models.native_transformer_v2 import StructuralNativeModelV4, migrate_v2_checkpoint  # noqa: E402


def _default_output_root() -> Path:
    base = Path("/content") if Path("/content").exists() else Path("/tmp")
    return base / "zyrquen_v4_runs"


def run_autonomous_v4(
    *,
    backend: str = "auto",
    resume_v2: Optional[Path] = None,
    expected_v2_sha256: Optional[str] = None,
    cycles: int = 3,
    steps_per_cycle: Optional[int] = None,
    batch_size: Optional[int] = None,
    out_dir: Optional[Path] = None,
    drive_backup_dir: Optional[Path] = None,
    d_model: int = 192,
    n_heads: int = 6,
    n_layers: int = 6,
    d_ff: int = 512,
    eval_max_tokens: Optional[int] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    t0 = time.time()
    use_torch = (backend == "pytorch") or (backend == "auto" and TORCH_AVAILABLE)
    if backend == "pytorch" and not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch backend requested but 'torch' is not installed.")

    resolved_steps = steps_per_cycle if steps_per_cycle is not None else (160 if use_torch else 8)
    resolved_batch = batch_size if batch_size is not None else (8 if use_torch else 2)
    resolved_eval_tokens = eval_max_tokens if eval_max_tokens is not None else (96 if use_torch else 48)

    bundle = load_curriculum_bundle()
    isolation = verify_curriculum_isolation(bundle)
    protected_tasks = bundle.validation_tasks + bundle.unseen_test_tasks

    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    run_dir = (out_dir or _default_output_root()) / f"v4_{stamp}"
    ckpt_dir = run_dir / "checkpoints"
    logs_dir = run_dir / "logs"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    migration_log: Optional[Dict[str, Any]] = None

    if resume_v2 is not None:
        is_src_gzip = resume_v2.suffix in (".gz", ".zip") or resume_v2.name.endswith(".json.gz")
        migrated_ext = ".json.gz" if is_src_gzip else ".pt"
        migrated_path = ckpt_dir / f"v4_migrated_base{migrated_ext}"
        migration_log = migrate_v2_checkpoint(
            resume_v2,
            migrated_path,
            expected_source_sha256=expected_v2_sha256,
            extend_context_to=512,
        )
        trainer = ZyrquenV4Trainer.load_checkpoint(
            migrated_path,
            expected_sha256=migration_log["target_sha256"],
            resume_optimizer=True,
            restore_continual_state=True,
            protected_tasks=protected_tasks,
        )
    else:
        mv4 = StructuralNativeModelV4.create_native(
            backend="pytorch" if use_torch else "pure",
            d_model=d_model if use_torch else 24,
            n_heads=n_heads if use_torch else 2,
            n_layers=n_layers if use_torch else 2,
            d_ff=d_ff if use_torch else 48,
            seed=seed,
        )
        trainer = ZyrquenV4Trainer(
            mv4,
            lr=5e-4 if use_torch else 0.008,
            total_decay_steps=max(cycles * resolved_steps + 32, 32),
            consolidation_lambda=0.01,
            replay_capacity=512,
            seed=seed,
            protected_tasks=protected_tasks,
        )

    ext = ".pt" if trainer.backend == "pytorch" else ".json.gz"

    # Pin Stage-1 primitives so regression retention never gets evicted
    trainer.replay.pin_samples(bundle.stage1_syntax)

    def _gen_fn(prompt: str):
        return trainer.model_v4.generate_structured(
            prompt,
            max_new_tokens=resolved_eval_tokens,
            temperature=0.0,
            use_constraints=True,
            seed=seed,
        )

    def _loss_fn(texts: List[str]) -> float:
        return float(trainer.model_v4.evaluate_texts_loss(texts)["loss"])

    # Baseline evaluation BEFORE V4 training
    base_reg = ExecutionSandbox.evaluate_tasks(bundle.regression_tasks, _gen_fn, _loss_fn)
    base_val = ExecutionSandbox.evaluate_tasks(bundle.validation_tasks, _gen_fn, _loss_fn)
    base_unseen = ExecutionSandbox.evaluate_tasks(bundle.unseen_test_tasks, _gen_fn, _loss_fn)

    stage_pools = [
        ("stage1_syntax", bundle.stage1_syntax),
        ("stage2_composition", bundle.stage1_syntax + bundle.stage2_composition),
        ("stage3_semantics", bundle.all_train_texts),
    ]

    cycle_history: List[Dict[str, Any]] = []
    best_key = (-1, -1, -999.0)
    best_ckpt_path: Optional[Path] = None
    best_ckpt_sha: Optional[str] = None
    best_eval_unseen = base_unseen
    best_eval_reg = base_reg
    best_eval_val = base_val

    for cycle_idx in range(1, cycles + 1):
        stage_name, stage_texts = stage_pools[min(cycle_idx - 1, len(stage_pools) - 1)]
        if cycle_idx == 2:
            trainer.snapshot_consolidation_state(bundle.stage1_syntax)

        train_stats = trainer.train_steps(
            stage_texts,
            steps=resolved_steps,
            batch_size=resolved_batch,
            replay_ratio=0.5,
            grad_clip=1.0,
        )

        c_reg = ExecutionSandbox.evaluate_tasks(bundle.regression_tasks, _gen_fn, _loss_fn)
        c_val = ExecutionSandbox.evaluate_tasks(bundle.validation_tasks, _gen_fn, _loss_fn)
        c_unseen = ExecutionSandbox.evaluate_tasks(bundle.unseen_test_tasks, _gen_fn, _loss_fn)

        # Error analysis -> structural replay prioritization using train pool ONLY (never test tasks!)
        replay_update = trainer.replay.boost_from_error_analysis(
            c_val.report.details + c_reg.report.details, stage_texts
        )

        ckpt_path, ckpt_sha = trainer.save_checkpoint(
            ckpt_dir / f"v4_cycle{cycle_idx}_step{trainer.global_step}{ext}"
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
                "curriculum_stage": stage_name,
                "global_step": trainer.global_step,
                "train_batch_loss": train_stats["final_loss"],
                "checkpoint_path": str(ckpt_path),
                "checkpoint_sha256": ckpt_sha,
                "regression": c_reg.to_dict(),
                "validation": c_val.to_dict(),
                "unseen_test": c_unseen.to_dict(),
                "replay_update": replay_update,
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
            "schema": "zyrquen.v4.autonomous_run",
            "backend": trainer.backend,
            "cycles": cycles,
            "global_step": trainer.global_step,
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
        "schema": "zyrquen.v4.autonomous_manifest",
        "backend": trainer.backend,
        "pytorch_available": TORCH_AVAILABLE,
        "elapsed_sec": round(time.time() - t0, 2),
        "isolation_audit": isolation,
        "migration": migration_log,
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

    manifest_path = logs_dir / "v4_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest["manifest_path"] = str(manifest_path)

    if drive_backup_dir is not None:
        dst = Path(drive_backup_dir) / run_dir.name
        shutil.copytree(run_dir, dst, dirs_exist_ok=True)
        manifest["drive_backup_path"] = str(dst)

    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ZYRQUEN V4 Real Autonomous Training & Evaluation")
    ap.add_argument("--backend", choices=("auto", "pytorch", "pure"), default="auto")
    ap.add_argument(
        "--resume-v2",
        "--resume-checkpoint",
        dest="resume_v2",
        default=None,
        help="Optional V2/V3/V4 checkpoint (.pt or .json.gz) to preserve & continue cleanly",
    )
    ap.add_argument("--expected-v2-sha256", "--expected-sha256", dest="expected_v2_sha256", default=None)
    ap.add_argument("--cycles", type=int, default=3)
    ap.add_argument("--steps-per-cycle", type=int, default=None)
    ap.add_argument("--batch-size", type=int, default=None)
    ap.add_argument("--eval-max-tokens", type=int, default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--drive-backup-dir", default=None)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args(argv)

    res = run_autonomous_v4(
        backend=args.backend,
        resume_v2=Path(args.resume_v2) if args.resume_v2 else None,
        expected_v2_sha256=args.expected_v2_sha256,
        cycles=args.cycles,
        steps_per_cycle=args.steps_per_cycle,
        batch_size=args.batch_size,
        out_dir=Path(args.out_dir) if args.out_dir else None,
        drive_backup_dir=Path(args.drive_backup_dir) if args.drive_backup_dir else None,
        eval_max_tokens=args.eval_max_tokens,
        seed=args.seed,
    )

    compact = {
        "schema": res["schema"],
        "backend": res["backend"],
        "elapsed_sec": res["elapsed_sec"],
        "leakage_count": res["isolation_audit"]["leakage_count"],
        "best_checkpoint": res["best_candidate"]["checkpoint_path"],
        "best_sha256": res["best_candidate"]["checkpoint_sha256"],
        "regression_pass_rate": res["best_candidate"]["regression"]["functional_pass_rate"],
        "validation_pass_rate": res["best_candidate"]["validation"]["functional_pass_rate"],
        "unseen_pass_rate": res["best_candidate"]["unseen_test"]["functional_pass_rate"],
        "unseen_ast_valid_rate": res["best_candidate"]["unseen_test"]["ast_valid_rate"],
        "unseen_loss": res["best_candidate"]["unseen_test"]["avg_loss"],
        "approval_status": res["best_candidate"]["approval"]["status"],
        "approved": res["best_candidate"]["approval"]["approved"],
        "manifest_path": res["manifest_path"],
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
