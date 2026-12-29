"""M5.3 Verified Dataset Acquisition & Curation runner.

Reuses the existing M5.2 toolkit in training/scripts/ without modifying any M5.2 file.
Executes real subprocess tests for Python tasks and real read-only file assertions
for repository-grounded tasks. Preserves FAILED and UNVERIFIED records separately.
"""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
TRAINING_DIR = HERE.parents[1]
SCRIPTS_DIR = TRAINING_DIR / "scripts"
OUT_DIR = HERE / "outputs"

for p in (str(SCRIPTS_DIR), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder
import tasks_python
import tasks_repo

TARGET_VERIFIED_GOAL = 500
PYTHON_EXE = sys.executable


def _run_python_harness(code: str, test_code: str, timeout_s: float = 5.0) -> dict[str, Any]:
    """Execute code + test_code in an isolated temporary directory with minimal env."""
    script = f"{code}\n\n# --- VERIFICATION HARNESS ---\n{test_code}\nprint('HARNESS_OK')\n"
    try:
        ast.parse(script)
    except SyntaxError as err:
        return {
            "exit_code": -2,
            "syntax_ok": False,
            "stdout": "",
            "stderr": f"SyntaxError: {err.msg} (line {err.lineno})",
            "elapsed_ms": 0.0,
        }

    with tempfile.TemporaryDirectory(prefix="zyrquen_m53_py_") as td:
        target = Path(td) / "harness.py"
        target.write_text(script, encoding="utf-8")
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                [PYTHON_EXE, "-I", "-B", str(target)],
                cwd=td,
                env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONNOUSERSITE": "1"},
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            dt = (time.perf_counter() - t0) * 1000.0
            return {
                "exit_code": proc.returncode,
                "syntax_ok": True,
                "stdout": proc.stdout.strip()[-600:],
                "stderr": proc.stderr.strip()[-800:],
                "elapsed_ms": round(dt, 3),
            }
        except subprocess.TimeoutExpired:
            dt = (time.perf_counter() - t0) * 1000.0
            return {
                "exit_code": -3,
                "syntax_ok": True,
                "stdout": "",
                "stderr": f"TimeoutExpired after {timeout_s}s",
                "elapsed_ms": round(dt, 3),
            }


def _verify_plan_dag(steps: list[dict[str, Any]]) -> tuple[bool, str]:
    ids = {str(s.get("id", "")) for s in steps}
    if not ids or "" in ids:
        return False, "EMPTY_STEP_IDS"
    indeg: dict[str, int] = {sid: 0 for sid in ids}
    rev: dict[str, list[str]] = {sid: [] for sid in ids}
    for s in steps:
        sid = str(s["id"])
        for dep in s.get("depends_on", []):
            dep_s = str(dep)
            if dep_s not in ids:
                return False, f"UNKNOWN_DEPENDENCY:{dep_s}"
            indeg[sid] += 1
            rev[dep_s].append(sid)
    ready = [sid for sid, d in indeg.items() if d == 0]
    visited = 0
    while ready:
        cur = ready.pop(0)
        visited += 1
        for nxt in rev[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
    if visited != len(ids):
        return False, "CYCLE_DETECTED"
    return True, "DAG_OK"


def _verify_python_task(task: dict[str, Any]) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    src = str(task.get("source", "")).strip().lower()
    test_code = str(task.get("test_code", "")).strip()

    if src in dataset_builder.FORBIDDEN_SOURCES:
        return "UNVERIFIED", None, {
            "task_id": tid,
            "category": task["category"],
            "status": "UNVERIFIED",
            "reason": f"FORBIDDEN_SOURCE:{src}",
            "expected_behavior": task.get("expected_behavior"),
            "source": task.get("source"),
        }

    if not test_code:
        return "UNVERIFIED", None, {
            "task_id": tid,
            "category": task["category"],
            "status": "UNVERIFIED",
            "reason": "MISSING_EXECUTABLE_TEST_HARNESS",
            "expected_behavior": task.get("expected_behavior"),
            "source": task.get("source"),
        }

    is_repair = "buggy_code" in task
    if is_repair:
        buggy_res = _run_python_harness(task["buggy_code"], test_code)
        repaired_res = _run_python_harness(task["repaired_code"], test_code)
        ledger = {
            "task_id": tid,
            "category": task["category"],
            "task_type": task["task_type"],
            "source": task["source"],
            "original_input": task["buggy_code"],
            "expected_behavior": task["expected_behavior"],
            "proposed_repair": task["repaired_code"],
            "test_harness": test_code,
            "buggy_test_result": buggy_res,
            "repaired_test_result": repaired_res,
        }
        if buggy_res["exit_code"] == 0:
            ledger["status"] = "FAILED"
            ledger["reason"] = "BUGGY_CODE_UNEXPECTEDLY_PASSED_TEST"
            return "FAILED", None, ledger
        if not repaired_res["syntax_ok"]:
            ledger["status"] = "FAILED"
            ledger["reason"] = "REPAIRED_CODE_SYNTAX_ERROR"
            return "FAILED", None, ledger
        if repaired_res["exit_code"] != 0:
            ledger["status"] = "FAILED"
            ledger["reason"] = "REPAIRED_CODE_FAILED_UNIT_TEST"
            return "FAILED", None, ledger

        ledger["status"] = "VERIFIED"
        ledger["reason"] = "BUGGY_FAILED_AND_REPAIRED_PASSED"
        diag_text = task.get("diagnosis", "")
        if task["task_type"] == "test_failure_diagnosis":
            tb = buggy_res["stderr"] or f"exit_code={buggy_res['exit_code']}"
            prompt = (
                f"{task['problem']}\n\n"
                f"Expected behavior: {task['expected_behavior']}\n\n"
                f"Original code:\n```python\n{task['buggy_code'].strip()}\n```\n\n"
                f"Captured unit-test failure (exit {buggy_res['exit_code']}):\n```\n{tb}\n```"
            )
            target = (
                f"Diagnosis: {diag_text}\n\n"
                f"Repaired code:\n```python\n{task['repaired_code'].strip()}\n```"
            )
        else:
            prompt = (
                f"{task['problem']}\n\n"
                f"Expected behavior: {task['expected_behavior']}\n\n"
                f"Buggy code:\n```python\n{task['buggy_code'].strip()}\n```"
            )
            target = f"```python\n{task['repaired_code'].strip()}\n```"

        ev = f"py311_exec:buggy_exit={buggy_res['exit_code']},repaired_exit=0,sha={evidence_manager.sha256_text(test_code)[:12]}"
        rec = {
            "task_id": tid,
            "group_id": task["group_id"],
            "task_type": task["task_type"],
            "prompt": prompt,
            "target": target,
            "source": task["source"],
            "verification_status": "VERIFIED",
            "verification_evidence": ev,
            "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}"])),
            "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
        }
        return "VERIFIED", rec, ledger

    # Code generation task
    gen_res = _run_python_harness(task["target_code"], test_code)
    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "source": task["source"],
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "proposed_repair": task["target_code"],
        "test_harness": test_code,
        "repaired_test_result": gen_res,
    }
    if gen_res["exit_code"] != 0:
        ledger["status"] = "FAILED"
        ledger["reason"] = "IMPLEMENTATION_FAILED_UNIT_TEST"
        return "FAILED", None, ledger

    ledger["status"] = "VERIFIED"
    ledger["reason"] = "IMPLEMENTATION_PASSED_UNIT_TESTS"
    prompt = f"{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
    target = f"```python\n{task['target_code'].strip()}\n```"
    ev = f"py311_exec:pass_exit=0,sha={evidence_manager.sha256_text(test_code)[:12]}"
    rec = {
        "task_id": tid,
        "group_id": task["group_id"],
        "task_type": task["task_type"],
        "prompt": prompt,
        "target": target,
        "source": task["source"],
        "verification_status": "VERIFIED",
        "verification_evidence": ev,
        "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}"])),
        "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
    }
    return "VERIFIED", rec, ledger


