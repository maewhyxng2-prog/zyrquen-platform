"""M6.0 — Large-Scale Verified Dataset Expansion runner.

Preserves M5.2 (21), M5.3 (22), M5.3.1 (34), M5.4 (7), M5.5 (34), and M5.6 (41)
as immutable baselines. Reuses M5.2 scripts in training/scripts/ without modifying them.
Delivers all requested artifacts directly under training/datasets/m6.0/.
Honest reporting: target 2,000 is marked BLOCKED whenever remaining > 0 (zero filler!).
"""
from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DATASETS_DIR = HERE.parent
TRAINING_DIR = DATASETS_DIR.parent
REPO_ROOT = TRAINING_DIR.parent
SCRIPTS_DIR = TRAINING_DIR / "scripts"
M53_DIR = DATASETS_DIR / "m5.3"
M56_OUT = DATASETS_DIR / "m5.6" / "outputs"

for p in (str(SCRIPTS_DIR), str(M53_DIR), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import curate_m53
import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder
import tasks_audits_m60
import tasks_py_diag_m60
import tasks_py_multifile_m60
import tasks_ts_live_m60
import tasks_wf_templates_m60

TARGET_GOAL = 2000
PYTHON_EXE = sys.executable
BASELINES = {
    "m52": TRAINING_DIR / "evidence" / "SHA256SUMS.txt",
    "m53": DATASETS_DIR / "m5.3" / "outputs" / "SHA256SUMS.txt",
    "m531": DATASETS_DIR / "m5.3.1" / "outputs" / "SHA256SUMS.txt",
    "m54": DATASETS_DIR / "m5.4" / "outputs" / "SHA256SUMS.txt",
    "m55": DATASETS_DIR / "m5.5" / "outputs" / "SHA256SUMS.txt",
    "m56": M56_OUT / "SHA256SUMS.txt",
}

IMPORT_RE = re.compile(r"import\s+\{([^}]+)\}\s+from\s+'([^']+)';\s*")
TOKEN_RE = re.compile(r"[a-z0-9_\u0e00-\u0e7f]{2,}")


def _run_tsx_script(ts_code: str, timeout_s: float = 90.0) -> dict[str, Any]:
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mts", dir=str(REPO_ROOT), prefix=".m60_probe_", delete=False, encoding="utf-8"
    ) as fh:
        fh.write(ts_code)
        probe_path = Path(fh.name)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            ["npx", "tsx", str(probe_path.relative_to(REPO_ROOT))],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        return {
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip()[-1500:],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }
    finally:
        if probe_path.exists():
            probe_path.unlink()


def _load_live_tool_registry() -> dict[str, dict[str, Any]]:
    res = _run_tsx_script(
        "import { TOOL_REGISTRY } from './server/workflowEngine.ts'; console.log(JSON.stringify(TOOL_REGISTRY));\n"
    )
    if res["exit_code"] != 0:
        raise RuntimeError(f"TOOL_REGISTRY_LOAD_FAILED:{res['stderr']}")
    return json.loads(res["stdout"])


