#!/usr/bin/env python3
"""R8 Verified Repository Repair Intelligence Baseline Comparison Runner.

Compares Champion (Step 110056) vs Candidate (Step 130056) + Rule-Based-Only Control
on `python_core/r8_verified_repair_eval.py` (8 unseen multi-file repos with post-repair
hidden tests and strict 5-state Evidence Gate).

Policy:
  - Identical training corpus leakage check, R8 task IDs, hidden-test withholding,
    and evaluation conditions for all runs.
  - Strict separation of Pipeline (rule-based) vs Neural synthesis & margin attribution.
  - Strict 5-state taxonomy: PASS, FAIL, BLOCKED, NOT RUN, UNVERIFIED.
  - Never modifies checkpoints, triggers training, or pushes to GitHub.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parent.parent
PYTHON_CORE = REPO_ROOT / "python_core"
for _p in (str(REPO_ROOT), str(PYTHON_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import r8_verified_repair_eval as r8  # noqa: E402
from tools.run_r6_r7_baseline_comparison import (  # noqa: E402
    DEFAULT_CANDIDATE_PATH,
    DEFAULT_CANDIDATE_SHA256,
    DEFAULT_CHAMPION_PATH,
    DEFAULT_CHAMPION_SHA256,
    collect_training_corpus,
    sha256_file,
    sha256_json,
    verify_checkpoint_input,
)


def _write_r8_bundle(out_dir: Path, bundle: Dict[str, Any]) -> tuple[Path, Path, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = out_dir / "r8_baseline_evidence_bundle.json"
    sidecar_path = out_dir / "r8_baseline_evidence_bundle.json.sha256"

    to_hash = dict(bundle)
    to_hash.pop("evidence_bundle_sha256", None)
    bundle["evidence_bundle_sha256"] = sha256_json(to_hash)

    bundle_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    file_sha = sha256_file(bundle_path)
    sidecar_path.write_text(f"{file_sha}  {bundle_path.name}\n", encoding="utf-8")
    return bundle_path, sidecar_path, file_sha


def run_r8_baseline_comparison(
    *,
    champion_path: Path,
    candidate_path: Path,
    champion_sha256: Optional[str] = DEFAULT_CHAMPION_SHA256,
    candidate_sha256: Optional[str] = DEFAULT_CANDIDATE_SHA256,
    training_files: Sequence[Path] = (),
    out_dir: Path,
    include_native_synthesis: bool = True,
) -> Dict[str, Any]:
    t0 = time.time()
    timestamp_utc = datetime.now(timezone.utc).isoformat()

    champ_check = verify_checkpoint_input("champion_110056", champion_path, champion_sha256)
    cand_check = verify_checkpoint_input("candidate_130056", candidate_path, candidate_sha256)
    corpus = collect_training_corpus(training_files)
    r8_cases = r8.build_r8_verified_repair_suite()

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
            "schema": "zyrquen.r8_baseline_evidence.v1",
            "timestamp_utc": timestamp_utc,
            "elapsed_sec": round(time.time() - t0, 3),
            "allowed_statuses": list(r8.ALLOWED_STATUSES),
            "overall_status": "BLOCKED",
            "block_reasons": block_reasons,
            "checkpoints": {"champion": champ_check, "candidate": cand_check},
            "actions_taken": {
                "checkpoints_modified": False,
                "training_executed": False,
                "git_push_executed": False,
            },
        }
        bp, sp, fsha = _write_r8_bundle(out_dir, bundle)
        bundle["evidence_file_path"] = str(bp)
        bundle["evidence_sha256_path"] = str(sp)
        bundle["evidence_file_sha256"] = fsha
        return bundle

    training_texts = list(corpus["texts"])

    print("[1/3] Running R8 (Unseen Multi-File + Hidden Tests) on Champion 110056...", flush=True)
    champ_r8 = r8.evaluate_r8_verified_repair(
        cases=r8_cases,
        training_texts=training_texts,
        require_training_corpus=True,
        checkpoint_path=champ_check["path"],
        include_native_synthesis=include_native_synthesis,
    )
    print("[2/3] Running R8 (Unseen Multi-File + Hidden Tests) on Candidate 130056...", flush=True)
    cand_r8 = r8.evaluate_r8_verified_repair(
        cases=r8_cases,
        training_texts=training_texts,
        require_training_corpus=True,
        checkpoint_path=cand_check["path"],
        include_native_synthesis=include_native_synthesis,
    )
    print("[3/3] Running R8 Rule-Based-Only Control (no neural synthesis)...", flush=True)
    ctrl_r8 = r8.evaluate_r8_verified_repair(
        cases=r8_cases,
        training_texts=training_texts,
        require_training_corpus=True,
        checkpoint_path=None,
        include_native_synthesis=False,
    )

    ch_status = str(champ_r8.get("overall_status") or "UNVERIFIED")
    ca_status = str(cand_r8.get("overall_status") or "UNVERIFIED")
    if "BLOCKED" in (ch_status, ca_status):
        overall_status = "BLOCKED"
    elif "FAIL" in (ch_status, ca_status):
        overall_status = "FAIL"
    elif ch_status == "PASS" and ca_status == "PASS":
        overall_status = "PASS"
    else:
        overall_status = "UNVERIFIED"

    ch_m = champ_r8.get("metrics") or {}
    ca_m = cand_r8.get("metrics") or {}
    ch_attr = champ_r8.get("attribution_summary") or {}
    ca_attr = cand_r8.get("attribution_summary") or {}

    ch_margin = ch_m.get("avg_contrastive_margin")
    ca_margin = ca_m.get("avg_contrastive_margin")
    margin_delta = (
        round(float(ca_margin) - float(ch_margin), 5)
        if isinstance(ch_margin, (int, float)) and isinstance(ca_margin, (int, float))
        else None
    )

    ca_wins = (
        ca_status == "PASS"
        and float(ca_m.get("hidden_test_pass_rate") or 0.0) >= float(ch_m.get("hidden_test_pass_rate") or 0.0)
        and float(ca_m.get("regression_break_rate") or 1.0) == 0.0
        and int(ca_attr.get("verified_native_synthesized_count") or 0) > int(ch_attr.get("verified_native_synthesized_count") or 0)
    )

    bundle = {
        "schema": "zyrquen.r8_baseline_evidence.v1",
        "timestamp_utc": timestamp_utc,
        "elapsed_sec": round(time.time() - t0, 3),
        "allowed_statuses": list(r8.ALLOWED_STATUSES),
        "overall_status": overall_status,
        "checkpoints": {"champion": champ_check, "candidate": cand_check},
        "shared_conditions": {
            "r8_task_ids": [str(c["id"]) for c in r8_cases],
            "r8_suite_sha256": sha256_json(r8_cases),
            "hidden_tests_withheld_during_repair": True,
            "include_native_synthesis": bool(include_native_synthesis),
            "corpus_records": corpus["total_records"],
            "corpus_sha256": corpus["corpus_sha256"],
        },
        "champion_110056": champ_r8,
        "candidate_130056": cand_r8,
        "rule_based_only_control": ctrl_r8,
        "comparison": {
            "champion_overall_status": ch_status,
            "candidate_overall_status": ca_status,
            "champion_pipeline_status": champ_r8.get("pipeline_status"),
            "candidate_pipeline_status": cand_r8.get("pipeline_status"),
            "champion_neural_synthesis_status": champ_r8.get("neural_synthesis_status"),
            "candidate_neural_synthesis_status": cand_r8.get("neural_synthesis_status"),
            "champion_hidden_test_pass_rate": ch_m.get("hidden_test_pass_rate"),
            "candidate_hidden_test_pass_rate": ca_m.get("hidden_test_pass_rate"),
            "champion_regression_break_rate": ch_m.get("regression_break_rate"),
            "candidate_regression_break_rate": ca_m.get("regression_break_rate"),
            "candidate_vs_champion_margin_delta": margin_delta,
            "recommendation": "PROMOTE_CANDIDATE_130056" if ca_wins else "KEEP_CHAMPION_110056",
        },
        "actions_taken": {
            "checkpoints_modified": False,
            "training_executed": False,
            "git_push_executed": False,
        },
    }

    bp, sp, fsha = _write_r8_bundle(out_dir, bundle)
    bundle["evidence_file_path"] = str(bp)
    bundle["evidence_sha256_path"] = str(sp)
    bundle["evidence_file_sha256"] = fsha
    return bundle


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    run_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    parser = argparse.ArgumentParser(
        description="Run R8 Unseen Multi-File + Hidden-Test baseline comparison on Champion 110056 vs Candidate 130056."
    )
    parser.add_argument("--champion", type=Path, default=DEFAULT_CHAMPION_PATH)
    parser.add_argument("--champion-sha256", type=str, default=DEFAULT_CHAMPION_SHA256)
    parser.add_argument("--candidate", type=Path, default=DEFAULT_CANDIDATE_PATH)
    parser.add_argument("--candidate-sha256", type=str, default=DEFAULT_CANDIDATE_SHA256)
    parser.add_argument("--no-default-sha256", action="store_true")
    parser.add_argument("--training-file", type=Path, action="append", default=[])
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=REPO_ROOT / "reports" / f"r8_baseline_{run_tag}",
    )
    parser.add_argument("--skip-native-synthesis", action="store_true")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    bundle = run_r8_baseline_comparison(
        champion_path=args.champion,
        candidate_path=args.candidate,
        champion_sha256=None if args.no_default_sha256 else args.champion_sha256,
        candidate_sha256=None if args.no_default_sha256 else args.candidate_sha256,
        training_files=args.training_file,
        out_dir=args.out_dir,
        include_native_synthesis=not args.skip_native_synthesis,
    )
    print(
        json.dumps(
            {
                "overall_status": bundle.get("overall_status"),
                "block_reasons": bundle.get("block_reasons"),
                "comparison": bundle.get("comparison"),
                "evidence_file_path": bundle.get("evidence_file_path"),
                "evidence_file_sha256": bundle.get("evidence_file_sha256"),
                "actions_taken": bundle.get("actions_taken"),
            },
            indent=2,
            ensure_ascii=True,
        )
    )
    return 2 if bundle.get("overall_status") == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
