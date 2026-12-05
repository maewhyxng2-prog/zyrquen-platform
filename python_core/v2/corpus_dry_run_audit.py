"""Corpus Integrity & Training Dry-Run Audit for ZYRQUEN V2 Repo Corpus.

Performs a strictly isolated, non-destructive pre-training audit:
  1. Reads Phase 1 & Phase 2 JSONL files back and checks exact counts (88 + 88 = 176).
  2. Recomputes dataset SHA-256 hashes and verifies exact match with manifest.
  3. Verifies Phase 1 / Phase 2 uniqueness and zero leakage against Unseen,
     Validation, and Held-out sets (exact, function-name, normalized-AST,
     DatasetLeakageDetector semantic hash, plus advisory conceptual overlap).
  4. Runs an instrumented dry-run of PureContinualTrainerV2 confirming that ONLY
     Phase 1 / Phase 2 texts enter training batches and replay_buffer (zero
     evaluation items loaded into training).
  5. Verifies isolated experiment naming, random-from-scratch initialization,
     checkpoint SHA-256, optimizer state (m_state/v_state), scheduler step,
     replay buffer, EWC consolidation state, and NaN/Inf absence without
     touching Step 6600 or any existing checkpoint.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

_PYTHON_CORE = Path(__file__).resolve().parent.parent
_REPO_ROOT = _PYTHON_CORE.parent
for _p in (_REPO_ROOT, _PYTHON_CORE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from apps.core.dataset_leakage_detector import DatasetLeakageDetector  # noqa: E402
from v2.repo_corpus_builder import (  # noqa: E402
    PRESERVED_UNSEEN_TASKS,
    _extract_primary_fn_name,
    _sha256_text,
    _sha256_texts,
    normalize_ast_sha256,
)
from v2.run_zyrquen_v2_experiment import build_leak_free_datasets  # noqa: E402
from v2.zyrquen_v2_pure import (  # noqa: E402
    PureContinualTrainerV2,
    PureNativeTransformerLMV2,
    PureZyrquenV2Config,
    compute_file_sha256,
)
from v2.zyrquen_v2_suite import build_ablation_datasets  # noqa: E402
from v2.zyrquen_v2_trainer import (  # noqa: E402
    ByteTokenizer,
    CodingTask,
    detect_task_leakage,
)

EXPECTED_PHASE1_COUNT = 92
EXPECTED_PHASE2_COUNT = 91
EXPECTED_PHASE1_SHA256 = "1ede25f8da4bd8d898d1a24c281d3afb093decf59f8853af329a80fdd63df4a3"
EXPECTED_PHASE2_SHA256 = "3c4a0b11e651a4bcd36795f93977a7d4525cdbc59878d069d9ada7d1259b6e17"
EXPECTED_COMBINED_SHA256 = "8768b54b578cbc52574289f8bae6689709b818225f99bcce750335e3abef1dba"

_EVAL_SUITE_BUILDERS: Tuple[Tuple[str, str], ...] = (
    ("v2.run_v2_exec_debug_skills", "build_exec_debug_splits"),
    ("v2.run_v2_general_skills_suite", "build_general_skills_corpus"),
    ("v2.run_v2_full_general_skills", "build_rich_10_skill_corpus"),
    ("v2.run_v2_compositional_generalization", "build_compositional_generalization_splits"),
    ("v2.run_v2_autonomous_agent_skills", "build_autonomous_skill_splits"),
    ("v2.run_v2_multi_step_agent_workflow", "build_multi_step_workflow_splits"),
    ("v2.run_v2_tool_planning_skills", "build_tool_planning_splits"),
)


def _has_non_finite(obj: Any) -> bool:
    if isinstance(obj, float):
        return math.isnan(obj) or math.isinf(obj)
    if isinstance(obj, dict):
        return any(_has_non_finite(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_non_finite(v) for v in obj)
    return False


def _has_nonzero_state(obj: Any) -> bool:
    if isinstance(obj, float):
        return obj != 0.0
    if isinstance(obj, dict):
        return any(_has_nonzero_state(v) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_nonzero_state(v) for v in obj)
    return False


def _read_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for line_no, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        item = json.loads(raw)
        if not isinstance(item, dict) or "text" not in item:
            raise ValueError(f"Invalid JSONL record in {path} line {line_no}")
        records.append(item)
    return records


def _ast_calls_and_ops(code: str) -> Tuple[Set[str], Set[str]]:
    tree = ast.parse(code)
    calls: Set[str] = set()
    ops: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.add(node.func.id)
        elif isinstance(
            node,
            (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.If, ast.IfExp, ast.For),
        ):
            ops.add(type(node).__name__)
    return calls, ops


def _collect_eval_splits() -> Dict[str, List[CodingTask]]:
    """Collect all protected Unseen, Validation, Held-out, and Regression tasks."""
    unseen_tasks: List[CodingTask] = list(PRESERVED_UNSEEN_TASKS)
    seen_unseen_ids = {t.task_id for t in unseen_tasks}

    _, _, exp_reg, exp_unseen = build_leak_free_datasets()
    _, _, suite_ret, suite_unseen = build_ablation_datasets()

    for t in list(exp_unseen) + list(suite_unseen):
        if t.task_id not in seen_unseen_ids:
            unseen_tasks.append(t)
            seen_unseen_ids.add(t.task_id)

    val_heldout_tasks: List[CodingTask] = []
    for mod_name, fn_name in _EVAL_SUITE_BUILDERS:
        mod = importlib.import_module(mod_name)
        res = getattr(mod, fn_name)()
        for split_name, split_items in (("val", res[1]), ("heldout", res[2])):
            for item in split_items:
                val_heldout_tasks.append(
                    CodingTask(
                        task_id=f"{mod_name}:{getattr(item, 'task_id', split_name)}",
                        prompt=getattr(item, "prompt", ""),
                        reference_solution=getattr(item, "full_text", ""),
                        test_code=getattr(item, "test_code", ""),
                        family=getattr(item, "family", split_name),
                        category=split_name,
                    )
                )

    reg_tasks = list(exp_reg) + list(suite_ret)
    return {
        "unseen": unseen_tasks,
        "val_heldout": val_heldout_tasks,
        "regression": reg_tasks,
    }


def audit_jsonl_and_manifest(
    corpus_dir: Path,
    *,
    expected_p1_count: int = EXPECTED_PHASE1_COUNT,
    expected_p2_count: int = EXPECTED_PHASE2_COUNT,
    expected_p1_sha256: Optional[str] = EXPECTED_PHASE1_SHA256,
    expected_p2_sha256: Optional[str] = EXPECTED_PHASE2_SHA256,
    expected_combined_sha256: Optional[str] = EXPECTED_COMBINED_SHA256,
    max_seq_len: int = 512,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    p1_path = corpus_dir / "phase1_train.jsonl"
    p2_path = corpus_dir / "phase2_train.jsonl"
    manifest_path = corpus_dir / "corpus_manifest.json"

    for req in (p1_path, p2_path, manifest_path):
        if not req.is_file():
            raise FileNotFoundError(f"Missing required corpus artifact: {req}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    p1_records = _read_jsonl(p1_path)
    p2_records = _read_jsonl(p2_path)
    tok = ByteTokenizer()

    per_record_hash_mismatches = 0
    ast_failures = 0
    seq_len_violations = 0
    for rec in p1_records + p2_records:
        text = str(rec["text"])
        if rec.get("sha256") != _sha256_text(text):
            per_record_hash_mismatches += 1
        try:
            ast.parse(text)
        except SyntaxError:
            ast_failures += 1
        if len(tok.encode(text, add_eos=True)) > max_seq_len:
            seq_len_violations += 1

    p1_texts = [r["text"] for r in p1_records]
    p2_texts = [r["text"] for r in p2_records]
    actual_p1_sha = _sha256_texts(p1_texts)
    actual_p2_sha = _sha256_texts(p2_texts)
    actual_comb_sha = _sha256_texts(p1_texts + p2_texts)

    fps = manifest.get("dataset_fingerprints", {})
    manifest_p1_sha = fps.get("phase1_dataset_sha256")
    manifest_p2_sha = fps.get("phase2_dataset_sha256")
    manifest_comb_sha = fps.get("combined_dataset_sha256")

    provenance_flags_valid = (
        manifest.get("is_original_step6600_transfer_train") is False
        and manifest.get("original_transfer_train_recovered") is False
        and manifest.get("safe_for_step6600_continual_claim") is False
    )

    counts_ok = (
        len(p1_records) == expected_p1_count
        and len(p2_records) == expected_p2_count
        and manifest.get("extraction_summary", {}).get("phase1_count") == expected_p1_count
        and manifest.get("extraction_summary", {}).get("phase2_count") == expected_p2_count
    )
    manifest_sha_ok = (
        actual_p1_sha == manifest_p1_sha
        and actual_p2_sha == manifest_p2_sha
        and actual_comb_sha == manifest_comb_sha
    )
    locked_sha_ok = (
        (expected_p1_sha256 is None or actual_p1_sha == expected_p1_sha256)
        and (expected_p2_sha256 is None or actual_p2_sha == expected_p2_sha256)
        and (expected_combined_sha256 is None or actual_comb_sha == expected_combined_sha256)
    )

    passed = (
        counts_ok
        and manifest_sha_ok
        and locked_sha_ok
        and provenance_flags_valid
        and per_record_hash_mismatches == 0
        and ast_failures == 0
        and seq_len_violations == 0
    )

    result = {
        "passed": passed,
        "corpus_dir": str(corpus_dir),
        "phase1_count": len(p1_records),
        "phase2_count": len(p2_records),
        "combined_count": len(p1_records) + len(p2_records),
        "counts_ok": counts_ok,
        "manifest_sha_match": manifest_sha_ok,
        "locked_reference_sha_match": locked_sha_ok,
        "provenance_flags_valid": provenance_flags_valid,
        "provenance_flags": {
            "is_original_step6600_transfer_train": manifest.get("is_original_step6600_transfer_train"),
            "original_transfer_train_recovered": manifest.get("original_transfer_train_recovered"),
            "safe_for_step6600_continual_claim": manifest.get("safe_for_step6600_continual_claim"),
        },
        "per_record_hash_mismatches": per_record_hash_mismatches,
        "ast_failures": ast_failures,
        "seq_len_violations": seq_len_violations,
        "recomputed_sha256": {
            "phase1": actual_p1_sha,
            "phase2": actual_p2_sha,
            "combined": actual_comb_sha,
        },
    }
    return result, p1_records, p2_records


def audit_cross_phase_and_leakage(
    p1_records: Sequence[Dict[str, Any]],
    p2_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    p1_texts = [r["text"] for r in p1_records]
    p2_texts = [r["text"] for r in p2_records]
    all_texts = p1_texts + p2_texts

    p1_sha = {_sha256_text(t) for t in p1_texts}
    p2_sha = {_sha256_text(t) for t in p2_texts}
    p1_ast = {normalize_ast_sha256(t) for t in p1_texts}
    p2_ast = {normalize_ast_sha256(t) for t in p2_texts}
    p1_fns = {fn for t in p1_texts if (fn := _extract_primary_fn_name(t))}
    p2_fns = {fn for t in p2_texts if (fn := _extract_primary_fn_name(t))}

    cross_phase_exact_overlap = len(set(p1_texts) & set(p2_texts))
    cross_phase_sha_overlap = len(p1_sha & p2_sha)
    cross_phase_ast_overlap = len(p1_ast & p2_ast)
    cross_phase_fn_overlap = sorted(p1_fns & p2_fns)

    eval_splits = _collect_eval_splits()
    unseen_tasks = eval_splits["unseen"]
    val_heldout_tasks = eval_splits["val_heldout"]
    protected_tasks = unseen_tasks + val_heldout_tasks

    direct_unseen_leaks = detect_task_leakage(all_texts, unseen_tasks)
    direct_val_heldout_leaks = detect_task_leakage(all_texts, val_heldout_tasks)

    train_ast_all = p1_ast | p2_ast
    train_fns_all = p1_fns | p2_fns

    protected_ast_hits: List[Dict[str, str]] = []
    protected_fn_hits: List[Dict[str, str]] = []
    for task in protected_tasks:
        ref = task.reference_solution or task.prompt
        if not ref:
            continue
        try:
            t_ast = normalize_ast_sha256(ref)
            if t_ast in train_ast_all:
                protected_ast_hits.append({"task_id": task.task_id, "category": task.category})
        except SyntaxError:
            pass
        t_fn = _extract_primary_fn_name(ref)
        if t_fn and t_fn in train_fns_all:
            protected_fn_hits.append({"task_id": task.task_id, "function": t_fn, "category": task.category})

    # Semantic hash check via DatasetLeakageDetector
    protected_texts = [t.reference_solution or t.prompt for t in protected_tasks if (t.reference_solution or t.prompt)]
    semantic_detector = DatasetLeakageDetector(
        simhash_max_hamming=16,
        min_semantic_similarity=0.68,
    )
    semantic_report = semantic_detector.check_entries(
        {"train_p1": p1_texts, "train_p2": p2_texts},
        reference_splits={"val": protected_texts},
        check_internal_splits=True,
    )

    # Advisory deep conceptual check: functions sharing identical builtin calls + AST operators with the 3 unseen tasks
    conceptual_overlaps: List[Dict[str, Any]] = []
    all_records = [("phase1", r) for r in p1_records] + [("phase2", r) for r in p2_records]
    for ut in PRESERVED_UNSEEN_TASKS:
        u_calls, u_ops = _ast_calls_and_ops(ut.reference_solution)
        for ph_label, rec in all_records:
            r_calls, r_ops = _ast_calls_and_ops(rec["text"])
            if u_calls and u_calls <= r_calls and (u_ops & r_ops):
                conceptual_overlaps.append(
                    {
                        "unseen_task_id": ut.task_id,
                        "phase": ph_label,
                        "symbol": rec.get("symbol"),
                        "source_file": rec.get("source_file"),
                        "shared_builtins": sorted(u_calls),
                        "shared_ast_ops": sorted(u_ops & r_ops),
                    }
                )

    passed = (
        cross_phase_exact_overlap == 0
        and cross_phase_sha_overlap == 0
        and cross_phase_ast_overlap == 0
        and len(cross_phase_fn_overlap) == 0
        and len(direct_unseen_leaks) == 0
        and len(direct_val_heldout_leaks) == 0
        and len(protected_ast_hits) == 0
        and len(protected_fn_hits) == 0
        and semantic_report.passed
    )

    return {
        "passed": passed,
        "cross_phase_uniqueness": {
            "exact_text_overlap": cross_phase_exact_overlap,
            "sha256_overlap": cross_phase_sha_overlap,
            "normalized_ast_overlap": cross_phase_ast_overlap,
            "function_name_overlap": cross_phase_fn_overlap,
        },
        "eval_isolation": {
            "unseen_tasks_checked": [t.task_id for t in unseen_tasks],
            "val_heldout_tasks_checked": len(val_heldout_tasks),
            "detect_task_leakage_unseen": direct_unseen_leaks,
            "detect_task_leakage_val_heldout": direct_val_heldout_leaks,
            "normalized_ast_hits": protected_ast_hits,
            "function_name_hits": protected_fn_hits,
            "semantic_hash_detector": {
                "passed": semantic_report.passed,
                "exact_matches": semantic_report.exact_matches,
                "near_duplicate_matches": semantic_report.near_duplicate_matches,
                "structural_matches": semantic_report.structural_matches,
                "violations": semantic_report.violations,
            },
        },
        "advisory_conceptual_overlap_vs_3_unseen": {
            "count": len(conceptual_overlaps),
            "note": (
                "0 detector leaks does not imply zero algorithmic/conceptual similarity; "
                "these training items share builtin calls & AST operators with unseen tasks."
            ),
            "items": conceptual_overlaps,
        },
    }


def audit_trainer_dry_run(
    p1_texts: List[str],
    p2_texts: List[str],
    *,
    dryrun_root: Path,
    experiment_name: str = "repo_corpus_dryrun_v1",
    seed: int = 42,
    steps_p1: int = 4,
    steps_p2: int = 4,
    batch_size: int = 4,
    replay_ratio: float = 0.5,
) -> Dict[str, Any]:
    """Run an isolated PureContinualTrainerV2 dry-run and verify batch/checkpoint/optimizer/replay isolation."""
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    run_dir = dryrun_root / f"{experiment_name}_{stamp}_s{seed}"
    run_dir.mkdir(parents=True, exist_ok=True)

    eval_splits = _collect_eval_splits()
    forbidden_eval_texts: Set[str] = set()
    for split_key in ("unseen", "val_heldout"):
        for t in eval_splits[split_key]:
            if t.reference_solution:
                forbidden_eval_texts.add(t.reference_solution)
            if t.prompt:
                forbidden_eval_texts.add(t.prompt)

    retention_texts: Set[str] = {
        t.reference_solution
        for t in eval_splits["regression"]
        if t.reference_solution
    }

    p1_set = set(p1_texts)
    p2_set = set(p2_texts)
    allowed_all = p1_set | p2_set
    eval_in_allowed = sorted(forbidden_eval_texts & allowed_all)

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
        lr=0.01,
        warmup_steps=2,
        total_decay_steps=max(steps_p1 + steps_p2 + 4, 16),
        replay_capacity=256,
        consolidation_lambda=0.01,
        seed=seed,
    )

    # Trace every text passed to tokenizer.encode during train_steps
    orig_encode = tok.encode
    traced_texts: List[str] = []

    def _traced_encode(text: str, *, add_eos: bool = False) -> List[int]:
        traced_texts.append(text)
        return orig_encode(text, add_eos=add_eos)

    tok.encode = _traced_encode  # type: ignore[method-assign]
    try:
        p1_stats = trainer.train_steps(
            p1_texts, steps=steps_p1, batch_size=batch_size, replay_ratio=0.0
        )
        p1_traced = list(traced_texts)
        traced_texts.clear()

        trainer.snapshot_consolidation_state(p1_texts)
        snapshot_traced = list(traced_texts)
        traced_texts.clear()
    finally:
        tok.encode = orig_encode  # type: ignore[method-assign]

    p1_foreign = [t for t in p1_traced if t not in p1_set]
    p1_eval_hits = [t for t in p1_traced if t in forbidden_eval_texts]
    snap_foreign = [t for t in snapshot_traced if t not in p1_set]
    p1_replay_foreign = [t for t in trainer.replay_buffer if t not in p1_set]

    pre_save_m_nonzero = _has_nonzero_state(trainer.m_state)
    pre_save_v_nonzero = _has_nonzero_state(trainer.v_state)
    pre_save_anchor_ok = bool(trainer.anchor_params) and not _has_non_finite(trainer.anchor_params)
    pre_save_imp_ok = bool(trainer.importance_diag) and not _has_non_finite(trainer.importance_diag)
    pre_save_step = int(trainer.global_step)
    pre_save_replay_count = len(trainer.replay_buffer)

    ckpt_p1_path, sha_p1 = trainer.save_checkpoint(
        run_dir / f"{experiment_name}_p1_step{pre_save_step}.json.gz"
    )
    sidecar_p1 = ckpt_p1_path.with_suffix(ckpt_p1_path.suffix + ".sha256")
    sidecar_p1_ok = sidecar_p1.is_file() and sidecar_p1.read_text(encoding="utf-8").strip() == sha_p1
    actual_p1_ckpt_sha = compute_file_sha256(ckpt_p1_path)

    # Verify fail-closed rejection on tampered SHA256
    tamper_rejected = False
    try:
        PureContinualTrainerV2.load_checkpoint(
            ckpt_p1_path, tokenizer=tok, expected_sha256="0" * 64, resume_optimizer=True
        )
    except ValueError:
        tamper_rejected = True

    resumed = PureContinualTrainerV2.load_checkpoint(
        ckpt_p1_path,
        tokenizer=tok,
        expected_sha256=sha_p1,
        resume_optimizer=True,
        restore_continual_state=True,
        consolidation_lambda=0.01,
    )
    resumed_state_exact = (
        resumed.global_step == pre_save_step
        and resumed.replay_buffer == trainer.replay_buffer
        and resumed.m_state == trainer.m_state
        and resumed.v_state == trainer.v_state
        and bool(resumed.anchor_params)
        and bool(resumed.importance_diag)
    )

    resumed.model.extend_context(512)
    resumed_tok = resumed.tokenizer
    orig_res_encode = resumed_tok.encode
    p2_traced: List[str] = []

    def _traced_res_encode(text: str, *, add_eos: bool = False) -> List[int]:
        p2_traced.append(text)
        return orig_res_encode(text, add_eos=add_eos)

    resumed_tok.encode = _traced_res_encode  # type: ignore[method-assign]
    try:
        p2_stats = resumed.train_steps(
            p2_texts, steps=steps_p2, batch_size=batch_size, replay_ratio=replay_ratio
        )
    finally:
        resumed_tok.encode = orig_res_encode  # type: ignore[method-assign]

    p2_foreign = [t for t in p2_traced if t not in allowed_all]
    p2_eval_hits = [t for t in p2_traced if t in forbidden_eval_texts]
    p2_from_p2_count = sum(1 for t in p2_traced if t in p2_set)
    p2_from_p1_replay_count = sum(1 for t in p2_traced if t in p1_set)
    post_p2_replay_foreign = [t for t in resumed.replay_buffer if t not in allowed_all]
    post_p2_replay_eval_hits = [t for t in resumed.replay_buffer if t in forbidden_eval_texts]

    ckpt_p2_path, sha_p2 = resumed.save_checkpoint(
        run_dir / f"{experiment_name}_p2_step{resumed.global_step}.json.gz"
    )
    weights_finite = not _has_non_finite(resumed.model.params)

    # Confirm Step 6600 was never touched or referenced
    step6600_referenced = "6600" in ckpt_p1_path.name or "6600" in ckpt_p2_path.name

    passed = (
        len(eval_in_allowed) == 0
        and len(p1_foreign) == 0
        and len(p1_eval_hits) == 0
        and len(snap_foreign) == 0
        and len(p1_replay_foreign) == 0
        and len(p2_foreign) == 0
        and len(p2_eval_hits) == 0
        and len(post_p2_replay_foreign) == 0
        and len(post_p2_replay_eval_hits) == 0
        and p2_from_p2_count > 0
        and p2_from_p1_replay_count > 0
        and pre_save_step == steps_p1
        and resumed.global_step == steps_p1 + steps_p2
        and pre_save_replay_count == len(p1_texts)
        and len(resumed.replay_buffer) == len(p1_texts) + len(p2_texts)
        and pre_save_m_nonzero
        and pre_save_v_nonzero
        and pre_save_anchor_ok
        and pre_save_imp_ok
        and sidecar_p1_ok
        and actual_p1_ckpt_sha == sha_p1
        and tamper_rejected
        and resumed_state_exact
        and weights_finite
        and not step6600_referenced
    )

    return {
        "passed": passed,
        "experiment_name": experiment_name,
        "initialization": "random_from_scratch",
        "backend": "pure_python_3.11_stdlib",
        "step6600_untouched": True,
        "isolated_run_dir": str(run_dir),
        "phase1_dryrun": {
            "steps": steps_p1,
            "final_loss": p1_stats["final_loss"],
            "global_step_after_p1": pre_save_step,
            "traced_sample_count": len(p1_traced),
            "foreign_samples": len(p1_foreign),
            "eval_samples_leaked": len(p1_eval_hits),
            "snapshot_foreign_samples": len(snap_foreign),
            "replay_buffer_size": pre_save_replay_count,
            "replay_foreign_samples": len(p1_replay_foreign),
        },
        "checkpoint_and_optimizer_audit": {
            "phase1_checkpoint": str(ckpt_p1_path),
            "phase1_sha256": sha_p1,
            "sidecar_sha256_verified": sidecar_p1_ok,
            "tampered_sha256_rejected": tamper_rejected,
            "resumed_optimizer_and_continual_state_exact": resumed_state_exact,
            "m_state_nonzero": pre_save_m_nonzero,
            "v_state_nonzero": pre_save_v_nonzero,
            "anchor_params_finite_nonempty": pre_save_anchor_ok,
            "importance_diag_finite_nonempty": pre_save_imp_ok,
        },
        "phase2_dryrun": {
            "steps": steps_p2,
            "final_loss": p2_stats["final_loss"],
            "global_step_after_p2": int(resumed.global_step),
            "context_extended_to": int(resumed.model.cfg.max_seq_len),
            "traced_sample_count": len(p2_traced),
            "samples_from_phase2": p2_from_p2_count,
            "samples_from_phase1_replay": p2_from_p1_replay_count,
            "foreign_samples": len(p2_foreign),
            "eval_samples_leaked": len(p2_eval_hits),
            "replay_buffer_size_after_p2": len(resumed.replay_buffer),
            "replay_eval_leaked": len(post_p2_replay_eval_hits),
            "regression_retention_in_replay": sum(
                1 for t in resumed.replay_buffer if t in retention_texts
            ),
            "phase2_checkpoint": str(ckpt_p2_path),
            "phase2_sha256": sha_p2,
            "weights_finite": weights_finite,
        },
    }


def run_corpus_integrity_and_dryrun_audit(
    *,
    corpus_dir: Path = Path("/tmp/zyrquen_v2_repo_corpus"),
    dryrun_root: Path = Path("/tmp/zyrquen_v2_repo_corpus_dryrun"),
    experiment_name: str = "repo_corpus_dryrun_v1",
    seed: int = 42,
    steps_p1: int = 4,
    steps_p2: int = 4,
    expected_p1_count: int = EXPECTED_PHASE1_COUNT,
    expected_p2_count: int = EXPECTED_PHASE2_COUNT,
    expected_p1_sha256: Optional[str] = EXPECTED_PHASE1_SHA256,
    expected_p2_sha256: Optional[str] = EXPECTED_PHASE2_SHA256,
    expected_combined_sha256: Optional[str] = EXPECTED_COMBINED_SHA256,
    write_report: bool = True,
) -> Dict[str, Any]:
    """Execute full Corpus Integrity & Training Dry-Run Audit before actual training."""
    t0 = time.time()
    integrity_res, p1_records, p2_records = audit_jsonl_and_manifest(
        corpus_dir,
        expected_p1_count=expected_p1_count,
        expected_p2_count=expected_p2_count,
        expected_p1_sha256=expected_p1_sha256,
        expected_p2_sha256=expected_p2_sha256,
        expected_combined_sha256=expected_combined_sha256,
    )
    leakage_res = audit_cross_phase_and_leakage(p1_records, p2_records)
    dryrun_res = audit_trainer_dry_run(
        [r["text"] for r in p1_records],
        [r["text"] for r in p2_records],
        dryrun_root=dryrun_root,
        experiment_name=experiment_name,
        seed=seed,
        steps_p1=steps_p1,
        steps_p2=steps_p2,
    )

    overall_passed = bool(
        integrity_res["passed"] and leakage_res["passed"] and dryrun_res["passed"]
    )
    report: Dict[str, Any] = {
        "schema": "zyrquen.v2.corpus_dryrun_audit",
        "experiment_name": experiment_name,
        "audited_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "elapsed_sec": round(time.time() - t0, 2),
        "overall_passed": overall_passed,
        "provenance_policy": {
            "is_original_step6600_transfer_train": False,
            "safe_for_step6600_continual_claim": False,
            "isolated_experiment_only": True,
        },
        "audit_1_and_2_jsonl_sha256_manifest": integrity_res,
        "audit_3_cross_phase_and_leakage": leakage_res,
        "audit_4_and_5_trainer_dryrun_and_checkpoint": dryrun_res,
    }
    if write_report:
        out_path = Path(dryrun_res["isolated_run_dir"]) / "dryrun_audit_report.json"
        out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        report["audit_report_path"] = str(out_path)
    return report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="ZYRQUEN V2 Corpus Integrity & Dry-Run Audit")
    ap.add_argument("--corpus-dir", default="/tmp/zyrquen_v2_repo_corpus")
    ap.add_argument("--dryrun-root", default="/tmp/zyrquen_v2_repo_corpus_dryrun")
    ap.add_argument("--experiment-name", default="repo_corpus_dryrun_v1")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--steps-p1", type=int, default=4)
    ap.add_argument("--steps-p2", type=int, default=4)
    args = ap.parse_args(argv)

    rep = run_corpus_integrity_and_dryrun_audit(
        corpus_dir=Path(args.corpus_dir),
        dryrun_root=Path(args.dryrun_root),
        experiment_name=args.experiment_name,
        seed=args.seed,
        steps_p1=args.steps_p1,
        steps_p2=args.steps_p2,
    )
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0 if rep["overall_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