def _run_batched_ts_tasks(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    imports_by_mod: dict[str, set[str]] = {}
    bodies: list[tuple[str, str]] = []
    for t in tasks:
        raw = t["tsx_body"]
        for m in IMPORT_RE.finditer(raw):
            mod = m.group(2)
            names = [n.strip() for n in m.group(1).split(",") if n.strip()]
            imports_by_mod.setdefault(mod, set()).update(names)
        body = IMPORT_RE.sub("", raw).strip()
        bodies.append((t["task_id"], body))

    header_lines = ["import assert from 'node:assert/strict';"]
    for mod in sorted(imports_by_mod):
        names = ", ".join(sorted(imports_by_mod[mod]))
        header_lines.append(f"import {{ {names} }} from '{mod}';")

    cases_lines = ["const __out: Record<string, any> = {};"]
    for tid, body in bodies:
        cases_lines.append(
            f"try {{ const __t0 = performance.now(); const __res = await (async () => {{ {body} }})(); "
            f"__out[{json.dumps(tid)}] = {{ ok: true, actual: __res, elapsed_ms: Number((performance.now() - __t0).toFixed(3)) }}; }} "
            f"catch (err: any) {{ __out[{json.dumps(tid)}] = {{ ok: false, error: String(err?.message || err) }}; }}"
        )
    cases_lines.append("console.log(JSON.stringify(__out));")
    full_ts = "\n".join(header_lines + [""] + cases_lines) + "\n"
    res = _run_tsx_script(full_ts, timeout_s=90.0)
    if res["exit_code"] != 0:
        raise RuntimeError(f"BATCH_TSX_FAILED:{res['stderr']}")
    return json.loads(res["stdout"])


def _verify_plan_task(task: dict[str, Any], registry: dict[str, dict[str, Any]], wf_sha: str) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    plan = task["plan"]
    steps = plan.get("steps", [])
    errors: list[str] = []
    dag_ok, dag_reason = curate_m53._verify_plan_dag(steps)
    if not dag_ok:
        errors.append(f"DAG:{dag_reason}")
    has_read_by_id: dict[str, bool] = {}
    for s in steps:
        sid = str(s.get("id", ""))
        tool = str(s.get("tool", ""))
        req_app = bool(s.get("requires_approval"))
        contract = registry.get(tool)
        if contract is None:
            errors.append(f"UNKNOWN_OR_FORBIDDEN_TOOL:{tool}")
            continue
        if req_app != bool(contract["approvalRequired"]):
            errors.append(f"APPROVAL_MISMATCH:{tool}:got={req_app},expected={contract['approvalRequired']}")
        has_read_by_id[sid] = bool(contract["readOnly"])
    if task.get("require_read_before_write") and dag_ok:
        for s in steps:
            contract = registry.get(str(s.get("tool", "")))
            if contract and not contract["readOnly"]:
                deps = [str(d) for d in s.get("depends_on", [])]
                if not any(has_read_by_id.get(d, False) for d in deps):
                    errors.append(f"WRITE_WITHOUT_PRECEDING_READ_OR_PREVIEW:{s['tool']}")
    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "difficulty": task.get("difficulty", "medium"),
        "source": task["source"],
        "repo_file": "server/workflowEngine.ts",
        "source_sha256": wf_sha,
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "actual_output": {"dag": dag_reason, "errors": errors},
        "verification_procedure": "live TOOL_REGISTRY contract check + DAG acyclicity + read-before-write gate",
        "status": "FAILED" if errors else "VERIFIED",
        "reason": "PLAN_CONTRACT_ERRORS:" + ",".join(errors) if errors else "LIVE_TOOL_REGISTRY_AND_DAG_VERIFIED",
    }
    return ("FAILED", None, ledger) if errors else ("VERIFIED", None, ledger)


def _run_unittest_dir(cwd: Path, timeout: float = 3.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [PYTHON_EXE, "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-v"],
            cwd=str(cwd),
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONNOUSERSITE": "1"},
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return {
            "exit_code": proc.returncode,
            "timed_out": False,
            "stdout": proc.stdout.strip()[-300:],
            "stderr": proc.stderr.strip()[-500:],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }
    except subprocess.TimeoutExpired:
        return {
            "exit_code": 124,
            "timed_out": True,
            "stdout": "",
            "stderr": f"TIMEOUT_EXPIRED_AFTER_{timeout}S",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 3),
        }


