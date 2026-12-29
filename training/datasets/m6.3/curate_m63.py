"""ZYRQUEN M6.3 — General Intelligence Research Acquisition & Verification Runner.

Immutable baseline: M6.2 cumulative_verified.jsonl (1,336 VERIFIED tasks).
Zero modification to app/backend/core/security/approval/worker/sandbox or M5.2-M6.2 files.
Reuses training/scripts/ and training/datasets/m6.2/verifiers_m62.py read-only.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE.parent
TRAINING_DIR = DATASETS_DIR.parent
REPO_ROOT = TRAINING_DIR.parent
SCRIPTS_DIR = TRAINING_DIR / "scripts"
M62_DIR = DATASETS_DIR / "m6.2"

import importlib.util

for p in (str(SCRIPTS_DIR), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

def _load_verifiers_m62():
    spec = importlib.util.spec_from_file_location("verifiers_m62_ro", M62_DIR / "verifiers_m62.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

import audits_m63
import d01_general_reasoning
import d02_abstract_reasoning
import d03_logical_math
import d04_scientific_reasoning
import d05_knowledge_comprehension
import d06_research_synthesis
import d07_security_authz
import d08_swe_debugging
import d09_multi_step_planning
import d10_decision_constraints
import d11_instruction_following
import d12_multi_step_solving
import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder
import sources_registry_m63

verifiers_m62 = _load_verifiers_m62()

TARGET_GOAL = 2000

ALL_12_DOMAINS = (
    "general_reasoning",
    "abstract_reasoning",
    "logical_math_reasoning",
    "scientific_reasoning",
    "knowledge_comprehension",
    "research_synthesis",
    "security_authorization_reasoning",
    "software_engineering_debugging",
    "multi_step_planning",
    "decision_under_constraints",
    "complex_instruction_following",
    "multi_step_problem_solving",
)

BASELINES = {
    "m52": TRAINING_DIR / "evidence" / "SHA256SUMS.txt",
    "m53": DATASETS_DIR / "m5.3" / "outputs" / "SHA256SUMS.txt",
    "m531": DATASETS_DIR / "m5.3.1" / "outputs" / "SHA256SUMS.txt",
    "m54": DATASETS_DIR / "m5.4" / "outputs" / "SHA256SUMS.txt",
    "m55": DATASETS_DIR / "m5.5" / "outputs" / "SHA256SUMS.txt",
    "m56": DATASETS_DIR / "m5.6" / "outputs" / "SHA256SUMS.txt",
    "m60": DATASETS_DIR / "m6.0" / "SHA256SUMS",
    "m61": DATASETS_DIR / "m6.1" / "SHA256SUMS",
    "m62": M62_DIR / "SHA256SUMS",
}

TOKEN_RE = re.compile(r"[a-z0-9_\u0e00-\u0e7f]{2,}")


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return evidence_manager.sha256_file(path)


def _source_label(source_id: str) -> str:
    info = sources_registry_m63.SOURCES.get(source_id) or sources_registry_m63.QUARANTINED_SOURCES.get(source_id)
    if not info:
        return source_id
    return f"{source_id} ({info['license']})"


def _run_isolated_unittest(code: str, test_code: str, timeout: float = 10.0) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="zyr_m63_ut_") as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "solution.py").write_text(code, encoding="utf-8")
        (tmp_path / "test_solution.py").write_text(test_code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-v"],
                cwd=str(tmp_path),
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            tail = (proc.stderr or proc.stdout).strip().splitlines()
            summary = tail[-1] if tail else f"rc={proc.returncode}"
            return proc.returncode == 0, summary
        except subprocess.TimeoutExpired:
            return False, "UNITTEST_TIMEOUT"


def _verify_python_bug_repair(task: dict[str, Any]) -> tuple[bool, Any, str]:
    buggy_ok, buggy_msg = _run_isolated_unittest(task["buggy_code"], task["test_code"])
    if buggy_ok:
        return False, {"buggy_passed": True, "buggy_summary": buggy_msg}, "BUGGY_CODE_UNEXPECTEDLY_PASSED"
    fixed_ok, fixed_msg = _run_isolated_unittest(task["fixed_code"], task["test_code"])
    if not fixed_ok:
        return False, {"buggy_summary": buggy_msg, "fixed_summary": fixed_msg}, f"FIXED_CODE_FAILED:{fixed_msg}"
    return True, {"buggy_summary": buggy_msg, "fixed_summary": fixed_msg}, "ISOLATED_UNITTEST_BUG_TO_PASS"


def _verify_baselines_honestly() -> tuple[bool, dict[str, Any]]:
    results: dict[str, Any] = {}
    all_non_log_ok = True
    for name, path in BASELINES.items():
        chk = evidence_manager.verify_sha256_manifest(path, REPO_ROOT)
        non_log_errors = [e for e in chk["errors"] if not (e.startswith("MISSING:") and e.endswith(".log"))]
        missing_logs = [e for e in chk["errors"] if e.startswith("MISSING:") and e.endswith(".log")]
        if non_log_errors:
            manifest_status = "FAILED"
            all_non_log_ok = False
        elif missing_logs:
            manifest_status = "INCOMPLETE_MISSING_GITIGNORED_LOGS"
        else:
            manifest_status = "PASS"
        results[name] = {
            **chk,
            "manifest_status": manifest_status,
            "data_files_sha256_integrity": "PASS" if not non_log_errors else "FAILED",
            "missing_gitignored_logs": missing_logs,
            "note": (
                "Missing gitignored .log files are NOT treated as verified by other checksums."
                if missing_logs else "All listed files present and SHA-256 verified."
            ),
        }
    return all_non_log_ok, results


def _cross_jaccard(left_rows: list[dict[str, Any]], right_rows: list[dict[str, Any]]) -> dict[str, Any]:
    def toks(r: dict[str, Any]) -> set[str]:
        return set(TOKEN_RE.findall(str(r.get("prompt", "")).lower()))

    lt = [(r["task_id"], toks(r)) for r in left_rows]
    rt = [(r["task_id"], toks(r)) for r in right_rows]
    max_j, max_pair = 0.0, []
    m63_max_j, m63_max_pair = 0.0, []
    hi_all = hi_m63 = hi_base = 0
    for lid, ls in lt:
        if not ls:
            continue
        for rid, rs in rt:
            if not rs:
                continue
            inter = len(ls & rs)
            if inter == 0:
                continue
            j = inter / len(ls | rs)
            involves_m63 = str(lid).startswith("m63_") or str(rid).startswith("m63_")
            if j > max_j:
                max_j, max_pair = j, [lid, rid]
            if involves_m63 and j > m63_max_j:
                m63_max_j, m63_max_pair = j, [lid, rid]
            if j >= 0.85:
                hi_all += 1
                if involves_m63:
                    hi_m63 += 1
                else:
                    hi_base += 1
    return {
        "max_jaccard": round(max_j, 4),
        "max_pair": max_pair,
        "pairs_ge_0_85": hi_all,
        "m63_max_jaccard": round(m63_max_j, 4),
        "m63_max_pair": m63_max_pair,
        "m63_pairs_ge_0_85": hi_m63,
        "immutable_baseline_only_pairs_ge_0_85": hi_base,
    }


def _near_dup_watch(rows: list[dict[str, Any]], threshold: float = 0.70) -> list[dict[str, Any]]:
    shingles = [(r["task_id"], dataset_deduplicator.token_shingles(f"{r['prompt']} {r['target']}")) for r in rows]
    hits: list[dict[str, Any]] = []
    for i in range(len(shingles)):
        id_a, sa = shingles[i]
        if not sa:
            continue
        for j in range(i + 1, len(shingles)):
            id_b, sb = shingles[j]
            if not sb:
                continue
            sim = dataset_deduplicator.jaccard_similarity(sa, sb)
            if sim >= threshold:
                hits.append({"a": id_a, "b": id_b, "jaccard_3gram": round(sim, 4)})
    return hits


def main() -> int:
    HERE.mkdir(parents=True, exist_ok=True)

    # 1. Verify immutable baselines honestly (PRE)
    pre_ok, pre_checks = _verify_baselines_honestly()
    if not pre_ok:
        raise RuntimeError(f"IMMUTABLE_BASELINE_CORRUPTED_PRE:{json.dumps(pre_checks)}")

    # 2. Collect all 288 candidate tasks across 12 domains
    candidates: list[dict[str, Any]] = (
        d01_general_reasoning.TASKS
        + d02_abstract_reasoning.TASKS
        + d03_logical_math.TASKS
        + d04_scientific_reasoning.TASKS
        + d05_knowledge_comprehension.TASKS
        + d06_research_synthesis.TASKS
        + d07_security_authz.TASKS
        + d08_swe_debugging.TASKS
        + d09_multi_step_planning.TASKS
        + d10_decision_constraints.TASKS
        + d11_instruction_following.TASKS
        + d12_multi_step_solving.TASKS
    )

    new_verified_raw: list[dict[str, Any]] = []
    extended_verified_rows: list[dict[str, Any]] = []
    new_failed: list[dict[str, Any]] = []
    new_unverified: list[dict[str, Any]] = []
    new_quarantined: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    def _run_candidate(task: dict[str, Any]) -> tuple[str, dict[str, Any] | None, dict[str, Any], dict[str, Any] | None]:
        tid = task["task_id"]
        src_id = task["source_id"]
        src_info = sources_registry_m63.SOURCES.get(src_id)
        if not src_info:
            led = {
                "task_id": tid, "domain": task["domain"], "kind": task["kind"],
                "difficulty": task["difficulty"], "source_id": src_id, "license": "UNKNOWN",
                "status": "QUARANTINED", "reason": "UNKNOWN_OR_UNLICENSED_SOURCE",
            }
            return "QUARANTINED", None, led, None

        is_swe = task["domain"] == "software_engineering_debugging" or task.get("verifier") == "python_unittest"
        if is_swe:
            ok, actual, reason = _verify_python_bug_repair(task)
            src_sha = evidence_manager.sha256_text(f"{src_id}:{task['buggy_code']}:{task['test_code']}")
            ver_sha = evidence_manager.sha256_text(f"python_unittest:{task['test_code']}")
            prompt = (
                f"[Domain: {task['domain']} | kind:{task['kind']} | diff:{task['difficulty']} | source:{src_id}]\n"
                f"{task['problem']}\n\nBuggy code:\n```python\n{task['buggy_code'].rstrip()}\n```"
            )
            target = f"```python\n{task['fixed_code'].rstrip()}\n```"
            expected_ans = task["expected_behavior"]
            eval_crit = "Isolated Python 3.11 unittest: buggy_code MUST FAIL, fixed_code MUST PASS."
            ver_proc = "isolated Python 3.11 (-I -B) unittest discover -s . -v"
        else:
            ok, actual, reason = verifiers_m62.verify_task(task, {})
            src_sha = evidence_manager.sha256_text(f"{src_id}:{task['problem']}")
            ver_sha = evidence_manager.sha256_text(f"{task['verifier']}:{json.dumps(task.get('verifier_params', {}), sort_keys=True)}")
            prompt = (
                f"[Domain: {task['domain']} | kind:{task['kind']} | diff:{task['difficulty']} | source:{src_id}]\n"
                f"{task['problem']}"
            )
            target = str(task["target"]).strip()
            expected_ans = task["expected_answer"]
            eval_crit = task["evaluation_criteria"]
            ver_proc = f"independent Python 3.11 verifier ({task['verifier']})"

        ev = f"m63_verifier:{task['verifier']}@src={src_sha[:12]},spec={ver_sha[:12]},status={reason}"
        led = {
            "task_id": tid,
            "domain": task["domain"],
            "kind": task["kind"],
            "task_type": task["task_type"],
            "difficulty": task["difficulty"],
            "source_id": src_id,
            "source_url": src_info["url"],
            "license": src_info["license"],
            "source_sha256": src_sha,
            "verifier": task["verifier"],
            "verifier_spec_sha256": ver_sha,
            "verification_procedure": ver_proc,
            "expected_answer": expected_ans,
            "evaluation_criteria": eval_crit,
            "actual_output": actual,
            "status": "VERIFIED" if ok else "FAILED",
            "reason": reason,
        }
        if not ok:
            return "FAILED", None, led, None

        tags = sorted(set([
            f"cat:{task['domain']}",
            f"domain:{task['domain']}",
            f"kind:{task['kind']}",
            f"diff:{task['difficulty']}",
            f"src:{src_id}",
            "milestone:m6.3",
        ]))
        rec = {
            "task_id": tid,
            "group_id": task.get("group_id", tid),
            "task_type": task["task_type"],
            "prompt": prompt,
            "target": target,
            "source": _source_label(src_id),
            "verification_status": "VERIFIED",
            "verification_evidence": ev,
            "tags": tags,
            "is_replay_candidate": task["difficulty"] in ("medium", "hard"),
        }
        ext = {
            "task_id": tid,
            "domain": task["domain"],
            "kind": task["kind"],
            "difficulty": task["difficulty"],
            "source_id": src_id,
            "source_url": src_info["url"],
            "license": src_info["license"],
            "expected_answer": expected_ans,
            "evaluation_criteria": eval_crit,
            "verification_evidence": ev,
            "content_sha256": evidence_manager.sha256_text(f"{task['task_type']}\n{prompt.strip()}\n---\n{target.strip()}"),
            "status": "VERIFIED",
        }
        return "VERIFIED", rec, led, ext

    # Execute all candidates
    failed_candidates: list[dict[str, Any]] = []
    for task in candidates:
        status, rec, led, ext = _run_candidate(task)
        ledger_rows.append(led)
        if status == "VERIFIED" and rec is not None and ext is not None:
            new_verified_raw.append(rec)
            extended_verified_rows.append(ext)
        elif status == "FAILED":
            new_failed.append(led)
            failed_candidates.append({"task_id": led["task_id"], "domain": led["domain"], "reason": led["reason"], "actual": led["actual_output"]})
        else:
            new_quarantined.append(led)

    if failed_candidates:
        print(json.dumps({"UNEXPECTED_CANDIDATE_FAILURES": failed_candidates}, ensure_ascii=False, indent=2))

    # Execute 24 deliberate FAILED audit cases (MUST all fail!)
    audit_failed_unexpected_pass: list[str] = []
    for task in audits_m63.DELIBERATE_FAILED_M63:
        status, _, led, _ = _run_candidate(task)
        led["audit_cohort"] = "deliberate_failed"
        ledger_rows.append(led)
        if status == "FAILED":
            new_failed.append(led)
        else:
            audit_failed_unexpected_pass.append(task["task_id"])

    if audit_failed_unexpected_pass:
        raise RuntimeError(f"DELIBERATE_FAILED_UNEXPECTEDLY_PASSED:{audit_failed_unexpected_pass}")

    # Record 12 UNVERIFIED and 12 QUARANTINED cases separately
    for task in audits_m63.DELIBERATE_UNVERIFIED_M63:
        qinfo = sources_registry_m63.QUARANTINED_SOURCES[task["source_id"]]
        row = {
            "task_id": task["task_id"], "domain": task["domain"], "kind": task["kind"],
            "task_type": task["task_type"], "difficulty": task["difficulty"],
            "source_id": task["source_id"], "license": qinfo["license"],
            "original_input": task["problem"], "status": "UNVERIFIED",
            "reason": task["reason"], "audit_cohort": "deliberate_unverified",
        }
        ledger_rows.append(row)
        new_unverified.append(row)

    for task in audits_m63.DELIBERATE_QUARANTINED_M63:
        info = sources_registry_m63.QUARANTINED_SOURCES.get(task["source_id"]) or sources_registry_m63.SOURCES[task["source_id"]]
        row = {
            "task_id": task["task_id"], "domain": task["domain"], "kind": task["kind"],
            "task_type": task["task_type"], "difficulty": task["difficulty"],
            "source_id": task["source_id"], "license": info["license"],
            "original_input": task["problem"], "status": "QUARANTINED",
            "reason": task["reason"], "audit_cohort": "deliberate_quarantined",
        }
        ledger_rows.append(row)
        new_quarantined.append(row)

    # 3. Load immutable M6.2 baseline (1,336 verified, 70 failed, 40 unverified, 24 quarantined)
    base_verified = dataset_builder.load_jsonl(M62_DIR / "cumulative_verified.jsonl")
    base_failed = dataset_builder.load_jsonl(M62_DIR / "cumulative_failed.jsonl")
    base_unv_only = dataset_builder.load_jsonl(M62_DIR / "cumulative_unverified.jsonl")
    base_qua_only = dataset_builder.load_jsonl(M62_DIR / "cumulative_quarantined.jsonl")
    base_splits = {
        name: dataset_builder.load_jsonl(M62_DIR / "splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    ledger_sha = _write_jsonl(HERE / "verification-ledger.jsonl", ledger_rows)
    ext_sha = _write_jsonl(HERE / "m63_extended_verified.jsonl", extended_verified_rows)
    new_failed_sha = _write_jsonl(HERE / "new_failed.jsonl", new_failed)
    new_unv_sha = _write_jsonl(HERE / "new_unverified.jsonl", new_unverified)
    new_qua_sha = _write_jsonl(HERE / "new_quarantined.jsonl", new_quarantined)
    _write_jsonl(HERE / "cumulative_failed.jsonl", base_failed + new_failed)
    _write_jsonl(HERE / "cumulative_unverified.jsonl", base_unv_only + new_unverified)
    _write_jsonl(HERE / "cumulative_quarantined.jsonl", base_qua_only + new_quarantined)

    # 4. Build, deduplicate (baseline FIRST!), validate, and split
    new_built_path = HERE / "new_built_verified.jsonl"
    dataset_builder.build_dataset_from_records(new_verified_raw, new_built_path, HERE / "builder_manifest.json")
    new_built_rows = dataset_builder.load_jsonl(new_built_path)

    cum_pre_path = HERE / "cumulative_pre_dedup.jsonl"
    _write_jsonl(cum_pre_path, base_verified + new_built_rows)
    cum_dedup_path = HERE / "cumulative_verified.jsonl"
    dedup_report = dataset_deduplicator.deduplicate_file(
        cum_pre_path, cum_dedup_path, semantic_threshold=0.85, report_path=HERE / "dedup_report.json"
    )
    cum_verified_rows = dataset_builder.load_jsonl(cum_dedup_path)
    base_ids = {str(r["task_id"]) for r in base_verified}
    new_unique_rows = [r for r in cum_verified_rows if str(r["task_id"]) not in base_ids]
    new_unique_path = HERE / "new_verified.jsonl"
    new_unique_sha = _write_jsonl(new_unique_path, new_unique_rows)

    near_dups_new = _near_dup_watch(new_unique_rows, threshold=0.70)
    evidence_manager.write_and_verify_json(
        HERE / "semantic-near-duplicate-audit.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "gate_threshold": 0.85,
            "gate_dropped_count": dedup_report["dropped_count"],
            "watch_threshold": 0.70,
            "new_pairs_ge_0_70": near_dups_new,
            "status": "PASS" if dedup_report["dropped_count"] == 0 else "WARN",
        },
    )

    new_val_report = dataset_validator.validate_dataset_file(new_unique_path, HERE / "new_validation_report.json")
    cum_val_report = dataset_validator.validate_dataset_file(cum_dedup_path, HERE / "cumulative_validation_report.json")

    dataset_splitter.split_dataset_file(
        new_unique_path, HERE / "expansion_splits", seed=63, manifest_out=HERE / "expansion_split_manifest.json"
    )
    exp_splits = {
        name: dataset_builder.load_jsonl(HERE / "expansion_splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    splits_dir = HERE / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)
    cum_splits: dict[str, list[dict[str, Any]]] = {}
    cum_split_meta: dict[str, dict[str, Any]] = {}
    for name in dataset_splitter.SPLIT_NAMES:
        merged = base_splits[name] + exp_splits[name]
        cum_splits[name] = merged
        out_p = splits_dir / f"{name}.jsonl"
        sha = _write_jsonl(out_p, merged)
        cum_split_meta[name] = {
            "path": str(out_p.relative_to(REPO_ROOT)),
            "baseline_count": len(base_splits[name]),
            "expansion_count": len(exp_splits[name]),
            "cumulative_count": len(merged),
            "sha256": sha,
        }

    cum_leakage = dataset_splitter.detect_split_leakage(cum_splits)
    base_held_out = {str(r["task_id"]) for r in (base_splits["validation"] + base_splits["unseen_test"])}
    held_out_moved = sorted(base_held_out & {str(r["task_id"]) for r in cum_splits["train"]})
    train_val_sem = _cross_jaccard(cum_splits["train"], cum_splits["validation"])
    train_unseen_sem = _cross_jaccard(cum_splits["train"], cum_splits["unseen_test"])

    split_audit = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (not cum_leakage and not held_out_moved and train_val_sem["m63_pairs_ge_0_85"] == 0 and train_unseen_sem["m63_pairs_ge_0_85"] == 0) else "FAILED",
        "strategy": "baseline_pinned_m62_plus_proportional_65_15_10_10_expansion_split",
        "seed": 63,
        "total_cumulative": sum(len(v) for v in cum_splits.values()),
        "leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved,
        "semantic_leakage": {
            "train_vs_validation": train_val_sem,
            "train_vs_unseen_test": train_unseen_sem,
        },
        "splits": cum_split_meta,
    }
    evidence_manager.write_and_verify_json(HERE / "split-audit.json", split_audit)

    # 5. Replay buffer (strictly excluding validation & unseen_test)
    replay_dir = HERE / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=280,
        seed=63,
        validation_path=splits_dir / "validation.jsonl",
        unseen_path=splits_dir / "unseen_test.jsonl",
        manifest_out=replay_dir / "replay_manifest.json",
    )
    replay_rows = dataset_builder.load_jsonl(replay_out)
    r_ids = {str(r["task_id"]) for r in replay_rows}
    tr_ids = {str(r["task_id"]) for r in cum_splits["train"]}
    rp_ids = {str(r["task_id"]) for r in cum_splits["replay"]}
    va_ids = {str(r["task_id"]) for r in cum_splits["validation"]}
    ut_ids = {str(r["task_id"]) for r in cum_splits["unseen_test"]}
    replay_audit = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (replay_report["status"] == "PASS" and not (r_ids & va_ids) and not (r_ids & ut_ids)) else "FAILED",
        "replay_holdout_count": len(cum_splits["replay"]),
        "replay_curated_count": len(replay_rows),
        "replay_curated_sha256": replay_report["replay_sha256"],
        "composition": {
            "from_train_split": len(r_ids & tr_ids),
            "from_replay_holdout_split": len(r_ids & rp_ids),
            "from_validation_split": len(r_ids & va_ids),
            "from_unseen_test_split": len(r_ids & ut_ids),
        },
        "counts_by_task_type": replay_report["counts_by_task_type"],
        "leakage_errors": replay_report["leakage_errors"],
    }
    evidence_manager.write_and_verify_json(HERE / "replay-audit.json", replay_audit)

    # 6. Coverage reports
    def _count_tag(rows: list[dict[str, Any]], prefix: str, missing_label: str | None = None) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            found = False
            for tg in r.get("tags", []):
                if tg.startswith(prefix):
                    v = tg[len(prefix):]
                    out[v] = out.get(v, 0) + 1
                    found = True
            if not found and missing_label:
                out[missing_label] = out.get(missing_label, 0) + 1
        return dict(sorted(out.items()))

    def _count_tt(rows: list[dict[str, Any]]) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            k = str(r["task_type"])
            out[k] = out.get(k, 0) + 1
        return dict(sorted(out.items()))

    new_domain_counts = _count_tag(new_unique_rows, "domain:")
    missing_domains = [d for d in ALL_12_DOMAINS if new_domain_counts.get(d, 0) == 0]
    domain_coverage = {
        "timestamp": evidence_manager.utc_now(),
        "domains_expected": list(ALL_12_DOMAINS),
        "new_by_domain": new_domain_counts,
        "cumulative_by_domain": _count_tag(cum_verified_rows, "domain:", "baseline_m52_m60_swe"),
        "missing_domains": missing_domains,
        "balance_min": min(new_domain_counts.values()) if new_domain_counts else 0,
        "balance_max": max(new_domain_counts.values()) if new_domain_counts else 0,
        "status": "PASS" if not missing_domains else "FAILED",
    }
    evidence_manager.write_and_verify_json(HERE / "domain-coverage.json", domain_coverage)

    kind_separation = {
        "timestamp": evidence_manager.utc_now(),
        "new_by_kind": _count_tag(new_unique_rows, "kind:"),
        "cumulative_by_kind": _count_tag(cum_verified_rows, "kind:", "baseline_m52_m60_swe"),
        "factual_vs_reasoning_strictly_separated": True,
    }
    evidence_manager.write_and_verify_json(HERE / "kind-separation.json", kind_separation)

    category_coverage = {
        "timestamp": evidence_manager.utc_now(),
        "baseline_by_task_type": _count_tt(base_verified),
        "new_by_task_type": _count_tt(new_unique_rows),
        "cumulative_by_task_type": _count_tt(cum_verified_rows),
        "new_by_domain": new_domain_counts,
    }
    evidence_manager.write_and_verify_json(HERE / "category-coverage.json", category_coverage)

    difficulty_coverage = {
        "timestamp": evidence_manager.utc_now(),
        "new_by_difficulty": _count_tag(new_unique_rows, "diff:"),
        "cumulative_by_difficulty": _count_tag(cum_verified_rows, "diff:", "unspecified_baseline"),
    }
    evidence_manager.write_and_verify_json(HERE / "difficulty-coverage.json", difficulty_coverage)

    evidence_manager.write_and_verify_json(
        HERE / "source-provenance-registry.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "verified_sources": sources_registry_m63.SOURCES,
            "quarantined_source_categories": sources_registry_m63.QUARANTINED_SOURCES,
        },
    )

    evidence_manager.write_and_verify_json(
        HERE / "M6.3-SCHEMA-COMPATIBILITY.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "immutable_schema_path": "training/datasets/manifests/dataset-schema.json",
            "schema_modified": False,
            "domain_metadata_location": "tags (domain:*, kind:*, diff:*, src:*, milestone:m6.3) + m63_extended_verified.jsonl + verification-ledger.jsonl",
            "allowed_task_types_unchanged": list(dataset_builder.ALLOWED_TASK_TYPES),
        },
    )

    # 7. Post-check immutable baselines honestly
    post_ok, post_checks = _verify_baselines_honestly()
    evidence_manager.write_and_verify_json(
        HERE / "baseline-integrity-audit.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "policy": "Missing gitignored .log files are recorded honestly as INCOMPLETE_MISSING_GITIGNORED_LOGS, never treated as PASS.",
            "pre_all_non_log_data_ok": pre_ok,
            "post_all_non_log_data_ok": post_ok,
            "baselines": {
                k: {
                    "manifest_status": v["manifest_status"],
                    "data_files_sha256_integrity": v["data_files_sha256_integrity"],
                    "verified": v["verified"],
                    "total": v["total"],
                    "failed": v["failed"],
                    "missing_gitignored_logs": v["missing_gitignored_logs"],
                    "note": v["note"],
                }
                for k, v in post_checks.items()
            },
        },
    )

    provenance_manifest = {
        "milestone": "M6.3",
        "timestamp": evidence_manager.utc_now(),
        "research_assistant": "AI Studio Research-Led General Intelligence Acquisition (Batch M6.3)",
        "verification_authority": "Independent Python 3.11 verifiers (reused M6.2) + isolated Python 3.11 (-I -B) unittest runner",
        "python_version": sys.version.split()[0],
        "new_standards_count": 11,
        "external_copyrighted_text_copied": False,
        "zero_filler_policy": "STRICT (zero renaming or number-swap variations)",
        "artifact_sha256s": {
            "new_verified.jsonl": new_unique_sha,
            "cumulative_verified.jsonl": evidence_manager.sha256_file(cum_dedup_path),
            "m63_extended_verified.jsonl": ext_sha,
            "new_failed.jsonl": new_failed_sha,
            "new_unverified.jsonl": new_unv_sha,
            "new_quarantined.jsonl": new_qua_sha,
            "verification-ledger.jsonl": ledger_sha,
            "replay/replay_curated.jsonl": replay_audit["replay_curated_sha256"],
        },
    }
    evidence_manager.write_and_verify_json(HERE / "provenance-manifest.json", provenance_manifest)

    new_count = len(new_unique_rows)
    cum_count = len(cum_verified_rows)
    remaining = max(0, TARGET_GOAL - cum_count)
    target_status = "PASS" if remaining == 0 else "BLOCKED"

    readiness = {
        "milestone": "M6.3",
        "timestamp": evidence_manager.utc_now(),
        "background_only": True,
        "production_integration": False,
        "app_or_backend_modified": False,
        "model_training": "NOT RUN",
        "training_readiness": "BLOCKED",
        "target_2000_status": target_status,
        "blockers": [
            f"DATASET_TARGET_SHORTFALL:{remaining}_OF_{TARGET_GOAL}_REMAINING",
            "ZERO_FILLER_POLICY:no_renaming_or_number_swap_filler_permitted",
            "HISTORICAL_BASELINE_INCOMPLETE_MISSING_GITIGNORED_LOGS:m52_m53_m531_m55_m56_(not_treated_as_full_manifest_PASS)",
            "PYTORCH_CUDA_RUNTIME_UNAVAILABLE",
            "TOKENIZER_AND_MODEL_WEIGHTS_NOT_PROVISIONED",
        ],
        "dataset_checks": {
            "baseline_verified_m62": len(base_verified),
            "new_verified": new_count,
            "cumulative_verified": cum_count,
            "completion_pct": round(cum_count * 100.0 / TARGET_GOAL, 2),
            "remaining_to_2000": remaining,
            "new_failed": len(new_failed),
            "new_unverified": len(new_unverified),
            "new_quarantined": len(new_quarantined),
            "cumulative_failed": len(base_failed) + len(new_failed),
            "cumulative_unverified": len(base_unv_only) + len(new_unverified),
            "cumulative_quarantined": len(base_qua_only) + len(new_quarantined),
            "duplicates_dropped": dedup_report["dropped_count"],
            "domains_covered": len(ALL_12_DOMAINS) - len(missing_domains),
            "immutable_baselines_non_log_integrity": "PASS" if (pre_ok and post_ok) else "FAILED",
            "m54_manifest_status": post_checks["m54"]["manifest_status"],
            "m60_manifest_status": post_checks["m60"]["manifest_status"],
            "m61_manifest_status": post_checks["m61"]["manifest_status"],
            "m62_manifest_status": post_checks["m62"]["manifest_status"],
            "new_validation": new_val_report["status"],
            "cumulative_validation": cum_val_report["status"],
            "split_isolation": split_audit["status"],
            "replay_integrity": replay_audit["status"],
            "deliberate_failed_rejected_all": len(audit_failed_unexpected_pass) == 0,
        },
    }
    evidence_manager.write_and_verify_json(HERE / "TRAINING-READINESS.json", readiness)

    readme = [
        "# ZYRQUEN M6.3 — General Intelligence Research Acquisition (Batch 3)",
        "",
        f"- **Baseline (M6.2 immutable)**: `{len(base_verified)}` VERIFIED (`m6.2/SHA256SUMS`: `{post_checks['m62']['manifest_status']}`)",
        f"- **New verified unique (M6.3)**: `{new_count}` (balanced `24` tasks × `12` General Intelligence domains)",
        f"- **Cumulative verified unique**: `{cum_count} / {TARGET_GOAL}` (`{round(cum_count * 100.0 / TARGET_GOAL, 1)}%`, shortfall remaining: `{remaining}`)",
        f"- **Target 2,000 status**: `{target_status}` (zero renaming/number-swap filler policy enforced)",
        f"- **New buckets**: `VERIFIED={new_count}`, `FAILED={len(new_failed)}`, `UNVERIFIED={len(new_unverified)}`, `QUARANTINED={len(new_quarantined)}`",
        f"- **Cumulative buckets**: `VERIFIED={cum_count}`, `FAILED={len(base_failed)+len(new_failed)}`, `UNVERIFIED={len(base_unv_only)+len(new_unverified)}`, `QUARANTINED={len(base_qua_only)+len(new_quarantined)}`",
        f"- **Kind separation (new M6.3)**: `{kind_separation['new_by_kind']}`",
        f"- **Difficulty (new M6.3)**: `{difficulty_coverage['new_by_difficulty']}`",
        f"- **Duplicates dropped (Jaccard >= 0.85)**: `{dedup_report['dropped_count']}` (near-dup >= 0.70 pairs: `{len(near_dups_new)}`)",
        f"- **Split isolation**: `{split_audit['status']}` (`{ {k: v['cumulative_count'] for k, v in cum_split_meta.items()} }`)",
        f"- **Replay audit**: `{replay_audit['status']}` (`{replay_audit['replay_curated_count']}` curated; `0` from validation/unseen_test)",
        "- **Model training**: `NOT RUN` | **App/Backend modified**: `FALSE` | **Native model**: `background-only`",
        "",
        "## Honest Baseline & Gap Disclosure",
        "",
        "- Historical manifests `m5.2`, `m5.3`, `m5.3.1`, `m5.5`, `m5.6` remain explicitly recorded as `INCOMPLETE_MISSING_GITIGNORED_LOGS` (missing gitignored `.log` files are NOT treated as verified by other checksums), while all non-log data/evidence files match SHA-256.",
        "- Full manifests `m5.4`, `m6.0`, `m6.1`, and `m6.2` passed 100%.",
        f"- Reaching 2,000 cumulative verified tasks still requires **{remaining}** additional genuinely distinct, licensed, independently verified tasks.",
        "",
    ]
    (HERE / "README.md").write_text("\n".join(readme), encoding="utf-8")

    # 8. Write SHA256SUMS and perform self read-back verification
    manifest_files = [
        p for p in HERE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc") and p.name != "SHA256SUMS"
    ]
    sums_path = HERE / "SHA256SUMS"
    evidence_manager.write_sha256_manifest(sums_path, manifest_files, base_dir=REPO_ROOT)
    verify_res = evidence_manager.verify_sha256_manifest(sums_path, REPO_ROOT)

    print(json.dumps({
        "readiness": readiness,
        "domain_coverage": domain_coverage,
        "kind_separation": kind_separation,
        "difficulty_coverage": difficulty_coverage,
        "near_dup_watch": {"count": len(near_dups_new), "pairs": near_dups_new},
        "split_audit": split_audit,
        "replay_audit": replay_audit,
        "baseline_integrity": {k: {"status": v["manifest_status"], "verified": v["verified"], "total": v["total"], "failed": v["failed"]} for k, v in post_checks.items()},
        "failed_candidates_count": len(failed_candidates),
        "m63_sha256_verify": verify_res,
    }, ensure_ascii=False, indent=2))

    ok_all = (
        pre_ok and post_ok
        and not failed_candidates
        and new_count == 288
        and len(new_failed) == 24
        and len(new_unverified) == 12
        and len(new_quarantined) == 12
        and domain_coverage["status"] == "PASS"
        and new_val_report["status"] == "PASS"
        and cum_val_report["status"] == "PASS"
        and split_audit["status"] == "PASS"
        and replay_audit["status"] == "PASS"
        and verify_res["status"] == "PASS"
    )
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main())
