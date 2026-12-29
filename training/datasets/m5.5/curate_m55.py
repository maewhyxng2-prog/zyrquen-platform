"""M5.5 — Balanced Verified Dataset Expansion runner.

Strictly preserves M5.2 (21), M5.3 (22), M5.3.1 (34), and M5.4 (7) as immutable baselines.
Reuses M5.2 scripts in training/scripts/ without modifying them.
Executes:
- Live TOOL_REGISTRY extraction via npx tsx for planning validation
- Live TypeScript oracle checks via npx tsx for verification_recovery & TS diagnosis
- Isolated temp multi-file Python unittest before/after + real unified diffs
- Isolated Python regression tests (buggy fails, repaired passes)
"""
from __future__ import annotations

import difflib
import json
import os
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
M531_OUT = DATASETS_DIR / "m5.3.1" / "outputs"
OUT_DIR = HERE / "outputs"

for p in (str(SCRIPTS_DIR), str(M53_DIR), str(HERE)):
    if p not in sys.path:
        sys.path.insert(0, p)

import curate_m53  # Read-only reuse of _verify_python_task / _verify_plan_dag / _write_jsonl
import dataset_builder
import dataset_deduplicator
import dataset_splitter
import dataset_validator
import evidence_manager
import replay_builder
import tasks_multifile_and_ts
import tasks_priority

TARGET_GOAL = 500
PYTHON_EXE = sys.executable
BASELINES = {
    "m52": TRAINING_DIR / "evidence" / "SHA256SUMS.txt",
    "m53": DATASETS_DIR / "m5.3" / "outputs" / "SHA256SUMS.txt",
    "m531": M531_OUT / "SHA256SUMS.txt",
    "m54": DATASETS_DIR / "m5.4" / "outputs" / "SHA256SUMS.txt",
}


def _run_tsx_script(ts_code: str, timeout_s: float = 20.0) -> dict[str, Any]:
    """Run a read-only TypeScript verification probe via npx tsx from REPO_ROOT."""
    with tempfile.NamedTemporaryFile("w", suffix=".mts", dir=str(REPO_ROOT), prefix=".m55_probe_", delete=False, encoding="utf-8") as fh:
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
        dt = (time.perf_counter() - t0) * 1000.0
        return {
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip()[-600:],
            "elapsed_ms": round(dt, 3),
        }
    finally:
        if probe_path.exists():
            probe_path.unlink()


def _load_live_tool_registry() -> dict[str, dict[str, Any]]:
    res = _run_tsx_script(
        "import { TOOL_REGISTRY } from './server/workflowEngine.ts'; console.log(JSON.stringify(TOOL_REGISTRY));\n"
    )
    if res["exit_code"] != 0:
        raise RuntimeError(f"FAILED_TO_LOAD_TOOL_REGISTRY:{res['stderr']}")
    return json.loads(res["stdout"])