def _verify_multifile_py(task: dict[str, Any]) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    files_buggy: dict[str, str] = task["files_buggy"]
    patch_files: dict[str, str] = task["patch_files"]
    diffs: list[str] = []
    for rel, new_text in sorted(patch_files.items()):
        old_text = files_buggy.get(rel, "")
        diffs.append("".join(difflib.unified_diff(
            old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
            fromfile=f"a/{rel}", tofile=f"b/{rel}",
        )))
    unified_diff = "\n".join(diffs).strip()

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_m60_mf_{tid}_") as td:
        root = Path(td)
        for rel, content in files_buggy.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        before = _run_unittest_dir(root)
        for rel, content in patch_files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        after = _run_unittest_dir(root)

    src_sha = evidence_manager.sha256_text(json.dumps(files_buggy, sort_keys=True))
    test_sha = evidence_manager.sha256_text(files_buggy.get("test_pkg.py", ""))
    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "difficulty": task.get("difficulty", "medium"),
        "source": task["source"],
        "source_sha256": src_sha,
        "test_sha256": test_sha,
        "verification_procedure": "isolated temp dir python3 -I -B -m unittest discover (before fails, after passes)",
        "before_test_result": before,
        "after_test_result": after,
        "actual_output": {"before_exit": before["exit_code"], "after_exit": after["exit_code"]},
        "expected_behavior": task["expected_behavior"],
        "unified_diff": unified_diff,
    }
    if before["exit_code"] == 0:
        ledger["status"] = "FAILED"
        ledger["reason"] = "BUGGY_MULTIFILE_UNEXPECTEDLY_PASSED"
        return "FAILED", None, ledger
    if after["exit_code"] != 0:
        ledger["status"] = "FAILED"
        ledger["reason"] = "PATCHED_MULTIFILE_FAILED_UNITTEST"
        return "FAILED", None, ledger

    ledger["status"] = "VERIFIED"
    ledger["reason"] = "MULTIFILE_BEFORE_FAILED_AFTER_PASSED"
    files_ctx = "\n\n".join(f"### {rel}\n```python\n{txt.strip()}\n```" for rel, txt in sorted(files_buggy.items()))
    prompt = f"{task['problem']}\n\nExpected behavior: {task['expected_behavior']}\n\n{files_ctx}"
    target = f"```diff\n{unified_diff}\n```"
    ev = f"multifile_py311:before={before['exit_code']},after=0,src={src_sha[:12]},test={test_sha[:12]}"
    rec = {
        "task_id": tid,
        "group_id": task["group_id"],
        "task_type": task["task_type"],
        "prompt": prompt,
        "target": target,
        "source": task["source"],
        "verification_status": "VERIFIED",
        "verification_evidence": ev,
        "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}", f"diff:{task['difficulty']}"])),
        "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
    }
    return "VERIFIED", rec, ledger


def _max_cross_jaccard(left_rows: list[dict[str, Any]], right_rows: list[dict[str, Any]]) -> dict[str, Any]:
    def toks(r: dict[str, Any]) -> set[str]:
        return set(TOKEN_RE.findall(str(r.get("prompt", "")).lower()))
    lt = [(r["task_id"], toks(r)) for r in left_rows]
    rt = [(r["task_id"], toks(r)) for r in right_rows]
    max_j = 0.0
    max_pair: list[str] = []
    high_pairs = 0
    m60_max_j = 0.0
    m60_max_pair: list[str] = []
    m60_high_pairs = 0
    base_high_pairs = 0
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
            involves_m60 = str(lid).startswith("m60_") or str(rid).startswith("m60_")
            if j >= 0.85:
                high_pairs += 1
                if involves_m60:
                    m60_high_pairs += 1
                else:
                    base_high_pairs += 1
            if j > max_j:
                max_j = j
                max_pair = [lid, rid]
            if involves_m60 and j > m60_max_j:
                m60_max_j = j
                m60_max_pair = [lid, rid]
    return {
        "max_jaccard": round(max_j, 4),
        "max_pair": max_pair,
        "pairs_ge_0_85": high_pairs,
        "m60_max_jaccard": round(m60_max_j, 4),
        "m60_max_pair": m60_max_pair,
        "m60_pairs_ge_0_85": m60_high_pairs,
        "immutable_baseline_only_pairs_ge_0_85": base_high_pairs,
    }


