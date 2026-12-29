"""Task-based evaluation runner covering 9 metrics without untrusted exec() or loss-only claims."""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
from typing import Any

from dataset_builder import load_jsonl
from dataset_validator import extract_python_snippet
from evidence_manager import sha256_file, utc_now, write_and_verify_json


def _safe_rate(num: int | float, den: int | float) -> float | None:
    if den <= 0:
        return None
    return round(float(num) / float(den), 6)


def _python_repair_check(expected: str, predicted: str) -> bool:
    exp_code = extract_python_snippet(expected) or expected.strip()
    pred_code = extract_python_snippet(predicted) or predicted.strip()
    if not pred_code:
        return False
    try:
        pred_tree = ast.parse(pred_code)
    except SyntaxError:
        return False
    try:
        exp_tree = ast.parse(exp_code)
        return ast.dump(pred_tree, include_attributes=False) == ast.dump(exp_tree, include_attributes=False)
    except SyntaxError:
        return pred_code.strip() == exp_code.strip()


def evaluate_predictions(
    records: list[dict[str, Any]],
    *,
    baseline_records: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Compute all 9 required task-based metrics safely (never runs exec() on generated code)."""
    if not records:
        return {
            "status": "UNVERIFIED",
            "reason": "NO_EVALUATION_RECORDS",
            "timestamp": utc_now(),
            "metrics": {},
            "baseline_comparison": {"status": "NO_BASELINE"},
        }

    exact_ok = 0
    repair_total = 0
    repair_ok = 0
    tests_passed = 0
    tests_total = 0
    planning_scores: list[float] = []
    tool_total = 0
    tool_ok = 0
    ver_total = 0
    ver_ok = 0
    replay_total = 0
    replay_ok = 0
    unseen_total = 0
    unseen_ok = 0
    task_outcomes: dict[str, bool] = {}

    for rec in records:
        tid = str(rec.get("task_id", ""))
        task_type = str(rec.get("task_type", ""))
        split = str(rec.get("split", "validation"))
        expected = str(rec.get("expected_target", ""))
        predicted = str(rec.get("predicted_target", ""))

        is_exact = expected.strip() == predicted.strip() and bool(expected.strip())
        if task_type in ("python_bug_repair", "python_code_gen"):
            repair_total += 1
            repaired = _python_repair_check(expected, predicted)
            if repaired:
                repair_ok += 1
            success = repaired or is_exact
        else:
            success = is_exact

        if isinstance(rec.get("explicit_task_success"), bool):
            success = bool(rec["explicit_task_success"])

        if success:
            exact_ok += 1
        if tid:
            task_outcomes[tid] = success

        tp = rec.get("tests_passed")
        tt = rec.get("tests_total")
        if isinstance(tp, int) and isinstance(tt, int) and tt >= 0:
            tests_passed += max(0, min(tp, tt))
            tests_total += tt

        if "planning_score" in rec and isinstance(rec["planning_score"], (int, float)):
            planning_scores.append(max(0.0, min(1.0, float(rec["planning_score"]))))

        exp_tools = rec.get("expected_tools")
        pred_tools = rec.get("predicted_tools")
        if isinstance(exp_tools, list) and isinstance(pred_tools, list):
            tool_total += 1
            if exp_tools == pred_tools:
                tool_ok += 1

        exp_ver = rec.get("expected_verification_pass")
        pred_ver = rec.get("predicted_verification_pass")
        if isinstance(exp_ver, bool) and isinstance(pred_ver, bool):
            ver_total += 1
            if exp_ver == pred_ver:
                ver_ok += 1

        if split == "replay":
            replay_total += 1
            if success:
                replay_ok += 1
        elif split == "unseen_test":
            unseen_total += 1
            if success:
                unseen_ok += 1

    baseline_comparison: dict[str, Any] = {"status": "NO_BASELINE"}
    regression_rate: float | None = None
    if baseline_records is not None and len(baseline_records) > 0:
        base_outcomes: dict[str, bool] = {}
        for brec in baseline_records:
            btid = str(brec.get("task_id", ""))
            if not btid:
                continue
            if isinstance(brec.get("explicit_task_success"), bool):
                base_outcomes[btid] = bool(brec["explicit_task_success"])
            else:
                base_outcomes[btid] = str(brec.get("predicted_target", "")).strip() == str(brec.get("expected_target", "")).strip()

        comparable = [tid for tid in task_outcomes if tid in base_outcomes]
        prev_passed = [tid for tid in comparable if base_outcomes[tid]]
        regressed = [tid for tid in prev_passed if not task_outcomes[tid]]
        improved = [tid for tid in comparable if (not base_outcomes[tid]) and task_outcomes[tid]]
        regression_rate = _safe_rate(len(regressed), len(prev_passed))
        cand_rate = _safe_rate(sum(1 for tid in comparable if task_outcomes[tid]), len(comparable)) or 0.0
        base_rate = _safe_rate(len(prev_passed), len(comparable)) or 0.0
        if not comparable:
            comp_status = "UNVERIFIED"
        elif regressed and cand_rate <= base_rate:
            comp_status = "REGRESSED"
        elif cand_rate > base_rate and not regressed:
            comp_status = "IMPROVED"
        elif cand_rate > base_rate and regressed:
            comp_status = "REGRESSED"
        else:
            comp_status = "NO_CHANGE"
        baseline_comparison = {
            "status": comp_status,
            "comparable_count": len(comparable),
            "baseline_success_rate": base_rate,
            "candidate_success_rate": cand_rate,
            "improved_task_ids": improved,
            "regressed_task_ids": regressed,
        }

    metrics = {
        "exact_task_success_rate": _safe_rate(exact_ok, len(records)),
        "python_repair_correctness_rate": _safe_rate(repair_ok, repair_total),
        "test_pass_rate": _safe_rate(tests_passed, tests_total),
        "regression_rate": regression_rate,
        "planning_quality_score": _safe_rate(sum(planning_scores), len(planning_scores)),
        "tool_use_correctness_rate": _safe_rate(tool_ok, tool_total),
        "verification_accuracy": _safe_rate(ver_ok, ver_total),
        "replay_retention_rate": _safe_rate(replay_ok, replay_total),
        "unseen_generalization_rate": _safe_rate(unseen_ok, unseen_total),
    }
    return {
        "status": "PASS",
        "timestamp": utc_now(),
        "total_tasks": len(records),
        "safe_ast_only": True,
        "metrics": metrics,
        "baseline_comparison": baseline_comparison,
    }


def validate_improvement_claim(
    *,
    training_loss_delta: float | None = None,
    eval_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Refuse to claim model improvement solely from training loss reduction."""
    if not eval_report or eval_report.get("status") != "PASS":
        return {
            "accepted": False,
            "status": "BLOCKED",
            "reason": "LOSS_ALONE_CANNOT_PROVE_IMPROVEMENT",
            "training_loss_delta": training_loss_delta,
        }
    comp = (eval_report.get("baseline_comparison") or {}).get("status")
    if comp != "IMPROVED":
        return {
            "accepted": False,
            "status": "BLOCKED",
            "reason": f"TASK_EVAL_NOT_IMPROVED:{comp}",
            "training_loss_delta": training_loss_delta,
        }
    return {
        "accepted": True,
        "status": "PASS",
        "reason": "VERIFIED_BY_TASK_EVAL_AND_BASELINE",
        "training_loss_delta": training_loss_delta,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate ZYRQUEN predictions across 9 task metrics")
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=False)
    parser.add_argument("--report", type=Path, required=False)
    args = parser.parse_args()

    preds = load_jsonl(args.predictions)
    base = load_jsonl(args.baseline) if args.baseline and args.baseline.is_file() else None
    report = evaluate_predictions(preds, baseline_records=base)
    report["predictions_sha256"] = sha256_file(args.predictions)
    if args.baseline and args.baseline.is_file():
        report["baseline_sha256"] = sha256_file(args.baseline)
    if args.report:
        write_and_verify_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