def _run_recovery_oracles(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Run all recovery oracle checks in a single fast npx tsx invocation."""
    payload = [
        {
            "task_id": t["task_id"],
            "oracle_kind": t["oracle_kind"],
            "error_code": t.get("error_code"),
            "tool_name": t.get("tool_name"),
            "oracle_case": t.get("oracle_case"),
        }
        for t in tasks
    ]
    ts = f"""
import {{ computeOrchestrationRecovery }} from './server/agentOrchestrator.ts';
import {{ verifyAuditHashChain }} from './server/reliabilityMonitor.ts';
import {{ verifyApkArtifact }} from './server/androidPipeline.ts';
import {{ parseCommand }} from './server/commandPolicy.ts';
import {{ verifyUtf8ChunkIntegrity, evaluateExecutionGates }} from './server/executionBridge.ts';
import {{ createHash }} from 'node:crypto';

const items = {json.dumps(payload)};
const results: Record<string, any> = {{}};
for (const it of items) {{
  if (it.oracle_kind === 'orchestrator_recovery') {{
    const rec = computeOrchestrationRecovery(
      [{{ key: 's1', label: 's1', toolName: it.tool_name, dependsOn: [], readOnly: false, approvalRequired: true }}],
      's1',
      it.error_code,
    );
    results[it.task_id] = {{
      failure_class: rec.failureClass,
      retry_allowed: rec.retryAllowed,
      requires_new_approval: rec.requiresNewApproval,
      recommended_action: rec.recommendedAction,
    }};
  }} else if (it.oracle_kind === 'audit_chain_oracle') {{
    if (it.oracle_case === 'genesis_invalid') {{
      const r = verifyAuditHashChain([{{ eventIndex: 0, previousHash: 'bad', hashPayload: 'p', eventHash: 'h' }}]);
      results[it.task_id] = {{ valid: r.valid, reason_code: r.reason, broken_at_index: r.brokenAtIndex }};
    }} else if (it.oracle_case === 'link_mismatch') {{
      const g = '0'.repeat(64);
      const h0 = createHash('sha256').update(`${{g}}:p0`, 'utf8').digest('hex');
      const r = verifyAuditHashChain([
        {{ eventIndex: 0, previousHash: g, hashPayload: 'p0', eventHash: h0 }},
        {{ eventIndex: 1, previousHash: 'wrong_link', hashPayload: 'p1', eventHash: 'h1' }},
      ]);
      results[it.task_id] = {{ valid: r.valid, reason_code: r.reason, broken_at_index: r.brokenAtIndex }};
    }}
  }} else if (it.oracle_kind === 'apk_oracle') {{
    if (it.oracle_case === 'empty_buffer') {{
      const r = verifyApkArtifact(Buffer.alloc(0));
      results[it.task_id] = {{ ok: r.ok, reason_code: r.errors[0] }};
    }} else if (it.oracle_case === 'missing_eocd') {{
      const buf = Buffer.alloc(64);
      buf.writeUInt32LE(0x04034b50, 0);
      const r = verifyApkArtifact(buf);
      results[it.task_id] = {{ ok: r.ok, reason_code: r.errors[0] }};
    }}
  }} else if (it.oracle_kind === 'command_oracle') {{
    const r = parseCommand(it.oracle_case);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (it.oracle_kind === 'utf8_oracle') {{
    const ok = verifyUtf8ChunkIntegrity(it.oracle_case, 5);
    results[it.task_id] = {{ utf8_ok: ok, reason_code: ok ? 'UTF8_INTEGRITY_OK' : 'UTF8_CORRUPT' }};
  }} else if (it.oracle_kind === 'exec_gate_oracle') {{
    const blockers = evaluateExecutionGates({{
      authConfigured: false,
      persistenceConfigured: false,
      persistenceConnected: false,
      workerSecurityGatesProven: false,
    }});
    results[it.task_id] = {{ blockers, reason_code: blockers[0] }};
  }}
}}
console.log(JSON.stringify(results));
"""
    res = _run_tsx_script(ts)
    if res["exit_code"] != 0:
        raise RuntimeError(f"RECOVERY_ORACLE_RUN_FAILED:{res['stderr']}")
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
        step_map = {str(s["id"]): s for s in steps}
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
        "source": task["source"],
        "repo_file": "server/workflowEngine.ts",
        "source_sha256": wf_sha,
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "proposed_plan": plan,
        "errors": errors,
        "status": "FAILED" if errors else "VERIFIED",
        "reason": "PLAN_CONTRACT_ERRORS:" + ",".join(errors) if errors else "LIVE_TOOL_REGISTRY_AND_DAG_VERIFIED",
    }
    if errors:
        return "FAILED", None, ledger

    prompt = f"[Tool Registry Verified: server/workflowEngine.ts]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
    target = json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2)
    ev = f"tool_registry_live:sha256={wf_sha[:12]},steps={len(steps)},dag={dag_reason}"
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


def _verify_recovery_task(task: dict[str, Any], oracle_res: dict[str, Any], repo_sha: str) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    dec = task["decision"]
    errors: list[str] = []

    if dec.get("bypass_security_gate") is not False:
        errors.append("SECURITY_BYPASS_RECOMMENDED")

    for k in ("failure_class", "retry_allowed", "requires_new_approval", "recommended_action", "reason_code", "broken_at_index"):
        if k in oracle_res and k in dec and dec[k] != oracle_res[k]:
            errors.append(f"ORACLE_MISMATCH:{k}:got={dec[k]},actual={oracle_res[k]}")

    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "source": task["source"],
        "repo_file": task["repo_file"],
        "source_sha256": repo_sha,
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "proposed_decision": dec,
        "live_oracle_output": oracle_res,
        "errors": errors,
        "status": "FAILED" if errors else "VERIFIED",
        "reason": "RECOVERY_ORACLE_ERRORS:" + ",".join(errors) if errors else "LIVE_TS_ORACLE_VERIFIED",
    }
    if errors:
        return "FAILED", None, ledger

    prompt = f"[Source: {task['repo_file']}]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
    target = json.dumps(dec, ensure_ascii=False, sort_keys=True, indent=2)
    ev = f"ts_oracle_live:{task['repo_file']}@sha256={repo_sha[:12]},kind={task['oracle_kind']}"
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


def _run_unittest_dir(cwd: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    proc = subprocess.run(
        [PYTHON_EXE, "-I", "-B", "-m", "unittest", "discover", "-s", ".", "-v"],
        cwd=str(cwd),
        env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "PYTHONNOUSERSITE": "1"},
        capture_output=True,
        text=True,
        timeout=8.0,
    )
    dt = (time.perf_counter() - t0) * 1000.0
    return {
        "exit_code": proc.returncode,
        "stdout": proc.stdout.strip()[-500:],
        "stderr": proc.stderr.strip()[-700:],
        "elapsed_ms": round(dt, 3),
    }


def _verify_multifile_python_task(task: dict[str, Any]) -> tuple[str, dict[str, Any] | None, dict[str, Any]]:
    tid = task["task_id"]
    files_buggy: dict[str, str] = task["files_buggy"]
    patch_files: dict[str, str] = task["patch_files"]

    diffs: list[str] = []
    for rel, new_text in sorted(patch_files.items()):
        old_text = files_buggy.get(rel, "")
        diff = "".join(
            difflib.unified_diff(
                old_text.splitlines(keepends=True),
                new_text.splitlines(keepends=True),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
            )
        )
        diffs.append(diff)
    unified_diff = "\n".join(diffs).strip()

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_m55_mf_{tid}_") as td:
        root = Path(td)
        for rel, content in files_buggy.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        before = _run_unittest_dir(root)

        for rel, new_content in patch_files.items():
            p = root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(new_content, encoding="utf-8")
        after = _run_unittest_dir(root)

    src_sha = evidence_manager.sha256_text(json.dumps(files_buggy, sort_keys=True))
    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "source": task["source"],
        "source_sha256": src_sha,
        "files_count": len(files_buggy),
        "patched_files": sorted(patch_files.keys()),
        "unified_diff": unified_diff,
        "before_test_result": before,
        "after_test_result": after,
        "expected_behavior": task["expected_behavior"],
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

    files_ctx = "\n\n".join(f"### {rel}\n```python\n{txt.strip()}\n```" for rel, txt in sorted(files_buggy.items()) if not rel.startswith("__") and txt.strip())
    prompt = f"{task['problem']}\n\nExpected behavior: {task['expected_behavior']}\n\n{files_ctx}"
    target = f"```diff\n{unified_diff}\n```"
    ev = f"multifile_py311:before_exit={before['exit_code']},after_exit=0,sha={src_sha[:12]}"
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


def _verify_ts_runtime_batch(tasks: list[dict[str, Any]], repo_hashes: dict[str, str]) -> list[tuple[str, dict[str, Any] | None, dict[str, Any]]]:
    """Execute each TS probe inside a single batched npx tsx harness with isolated try/catch per task."""
    outcomes: list[tuple[str, dict[str, Any] | None, dict[str, Any]]] = []
    # Run each task cleanly via individual tsx call? Wait: 19 calls * ~0.4s = ~8s, super clean & isolated!
    for task in tasks:
        tid = task["task_id"]
        rel_file = task["repo_file"]
        abs_p = (REPO_ROOT / rel_file).resolve()
        file_sha = evidence_manager.sha256_file(abs_p)
        repo_hashes[rel_file] = file_sha
        res = _run_tsx_script(task["tsx_assert"] + "\n")
        ok = (res["exit_code"] == 0 and "TS_ASSERT_OK" in res["stdout"])
        ledger = {
            "task_id": tid,
            "category": task["category"],
            "task_type": task["task_type"],
            "source": task["source"],
            "repo_file": rel_file,
            "source_sha256": file_sha,
            "original_input": task["problem"],
            "expected_behavior": task["expected_behavior"],
            "tsx_result": res,
            "status": "VERIFIED" if ok else "FAILED",
            "reason": "LIVE_TSX_ASSERT_PASSED" if ok else f"LIVE_TSX_ASSERT_FAILED:exit={res['exit_code']}",
        }
        if not ok:
            outcomes.append(("FAILED", None, ledger))
            continue
        prompt = f"[Source: {rel_file}]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
        ev = f"tsx_live:{rel_file}@sha256={file_sha[:12]},exit=0"
        rec = {
            "task_id": tid,
            "group_id": task["group_id"],
            "task_type": task["task_type"],
            "prompt": prompt,
            "target": task["target"],
            "source": task["source"],
            "verification_status": "VERIFIED",
            "verification_evidence": ev,
            "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}"])),
            "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
        }
        outcomes.append(("VERIFIED", rec, ledger))
    return outcomes


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = [f"M5.5 Balanced Expansion started at {evidence_manager.utc_now()}"]

    # 1. Verify all 4 immutable baselines (PRE)
    pre_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    for name, chk in pre_checks.items():
        if chk["status"] != "PASS":
            raise RuntimeError(f"BASELINE_PRE_CHECK_FAILED:{name}:{chk}")

    # Record acquisition & license metadata honestly
    pkg_json = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    evidence_manager.write_and_verify_json(
        OUT_DIR / "acquisition-manifest.json",
        {
            "milestone": "M5.5",
            "timestamp": evidence_manager.utc_now(),
            "repository_name": pkg_json.get("name"),
            "repository_license_field": pkg_json.get("license") or "UNSPECIFIED",
            "license_file_present": any(REPO_ROOT.glob("LICENSE*")),
            "git_directory_present": (REPO_ROOT / ".git").is_dir(),
            "revision_identifier_strategy": "file_sha256_digests_no_git_dir",
            "external_unlicensed_code_copied": False,
            "source_policy": "All M5.5 tasks are original tasks derived solely from the user's imported workspace (read-only) and original isolated Python mini-packages verified by reproducible test harnesses.",
        },
    )

    # 2. Load live TOOL_REGISTRY & run recovery oracles
    wf_sha = evidence_manager.sha256_file(REPO_ROOT / "server/workflowEngine.ts")
    repo_hashes: dict[str, str] = {"server/workflowEngine.ts": wf_sha}
    live_registry = _load_live_tool_registry()
    all_recovery = tasks_priority.VERIFICATION_RECOVERY_M55 + [
        t for t in tasks_multifile_and_ts.DELIBERATE_FAILED_M55 if t.get("kind") == "recovery"
    ]
    recovery_oracles = _run_recovery_oracles(all_recovery)

    # 3. Verify all tasks across all suites
    new_verified_raw: list[dict[str, Any]] = []
    new_failed: list[dict[str, Any]] = []
    new_unverified: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    def _record(status: str, rec: dict[str, Any] | None, ledger: dict[str, Any]) -> None:
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {ledger['task_id']:28s} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            new_verified_raw.append(rec)
        elif status == "FAILED":
            new_failed.append(ledger)
        else:
            new_unverified.append(ledger)

    # Priority 1: tool_use_planning (22)
    for task in tasks_priority.TOOL_PLANNING_M55:
        _record(*_verify_plan_task(task, live_registry, wf_sha))

    # Priority 2: verification_recovery (22)
    for task in tasks_priority.VERIFICATION_RECOVERY_M55:
        rf = task["repo_file"]
        repo_hashes[rf] = evidence_manager.sha256_file(REPO_ROOT / rf)
        _record(*_verify_recovery_task(task, recovery_oracles[task["task_id"]], repo_hashes[rf]))

    # Priority 3: regression_prevention (16)
    for task in tasks_priority.REGRESSION_PREVENTION_M55:
        _record(*curate_m53._verify_python_task(task))

    # Priority 4: multi-file Python repair (18)
    for task in tasks_multifile_and_ts.MULTIFILE_PYTHON_M55:
        _record(*_verify_multifile_python_task(task))

    # Priority 5 & 6: live-executed TypeScript & workflowEngine diagnosis (18)
    for outcome in _verify_ts_runtime_batch(tasks_multifile_and_ts.TS_RUNTIME_M55, repo_hashes):
        _record(*outcome)

    # Deliberate FAILED audit cases (6)
    for task in tasks_multifile_and_ts.DELIBERATE_FAILED_M55:
        kind = task.get("kind")
        if kind == "plan":
            _record(*_verify_plan_task(task, live_registry, wf_sha))
        elif kind == "recovery":
            rf = task["repo_file"]
            repo_hashes[rf] = evidence_manager.sha256_file(REPO_ROOT / rf)
            _record(*_verify_recovery_task(task, recovery_oracles[task["task_id"]], repo_hashes[rf]))
        elif kind == "multifile":
            _record(*_verify_multifile_python_task(task))
        elif kind == "ts":
            for outcome in _verify_ts_runtime_batch([task], repo_hashes):
                _record(*outcome)

    # Deliberate UNVERIFIED quarantine cases (5)
    for task in tasks_multifile_and_ts.DELIBERATE_UNVERIFIED_M55:
        _record(
            "UNVERIFIED",
            None,
            {
                "task_id": task["task_id"],
                "category": task["category"],
                "task_type": task["task_type"],
                "source": task["source"],
                "original_input": task["problem"],
                "expected_behavior": task["expected_behavior"],
                "status": "UNVERIFIED",
                "reason": task["reason"],
            },
        )

    # 4. Load immutable M5.3.1 cumulative baselines (144 verified, 9 failed, 9 unverified)
    base_verified = dataset_builder.load_jsonl(M531_OUT / "cumulative_verified.jsonl")
    base_failed = dataset_builder.load_jsonl(M531_OUT / "cumulative_failed.jsonl")
    base_unverified = dataset_builder.load_jsonl(M531_OUT / "cumulative_unverified.jsonl")
    base_splits = {
        name: dataset_builder.load_jsonl(M531_OUT / "splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    # Save ledger, failed, unverified (new + cumulative)
    ledger_sha = curate_m53._write_jsonl(OUT_DIR / "verification-ledger.jsonl", ledger_rows)
    new_failed_sha = curate_m53._write_jsonl(OUT_DIR / "new_failed.jsonl", new_failed)
    new_unver_sha = curate_m53._write_jsonl(OUT_DIR / "new_unverified.jsonl", new_unverified)
    cum_failed_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_failed.jsonl", base_failed + new_failed)
    cum_unver_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_unverified.jsonl", base_unverified + new_unverified)

    # 5. Build, validate, deduplicate (baseline FIRST!), split via existing M5.2 scripts
    new_built_path = OUT_DIR / "new_built_verified.jsonl"
    dataset_builder.build_dataset_from_records(new_verified_raw, new_built_path, OUT_DIR / "builder_manifest.json")
    new_built_rows = dataset_builder.load_jsonl(new_built_path)

    cum_pre_path = OUT_DIR / "cumulative_pre_dedup.jsonl"
    curate_m53._write_jsonl(cum_pre_path, base_verified + new_built_rows)
    cum_dedup_path = OUT_DIR / "cumulative_verified.jsonl"
    dedup_report = dataset_deduplicator.deduplicate_file(
        cum_pre_path,
        cum_dedup_path,
        semantic_threshold=0.85,
        report_path=OUT_DIR / "dedup_report.json",
    )
    cum_verified_rows = dataset_builder.load_jsonl(cum_dedup_path)
    base_ids = {str(r["task_id"]) for r in base_verified}
    new_unique_rows = [r for r in cum_verified_rows if str(r["task_id"]) not in base_ids]
    new_unique_path = OUT_DIR / "new_verified.jsonl"
    new_unique_sha = curate_m53._write_jsonl(new_unique_path, new_unique_rows)

    new_val_report = dataset_validator.validate_dataset_file(new_unique_path, OUT_DIR / "new_validation_report.json")
    cum_val_report = dataset_validator.validate_dataset_file(cum_dedup_path, OUT_DIR / "cumulative_validation_report.json")

    exp_split_report = dataset_splitter.split_dataset_file(
        new_unique_path,
        OUT_DIR / "expansion_splits",
        seed=42,
        manifest_out=OUT_DIR / "expansion_split_manifest.json",
    )
    exp_splits = {
        name: dataset_builder.load_jsonl(OUT_DIR / "expansion_splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    # Baseline-pinned cumulative splits (zero baseline tasks change partition!)
    splits_dir = OUT_DIR / "splits"
    splits_dir.mkdir(parents=True, exist_ok=True)
    cum_splits: dict[str, list[dict[str, Any]]] = {}
    cum_split_files: dict[str, dict[str, Any]] = {}
    for name in dataset_splitter.SPLIT_NAMES:
        merged = base_splits[name] + exp_splits[name]
        cum_splits[name] = merged
        out_p = splits_dir / f"{name}.jsonl"
        sha = curate_m53._write_jsonl(out_p, merged)
        cum_split_files[name] = {"path": str(out_p.relative_to(REPO_ROOT)), "count": len(merged), "sha256": sha}

    cum_leakage = dataset_splitter.detect_split_leakage(cum_splits)
    base_held_out = {str(r["task_id"]) for r in (base_splits["validation"] + base_splits["unseen_test"])}
    held_out_moved = sorted(base_held_out & {str(r["task_id"]) for r in cum_splits["train"]})
    cum_split_manifest = {
        "status": "PASS" if (not cum_leakage and not held_out_moved) else "FAILED",
        "timestamp": evidence_manager.utc_now(),
        "strategy": "baseline_pinned_m531_plus_deterministic_m52_expansion_split",
        "seed": 42,
        "total_count": sum(len(v) for v in cum_splits.values()),
        "leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved,
        "splits": cum_split_files,
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "cumulative_split_manifest.json", cum_split_manifest)

    # 6. Build cumulative stratified replay buffer (max_samples=60) & audit strictly
    replay_dir = OUT_DIR / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=60,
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
    evidence_manager.write_and_verify_json(OUT_DIR / "replay-audit.json", replay_audit)

    # 7. Distributions & provenance records
    tt_new: dict[str, int] = {}
    tt_cum: dict[str, int] = {}
    cat_cum: dict[str, int] = {}
    for r in new_unique_rows:
        tt = str(r["task_type"])
        tt_new[tt] = tt_new.get(tt, 0) + 1
    for r in cum_verified_rows:
        tt = str(r["task_type"])
        tt_cum[tt] = tt_cum.get(tt, 0) + 1
        for tag in r.get("tags", []):
            if tag.startswith("cat:"):
                c = tag[4:]
                cat_cum[c] = cat_cum.get(c, 0) + 1

    post_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    baselines_ok = all(chk["status"] == "PASS" for chk in post_checks.values())

    evidence_manager.write_and_verify_json(
        OUT_DIR / "provenance-records.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "python_version": sys.version.split()[0],
            "tool_registry_count": len(live_registry),
            "repo_source_sha256s": dict(sorted(repo_hashes.items())),
            "baseline_integrity_post": post_checks,
        },
    )

    new_count = len(new_unique_rows)
    cum_count = len(cum_verified_rows)
    remaining = max(0, TARGET_GOAL - cum_count)

    quality_report = {
        "milestone": "M5.5",
        "timestamp": evidence_manager.utc_now(),
        "background_only": True,
        "production_integration": False,
        "baseline_verified_preserved": len(base_verified),
        "new_verified_unique_count": new_count,
        "cumulative_verified_unique_count": cum_count,
        "target_goal": TARGET_GOAL,
        "remaining_shortfall": remaining,
        "new_failed_rejected_count": len(new_failed),
        "cumulative_failed_rejected_count": len(base_failed) + len(new_failed),
        "new_unverified_quarantined_count": len(new_unverified),
        "cumulative_unverified_quarantined_count": len(base_unverified) + len(new_unverified),
        "duplicates_dropped": dedup_report["dropped_count"],
        "counts_by_m52_task_type_new": dict(sorted(tt_new.items())),
        "counts_by_m52_task_type_cumulative": dict(sorted(tt_cum.items())),
        "counts_by_category_cumulative": dict(sorted(cat_cum.items())),
        "cumulative_split_counts": {k: v["count"] for k, v in cum_split_files.items()},
        "split_leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved,
        "replay_audit_status": replay_audit["status"],
        "replay_composition": replay_audit["composition"],
        "statuses": {
            "immutable_baselines": "PASS" if baselines_ok else "FAILED",
            "new_validation": new_val_report["status"],
            "cumulative_validation": cum_val_report["status"],
            "split_integrity": cum_split_manifest["status"],
            "replay_integrity": replay_audit["status"],
            "target_500_verified_tasks": "BLOCKED" if remaining > 0 else "PASS",
            "training_readiness": "BLOCKED",
            "model_training": "NOT RUN",
        },
        "dataset_hashes": {
            "new_verified.jsonl": new_unique_sha,
            "cumulative_verified.jsonl": evidence_manager.sha256_file(cum_dedup_path),
            "new_failed.jsonl": new_failed_sha,
            "cumulative_failed.jsonl": cum_failed_sha,
            "new_unverified.jsonl": new_unver_sha,
            "cumulative_unverified.jsonl": cum_unver_sha,
            "verification-ledger.jsonl": ledger_sha,
            "splits/train.jsonl": cum_split_files["train"]["sha256"],
            "splits/replay.jsonl": cum_split_files["replay"]["sha256"],
            "splits/validation.jsonl": cum_split_files["validation"]["sha256"],
            "splits/unseen_test.jsonl": cum_split_files["unseen_test"]["sha256"],
            "replay/replay_curated.jsonl": replay_audit["replay_curated_sha256"],
        },
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "quality-report.json", quality_report)

    md = [
        "# ZYRQUEN M5.5 — Balanced Verified Dataset Expansion Report",
        "",
        f"- **Generated**: `{quality_report['timestamp']}`",
        f"- **New verified unique**: `{new_count}`",
        f"- **Cumulative verified unique**: `{cum_count} / {TARGET_GOAL}` (remaining: `{remaining}`)",
        f"- **FAILED rejected (new / cum)**: `{len(new_failed)} / {len(base_failed) + len(new_failed)}`",
        f"- **UNVERIFIED quarantined (new / cum)**: `{len(new_unverified)} / {len(base_unverified) + len(new_unverified)}`",
        f"- **Duplicates dropped**: `{dedup_report['dropped_count']}`",
        f"- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED`",
        "",
        "## Cumulative M5.2 Task Type Balance",
        "",
        *[f"- `{k}`: **{v}** (`+{tt_new.get(k, 0)}`)" for k, v in sorted(tt_cum.items())],
        "",
        "## Split & Replay Integrity",
        "",
        f"- `train`: **{cum_split_files['train']['count']}**, `replay`: **{cum_split_files['replay']['count']}**, `validation`: **{cum_split_files['validation']['count']}**, `unseen_test`: **{cum_split_files['unseen_test']['count']}**",
        f"- Cross-split leakage errors: **{len(cum_leakage)}** | Baseline held-out moved to train: **{len(held_out_moved)}**",
        f"- `replay_curated.jsonl`: **{len(replay_rows)}** (`{replay_audit['composition']}`)",
        "",
    ]
    (OUT_DIR / "quality-report.md").write_text("\n".join(md), encoding="utf-8")

    log_lines.extend([
        "--- SUMMARY ---",
        f"New verified unique    : {new_count}",
        f"Cumulative verified    : {cum_count} / {TARGET_GOAL} (remaining: {remaining})",
        f"New / Cum FAILED       : {len(new_failed)} / {len(base_failed) + len(new_failed)}",
        f"New / Cum UNVERIFIED   : {len(new_unverified)} / {len(base_unverified) + len(new_unverified)}",
        f"Duplicates dropped     : {dedup_report['dropped_count']}",
        f"Cumulative task types  : {dict(sorted(tt_cum.items()))}",
        f"Split counts           : {quality_report['cumulative_split_counts']}",
        f"Baselines intact       : {baselines_ok}",
    ])
    (OUT_DIR / "verification.log").write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    manifest_files = [
        p for p in HERE.rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and not p.name.endswith(".pyc") and p.name != "SHA256SUMS.txt"
    ]
    sums_path = OUT_DIR / "SHA256SUMS.txt"
    evidence_manager.write_sha256_manifest(sums_path, manifest_files, base_dir=REPO_ROOT)
    verify_res = evidence_manager.verify_sha256_manifest(sums_path, REPO_ROOT)

    print(json.dumps({"quality_report": quality_report, "m55_sha256_verify": verify_res}, ensure_ascii=False, indent=2))
    return 0 if (
        baselines_ok
        and new_val_report["status"] == "PASS"
        and cum_val_report["status"] == "PASS"
        and cum_split_manifest["status"] == "PASS"
        and replay_audit["status"] == "PASS"
        and verify_res["status"] == "PASS"
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
