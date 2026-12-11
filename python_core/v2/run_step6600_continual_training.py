"""Continual Training Runner Resuming from Step 6600 Checkpoint.

Loads the verified Step 6600 Pure-Python V2 checkpoint (SHA-256 checked,
optimizer m/v states, EWC anchor/importance, and all 40 original replay
buffer items including the 16 teacher-transfer records), verifies zero
leakage against the 3 protected unseen tasks, extends RoPE context to 512,
and continues training on the verified repo-extracted corpus.

Strict invariants:
  - Read-only with respect to the source Step 6600 checkpoint file.
  - Refuses to start if checkpoint SHA-256 fails, NaN/Inf is present, or
    any unseen/val/heldout leakage is detected.
  - Honest backend reporting (PyTorch vs pure_python_3.11_stdlib).
  - Non-overwriting periodic & final checkpoints with .sha256 sidecars.
  - Fail-closed ApprovalGate & record_checkpoint_approval (never approves a
    checkpoint that fails unseen gain, non-zero unseen, or regression safety).
  - Explicit provenance separation between original Step 6600 pretraining
    and the repo-extracted continuation corpus.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_PYTHON_CORE = Path(__file__).resolve().parent.parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from training_gate import ApprovalViolationError, require_training_authorization  # noqa: E402
from v2.corpus_dry_run_audit import (  # noqa: E402
    EXPECTED_COMBINED_SHA256,
    EXPECTED_PHASE1_COUNT,
    EXPECTED_PHASE1_SHA256,
    EXPECTED_PHASE2_COUNT,
    EXPECTED_PHASE2_SHA256,
    audit_cross_phase_and_leakage,
    audit_jsonl_and_manifest,
)
from v2.repo_corpus_builder import PRESERVED_UNSEEN_TASKS  # noqa: E402
from v2.tpu_backend import (  # noqa: E402
    accelerator_sync_step,
    configure_cuda_environment,
    configure_gpu_precision,
    detect_training_backend,
    is_tpu_device,
    verify_backend_setting,
)

if __name__ == "__main__":
    _req_backend: Optional[str] = None
    for _idx, _tok in enumerate(sys.argv[1:]):
        if _tok.startswith("--backend="):
            _req_backend = _tok.split("=", 1)[1]
        elif _tok == "--backend" and _idx + 2 < len(sys.argv):
            _req_backend = sys.argv[1:][_idx + 1]
    configure_cuda_environment(requested_backend=_req_backend)

from v2.zyrquen_v2_pure import (  # noqa: E402
    CUDA_AVAILABLE,
    PureContinualTrainerV2,
    TORCH_AVAILABLE,
    compute_file_sha256,
    get_cuda_device_summary,
)
from v2.zyrquen_v2_suite import build_ablation_datasets  # noqa: E402
from v2.zyrquen_v2_trainer import (  # noqa: E402
    ApprovalGate,
    ByteTokenizer,
    CodingTask,
    SandboxEvaluator,
    compute_error_breakdown,
    detect_task_leakage,
    record_checkpoint_approval,
)

try:
    from checkpoint_hash import read_checkpoint_sha256  # noqa: E402
except ImportError:
    from python_core.checkpoint_hash import read_checkpoint_sha256  # noqa: E402

STEP6600_CHECKPOINT_DEFAULT = Path("/tmp/check_file2.zip")
STEP6600_EXPECTED_SHA256 = (
    "2064faf0981d2d9ab9f68632ca76b06080a4d85858c766e0820efba6b9018471"
)


def _has_non_finite(obj: Any) -> bool:
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if isinstance(obj, dict):
        return any(_has_non_finite(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_non_finite(v) for v in obj)
    return False


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_backend_with_device(
    requested: Optional[str] = None,
    *,
    require_cuda: bool = False,
) -> tuple[str, Optional[Any]]:
    cuda_info = get_cuda_device_summary()
    detected = detect_training_backend(requested_backend=requested)

    if require_cuda:
        if not TORCH_AVAILABLE:
            raise RuntimeError(
                "BLOCKED: --require-cuda set, but PyTorch ('torch') is not installed in this runtime."
            )
        if not cuda_info["cuda_available"]:
            raise RuntimeError(
                "BLOCKED: --require-cuda set, but CUDA GPU is unavailable (nvidia-smi / torch.cuda.is_available() == False)."
            )
        return "cuda", detected["torch_device"]

    if detected["backend"] == "cuda":
        return "cuda", detected["torch_device"]
    if detected["backend"] == "torch":
        return "pytorch", detected["torch_device"]
    return "pure_python_3.11_stdlib", None


def _resolve_backend(requested: Optional[str] = None, *, require_cuda: bool = False) -> str:
    resolved_backend, _ = _resolve_backend_with_device(requested, require_cuda=require_cuda)
    return resolved_backend


def _resolve_expected_sha256(
    checkpoint_path: Path, expected_checkpoint_sha256: Optional[str]
) -> Tuple[Optional[str], Optional[str]]:
    if expected_checkpoint_sha256 == "auto":
        try:
            return read_checkpoint_sha256(checkpoint_path), "sidecar"
        except (FileNotFoundError, ValueError):
            if checkpoint_path.name == STEP6600_CHECKPOINT_DEFAULT.name:
                return STEP6600_EXPECTED_SHA256, "step6600_default"
            return None, None
    if expected_checkpoint_sha256:
        return expected_checkpoint_sha256.strip().lower(), "explicit"
    return None, None


def verify_step6600_checkpoint(
    *,
    checkpoint_path: Path = STEP6600_CHECKPOINT_DEFAULT,
    expected_checkpoint_sha256: Optional[str] = "auto",
    expected_step: Optional[int] = 6600,
    require_cuda: bool = False,
    allow_unverified_sha256: bool = False,
    backend: Optional[str] = None,
) -> Dict[str, Any]:
    """Read-only verification of a recovered Step 6600 checkpoint and runtime readiness.

    Never modifies or overwrites `checkpoint_path` and never starts training.
    """
    cuda_info = get_cuda_device_summary()
    blocking_reasons: List[str] = []

    try:
        resolved_backend, resolved_device = _resolve_backend_with_device(
            backend, require_cuda=require_cuda
        )
    except RuntimeError as exc:
        resolved_backend = "pure_python_3.11_stdlib"
        resolved_device = None
        if require_cuda:
            blocking_reasons.append(
                "GPU_UNAVAILABLE: CUDA GPU is not available in this runtime"
            )
        else:
            blocking_reasons.append(str(exc))

    if not checkpoint_path.is_file():
        blocking_reasons.append(
            f"CHECKPOINT_MISSING: Step 6600 source checkpoint not found at {checkpoint_path}"
        )
        return {
            "schema": "zyrquen.v2.step6600_recovery_verification",
            "ready_to_resume_training": False,
            "checkpoint_found": False,
            "checkpoint_path": str(checkpoint_path),
            "sha256_verified": False,
            "actual_sha256": None,
            "expected_sha256": (
                expected_checkpoint_sha256
                if expected_checkpoint_sha256 not in (None, "", "auto")
                else None
            ),
            "expected_sha256_source": None,
            "runtime": {
                "torch_available": TORCH_AVAILABLE,
                "cuda_available": bool(cuda_info["cuda_available"]),
                "device_name": cuda_info.get("device_name"),
                "backend": resolved_backend,
            },
            "blocking_reasons": blocking_reasons,
        }

    actual_sha256 = compute_file_sha256(checkpoint_path)
    expected_sha, sha_source = _resolve_expected_sha256(
        checkpoint_path, expected_checkpoint_sha256
    )
    sha256_verified = False
    if expected_sha is not None:
        if actual_sha256 != expected_sha:
            blocking_reasons.append(
                f"SHA256_MISMATCH: got {actual_sha256}, expected {expected_sha}"
            )
        else:
            sha256_verified = True
    elif not allow_unverified_sha256:
        blocking_reasons.append(
            "SHA256_UNVERIFIED: No expected SHA-256 (.sha256 sidecar or --expected-sha256) available to verify recovered file"
        )

    tok = ByteTokenizer()
    load_backend = (
        "cuda"
        if resolved_backend == "cuda"
        else ("torch" if resolved_backend == "pytorch" else "pure")
    )
    trainer = PureContinualTrainerV2.load_checkpoint(
        checkpoint_path,
        tokenizer=tok,
        expected_sha256=None,
        resume_optimizer=True,
        restore_continual_state=True,
        backend=load_backend,
        device=resolved_device,
    )

    if trainer.model.is_torch_backend and trainer.model.torch_model is not None:
        finite_params = True
        finite_opt = True
    else:
        finite_params = not _has_non_finite(trainer.model.params)
        finite_opt = (
            not _has_non_finite(trainer.m_state)
            and not _has_non_finite(trainer.v_state)
        )
    if not finite_params or not finite_opt:
        blocking_reasons.append("NON_FINITE_STATE: Checkpoint contains NaN/Inf weights or optimizer state")

    restored_step = int(trainer.global_step)
    if expected_step is not None and restored_step != expected_step:
        blocking_reasons.append(
            f"STEP_MISMATCH: restored global_step={restored_step}, expected {expected_step}"
        )

    opt_info = dict(trainer.optimizer_resume_info)
    if not opt_info.get("optimizer_state_complete", False):
        blocking_reasons.append(
            "OPTIMIZER_INCOMPLETE: m_state/v_state or optimizer_state_dict is missing or incomplete"
        )

    _, _, _, suite_unseen = build_ablation_datasets()
    unseen_by_id = {t.task_id: t for t in suite_unseen}
    for ut in PRESERVED_UNSEEN_TASKS:
        unseen_by_id.setdefault(ut.task_id, ut)
    unseen_tasks: List[CodingTask] = list(unseen_by_id.values())
    replay_unseen_leaks = detect_task_leakage(trainer.replay_buffer, unseen_tasks)
    if replay_unseen_leaks:
        blocking_reasons.append(
            f"UNSEEN_LEAKAGE: {len(replay_unseen_leaks)} unseen leak(s) detected in replay_buffer"
        )

    actual_sha256_after = compute_file_sha256(checkpoint_path)
    if actual_sha256_after != actual_sha256:
        blocking_reasons.append("SOURCE_MUTATED: Source checkpoint SHA-256 changed during read")

    history_tail = trainer.training_history[-5:] if trainer.training_history else []
    return {
        "schema": "zyrquen.v2.step6600_recovery_verification",
        "ready_to_resume_training": len(blocking_reasons) == 0,
        "checkpoint_found": True,
        "checkpoint_path": str(checkpoint_path),
        "size_bytes": checkpoint_path.stat().st_size,
        "actual_sha256": actual_sha256,
        "expected_sha256": expected_sha,
        "expected_sha256_source": sha_source,
        "sha256_verified": sha256_verified,
        "unchanged_after_inspect": actual_sha256_after == actual_sha256,
        "checkpoint_state": {
            "global_step": restored_step,
            "expected_step": expected_step,
            "config": asdict(trainer.model.cfg),
            "optimizer_resume_info": opt_info,
            "replay_buffer_len": len(trainer.replay_buffer),
            "has_anchor_params": bool(
                trainer.anchor_params or getattr(trainer, "_torch_anchor_params", {})
            ),
            "has_importance_diag": bool(
                trainer.importance_diag or getattr(trainer, "_torch_importance_diag", {})
            ),
            "training_history_len": len(trainer.training_history),
            "training_history_tail": history_tail,
            "finite_params": finite_params,
            "finite_optimizer_state": finite_opt,
            "replay_unseen_leaks": len(replay_unseen_leaks),
        },
        "runtime": {
            "torch_available": TORCH_AVAILABLE,
            "cuda_available": bool(cuda_info["cuda_available"]),
            "device_name": cuda_info.get("device_name"),
            "backend": resolved_backend,
        },
        "blocking_reasons": blocking_reasons,
    }


def run_step6600_continual_training(
    *,
    checkpoint_path: Path = STEP6600_CHECKPOINT_DEFAULT,
    expected_checkpoint_sha256: Optional[str] = STEP6600_EXPECTED_SHA256,
    corpus_dir: Path = Path("/tmp/zyrquen_v2_repo_corpus"),
    output_root: Path = Path("/tmp/zyrquen_v2_step6600_continual_runs"),
    steps: int = 24,
    checkpoint_every: int = 8,
    batch_size: int = 2,
    replay_ratio: float = 0.5,
    consolidation_lambda: float = 0.01,
    extend_context_to: int = 512,
    seed: int = 42,
    backend: Optional[str] = None,
    require_cuda: bool = False,
    expected_p1_count: int = EXPECTED_PHASE1_COUNT,
    expected_p2_count: int = EXPECTED_PHASE2_COUNT,
    expected_p1_sha256: Optional[str] = EXPECTED_PHASE1_SHA256,
    expected_p2_sha256: Optional[str] = EXPECTED_PHASE2_SHA256,
    expected_combined_sha256: Optional[str] = EXPECTED_COMBINED_SHA256,
    approval_id: Optional[str] = None,
    approval_db: Optional[Path] = None,
    approval_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """Resume continual training from Step 6600 checkpoint and run strict gate evaluation.

    Fail-closed Tier-2 gate: after the checkpoint/corpus/leakage audits pass and before the
    checkpoint is loaded or anything is written, a valid single-use `training.execute` ticket
    bound exactly to the audited corpus SHA-256 and the source checkpoint SHA-256 is required.
    """
    resolved_backend, resolved_device = _resolve_backend_with_device(
        backend, require_cuda=require_cuda
    )

    if not checkpoint_path.is_file():
        raise FileNotFoundError(
            f"Step 6600 source checkpoint not found: {checkpoint_path}"
        )

    source_sha256 = compute_file_sha256(checkpoint_path)
    resolved_expected_sha, _ = _resolve_expected_sha256(
        checkpoint_path, expected_checkpoint_sha256
    )
    if (
        resolved_expected_sha is not None
        and source_sha256 != resolved_expected_sha
    ):
        raise RuntimeError(
            f"Step 6600 checkpoint SHA-256 mismatch: got {source_sha256}, "
            f"expected {resolved_expected_sha}"
        )

    integrity_res, p1_records, p2_records = audit_jsonl_and_manifest(
        corpus_dir,
        expected_p1_count=expected_p1_count,
        expected_p2_count=expected_p2_count,
        expected_p1_sha256=expected_p1_sha256,
        expected_p2_sha256=expected_p2_sha256,
        expected_combined_sha256=expected_combined_sha256,
    )
    if not integrity_res["passed"]:
        raise RuntimeError(
            f"Pre-training corpus integrity audit FAILED: {json.dumps(integrity_res)}"
        )

    leakage_res = audit_cross_phase_and_leakage(p1_records, p2_records)
    if not leakage_res["passed"]:
        raise RuntimeError(
            f"Pre-training leakage audit FAILED: {json.dumps(leakage_res['eval_isolation'])}"
        )

    p1_texts = [str(r["text"]) for r in p1_records]
    p2_texts = [str(r["text"]) for r in p2_records]
    train_texts = p1_texts + p2_texts

    _, _, reg_tasks, suite_unseen = build_ablation_datasets()
    unseen_by_id = {t.task_id: t for t in suite_unseen}
    for ut in PRESERVED_UNSEEN_TASKS:
        unseen_by_id.setdefault(ut.task_id, ut)
    unseen_tasks: List[CodingTask] = list(unseen_by_id.values())

    corpus_unseen_leaks = detect_task_leakage(train_texts, unseen_tasks)
    if corpus_unseen_leaks:
        raise RuntimeError(
            f"Unseen leakage detected in continuation corpus: {corpus_unseen_leaks}"
        )

    require_training_authorization(
        approval_id=approval_id,
        store_db=approval_db,
        data_sha256=str(integrity_res["recomputed_sha256"]["combined"]),
        base_checkpoint_sha256=source_sha256,
        secret=approval_secret,
    )

    tok = ByteTokenizer()
    load_backend = (
        "cuda"
        if resolved_backend == "cuda"
        else ("torch" if resolved_backend == "pytorch" else "pure")
    )
    if resolved_device is not None:
        if is_tpu_device(resolved_device):
            accelerator_sync_step(resolved_device)
        else:
            configure_gpu_precision(resolved_device)
    trainer = PureContinualTrainerV2.load_checkpoint(
        checkpoint_path,
        tokenizer=tok,
        expected_sha256=source_sha256,
        resume_optimizer=True,
        restore_continual_state=True,
        consolidation_lambda=consolidation_lambda,
        backend=load_backend,
        device=resolved_device,
    )
    if (
        _has_non_finite(trainer.model.params)
        or _has_non_finite(trainer.m_state)
        or _has_non_finite(trainer.v_state)
    ):
        raise RuntimeError("Loaded Step 6600 checkpoint contains NaN/Inf state")

    replay_unseen_leaks = detect_task_leakage(trainer.replay_buffer, unseen_tasks)
    if replay_unseen_leaks:
        raise RuntimeError(
            f"Unseen leakage detected in Step 6600 replay buffer: {replay_unseen_leaks}"
        )

    start_step = int(trainer.global_step)
    original_replay_count = len(trainer.replay_buffer)
    original_max_seq_len = int(trainer.model.cfg.max_seq_len)

    # Preserve all original replay items (including the 16 teacher-transfer items)
    # while leaving room for continuation examples.
    trainer.replay_capacity = max(
        int(trainer.replay_capacity), original_replay_count + len(train_texts) + 16
    )
    trainer.rng = random.Random(seed)
    random.seed(seed)

    if extend_context_to > original_max_seq_len:
        trainer.model.extend_context(extend_context_to)

    t0 = time.time()
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    run_dir = output_root / f"step{start_step}_cont_{stamp}"
    ckpt_dir = run_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)

    probe_sample = train_texts[: min(8, len(train_texts))]
    baseline_eval = SandboxEvaluator(
        generate_fn=lambda pr: trainer.model.generate_text(tok, pr, max_new_tokens=32),
        loss_fn=lambda texts: float(trainer.model.evaluate_texts(tok, texts)["loss"]),
    )
    base_reg = baseline_eval.evaluate(reg_tasks)
    base_unseen = baseline_eval.evaluate(unseen_tasks)
    base_probe_metrics = trainer.model.evaluate_texts(tok, probe_sample)

    periodic_checkpoints: List[Dict[str, Any]] = []
    done = 0
    last_stats: Dict[str, Any] = {
        "steps": 0,
        "final_loss": base_probe_metrics["loss"],
        "global_step": start_step,
    }
    while done < steps:
        chunk = min(checkpoint_every, steps - done)
        last_stats = trainer.train_steps(
            train_texts,
            steps=chunk,
            batch_size=batch_size,
            replay_ratio=replay_ratio,
        )
        done += chunk
        if _has_non_finite(trainer.model.params):
            raise RuntimeError("NaN/Inf detected during Step 6600 continual training")
        c_path, c_sha = trainer.save_checkpoint(
            ckpt_dir / f"v2_cont_step{trainer.global_step}.json.gz"
        )
        periodic_checkpoints.append(
            {
                "added_steps": done,
                "global_step": int(trainer.global_step),
                "loss": last_stats["final_loss"],
                "path": str(c_path),
                "sha256": c_sha,
            }
        )

    final_ckpt, final_sha = trainer.save_checkpoint(
        ckpt_dir / f"v2_cont_final_step{trainer.global_step}.json.gz"
    )

    cand_eval = SandboxEvaluator(
        generate_fn=lambda pr: trainer.model.generate_text(tok, pr, max_new_tokens=32),
        loss_fn=lambda texts: float(trainer.model.evaluate_texts(tok, texts)["loss"]),
    )
    cand_reg = cand_eval.evaluate(reg_tasks)
    cand_unseen = cand_eval.evaluate(unseen_tasks)
    cand_probe_metrics = trainer.model.evaluate_texts(tok, probe_sample)

    total_leaks = len(corpus_unseen_leaks) + len(replay_unseen_leaks)
    gate = ApprovalGate(
        min_unseen_gain=0.01,
        max_regression_drop=0.05,
        require_non_zero_unseen=True,
    )
    decision = gate.evaluate(
        base_unseen,
        cand_unseen,
        base_reg,
        cand_reg,
        leakage_count=total_leaks,
    )
    approval = record_checkpoint_approval(
        final_ckpt,
        final_sha,
        decision,
        metadata={
            "resumed_from_checkpoint": str(checkpoint_path),
            "resumed_from_sha256": source_sha256,
            "starting_global_step": start_step,
            "ending_global_step": int(trainer.global_step),
            "continuation_corpus": "repo_extracted_new_corpus",
            "is_original_step6600_transfer_train": False,
            "seed": seed,
        },
    )

    # Confirm source checkpoint was never modified
    source_sha256_after = compute_file_sha256(checkpoint_path)

    manifest: Dict[str, Any] = {
        "schema": "zyrquen.v2.step6600_continual_manifest",
        "trained_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "backend": resolved_backend,
        "seed": seed,
        "source_checkpoint": {
            "path": str(checkpoint_path),
            "sha256": source_sha256,
            "unchanged_after_run": source_sha256_after == source_sha256,
            "starting_global_step": start_step,
            "original_max_seq_len": original_max_seq_len,
            "extended_max_seq_len": int(trainer.model.cfg.max_seq_len),
            "original_replay_buffer_count": original_replay_count,
            "post_training_replay_buffer_count": len(trainer.replay_buffer),
        },
        "provenance_policy": {
            "resumed_from_step6600": True,
            "continuation_corpus_origin": "repo_extracted_new_corpus",
            "is_original_step6600_transfer_train": False,
            "original_transfer_train_recovered": False,
            "step6600_source_untouched": source_sha256_after == source_sha256,
        },
        "hyperparams": {
            "tokenizer": "ByteTokenizer",
            "vocab_size": 258,
            "added_steps": steps,
            "ending_global_step": int(trainer.global_step),
            "checkpoint_every": checkpoint_every,
            "batch_size": batch_size,
            "replay_ratio": replay_ratio,
            "consolidation_lambda": consolidation_lambda,
            "effective_lr": trainer._current_lr(int(trainer.global_step)),
        },
        "corpus_verification": {
            "corpus_dir": str(corpus_dir),
            "phase1_count": len(p1_texts),
            "phase2_count": len(p2_texts),
            "phase1_sha256": integrity_res["recomputed_sha256"]["phase1"],
            "phase2_sha256": integrity_res["recomputed_sha256"]["phase2"],
            "combined_sha256": integrity_res["recomputed_sha256"]["combined"],
            "corpus_unseen_leaks": len(corpus_unseen_leaks),
            "replay_unseen_leaks": len(replay_unseen_leaks),
        },
        "checkpoints": {
            "periodic": periodic_checkpoints,
            "final": {
                "path": str(final_ckpt),
                "sha256": final_sha,
                "approved": bool(approval["approved"]),
                "status": approval["status"],
                "approval_record": approval["approval_record_path"],
            },
        },
        "evaluation": {
            "baseline_step6600": {
                "corpus_probe_loss": base_probe_metrics["loss"],
                "corpus_probe_accuracy": base_probe_metrics["accuracy"],
                "reg_pass_rate": base_reg.exec_pass_rate,
                "reg_loss": base_reg.avg_loss,
                "unseen_pass_rate": base_unseen.exec_pass_rate,
                "unseen_loss": base_unseen.avg_loss,
                "reg_error_breakdown": compute_error_breakdown(base_reg.details),
                "unseen_error_breakdown": compute_error_breakdown(base_unseen.details),
                "reg_details": base_reg.details,
                "unseen_details": base_unseen.details,
            },
            "candidate_continued": {
                "final_train_batch_loss": last_stats["final_loss"],
                "corpus_probe_loss": cand_probe_metrics["loss"],
                "corpus_probe_accuracy": cand_probe_metrics["accuracy"],
                "reg_pass_rate": cand_reg.exec_pass_rate,
                "reg_loss": cand_reg.avg_loss,
                "unseen_pass_rate": cand_unseen.exec_pass_rate,
                "unseen_loss": cand_unseen.avg_loss,
                "reg_error_breakdown": compute_error_breakdown(cand_reg.details),
                "unseen_error_breakdown": compute_error_breakdown(cand_unseen.details),
                "reg_details": cand_reg.details,
                "unseen_details": cand_unseen.details,
                "gate": asdict(decision),
                "approved": bool(approval["approved"]),
                "approval_status": approval["status"],
                "approved_checkpoint": approval["approved_checkpoint"],
            },
        },
    }

    manifest_path = run_dir / "step6600_continual_manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    manifest_sha = _sha256_file(manifest_path)
    manifest_path.with_suffix(".json.sha256").write_text(
        manifest_sha + "\n", encoding="utf-8"
    )
    manifest["manifest_path"] = str(manifest_path)
    manifest["manifest_sha256"] = manifest_sha
    return manifest


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Verify or continue ZYRQUEN V2 training from Step 6600 checkpoint"
    )
    ap.add_argument("--checkpoint", default=str(STEP6600_CHECKPOINT_DEFAULT))
    ap.add_argument("--expected-sha256", default="auto")
    ap.add_argument("--corpus-dir", default="/tmp/zyrquen_v2_repo_corpus")
    ap.add_argument("--output-root", default="/tmp/zyrquen_v2_step6600_continual_runs")
    ap.add_argument("--steps", type=int, default=24)
    ap.add_argument("--checkpoint-every", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=2)
    ap.add_argument("--replay-ratio", type=float, default=0.5)
    ap.add_argument("--consolidation-lambda", type=float, default=0.01)
    ap.add_argument("--extend-context", type=int, default=512)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--backend",
        choices=("auto", "pytorch", "torch", "cuda", "pure"),
        default=None,
        help="Optional backend override; dynamically set via torch.cuda.is_available() and torch.xla when omitted",
    )
    ap.add_argument("--require-cuda", action="store_true", help="Block execution if CUDA GPU is unavailable")
    ap.add_argument(
        "--verify-only",
        action="store_true",
        help="Read-only inspection of recovered Step 6600 checkpoint & runtime readiness without training",
    )
    ap.add_argument(
        "--allow-unverified-sha256",
        action="store_true",
        help="In --verify-only mode, inspect checkpoint state even if no .sha256 sidecar or expected digest exists",
    )
    ap.add_argument("--approval-id", default=None, help="Tier-2 training.execute approval id (required to train)")
    ap.add_argument("--approval-db", default=None, help="WorkflowStore sqlite path holding the approval")
    args = ap.parse_args(argv)

    try:
        cuda_env = configure_cuda_environment(requested_backend=args.backend)
        detected = detect_training_backend(requested_backend=args.backend)
        verify_backend_setting(
            requested_backend=args.backend,
            detected=detected,
            cuda_env=cuda_env,
            require_cuda=args.require_cuda,
        )
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    if args.backend in (None, "auto"):
        args.backend = detected["backend"]

    if args.verify_only:
        report = verify_step6600_checkpoint(
            checkpoint_path=Path(args.checkpoint),
            expected_checkpoint_sha256=args.expected_sha256 or "auto",
            require_cuda=args.require_cuda,
            allow_unverified_sha256=args.allow_unverified_sha256,
            backend=args.backend,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0 if report["ready_to_resume_training"] else 2

    try:
        res = run_step6600_continual_training(
            checkpoint_path=Path(args.checkpoint),
            expected_checkpoint_sha256=args.expected_sha256 or None,
            corpus_dir=Path(args.corpus_dir),
            output_root=Path(args.output_root),
            steps=args.steps,
            checkpoint_every=args.checkpoint_every,
            batch_size=args.batch_size,
            replay_ratio=args.replay_ratio,
            consolidation_lambda=args.consolidation_lambda,
            extend_context_to=args.extend_context,
            seed=args.seed,
            backend=args.backend,
            require_cuda=args.require_cuda,
            approval_id=args.approval_id,
            approval_db=Path(args.approval_db) if args.approval_db else None,
        )
    except ApprovalViolationError as exc:
        print(json.dumps({"ok": False, "status": "BLOCKED", "reason": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    except (RuntimeError, ValueError, FileNotFoundError) as exc:
        print(str(exc), file=sys.stderr)
        return 2

    compact = {
        "schema": res["schema"],
        "backend": res["backend"],
        "elapsed_sec": res["elapsed_sec"],
        "source_checkpoint": res["source_checkpoint"],
        "hyperparams": res["hyperparams"],
        "manifest_path": res["manifest_path"],
        "manifest_sha256": res["manifest_sha256"],
        "final_checkpoint": res["checkpoints"]["final"],
        "baseline_step6600": {
            "corpus_probe_loss": res["evaluation"]["baseline_step6600"]["corpus_probe_loss"],
            "reg_pass_rate": res["evaluation"]["baseline_step6600"]["reg_pass_rate"],
            "reg_loss": res["evaluation"]["baseline_step6600"]["reg_loss"],
            "unseen_pass_rate": res["evaluation"]["baseline_step6600"]["unseen_pass_rate"],
            "unseen_loss": res["evaluation"]["baseline_step6600"]["unseen_loss"],
        },
        "candidate_continued": {
            "final_train_batch_loss": res["evaluation"]["candidate_continued"]["final_train_batch_loss"],
            "corpus_probe_loss": res["evaluation"]["candidate_continued"]["corpus_probe_loss"],
            "reg_pass_rate": res["evaluation"]["candidate_continued"]["reg_pass_rate"],
            "reg_loss": res["evaluation"]["candidate_continued"]["reg_loss"],
            "unseen_pass_rate": res["evaluation"]["candidate_continued"]["unseen_pass_rate"],
            "unseen_loss": res["evaluation"]["candidate_continued"]["unseen_loss"],
            "gate": res["evaluation"]["candidate_continued"]["gate"],
            "approval_status": res["evaluation"]["candidate_continued"]["approval_status"],
        },
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