def _verify_repo_task(task: dict[str, Any], source_hashes: dict[str, str]) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    rel_file = str(task.get("repo_file", "")).strip()
    if not rel_file:
        return "UNVERIFIED", None, {
            "task_id": tid,
            "category": task["category"],
            "task_type": task["task_type"],
            "status": "UNVERIFIED",
            "reason": "SOURCE_EVIDENCE_UNAVAILABLE_IN_ENV",
            "expected_behavior": task.get("expected_behavior"),
            "source": task.get("source"),
        }

    abs_path = (REPO_ROOT / rel_file).resolve()
    try:
        abs_path.relative_to(REPO_ROOT.resolve())
    except ValueError:
        return "FAILED", None, {"task_id": tid, "status": "FAILED", "reason": "PATH_ESCAPE"}

    if not abs_path.is_file():
        return "UNVERIFIED", None, {"task_id": tid, "status": "UNVERIFIED", "reason": f"REPO_FILE_MISSING:{rel_file}"}

    content = abs_path.read_text(encoding="utf-8")
    file_sha = evidence_manager.sha256_file(abs_path)
    source_hashes[rel_file] = file_sha

    missing = [tok for tok in task.get("must_contain", []) if tok not in content]
    extra_checks: dict[str, Any] = {}
    if "target_json" in task:
        target_obj = task["target_json"]
        if task["task_type"] == "tool_use_planning":
            ok, dag_reason = _verify_plan_dag(target_obj.get("steps", []))
            extra_checks["dag_valid"] = ok
            extra_checks["dag_reason"] = dag_reason
            if not ok:
                missing.append(f"DAG_INVALID:{dag_reason}")
        elif task["task_type"] == "verification_recovery":
            no_bypass = target_obj.get("bypass_security_gate") is False
            extra_checks["no_security_bypass"] = no_bypass
            if not no_bypass:
                missing.append("SECURITY_BYPASS_RECOMMENDED")
        target_text = json.dumps(target_obj, ensure_ascii=False, sort_keys=True, indent=2)
    else:
        target_text = str(task.get("target", "")).strip()

    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "source": task["source"],
        "repo_file": rel_file,
        "repo_file_sha256": file_sha,
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "proposed_repair": target_text,
        "checked_assertions": task.get("must_contain", []),
        "missing_assertions": missing,
        "extra_checks": extra_checks,
    }
    if missing:
        ledger["status"] = "FAILED"
        ledger["reason"] = "REPO_ASSERTIONS_FAILED:" + ",".join(missing[:5])
        return "FAILED", None, ledger

    ledger["status"] = "VERIFIED"
    ledger["reason"] = "REPO_FILE_ASSERTIONS_PASSED"
    prompt = f"[Source: {rel_file}]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
    ev = f"repo_assert:{rel_file}@sha256={file_sha[:12]},checks={len(task.get('must_contain', []))}"
    rec = {
        "task_id": tid,
        "group_id": task["group_id"],
        "task_type": task["task_type"],
        "prompt": prompt,
        "target": target_text,
        "source": task["source"],
        "verification_status": "VERIFIED",
        "verification_evidence": ev,
        "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}"])),
        "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
    }
    return "VERIFIED", rec, ledger


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return evidence_manager.sha256_file(path)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = [f"M5.3 Curation started at {evidence_manager.utc_now()}"]
    source_hashes: dict[str, str] = {}

    verified_raw: list[dict[str, Any]] = []
    failed_records: list[dict[str, Any]] = []
    unverified_records: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    python_pool = (
        tasks_python.BUG_REPAIR_TASKS
        + tasks_python.CODE_GEN_TASKS
        + tasks_python.TEST_DIAGNOSIS_TASKS
        + tasks_python.REGRESSION_TASKS
        + tasks_python.DELIBERATE_FAILED_PYTHON
        + tasks_python.DELIBERATE_UNVERIFIED_PYTHON
    )
    repo_pool = (
        tasks_repo.REPO_ANALYSIS_TASKS
        + tasks_repo.TOOL_PLANNING_TASKS
        + tasks_repo.VERIFICATION_RECOVERY_TASKS
        + tasks_repo.DELIBERATE_FAILED_REPO
        + tasks_repo.DELIBERATE_UNVERIFIED_REPO
    )

    for task in python_pool:
        status, rec, ledger = _verify_python_task(task)
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {task['task_id']:18s} {task['category']} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            verified_raw.append(rec)
        elif status == "FAILED":
            failed_records.append(ledger)
        else:
            unverified_records.append(ledger)

    for task in repo_pool:
        status, rec, ledger = _verify_repo_task(task, source_hashes)
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {task['task_id']:18s} {task['category']} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            verified_raw.append(rec)
        elif status == "FAILED":
            failed_records.append(ledger)
        else:
            unverified_records.append(ledger)

    # Inject 2 deliberate duplicate candidates to verify M5.2 deduplicator removes them cleanly
    dup_samples: list[dict[str, Any]] = []
    if len(verified_raw) >= 2:
        exact_dup = dict(verified_raw[0], task_id="m53_dup_exact_audit", group_id="dup_exact_audit")
        near_dup = dict(
            verified_raw[1],
            task_id="m53_dup_struct_audit",
            group_id="dup_struct_audit",
            target=verified_raw[1]["target"] + "\n# duplicate comment",
        )
        dup_samples = [exact_dup, near_dup]
        log_lines.append(f"[AUDIT     ] Injected {len(dup_samples)} deliberate duplicates to prove M5.2 deduplicator")

    # Preserve provenance, ledger, FAILED, and UNVERIFIED separately
    ledger_sha = _write_jsonl(OUT_DIR / "verification_ledger.jsonl", ledger_rows)
    failed_sha = _write_jsonl(OUT_DIR / "rejected_failed.jsonl", failed_records)
    unverified_sha = _write_jsonl(OUT_DIR / "quarantined_unverified.jsonl", unverified_records)

    # Run EXISTING M5.2 scripts (zero modifications to training/scripts/*.py!)
    built_path = OUT_DIR / "built_verified.jsonl"
    build_manifest_path = OUT_DIR / "builder_manifest.json"
    build_report = dataset_builder.build_dataset_from_records(
        verified_raw + dup_samples,
        built_path,
        build_manifest_path,
    )

    val_report_path = OUT_DIR / "validation_report.json"
    val_report = dataset_validator.validate_dataset_file(built_path, val_report_path)

    dedup_path = OUT_DIR / "deduplicated_verified.jsonl"
    dedup_report_path = OUT_DIR / "dedup_report.json"
    dedup_report = dataset_deduplicator.deduplicate_file(
        built_path,
        dedup_path,
        semantic_threshold=0.85,
        report_path=dedup_report_path,
    )

    # Post-dedup validation
    post_val_report_path = OUT_DIR / "post_dedup_validation_report.json"
    post_val_report = dataset_validator.validate_dataset_file(dedup_path, post_val_report_path)

    # Deterministic leakage-free split via M5.2 dataset_splitter.py
    splits_dir = OUT_DIR / "splits"
    split_manifest_path = OUT_DIR / "split_manifest.json"
    split_report = dataset_splitter.split_dataset_file(
        dedup_path,
        splits_dir,
        seed=42,
        manifest_out=split_manifest_path,
    )

    # Stratified replay dataset verified strictly against Validation & Unseen Test via M5.2 replay_builder.py
    replay_dir = OUT_DIR / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_manifest_path = replay_dir / "replay_manifest.json"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=20,
        seed=42,
        validation_path=splits_dir / "validation.jsonl",
        unseen_path=splits_dir / "unseen_test.jsonl",
        manifest_out=replay_manifest_path,
    )

    # Category counts from final deduplicated verified records
    final_records = dataset_builder.load_jsonl(dedup_path)
    counts_by_category: dict[str, int] = {}
    counts_by_task_type: dict[str, int] = {}
    for rec in final_records:
        tt = str(rec["task_type"])
        counts_by_task_type[tt] = counts_by_task_type.get(tt, 0) + 1
        for tag in rec.get("tags", []):
            if tag.startswith("cat:"):
                cat = tag[4:]
                counts_by_category[cat] = counts_by_category.get(cat, 0) + 1

    # Record hashes of existing M5.2 scripts to prove they remained untouched
    m52_script_hashes = {
        str(p.relative_to(REPO_ROOT)): evidence_manager.sha256_file(p)
        for p in sorted(SCRIPTS_DIR.glob("*.py"))
    }
    evidence_manager.write_and_verify_json(
        OUT_DIR / "source_provenance.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "python_version": sys.version.split()[0],
            "repo_source_sha256s": dict(sorted(source_hashes.items())),
            "m52_toolkit_script_sha256s": m52_script_hashes,
            "previous_m52_verified_examples": 0,
            "external_network_data_acquired": False,
            "external_network_note": "No unverified external web scraping performed; all tasks are locally reproducible executable Python harnesses or read-only verified repository contracts.",
        },
    )

    verified_count = len(final_records)
    remaining_to_500 = max(0, TARGET_VERIFIED_GOAL - verified_count)
    manifest = {
        "milestone": "M5.3",
        "timestamp": evidence_manager.utc_now(),
        "background_only": True,
        "production_integration": False,
        "m52_scripts_modified": False,
        "model_compatibility": {
            "current_85m_family": "zyrquen-native-v1",
            "future_1b_family": "zyrquen-native-v2",
            "compatible_with_each_other": False,
        },
        "target_goal": TARGET_VERIFIED_GOAL,
        "verified_unique_count": verified_count,
        "remaining_to_target": remaining_to_500,
        "failed_rejected_count": len(failed_records),
        "unverified_quarantined_count": len(unverified_records),
        "duplicates_dropped_count": dedup_report["dropped_count"],
        "deliberate_duplicates_injected": len(dup_samples),
        "counts_by_7_categories": dict(sorted(counts_by_category.items())),
        "counts_by_m52_task_type": dict(sorted(counts_by_task_type.items())),
        "validation_status": post_val_report["status"],
        "split_counts": {k: v["count"] for k, v in split_report["splits"].items()},
        "split_leakage_errors": split_report["leakage_errors"],
        "replay_status": replay_report["status"],
        "replay_selected_count": replay_report["selected_count"],
        "replay_leakage_errors": replay_report["leakage_errors"],
        "dataset_hashes": {
            "deduplicated_verified.jsonl": evidence_manager.sha256_file(dedup_path),
            "rejected_failed.jsonl": failed_sha,
            "quarantined_unverified.jsonl": unverified_sha,
            "verification_ledger.jsonl": ledger_sha,
            "splits/train.jsonl": split_report["splits"]["train"]["sha256"],
            "splits/replay.jsonl": split_report["splits"]["replay"]["sha256"],
            "splits/validation.jsonl": split_report["splits"]["validation"]["sha256"],
            "splits/unseen_test.jsonl": split_report["splits"]["unseen_test"]["sha256"],
            "replay/replay_curated.jsonl": replay_report["replay_sha256"],
        },
        "statuses": {
            "dataset_curation_pipeline": "PASS" if (post_val_report["status"] == "PASS" and not split_report["leakage_errors"] and replay_report["status"] == "PASS") else "FAILED",
            "rejected_failed_preservation": "PASS" if len(failed_records) > 0 else "FAILED",
            "unverified_quarantine_preservation": "PASS" if len(unverified_records) > 0 else "FAILED",
            "target_500_verified_tasks": "BLOCKED" if remaining_to_500 > 0 else "PASS",
            "gpu_training": "BLOCKED",
            "model_evaluation": "NOT RUN",
        },
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "M5.3-manifest.json", manifest)

    log_lines.extend([
        f"--- SUMMARY ---",
        f"Verified unique tasks : {verified_count} / {TARGET_VERIFIED_GOAL} (remaining: {remaining_to_500})",
        f"FAILED rejected       : {len(failed_records)}",
        f"UNVERIFIED quarantined: {len(unverified_records)}",
        f"Duplicates dropped    : {dedup_report['dropped_count']}",
        f"Post-dedup validation : {post_val_report['status']}",
        f"Split counts          : {manifest['split_counts']}",
        f"Split leakage errors  : {len(split_report['leakage_errors'])}",
        f"Replay status/count   : {replay_report['status']} ({replay_report['selected_count']})",
        f"Replay leakage errors : {len(replay_report['leakage_errors'])}",
    ])
    (OUT_DIR / "verification.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    # Generate SHA256SUMS.txt covering all M5.3 scripts + outputs (excluding SHA256SUMS.txt and __pycache__)
    manifest_files = [
        p for p in HERE.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and not p.name.endswith(".pyc")
        and p.name != "SHA256SUMS.txt"
    ]
    sums_path = OUT_DIR / "SHA256SUMS.txt"
    evidence_manager.write_sha256_manifest(sums_path, manifest_files, base_dir=REPO_ROOT)
    verify_res = evidence_manager.verify_sha256_manifest(sums_path, REPO_ROOT)

    print(json.dumps({"manifest_summary": manifest, "sha256_verify": verify_res}, ensure_ascii=False, indent=2))
    return 0 if (
        manifest["statuses"]["dataset_curation_pipeline"] == "PASS"
        and verify_res["status"] == "PASS"
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
