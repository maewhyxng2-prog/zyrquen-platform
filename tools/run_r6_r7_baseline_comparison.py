#!/usr/bin/env python3
"""R6 + R7 Verified Repository Repair Baseline Comparison Runner.

Compares Champion (Step 110056) vs Candidate (Step 130056) on:
  - R6 Unseen Multi-File Repository Generalization (`python_core/r6_unseen_eval.py`)
  - R7 Competitive Engineering Benchmark (`python_core/r7_competitive_eval.py`)

Policy:
  - Identical dataset/leakage corpus, task IDs, hidden-test policy, and evaluation
    constraints for both models.
  - Strict separation of Neural capability (synthesis + contrastive reranking) vs
    Rule-based / structural pipeline capability (localization + heuristic/AST rules).
  - Strict 5-state classification: PASS, FAIL, BLOCKED, NOT RUN, UNVERIFIED.
  - Saves a SHA-256-verified JSON Evidence Bundle without modifying checkpoints,
    triggering training, or pushing to GitHub.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import r6_unseen_eval as r6  # noqa: E402
import r7_competitive_eval as r7  # noqa: E402
from tools.resume_v2_lab import load_texts_from_file  # noqa: E402

ALLOWED_STATUSES = ("PASS", "FAIL", "BLOCKED", "NOT RUN", "UNVERIFIED")

DEFAULT_CHAMPION_PATH = Path(
    "/content/drive/MyDrive/ZYRQUEN_HARD_110056_CUDA/20261208_065555/checkpoints/"
    "zyrquen_v2_hard_resume90056_step110056.json.gz"
)
DEFAULT_CHAMPION_SHA256 = "c290043bdf44b6d302707ade4214d1e6604dfb22e31dac0915815f85605ec91c"

DEFAULT_CANDIDATE_PATH = Path(
    "/content/drive/MyDrive/ZYRQUEN_HARD_T9600_130056_CUDA/20261208_080128/checkpoints/"
    "zyrquen_v2_hard_t9600_resume110056_step130056.json.gz"
)
DEFAULT_CANDIDATE_SHA256 = "7c7f8c52f1ab095d0e6a645c5b9549b71e05c6598b91a29850a9420ff723b20d"

DEFAULT_TRAINING_CANDIDATE_PATHS = (
    REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_clean_coding_repair.jsonl",
    REPO_ROOT / "resume_10056" / "CANDIDATE_DATASETS" / "train_scaled_coding_repair.jsonl",
    REPO_ROOT / "data" / "nagi_v11" / "train.jsonl",
    REPO_ROOT / "data" / "nagi_v11_train9600" / "train.jsonl",
)


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_json(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def verify_checkpoint_input(
    label: str,
    ckpt_path: Path,
    expected_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    resolved = ckpt_path.expanduser()
    if not resolved.is_file():
        return {
            "label": label,
            "path": str(resolved),
            "exists": False,
            "expected_sha256": expected_sha256,
            "actual_sha256": None,
            "sha256_match": False,
            "status": "BLOCKED",
            "reason": f"Checkpoint file not found: {resolved}",
        }

    actual_sha = sha256_file(resolved)
    sidecar = Path(f"{resolved}.sha256")
    resolved_expected = expected_sha256
    if resolved_expected is None and sidecar.is_file():
        tokens = sidecar.read_text(encoding="utf-8").strip().split()
        if tokens and len(tokens[0]) == 64:
            resolved_expected = tokens[0].lower()

    if resolved_expected is not None and actual_sha.lower() != resolved_expected.lower():
        return {
            "label": label,
            "path": str(resolved),
            "exists": True,
            "expected_sha256": resolved_expected.lower(),
            "actual_sha256": actual_sha,
            "sha256_match": False,
            "status": "BLOCKED",
            "reason": f"SHA-256 mismatch for {resolved.name}: expected {resolved_expected}, got {actual_sha}",
        }

    return {
        "label": label,
        "path": str(resolved),
        "exists": True,
        "size_bytes": resolved.stat().st_size,
        "expected_sha256": resolved_expected.lower() if resolved_expected else None,
        "actual_sha256": actual_sha,
        "sha256_match": True,
        "status": "PASS",
        "reason": "verified",
    }


def collect_training_corpus(explicit_files: Sequence[Path]) -> Dict[str, Any]:
    paths: List[Path] = []
    if explicit_files:
        paths = [p.expanduser() for p in explicit_files]
    else:
        paths = [p for p in DEFAULT_TRAINING_CANDIDATE_PATHS if p.is_file()]

    texts: List[str] = []
    dataset_records: List[Dict[str, Any]] = []
    missing_explicit: List[str] = []

    for p in paths:
        if not p.is_file():
            missing_explicit.append(str(p))
            continue
        file_texts = load_texts_from_file(p)
        texts.extend(file_texts)
        dataset_records.append(
            {
                "path": str(p),
                "sha256": sha256_file(p),
                "record_count": len(file_texts),
            }
        )

    if missing_explicit or not dataset_records:
        reason = (
            f"Explicit training file(s) missing: {missing_explicit}"
            if missing_explicit
            else "No training dataset files found for mandatory leakage audit."
        )
        return {
            "status": "BLOCKED",
            "reason": reason,
            "dataset_files": dataset_records,
            "total_records": len(texts),
            "corpus_sha256": None,
            "texts": [],
        }

    return {
        "status": "PASS",
        "reason": "loaded",
        "dataset_files": dataset_records,
        "total_records": len(texts),
        "corpus_sha256": sha256_json([r["sha256"] for r in dataset_records]),
        "texts": texts,
    }


def _classify_r6_breakdown(r6_payload: Dict[str, Any], *, include_native_synthesis: bool) -> Dict[str, Any]:
    if r6_payload.get("status") == "BLOCKED_LEAKAGE_DETECTED":
        return {
            "overall_status": "BLOCKED",
            "rule_based_pipeline_status": "BLOCKED",
            "neural_synthesis_status": "BLOCKED",
            "neural_reranking_status": "BLOCKED",
            "regression_safety_status": "BLOCKED",
            "hidden_test_status": "NOT RUN",
            "reason": "Data leakage detected between training corpus and R6 unseen suite.",
            "neural_metrics": {},
            "rule_based_metrics": {},
        }

    attr = dict(r6_payload.get("attribution_summary") or {})
    repairable_total = int(r6_payload.get("repairable_total") or 0)
    repairable_passed = int(r6_payload.get("repairable_passed") or 0)
    neg_rate = float(r6_payload.get("negative_abstention_rate") or 0.0)
    reg_rate = float(r6_payload.get("regression_break_rate") or 0.0)
    rep_rate = float(r6_payload.get("repairable_pass_rate") or 0.0)
    synth_attempted = int(attr.get("synthesis_attempted_count") or 0)
    synth_ast_valid = int(attr.get("synthesis_ast_valid_count") or 0)
    synth_accepted = int(attr.get("synthesis_accepted_count") or 0)
    verified_synth = int(attr.get("verified_native_synthesized_count") or 0)
    verified_struct = int(attr.get("verified_structural_reranked_count") or 0)
    pos_margin = int(attr.get("reranking_positive_margin_count") or 0)
    nonzero_margin = int(attr.get("reranking_nonzero_margin_count") or 0)

    if reg_rate > 0.0:
        regression_status = "FAIL"
    else:
        regression_status = "PASS"

    if rep_rate == 1.0 and neg_rate == 1.0 and reg_rate == 0.0:
        rule_status = "PASS"
    elif reg_rate > 0.0 or repairable_passed < repairable_total or neg_rate < 1.0:
        rule_status = "FAIL"
    else:
        rule_status = "UNVERIFIED"

    if not include_native_synthesis:
        neural_synth_status = "NOT RUN"
    elif synth_attempted == 0:
        neural_synth_status = "UNVERIFIED"
    elif verified_synth > 0:
        neural_synth_status = "PASS"
    else:
        neural_synth_status = "FAIL"

    if repairable_total == 0:
        neural_rerank_status = "UNVERIFIED"
    elif nonzero_margin == 0:
        neural_rerank_status = "UNVERIFIED"
    elif pos_margin == repairable_total:
        neural_rerank_status = "PASS"
    else:
        neural_rerank_status = "FAIL"

    # Overall Verified Agent Repair requires BOTH pipeline pass AND real neural contribution
    # (never inflate rule-based PASS into neural PASS).
    if reg_rate > 0.0 or rep_rate < 1.0 or neg_rate < 1.0:
        overall_status = "FAIL"
    elif neural_synth_status == "PASS":
        overall_status = "PASS"
    else:
        overall_status = "UNVERIFIED"

    return {
        "overall_status": overall_status,
        "rule_based_pipeline_status": rule_status,
        "neural_synthesis_status": neural_synth_status,
        "neural_reranking_status": neural_rerank_status,
        "regression_safety_status": regression_status,
        "hidden_test_status": "NOT RUN",
        "neural_metrics": {
            "synthesis_attempted_count": synth_attempted,
            "synthesis_ast_valid_count": synth_ast_valid,
            "synthesis_ast_valid_rate": attr.get("synthesis_ast_valid_rate", 0.0),
            "synthesis_accepted_count": synth_accepted,
            "verified_native_synthesized_count": verified_synth,
            "reranking_nonzero_margin_count": nonzero_margin,
            "reranking_positive_margin_count": pos_margin,
            "avg_contrastive_margin": r6_payload.get("avg_contrastive_margin"),
            "max_seq_len_in_npg": attr.get("max_seq_len"),
            "generation_budget_cap": attr.get("generation_budget_cap"),
        },
        "rule_based_metrics": {
            "repairable_total": repairable_total,
            "repairable_passed": repairable_passed,
            "repairable_pass_rate": rep_rate,
            "negative_total": int(r6_payload.get("negative_total") or 0),
            "negative_abstained": int(r6_payload.get("negative_abstained") or 0),
            "negative_abstention_rate": neg_rate,
            "regression_broken_count": int(r6_payload.get("regression_broken_count") or 0),
            "regression_break_rate": reg_rate,
            "localization_top1_rate": r6_payload.get("localization_top1_rate"),
            "localization_top3_rate": r6_payload.get("localization_top3_rate"),
            "verified_structural_reranked_count": verified_struct,
        },
    }


def _classify_r7_agent(agent_payload: Dict[str, Any], role_label: str) -> Dict[str, Any]:
    rep_rate = float(agent_payload.get("task_resolution_rate") or 0.0)
    neg_rate = float(agent_payload.get("negative_abstention_rate") or 0.0)
    raw_reg_rate = agent_payload.get("regression_break_rate")
    reg_rate: Optional[float] = float(raw_reg_rate) if raw_reg_rate is not None else None
    margin = agent_payload.get("avg_contrastive_margin")

    raw_safety = str(agent_payload.get("regression_safety_status") or "").strip().upper()
    if raw_safety in ("PASS", "FAIL", "NOT_EVALUATED", "INVALID_FIXTURE", "BLOCKED"):
        regression_safety_status = raw_safety
    elif reg_rate is None:
        regression_safety_status = "NOT_EVALUATED"
    elif reg_rate > 0.0:
        regression_safety_status = "FAIL"
    else:
        regression_safety_status = "PASS"

    if regression_safety_status == "BLOCKED":
        pipeline_status = "BLOCKED"
    elif (reg_rate is not None and reg_rate > 0.0) or regression_safety_status in ("FAIL", "INVALID_FIXTURE") or rep_rate < 1.0 or neg_rate < 1.0:
        pipeline_status = "FAIL"
    elif regression_safety_status == "NOT_EVALUATED":
        pipeline_status = "UNVERIFIED"
    else:
        pipeline_status = "PASS"

    if margin is None:
        neural_rerank_status = "NOT RUN" if not agent_payload.get("model_trained") else "UNVERIFIED"
    elif float(margin) > 0.0:
        neural_rerank_status = "PASS"
    else:
        neural_rerank_status = "FAIL"

    return {
        "role": role_label,
        "agent_id": agent_payload.get("agent_id"),
        "checkpoint_sha256": agent_payload.get("checkpoint_sha256"),
        "parameter_count": agent_payload.get("parameter_count"),
        "pipeline_status": pipeline_status,
        "neural_synthesis_status": "NOT RUN",  # r7 `_run_zyrquen_agent` explicitly disables native synthesis
        "neural_reranking_status": neural_rerank_status,
        "regression_safety_status": regression_safety_status,
        "hidden_test_status": "NOT RUN",
        "metrics": {
            "task_resolution_rate": rep_rate,
            "negative_abstention_rate": neg_rate,
            "overall_verified_accuracy": agent_payload.get("overall_verified_accuracy"),
            "regression_break_rate": reg_rate,
            "regression_coverage": agent_payload.get("regression_coverage"),
            "regression_evaluated_count": agent_payload.get("regression_evaluated_count"),
            "localization_top1_rate": agent_payload.get("localization_top1_rate"),
            "avg_contrastive_margin": margin,
            "execution_cost": agent_payload.get("execution_cost"),
        },
        "per_case": agent_payload.get("results") or [],
    }


def _write_evidence_bundle(out_dir: Path, bundle: Dict[str, Any]) -> Tuple[Path, Path, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / "r6_r7_baseline_evidence_bundle.json"
    sidecar_path = out_dir / "r6_r7_baseline_evidence_bundle.json.sha256"

    # Compute deterministic content hash excluding self-digest placeholder
    to_hash = dict(bundle)
    to_hash.pop("evidence_bundle_sha256", None)
    digest = sha256_json(to_hash)
    bundle["evidence_bundle_sha256"] = digest

    serialized = json.dumps(bundle, indent=2, ensure_ascii=True) + "\n"
    bundle_path.write_text(serialized, encoding="utf-8")
    file_sha = sha256_file(bundle_path)
    sidecar_path.write_text(f"{file_sha}  {bundle_path.name}\n", encoding="utf-8")
    return bundle_path, sidecar_path, file_sha


def run_baseline_comparison(
    *,
    champion_path: Path,
    candidate_path: Path,
    champion_sha256: Optional[str] = DEFAULT_CHAMPION_SHA256,
    candidate_sha256: Optional[str] = DEFAULT_CANDIDATE_SHA256,
    training_files: Sequence[Path] = (),
    out_dir: Path,
    include_native_synthesis: bool = True,
    run_r6: bool = True,
    run_r7: bool = True,
    champion_step: int = 110056,
    candidate_step: int = 130056,
    champion_agent_id: str = "zyrquen_baseline_step8500",
    candidate_agent_id: str = "zyrquen_candidate_r1_r5",
) -> Dict[str, Any]:
    t0 = time.time()
    timestamp_utc = datetime.now(timezone.utc).isoformat()

    champ_check = verify_checkpoint_input("champion_110056", champion_path, champion_sha256)
    cand_check = verify_checkpoint_input("candidate_130056", candidate_path, candidate_sha256)
    corpus = collect_training_corpus(training_files)

    r6_cases = r6.build_unseen_repo_suite()
    r7_cases = r7.build_r7_competitive_suite()
    r6_task_ids = [str(c["id"]) for c in r6_cases]
    r7_task_ids = [str(c["id"]) for c in r7_cases]

    shared_conditions = {
        "r6_task_ids": r6_task_ids,
        "r6_suite_sha256": sha256_json(r6_cases),
        "r7_task_ids": r7_task_ids,
        "r7_suite_sha256": sha256_json(r7_cases),
        "r7_budget": dict(r7.COMPETITIVE_BUDGET),
        "hidden_test_policy": {
            "status": "NOT RUN",
            "reason": "R6 and R7 contain visible target_tests + regression_tests only; dedicated unseen hidden tests belong to R8.",
        },
        "training_corpus_for_leakage_audit": {
            "status": corpus["status"],
            "reason": corpus["reason"],
            "total_records": corpus["total_records"],
            "corpus_sha256": corpus["corpus_sha256"],
            "files": corpus["dataset_files"],
        },
        "include_native_synthesis_in_r6": bool(include_native_synthesis),
    }

    if (
        champ_check["status"] != "PASS"
        or cand_check["status"] != "PASS"
        or corpus["status"] != "PASS"
        or not corpus.get("texts")
    ):
        block_reasons = [
            x["reason"]
            for x in (champ_check, cand_check, corpus)
            if x.get("status") != "PASS"
        ]
        if corpus.get("status") == "PASS" and not corpus.get("texts"):
            block_reasons.append("Verified training corpus contains zero usable records.")
        bundle: Dict[str, Any] = {
            "schema": "zyrquen.r6_r7_baseline_evidence.v1",
            "timestamp_utc": timestamp_utc,
            "elapsed_sec": round(time.time() - t0, 3),
            "overall_status": "BLOCKED",
            "block_reasons": block_reasons,
            "checkpoints": {
                "champion": champ_check,
                "candidate": cand_check,
            },
            "shared_conditions": shared_conditions,
            "r6_unseen_eval": {"status": "BLOCKED"},
            "r7_competitive_benchmark": {"status": "BLOCKED"},
            "comparison": {"status": "BLOCKED"},
            "actions_taken": {
                "checkpoints_modified": False,
                "training_executed": False,
                "git_push_executed": False,
            },
        }
        b_path, s_path, f_sha = _write_evidence_bundle(out_dir, bundle)
        bundle["evidence_file_path"] = str(b_path)
        bundle["evidence_sha256_path"] = str(s_path)
        bundle["evidence_file_sha256"] = f_sha
        return bundle

    training_texts: List[str] = list(corpus["texts"])

    # 1) R6 Unseen Multi-File Generalization (identical suite & training_texts for both)
    r6_section: Dict[str, Any]
    if not run_r6:
        r6_section = {"status": "NOT RUN", "champion": None, "candidate": None, "rule_based_only": None}
    else:
        print("[1/4] Running R6 Unseen Eval on Champion 110056...", flush=True)
        r6_champ_raw = r6.evaluate_r6_unseen_generalization(
            cases=r6_cases,
            training_texts=training_texts,
            checkpoint_path=champ_check["path"],
            include_native_synthesis=include_native_synthesis,
        )
        print("[2/4] Running R6 Unseen Eval on Candidate 130056...", flush=True)
        r6_cand_raw = r6.evaluate_r6_unseen_generalization(
            cases=r6_cases,
            training_texts=training_texts,
            checkpoint_path=cand_check["path"],
            include_native_synthesis=include_native_synthesis,
        )
        print("[3/4] Running R6 Rule-Based-Only Control (no neural synthesis)...", flush=True)
        r6_rule_raw = r6.evaluate_r6_unseen_generalization(
            cases=r6_cases,
            training_texts=training_texts,
            checkpoint_path=None,
            include_native_synthesis=False,
        )

        r6_champ_cls = _classify_r6_breakdown(r6_champ_raw, include_native_synthesis=include_native_synthesis)
        r6_cand_cls = _classify_r6_breakdown(r6_cand_raw, include_native_synthesis=include_native_synthesis)
        r6_rule_cls = _classify_r6_breakdown(r6_rule_raw, include_native_synthesis=False)

        if "BLOCKED" in (r6_champ_cls.get("overall_status"), r6_cand_cls.get("overall_status")):
            r6_overall = "BLOCKED"
        elif r6_champ_cls.get("overall_status") == "FAIL" or r6_cand_cls.get("overall_status") == "FAIL":
            r6_overall = "FAIL"
        elif (
            r6_champ_cls.get("overall_status") == "PASS"
            and r6_cand_cls.get("overall_status") == "PASS"
        ):
            r6_overall = "PASS"
        else:
            r6_overall = "UNVERIFIED"

        r6_section = {
            "status": r6_overall,
            "champion": {"classification": r6_champ_cls, "raw": r6_champ_raw},
            "candidate": {"classification": r6_cand_cls, "raw": r6_cand_raw},
            "rule_based_only_cold": {"classification": r6_rule_cls, "raw": r6_rule_raw},
        }

    # 2) R7 Competitive Benchmark (candidate=130056 vs baseline=110056 vs cold/naive/loc_only)
    r7_section: Dict[str, Any]
    if not run_r7:
        r7_section = {"status": "NOT RUN"}
    else:
        print(f"[4/4] Running R7 Competitive Benchmark (step {candidate_step} vs step {champion_step} + controls)...", flush=True)
        r7_raw = r7.evaluate_r7_competitive_benchmark(
            cases=r7_cases,
            training_texts=training_texts,
            candidate_checkpoint_path=cand_check["path"],
            baseline_checkpoint_path=champ_check["path"],
            candidate_agent_id=candidate_agent_id,
            baseline_agent_id=champion_agent_id,
        )
        r7_raw_status = str(r7_raw.get("status") or "UNVERIFIED").upper()
        if r7_raw_status in ("BLOCKED", "BLOCKED_LEAKAGE_DETECTED", "INVALID_FIXTURE"):
            r7_section = {"status": "BLOCKED", "raw_status": r7_raw_status, "raw": r7_raw}
        else:
            agents = list(r7_raw.get("agents") or [])
            champ_sha_l = str(champ_check["actual_sha256"]).lower()
            cand_sha_l = str(cand_check["actual_sha256"]).lower()
            champ_matches = [
                a for a in agents
                if isinstance(a, dict)
                and str(a.get("checkpoint_sha256") or "").lower() == champ_sha_l
            ]
            cand_matches = [
                a for a in agents
                if isinstance(a, dict)
                and str(a.get("checkpoint_sha256") or "").lower() == cand_sha_l
            ]
            by_id = {
                str(a.get("agent_id")): a
                for a in agents
                if isinstance(a, dict) and a.get("agent_id")
            }

            id_errors: List[str] = []
            if len(champ_matches) != 1:
                id_errors.append(
                    f"Expected exactly 1 R7 champion agent matching sha256={champ_sha_l}, found {len(champ_matches)}"
                )
            if len(cand_matches) != 1:
                id_errors.append(
                    f"Expected exactly 1 R7 candidate agent matching sha256={cand_sha_l}, found {len(cand_matches)}"
                )

            if id_errors:
                r7_section = {
                    "status": "BLOCKED",
                    "reason": "; ".join(id_errors),
                    "raw_status": r7_raw_status,
                    "raw": r7_raw,
                }
            else:
                champ_agent = champ_matches[0]
                cand_agent = cand_matches[0]
                cold_agent = by_id.get("untrained_native_cold_v4")
                naive_agent = by_id.get("naive_heuristic")
                loc_agent = by_id.get("localization_only_abstainer")

                cand_r7_cls = _classify_r7_agent(cand_agent, f"candidate_step{candidate_step}")
                champ_r7_cls = _classify_r7_agent(champ_agent, f"champion_step{champion_step}")
                cold_r7_cls = _classify_r7_agent(cold_agent or {}, "untrained_native_cold_v4")
                naive_r7_cls = _classify_r7_agent(naive_agent or {}, "naive_heuristic")
                loc_r7_cls = _classify_r7_agent(loc_agent or {}, "localization_only_abstainer")

                if r7_raw_status == "PASS":
                    r7_norm_status = "PASS"
                elif r7_raw_status in ("FAIL", "PARTIAL"):
                    r7_norm_status = "FAIL"
                else:
                    r7_norm_status = "UNVERIFIED"

                # Note: R7 `_run_zyrquen_agent` disables native synthesis, so full Neural repair is NOT RUN in R7;
                # R7 measures pipeline + neural contrastive reranking margin.
                r7_section = {
                    "status": r7_norm_status,
                    "raw_status": r7_raw_status,
                    "champion": champ_r7_cls,
                    "candidate": cand_r7_cls,
                    "baselines": {
                        "untrained_native_cold_v4": cold_r7_cls,
                        "naive_heuristic": naive_r7_cls,
                        "localization_only_abstainer": loc_r7_cls,
                    },
                    "raw": r7_raw,
                }

    # 3) Head-to-head comparison using the caller-supplied checkpoint identities
    comparison: Dict[str, Any] = {
        "champion_step": champion_step,
        "candidate_step": candidate_step,
        "hidden_tests": "NOT RUN",
        "neural_patch_synthesis": "NOT RUN",
        "candidate_vs_champion_r6_margin_delta": None,
        "candidate_vs_champion_r7_margin_delta": None,
        "recommendation": f"KEEP_CHAMPION_{champion_step}_FOR_NOW",
    }

    if run_r6 and r6_section.get("status") not in ("BLOCKED", "NOT RUN"):
        ch_nm = r6_section["champion"]["classification"]["neural_metrics"]
        ca_nm = r6_section["candidate"]["classification"]["neural_metrics"]
        ch_m = ch_nm.get("avg_contrastive_margin")
        ca_m = ca_nm.get("avg_contrastive_margin")
        if isinstance(ch_m, (int, float)) and isinstance(ca_m, (int, float)):
            comparison["candidate_vs_champion_r6_margin_delta"] = round(float(ca_m) - float(ch_m), 5)
        ch_syn = r6_section["champion"]["classification"]["neural_synthesis_status"]
        ca_syn = r6_section["candidate"]["classification"]["neural_synthesis_status"]
        if ca_syn == "PASS" and ch_syn != "PASS":
            comparison["neural_patch_synthesis"] = "PASS"
        elif ca_syn == "FAIL" and ch_syn == "FAIL":
            comparison["neural_patch_synthesis"] = "FAIL"
        else:
            comparison["neural_patch_synthesis"] = ca_syn

    if run_r7 and r7_section.get("status") not in ("BLOCKED", "NOT RUN"):
        ch_m7 = r7_section["champion"]["metrics"].get("avg_contrastive_margin")
        ca_m7 = r7_section["candidate"]["metrics"].get("avg_contrastive_margin")
        if isinstance(ch_m7, (int, float)) and isinstance(ca_m7, (int, float)):
            comparison["candidate_vs_champion_r7_margin_delta"] = round(float(ca_m7) - float(ch_m7), 5)

    # Determine overall bundle status strictly within ALLOWED_STATUSES
    sub_statuses = [
        s for s in (r6_section.get("status"), r7_section.get("status")) if s is not None
    ]
    if "BLOCKED" in sub_statuses:
        overall_bundle_status = "BLOCKED"
    elif all(s == "NOT RUN" for s in sub_statuses):
        overall_bundle_status = "NOT RUN"
    elif "FAIL" in sub_statuses:
        overall_bundle_status = "FAIL"
    elif "UNVERIFIED" in sub_statuses:
        overall_bundle_status = "UNVERIFIED"
    else:
        overall_bundle_status = "PASS"

    bundle = {
        "schema": "zyrquen.r6_r7_baseline_evidence.v1",
        "timestamp_utc": timestamp_utc,
        "elapsed_sec": round(time.time() - t0, 3),
        "allowed_statuses": list(ALLOWED_STATUSES),
        "overall_status": overall_bundle_status,
        "checkpoints": {
            "champion": champ_check,
            "candidate": cand_check,
        },
        "shared_conditions": shared_conditions,
        "r6_unseen_eval": r6_section,
        "r7_competitive_benchmark": r7_section,
        "comparison": comparison,
        "actions_taken": {
            "checkpoints_modified": False,
            "training_executed": False,
            "git_push_executed": False,
        },
    }

    b_path, s_path, f_sha = _write_evidence_bundle(out_dir, bundle)
    bundle["evidence_file_path"] = str(b_path)
    bundle["evidence_sha256_path"] = str(s_path)
    bundle["evidence_file_sha256"] = f_sha
    return bundle


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    run_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    parser = argparse.ArgumentParser(
        description="Run identical R6 + R7 repository repair baseline comparison on caller-supplied champion and candidate checkpoints."
    )
    parser.add_argument("--champion", type=Path, default=DEFAULT_CHAMPION_PATH)
    parser.add_argument("--champion-sha256", type=str, default=DEFAULT_CHAMPION_SHA256)
    parser.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE_PATH)
    parser.add_argument("--candidate-sha256", type=str, default=DEFAULT_CANDIDATE_SHA256)
    parser.add_argument("--champion-step", type=int, default=110056)
    parser.add_argument("--candidate-step", type=int, default=130056)
    parser.add_argument("--champion-agent-id", type=str, default="zyrquen_baseline_step8500")
    parser.add_argument("--candidate-agent-id", type=str, default="zyrquen_candidate_r1_r5")
    parser.add_argument(
        "--no-default-sha256",
        action="store_true",
        help="Do not pin default Step 110056 / 130056 SHA-256 digests (useful when passing custom checkpoint paths).",
    )
    parser.add_argument(
        "--training-file",
        type=Path,
        action="append",
        default=[],
        help="Training JSON/JSONL file(s) to check for zero-leakage isolation (repeatable).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "reports" / f"r6_r7_baseline_{run_tag}",
        help="Output directory for the SHA-256-verified JSON Evidence Bundle.",
    )
    parser.add_argument(
        "--skip-native-synthesis",
        action="store_true",
        help="Skip neural autoregressive synthesis in R6 (marks neural_synthesis_status='NOT RUN').",
    )
    parser.add_argument("--skip-r6", action="store_true")
    parser.add_argument("--skip-r7", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    champ_sha = None if args.no_default_sha256 else args.champion_sha256
    cand_sha = None if args.no_default_sha256 else args.candidate_sha256

    bundle = run_baseline_comparison(
        champion_path=args.champion,
        candidate_path=args.candidate,
        champion_sha256=champ_sha,
        candidate_sha256=cand_sha,
        training_files=args.training_file,
        out_dir=args.out_dir,
        include_native_synthesis=not args.skip_native_synthesis,
        run_r6=not args.skip_r6,
        run_r7=not args.skip_r7,
        champion_step=args.champion_step,
        candidate_step=args.candidate_step,
        champion_agent_id=args.champion_agent_id,
        candidate_agent_id=args.candidate_agent_id,
    )

    summary = {
        "overall_status": bundle["overall_status"],
        "champion_status": bundle["checkpoints"]["champion"]["status"],
        "candidate_status": bundle["checkpoints"]["candidate"]["status"],
        "r6_status": bundle["r6_unseen_eval"].get("status"),
        "r7_status": bundle["r7_competitive_benchmark"].get("status"),
        "comparison": bundle["comparison"],
        "evidence_file_path": bundle.get("evidence_file_path"),
        "evidence_file_sha256": bundle.get("evidence_file_sha256"),
        "actions_taken": bundle["actions_taken"],
    }
    print(json.dumps(summary, indent=2, ensure_ascii=True))
    return 2 if bundle["overall_status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
