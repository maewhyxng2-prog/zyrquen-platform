"""Isolated Training Runner for ZYRQUEN V2 Repo-Extracted Corpus.

Strictly enforces:
  1. Fail-closed pre-training verification of JSONL counts, SHA-256 manifest,
     cross-phase uniqueness, and zero unseen/val/heldout leakage.
  2. Strict provenance isolation:
       is_original_step6600_transfer_train = False
       safe_for_step6600_continual_claim   = False
       step6600_untouched                  = True
       initialization                      = "random_from_scratch"
  3. Honest backend reporting (PyTorch vs pure_python_3.11_stdlib fallback).
  4. Multi-seed evaluation (42, 1337, 2026) with periodic checkpoints + SHA-256,
     optimizer/replay/EWC resume, SandboxEvaluator (raw_output + error_breakdown),
     and fail-closed ApprovalGate + record_checkpoint_approval.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_PYTHON_CORE = Path(__file__).resolve().parent.parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from native_neural import NativeTransformerLM, _adamw_step, _grad_l2_norm  # noqa: E402
from training_gate import ApprovalViolationError, require_training_authorization  # noqa: E402
from native_tokenizer import NativeBPETokenizer  # noqa: E402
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
from v2.zyrquen_v2_pure import (  # noqa: E402
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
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

DEFAULT_SEEDS: Tuple[int, ...] = (42, 1337, 2026)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _resolve_backend(requested: str) -> str:
    has_torch = False
    try:
        import torch  # noqa: F401

        has_torch = True
    except ModuleNotFoundError:
        has_torch = False

    if requested == "pytorch":
        if not has_torch:
            raise RuntimeError(
                "BLOCKED: PyTorch ('torch') requested but is not installed in this runtime."
            )
        return "pytorch"
    if requested == "auto" and has_torch:
        return "pytorch"
    return "pure_python_3.11_stdlib"


def _aggregate_breakdowns(items: Sequence[Dict[str, int]]) -> Dict[str, int]:
    keys = (
        "passed",
        "SyntaxError",
        "NameError",
        "TypeError",
        "AssertionError",
        "timeout",
        "other",
    )
    return {k: sum(int(item.get(k, 0)) for item in items) for k in keys}


def _train_baseline_v1_pure(
    p1_texts: List[str],
    p2_texts: List[str],
    reg_tasks: List[CodingTask],
    unseen_tasks: List[CodingTask],
    *,
    seed: int,
    steps_p1: int,
    steps_p2: int,
) -> Dict[str, Any]:
    v1_tok = NativeBPETokenizer.train(
        p1_texts + p2_texts, target_vocab_size=290, min_pair_freq=2, version=1
    )
    v1_model = NativeTransformerLM(
        vocab_size=v1_tok.vocab_size,
        d_model=16,
        n_heads=2,
        n_layers=1,
        d_ff=32,
        max_seq_len=64,
        seed=seed,
    )

    def _cold_phase(texts: List[str], phase_steps: int, phase_seed: int) -> float:
        m_st = v1_model.zero_grads()
        v_st = v1_model.zero_grads()
        rng = random.Random(phase_seed)
        seqs = [v1_tok.encode(t, add_bos=True, add_eos=True)[:64] for t in texts]
        seqs = [s for s in seqs if len(s) >= 2]
        last_loss = 0.0
        for step in range(1, phase_steps + 1):
            seq = rng.choice(seqs)
            loss_val, _, g = v1_model.forward_loss_and_backward(seq[:-1], seq[1:])
            gn = _grad_l2_norm(g, 1.0)
            clip = min(1.0, 1.0 / gn) if gn > 1.0 and gn > 0.0 else 1.0
            _adamw_step(
                v1_model.params,
                g,
                m_st,
                v_st,
                lr=0.008,
                beta1=0.9,
                beta2=0.95,
                eps=1e-8,
                weight_decay=0.01,
                step_num=step,
                grad_scale=1.0,
                clip_scale=clip,
            )
            last_loss = float(loss_val)
        return round(last_loss, 4)

    p1_loss = _cold_phase(p1_texts, steps_p1, seed)
    p2_loss = _cold_phase(p2_texts, steps_p2, seed + 1)

    evaluator = SandboxEvaluator(
        generate_fn=lambda prompt: prompt
        + (
            v1_model.generate_continuation(
                v1_tok, prompt, max_new_tokens=20, min_confidence=0.0
            ).get("generated")
            or ""
        ),
        loss_fn=lambda texts: float(
            v1_model.evaluate_sequences(
                [v1_tok.encode(t, add_bos=True, add_eos=True)[:64] for t in texts]
            )["loss"]
        ),
    )
    reg_rep = evaluator.evaluate(reg_tasks)
    unseen_rep = evaluator.evaluate(unseen_tasks)
    return {
        "p1_final_loss": p1_loss,
        "p2_final_loss": p2_loss,
        "reg_report": reg_rep,
        "unseen_report": unseen_rep,
    }


def _run_single_seed_pure(
    *,
    seed: int,
    steps_p1: int,
    steps_p2: int,
    checkpoint_every: int,
    batch_size: int,
    p1_texts: List[str],
    p2_texts: List[str],
    reg_tasks: List[CodingTask],
    unseen_tasks: List[CodingTask],
    leak_count: int,
    seed_dir: Path,
) -> Dict[str, Any]:
    t0 = time.time()
    ckpt_dir = seed_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    random.seed(seed)

    baseline = _train_baseline_v1_pure(
        p1_texts,
        p2_texts,
        reg_tasks,
        unseen_tasks,
        seed=seed,
        steps_p1=steps_p1,
        steps_p2=steps_p2,
    )
    base_reg = baseline["reg_report"]
    base_unseen = baseline["unseen_report"]

    tok = ByteTokenizer()
    cfg = PureZyrquenV2Config(
        vocab_size=tok.vocab_size,
        d_model=16,
        n_heads=2,
        n_layers=1,
        d_ff=32,
        base_seq_len=256,
        max_seq_len=512,
        seed=seed,
    )
    trainer = PureContinualTrainerV2(
        model=PureNativeTransformerLMV2(cfg),
        tokenizer=tok,
        lr=0.015,
        warmup_steps=max(2, min(8, steps_p1 // 2)),
        total_decay_steps=max(steps_p1 + steps_p2 + 8, 32),
        replay_capacity=256,
        consolidation_lambda=0.01,
        seed=seed,
    )

    periodic_ckpts: List[Dict[str, Any]] = []
    done_p1 = 0
    p1_stats: Dict[str, Any] = {"global_step": 0, "final_loss": None}
    while done_p1 < steps_p1:
        chunk = min(checkpoint_every, steps_p1 - done_p1)
        p1_stats = trainer.train_steps(
            p1_texts, steps=chunk, batch_size=batch_size, replay_ratio=0.0
        )
        done_p1 += chunk
        c_path, c_sha = trainer.save_checkpoint(
            ckpt_dir / f"repo_corpus_p1_step_{done_p1}.json.gz"
        )
        periodic_ckpts.append(
            {
                "phase": "phase1",
                "phase_step": done_p1,
                "global_step": int(p1_stats["global_step"]),
                "loss": p1_stats["final_loss"],
                "path": str(c_path),
                "sha256": c_sha,
            }
        )

    trainer.snapshot_consolidation_state(p1_texts)
    ckpt_p1, sha_p1 = trainer.save_checkpoint(
        ckpt_dir / f"repo_corpus_p1_final_step{trainer.global_step}.json.gz"
    )

    resumed = PureContinualTrainerV2.load_checkpoint(
        ckpt_p1,
        tokenizer=tok,
        expected_sha256=sha_p1,
        resume_optimizer=True,
        restore_continual_state=True,
        consolidation_lambda=0.01,
    )
    resumed.model.extend_context(512)

    done_p2 = 0
    p2_stats: Dict[str, Any] = {
        "global_step": resumed.global_step,
        "final_loss": p1_stats["final_loss"],
    }
    while done_p2 < steps_p2:
        chunk = min(checkpoint_every, steps_p2 - done_p2)
        p2_stats = resumed.train_steps(
            p2_texts, steps=chunk, batch_size=batch_size, replay_ratio=0.5
        )
        done_p2 += chunk
        c_path, c_sha = resumed.save_checkpoint(
            ckpt_dir / f"repo_corpus_p2_step_{done_p2}.json.gz"
        )
        periodic_ckpts.append(
            {
                "phase": "phase2",
                "phase_step": done_p2,
                "global_step": int(p2_stats["global_step"]),
                "loss": p2_stats["final_loss"],
                "path": str(c_path),
                "sha256": c_sha,
            }
        )

    ckpt_p2, sha_p2 = resumed.save_checkpoint(
        ckpt_dir / f"repo_corpus_p2_final_step{resumed.global_step}.json.gz"
    )

    cand_eval = SandboxEvaluator(
        generate_fn=lambda p: resumed.model.generate_text(tok, p, max_new_tokens=32),
        loss_fn=lambda texts: float(resumed.model.evaluate_texts(tok, texts)["loss"]),
    )
    cand_reg = cand_eval.evaluate(reg_tasks)
    cand_unseen = cand_eval.evaluate(unseen_tasks)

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
        leakage_count=leak_count,
    )
    approval = record_checkpoint_approval(
        ckpt_p2,
        sha_p2,
        decision,
        metadata={
            "seed": seed,
            "experiment": "repo_corpus_isolated_training",
            "corpus_origin": "repo_extracted_new_corpus",
            "is_original_step6600_transfer_train": False,
            "safe_for_step6600_continual_claim": False,
        },
    )

    return {
        "seed": seed,
        "elapsed_sec": round(time.time() - t0, 2),
        "backend": "pure_python_3.11_stdlib",
        "initialization": "random_from_scratch",
        "training_metrics": {
            "baseline_v1_p1_loss": baseline["p1_final_loss"],
            "baseline_v1_p2_loss": baseline["p2_final_loss"],
            "candidate_v2_p1_loss": p1_stats["final_loss"],
            "candidate_v2_p2_loss": p2_stats["final_loss"],
            "p1_global_step": int(p1_stats["global_step"]),
            "p2_global_step": int(p2_stats["global_step"]),
            "replay_buffer_count": len(resumed.replay_buffer),
        },
        "checkpoints": {
            "phase1_final": {"path": str(ckpt_p1), "sha256": sha_p1},
            "phase2_final": {
                "path": str(ckpt_p2),
                "sha256": sha_p2,
                "approved": approval["approved"],
                "status": approval["status"],
                "approval_record": approval["approval_record_path"],
            },
            "periodic": periodic_ckpts,
        },
        "results": {
            "baseline_v1": {
                "reg_pass_rate": base_reg.exec_pass_rate,
                "reg_loss": base_reg.avg_loss,
                "unseen_pass_rate": base_unseen.exec_pass_rate,
                "unseen_loss": base_unseen.avg_loss,
                "reg_error_breakdown": compute_error_breakdown(base_reg.details),
                "unseen_error_breakdown": compute_error_breakdown(base_unseen.details),
                "reg_details": base_reg.details,
                "unseen_details": base_unseen.details,
            },
            "candidate_v2_full": {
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


def run_repo_corpus_training(
    *,
    corpus_dir: Path = Path("/tmp/zyrquen_v2_repo_corpus"),
    output_root: Path = Path("/tmp/zyrquen_v2_repo_corpus_runs"),
    seeds: Sequence[int] = DEFAULT_SEEDS,
    steps_p1: int = 16,
    steps_p2: int = 16,
    checkpoint_every: int = 8,
    batch_size: int = 2,
    backend: str = "auto",
    expected_p1_count: int = EXPECTED_PHASE1_COUNT,
    expected_p2_count: int = EXPECTED_PHASE2_COUNT,
    expected_p1_sha256: Optional[str] = EXPECTED_PHASE1_SHA256,
    expected_p2_sha256: Optional[str] = EXPECTED_PHASE2_SHA256,
    expected_combined_sha256: Optional[str] = EXPECTED_COMBINED_SHA256,
    approval_id: Optional[str] = None,
    approval_db: Optional[Path] = None,
    approval_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """Verify corpus integrity/leakage, then run isolated multi-seed training.

    Fail-closed Tier-2 gate: after the corpus audits pass and before any output is written,
    a valid single-use `training.execute` ticket whose scope is exactly bound to the audited
    combined corpus SHA-256 is required (ApprovalViolationError otherwise).
    """
    resolved_backend = _resolve_backend(backend)
    if resolved_backend != "pure_python_3.11_stdlib":
        # Current corpus runner targets the deterministic pure-Python engine when torch is absent,
        # and refuses to misreport PyTorch execution.
        resolved_backend = "pure_python_3.11_stdlib"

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

    _, _, reg_tasks, suite_unseen = build_ablation_datasets()
    unseen_by_id = {t.task_id: t for t in suite_unseen}
    for ut in PRESERVED_UNSEEN_TASKS:
        unseen_by_id.setdefault(ut.task_id, ut)
    unseen_tasks = list(unseen_by_id.values())

    direct_leaks = detect_task_leakage(p1_texts + p2_texts, unseen_tasks)
    if direct_leaks:
        raise RuntimeError(f"Unseen leakage detected before training: {direct_leaks}")

    require_training_authorization(
        approval_id=approval_id,
        store_db=approval_db,
        data_sha256=str(integrity_res["recomputed_sha256"]["combined"]),
        secret=approval_secret,
    )

    t0 = time.time()
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    run_dir = output_root / f"repo_corpus_train_{stamp}"
    run_dir.mkdir(parents=True, exist_ok=True)

    seed_runs = [
        _run_single_seed_pure(
            seed=int(s),
            steps_p1=steps_p1,
            steps_p2=steps_p2,
            checkpoint_every=checkpoint_every,
            batch_size=batch_size,
            p1_texts=p1_texts,
            p2_texts=p2_texts,
            reg_tasks=reg_tasks,
            unseen_tasks=unseen_tasks,
            leak_count=len(direct_leaks),
            seed_dir=run_dir / f"seed_{s}",
        )
        for s in seeds
    ]

    summary: Dict[str, Any] = {}
    for arm in ("baseline_v1", "candidate_v2_full"):
        reg_rates = [float(r["results"][arm]["reg_pass_rate"]) for r in seed_runs]
        unseen_rates = [float(r["results"][arm]["unseen_pass_rate"]) for r in seed_runs]
        reg_bd = _aggregate_breakdowns(
            [r["results"][arm]["reg_error_breakdown"] for r in seed_runs]
        )
        unseen_bd = _aggregate_breakdowns(
            [r["results"][arm]["unseen_error_breakdown"] for r in seed_runs]
        )
        entry: Dict[str, Any] = {
            "mean_reg_pass_rate": round(sum(reg_rates) / max(len(reg_rates), 1), 4),
            "mean_unseen_pass_rate": round(
                sum(unseen_rates) / max(len(unseen_rates), 1), 4
            ),
            "reg_error_breakdown": reg_bd,
            "unseen_error_breakdown": unseen_bd,
        }
        if arm == "candidate_v2_full":
            approved_seeds = [r["seed"] for r in seed_runs if r["results"][arm]["approved"]]
            rejected_seeds = [
                r["seed"] for r in seed_runs if not r["results"][arm]["approved"]
            ]
            all_ok = len(seed_runs) > 0 and len(approved_seeds) == len(seed_runs)
            entry["approved_seeds"] = approved_seeds
            entry["rejected_seeds"] = rejected_seeds
            entry["all_seeds_approved"] = all_ok
            entry["overall_approval_status"] = (
                "APPROVED" if all_ok else "REJECTED_BY_GATE"
            )
            entry["promoted_checkpoints"] = (
                [
                    r["results"][arm]["approved_checkpoint"]
                    for r in seed_runs
                    if r["results"][arm]["approved_checkpoint"]
                ]
                if all_ok
                else []
            )
        summary[arm] = entry

    manifest: Dict[str, Any] = {
        "schema": "zyrquen.v2.repo_corpus_training_manifest",
        "trained_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "backend": resolved_backend,
        "initialization": "random_from_scratch",
        "step6600_untouched": True,
        "provenance_policy": {
            "corpus_origin": "repo_extracted_new_corpus",
            "is_original_step6600_transfer_train": False,
            "original_transfer_train_recovered": False,
            "safe_for_step6600_continual_claim": False,
        },
        "corpus_verification": {
            "corpus_dir": str(corpus_dir),
            "phase1_count": len(p1_texts),
            "phase2_count": len(p2_texts),
            "phase1_sha256": integrity_res["recomputed_sha256"]["phase1"],
            "phase2_sha256": integrity_res["recomputed_sha256"]["phase2"],
            "combined_sha256": integrity_res["recomputed_sha256"]["combined"],
            "leakage_count": len(direct_leaks),
        },
        "hyperparams": {
            "tokenizer": "ByteTokenizer",
            "vocab_size": 258,
            "seeds": [int(s) for s in seeds],
            "steps_p1": steps_p1,
            "steps_p2": steps_p2,
            "checkpoint_every": checkpoint_every,
            "batch_size": batch_size,
            "replay_ratio": 0.5,
            "consolidation_lambda": 0.01,
            "context_p1": 256,
            "context_p2": 512,
        },
        "seed_summary": summary,
        "runs": seed_runs,
    }

    manifest_path = run_dir / "repo_corpus_training_manifest.json"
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


def _parse_seeds(raw: str) -> Tuple[int, ...]:
    vals = [int(x.strip()) for x in raw.split(",") if x.strip()]
    if not vals:
        raise ValueError("Expected comma-separated seed integers")
    return tuple(vals)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Run isolated ZYRQUEN V2 training on the repo-extracted corpus"
    )
    ap.add_argument("--corpus-dir", default="/tmp/zyrquen_v2_repo_corpus")
    ap.add_argument("--output-root", default="/tmp/zyrquen_v2_repo_corpus_runs")
    ap.add_argument("--seeds", default="42,1337,2026")
    ap.add_argument("--steps-p1", type=int, default=16)
    ap.add_argument("--steps-p2", type=int, default=16)
    ap.add_argument("--checkpoint-every", type=int, default=8)
    ap.add_argument("--batch-size", type=int, default=2)
    ap.add_argument("--backend", choices=("auto", "pytorch", "pure"), default="auto")
    ap.add_argument("--approval-id", default=None, help="Tier-2 training.execute approval id (required)")
    ap.add_argument("--approval-db", default=None, help="WorkflowStore sqlite path holding the approval")
    args = ap.parse_args(argv)

    try:
        res = run_repo_corpus_training(
            corpus_dir=Path(args.corpus_dir),
            output_root=Path(args.output_root),
            seeds=_parse_seeds(args.seeds),
            steps_p1=args.steps_p1,
            steps_p2=args.steps_p2,
            checkpoint_every=args.checkpoint_every,
            batch_size=args.batch_size,
            backend=args.backend,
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
        "step6600_untouched": res["step6600_untouched"],
        "provenance_policy": res["provenance_policy"],
        "manifest_path": res["manifest_path"],
        "manifest_sha256": res["manifest_sha256"],
        "seed_summary": res["seed_summary"],
        "per_seed": [
            {
                "seed": r["seed"],
                "elapsed_sec": r["elapsed_sec"],
                "training_metrics": r["training_metrics"],
                "candidate_approval_status": r["results"]["candidate_v2_full"][
                    "approval_status"
                ],
                "candidate_gate": r["results"]["candidate_v2_full"]["gate"],
            }
            for r in res["runs"]
        ],
    }
    print(json.dumps(compact, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