def main() -> int:
    HERE.mkdir(parents=True, exist_ok=True)
    # 1. Verify all 6 immutable baselines (PRE)
    pre_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    for name, chk in pre_checks.items():
        if chk["status"] != "PASS":
            raise RuntimeError(f"BASELINE_PRE_CHECK_FAILED:{name}:{chk}")

    # 2. Run live TS verification in ONE fast batch
    wf_sha = evidence_manager.sha256_file(REPO_ROOT / "server/workflowEngine.ts")
    repo_hashes: dict[str, str] = {"server/workflowEngine.ts": wf_sha}
    live_registry = _load_live_tool_registry()

    all_ts = (
        tasks_wf_templates_m60.WF_ENGINE_TASKS_M60
        + tasks_ts_live_m60.TS_LIVE_TASKS_M60
        + [t for t in tasks_audits_m60.DELIBERATE_FAILED_M60 if t.get("kind") == "ts"]
    )
    ts_results = _run_batched_ts_tasks(all_ts)

    new_verified_raw: list[dict[str, Any]] = []
    new_failed: list[dict[str, Any]] = []
    new_unverified: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    def _record(status: str, rec: dict[str, Any] | None, ledger: dict[str, Any]) -> None:
        ledger_rows.append(ledger)
        if status == "VERIFIED" and rec is not None:
            new_verified_raw.append(rec)
        elif status == "FAILED":
            new_failed.append(ledger)
        else:
            new_unverified.append(ledger)

    def _record_ts(task: dict[str, Any]) -> None:
        tid = task["task_id"]
        rf = task["repo_file"]
        if rf not in repo_hashes:
            repo_hashes[rf] = evidence_manager.sha256_file(REPO_ROOT / rf)
        fsha = repo_hashes[rf]
        test_sha = evidence_manager.sha256_text(task["tsx_body"])
        res = ts_results[tid]
        ok = bool(res.get("ok"))
        ledger = {
            "task_id": tid,
            "category": task["category"],
            "task_type": task["task_type"],
            "difficulty": task.get("difficulty", "medium"),
            "source": task["source"],
            "repo_file": rf,
            "source_sha256": fsha,
            "test_sha256": test_sha,
            "verification_procedure": f"live npx tsx assertion against {rf}",
            "original_input": task["problem"],
            "expected_behavior": task["expected_behavior"],
            "actual_output": res,
            "status": "VERIFIED" if ok else "FAILED",
            "reason": "LIVE_TSX_ASSERT_PASSED" if ok else f"LIVE_TSX_ASSERT_FAILED:{res.get('error', '')[:180]}",
        }
        if not ok:
            _record("FAILED", None, ledger)
            return
        prompt = f"[Source: {rf} | difficulty:{task['difficulty']}]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
        ev = f"tsx_live:{rf}@sha256={fsha[:12]},test={test_sha[:12]},ok=true"
        rec = {
            "task_id": tid,
            "group_id": task["group_id"],
            "task_type": task["task_type"],
            "prompt": prompt,
            "target": task["target"],
            "source": task["source"],
            "verification_status": "VERIFIED",
            "verification_evidence": ev,
            "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}", f"diff:{task['difficulty']}"])),
            "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
        }
        _record("VERIFIED", rec, ledger)

    # 120 workflowEngine live tasks
    for t in tasks_wf_templates_m60.WF_ENGINE_TASKS_M60:
        _record_ts(t)
    # 100 TypeScript repo live tasks
    for t in tasks_ts_live_m60.TS_LIVE_TASKS_M60:
        _record_ts(t)
    # 60 multi-file Python tasks
    for t in tasks_py_multifile_m60.MULTIFILE_PYTHON_M60:
        _record(*_verify_multifile_py(t))
    # 60 Python diagnosis / regression tasks
    for t in tasks_py_diag_m60.PY_DIAG_M60:
        status, rec, ledger = curate_m53._verify_python_task(t)
        ledger["difficulty"] = t["difficulty"]
        ledger["source_sha256"] = evidence_manager.sha256_text(t["buggy_code"])
        ledger["test_sha256"] = evidence_manager.sha256_text(t["test_code"])
        ledger["verification_procedure"] = "isolated python3 -I -B execution (buggy fails, repaired passes)"
        ledger["actual_output"] = {"before_exit": ledger.get("before_test_result", {}).get("exit_code"), "after_exit": ledger.get("after_test_result", {}).get("exit_code")}
        if rec is not None:
            rec["tags"] = sorted(set(rec.get("tags", []) + [f"diff:{t['difficulty']}"]))
        _record(status, rec, ledger)

    # 12 deliberate FAILED audit cases
    for t in tasks_audits_m60.DELIBERATE_FAILED_M60:
        k = t["kind"]
        if k == "plan":
            _record(*_verify_plan_task(t, live_registry, wf_sha))
        elif k == "ts":
            _record_ts(t)
        elif k == "multifile":
            _record(*_verify_multifile_py(t))
        elif k == "python":
            status, rec, ledger = curate_m53._verify_python_task(t)
            ledger["difficulty"] = t["difficulty"]
            _record(status, rec, ledger)

    # 10 deliberate UNVERIFIED / QUARANTINED cases
    for t in tasks_audits_m60.DELIBERATE_UNVERIFIED_M60:
        _record(t["status"], None, {
            "task_id": t["task_id"],
            "category": t["category"],
            "task_type": t["task_type"],
            "difficulty": t["difficulty"],
            "source": t["source"],
            "original_input": t["problem"],
            "expected_behavior": "Requires unavailable infrastructure or unverified license.",
            "actual_output": None,
            "status": t["status"],
            "reason": t["reason"],
        })

    # 3. Load immutable M5.6 baseline (500 verified, 24 failed, 20 unverified)
    base_verified = dataset_builder.load_jsonl(M56_OUT / "cumulative_verified.jsonl")
    base_failed = dataset_builder.load_jsonl(M56_OUT / "cumulative_failed.jsonl")
    base_unverified = dataset_builder.load_jsonl(M56_OUT / "cumulative_unverified.jsonl")
    base_splits = {
        name: dataset_builder.load_jsonl(M56_OUT / "splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    ledger_sha = curate_m53._write_jsonl(HERE / "verification-ledger.jsonl", ledger_rows)
    new_failed_sha = curate_m53._write_jsonl(HERE / "new_failed.jsonl", new_failed)
    new_unver_sha = curate_m53._write_jsonl(HERE / "new_unverified.jsonl", new_unverified)
    curate_m53._write_jsonl(HERE / "cumulative_failed.jsonl", base_failed + new_failed)
    curate_m53._write_jsonl(HERE / "cumulative_unverified.jsonl", base_unverified + new_unverified)

    # 4. Build, cross-milestone deduplicate (baseline FIRST!), validate, and split
    new_built_path = HERE / "new_built_verified.jsonl"
    dataset_builder.build_dataset_from_records(new_verified_raw, new_built_path, HERE / "builder_manifest.json")
    new_built_rows = dataset_builder.load_jsonl(new_built_path)

    cum_pre_path = HERE / "cumulative_pre_dedup.jsonl"
    curate_m53._write_jsonl(cum_pre_path, base_verified + new_built_rows)
    cum_dedup_path = HERE / "cumulative_verified.jsonl"
    dedup_report = dataset_deduplicator.deduplicate_file(
        cum_pre_path, cum_dedup_path, semantic_threshold=0.85, report_path=HERE / "dedup_report.json"
    )
    cum_verified_rows = dataset_builder.load_jsonl(cum_dedup_path)
    base_ids = {str(r["task_id"]) for r in base_verified}
    new_unique_rows = [r for r in cum_verified_rows if str(r["task_id"]) not in base_ids]
    new_unique_path = HERE / "new_verified.jsonl"
    new_unique_sha = curate_m53._write_jsonl(new_unique_path, new_unique_rows)

    new_val_report = dataset_validator.validate_dataset_file(new_unique_path, HERE / "new_validation_report.json")
    cum_val_report = dataset_validator.validate_dataset_file(cum_dedup_path, HERE / "cumulative_validation_report.json")

    dataset_splitter.split_dataset_file(
        new_unique_path, HERE / "expansion_splits", seed=42, manifest_out=HERE / "expansion_split_manifest.json"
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
        sha = curate_m53._write_jsonl(out_p, merged)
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
    train_val_sem = _max_cross_jaccard(cum_splits["train"], cum_splits["validation"])
    train_unseen_sem = _max_cross_jaccard(cum_splits["train"], cum_splits["unseen_test"])

    split_audit = {
        "timestamp": evidence_manager.utc_now(),
        "status": "PASS" if (not cum_leakage and not held_out_moved and train_val_sem["m60_pairs_ge_0_85"] == 0 and train_unseen_sem["m60_pairs_ge_0_85"] == 0) else "FAILED",
        "strategy": "baseline_pinned_m56_plus_proportional_65_15_10_10_expansion_split",
        "tokenizer": "unicode_alnum_plus_thai_min_len_2",
        "seed": 42,
        "total_cumulative": sum(len(v) for v in cum_splits.values()),
        "leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved,
        "semantic_leakage": {
            "train_vs_validation": train_val_sem,
            "train_vs_unseen_test": train_unseen_sem,
            "note": "Immutable M5.6 baseline splits are never modified; baseline-only Jaccard pairs >= 0.85 are disclosed separately from new M6.0 pairs.",
        },
        "splits": cum_split_meta,
    }
    evidence_manager.write_and_verify_json(HERE / "split-audit.json", split_audit)

    # 5. Replay buffer (max_samples=150) strictly excluding validation & unseen_test
    replay_dir = HERE / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=150,
        seed=42,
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

    # 6. Category & difficulty coverage
    def _count_tt(rows: list[dict[str, Any]]) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            k = str(r["task_type"])
            out[k] = out.get(k, 0) + 1
        return dict(sorted(out.items()))

    def _count_tag(rows: list[dict[str, Any]], prefix: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in rows:
            found = False
            for tg in r.get("tags", []):
                if tg.startswith(prefix):
                    v = tg[len(prefix):]
                    out[v] = out.get(v, 0) + 1
                    found = True
            if not found and prefix == "diff:":
                out["unspecified_baseline"] = out.get("unspecified_baseline", 0) + 1
        return dict(sorted(out.items()))

    category_coverage = {
        "timestamp": evidence_manager.utc_now(),
        "baseline_by_task_type": _count_tt(base_verified),
        "new_by_task_type": _count_tt(new_unique_rows),
        "cumulative_by_task_type": _count_tt(cum_verified_rows),
        "baseline_by_category": _count_tag(base_verified, "cat:"),
        "new_by_category": _count_tag(new_unique_rows, "cat:"),
        "cumulative_by_category": _count_tag(cum_verified_rows, "cat:"),
    }
    evidence_manager.write_and_verify_json(HERE / "category-coverage.json", category_coverage)

    difficulty_coverage = {
        "timestamp": evidence_manager.utc_now(),
        "new_by_difficulty": _count_tag(new_unique_rows, "diff:"),
        "cumulative_by_difficulty": _count_tag(cum_verified_rows, "diff:"),
        "note": "Baseline M5.2-M5.6 records remain immutable and are counted as unspecified_baseline where difficulty tags were not part of the earlier schema.",
    }
    evidence_manager.write_and_verify_json(HERE / "difficulty-coverage.json", difficulty_coverage)

    # 7. Post-verify all 6 immutable baselines & write provenance, readiness, README
    post_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    baselines_ok = all(chk["status"] == "PASS" for chk in post_checks.values())

    provenance_manifest = {
        "milestone": "M6.0",
        "timestamp": evidence_manager.utc_now(),
        "python_version": sys.version.split()[0],
        "tool_registry_count": len(live_registry),
        "git_directory_present": (REPO_ROOT / ".git").is_dir(),
        "revision_strategy": "file_sha256_digests_no_git_dir",
        "external_unlicensed_code_copied": False,
        "repo_source_sha256s": dict(sorted(repo_hashes.items())),
        "baseline_integrity_pre": pre_checks,
        "baseline_integrity_post": post_checks,
        "dedup_summary": {
            "input_count": dedup_report["input_count"],
            "kept_count": dedup_report["kept_count"],
            "dropped_count": dedup_report["dropped_count"],
            "semantic_threshold": dedup_report["semantic_threshold"],
            "output_sha256": dedup_report["output_sha256"],
        },
        "artifact_sha256s": {
            "new_verified.jsonl": new_unique_sha,
            "cumulative_verified.jsonl": evidence_manager.sha256_file(cum_dedup_path),
            "new_failed.jsonl": new_failed_sha,
            "new_unverified.jsonl": new_unver_sha,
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
        "milestone": "M6.0",
        "timestamp": evidence_manager.utc_now(),
        "background_only": True,
        "production_integration": False,
        "model_training": "NOT RUN",
        "training_readiness": "BLOCKED",
        "target_2000_status": target_status,
        "blockers": [
            f"DATASET_TARGET_SHORTFALL:{remaining}_OF_{TARGET_GOAL}_REMAINING",
            "ZERO_FILLER_POLICY:additional_diverse_or_licensed_external_sources_required_for_2000",
            "PYTORCH_CUDA_RUNTIME_UNAVAILABLE",
            "TOKENIZER_AND_MODEL_WEIGHTS_NOT_PROVISIONED",
        ],
        "dataset_checks": {
            "baseline_verified": len(base_verified),
            "new_verified": new_count,
            "cumulative_verified": cum_count,
            "remaining_to_2000": remaining,
            "new_failed": len(new_failed),
            "new_unverified_or_quarantined": len(new_unverified),
            "cumulative_failed": len(base_failed) + len(new_failed),
            "cumulative_unverified_or_quarantined": len(base_unverified) + len(new_unverified),
            "duplicates_dropped": dedup_report["dropped_count"],
            "immutable_baselines": "PASS" if baselines_ok else "FAILED",
            "new_validation": new_val_report["status"],
            "cumulative_validation": cum_val_report["status"],
            "split_isolation": split_audit["status"],
            "replay_integrity": replay_audit["status"],
        },
    }
    evidence_manager.write_and_verify_json(HERE / "TRAINING-READINESS.json", readiness)

    readme = [
        "# ZYRQUEN M6.0 — Large-Scale Verified Dataset Expansion",
        "",
        f"- **Baseline (M5.6 immutable)**: `{len(base_verified)}`",
        f"- **New verified unique**: `{new_count}`",
        f"- **Cumulative verified unique**: `{cum_count} / {TARGET_GOAL}` (remaining: `{remaining}`)",
        f"- **Target 2,000 status**: `{target_status}` (zero renaming/number-swap filler permitted)",
        f"- **FAILED (new / cumulative)**: `{len(new_failed)} / {len(base_failed) + len(new_failed)}`",
        f"- **UNVERIFIED / QUARANTINED (new / cumulative)**: `{len(new_unverified)} / {len(base_unverified) + len(new_unverified)}`",
        f"- **Duplicates dropped**: `{dedup_report['dropped_count']}`",
        f"- **Split isolation**: `{split_audit['status']}` (`{ {k: v['cumulative_count'] for k, v in cum_split_meta.items()} }`)",
        f"- **Replay audit**: `{replay_audit['status']}` (`{replay_audit['replay_curated_count']}` curated; `0` from validation/unseen_test)",
        "- **Training readiness**: `BLOCKED` | **Model training**: `NOT RUN`",
        "",
        "## Why Target 2,000 Is Honestly BLOCKED",
        "",
        "Every M6.0 task is genuinely distinct and executed live against either the real `server/*.ts` codebase via `npx tsx` or isolated Python 3.11 `unittest` packages. Reaching 2,000 without repetitive renaming/number-swap templates requires additional curated expansion rounds and/or verified permissively-licensed external repositories.",
        "",
    ]
    (HERE / "README.md").write_text("\n".join(readme), encoding="utf-8")

    # 8. Write SHA256SUMS (exact filename requested) and self-verify
    manifest_files = [
        p for p in HERE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc") and p.name != "SHA256SUMS"
    ]
    sums_path = HERE / "SHA256SUMS"
    evidence_manager.write_sha256_manifest(sums_path, manifest_files, base_dir=REPO_ROOT)
    verify_res = evidence_manager.verify_sha256_manifest(sums_path, REPO_ROOT)

    print(json.dumps({
        "readiness": readiness,
        "category_coverage": category_coverage,
        "difficulty_coverage": difficulty_coverage,
        "split_audit": split_audit,
        "replay_audit": replay_audit,
        "m60_sha256_verify": verify_res,
    }, ensure_ascii=False, indent=2))
    return 0 if (
        baselines_ok
        and new_val_report["status"] == "PASS"
        and cum_val_report["status"] == "PASS"
        and split_audit["status"] == "PASS"
        and replay_audit["status"] == "PASS"
        and verify_res["status"] == "PASS"
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
