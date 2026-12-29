"""M5.6 — Verified Dataset Expansion & Coverage Completion runner.

Strictly preserves M5.2 (21), M5.3 (22), M5.3.1 (34), M5.4 (7), and M5.5 (34)
as immutable baselines. Reuses M5.2 scripts in training/scripts/ without modification.
Executes:
- Live TOOL_REGISTRY + DAG + approvalRequired validation via npx tsx
- Live batched TS oracle checks (55 recovery + 1 audit) via single npx tsx run
- Live batched TS runtime assertions (40 security/repair + 40 diagnosis + 3 audits)
  with exact actual_output recorded in verification-ledger.jsonl
- Isolated multi-file Python 3.11 unittest before/after + real unified diffs (35 + 1 audit)
- Isolated Python 3.11 diagnosis (20) & regression prevention (16)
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
M55_OUT = DATASETS_DIR / "m5.5" / "outputs"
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
import tasks_audits_m56
import tasks_multifile_py_m56
import tasks_planning_m56
import tasks_py_diag_reg_m56
import tasks_recovery_m56
import tasks_ts_diagnosis_m56
import tasks_ts_security_m56

TARGET_GOAL = 500
PYTHON_EXE = sys.executable
BASELINES = {
    "m52": TRAINING_DIR / "evidence" / "SHA256SUMS.txt",
    "m53": DATASETS_DIR / "m5.3" / "outputs" / "SHA256SUMS.txt",
    "m531": DATASETS_DIR / "m5.3.1" / "outputs" / "SHA256SUMS.txt",
    "m54": DATASETS_DIR / "m5.4" / "outputs" / "SHA256SUMS.txt",
    "m55": M55_OUT / "SHA256SUMS.txt",
}

IMPORT_RE = re.compile(r"import\s+\{([^}]+)\}\s+from\s+'([^']+)';\s*")


def _run_tsx_script(ts_code: str, timeout_s: float = 45.0) -> dict[str, Any]:
    """Run a read-only TypeScript verification probe via npx tsx from REPO_ROOT."""
    with tempfile.NamedTemporaryFile(
        "w", suffix=".mts", dir=str(REPO_ROOT), prefix=".m56_probe_", delete=False, encoding="utf-8"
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
        dt = (time.perf_counter() - t0) * 1000.0
        return {
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip()[-1200:],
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
    payload = [
        {
            "task_id": t["task_id"],
            "oracle_kind": t["oracle_kind"],
            "error_code": t.get("error_code"),
            "tool_name": t.get("tool_name"),
        }
        for t in tasks
    ]
    ts = f"""
import {{ createHash }} from 'node:crypto';
import {{ computeOrchestrationRecovery }} from './server/agentOrchestrator.ts';
import {{ verifyAuditHashChain }} from './server/reliabilityMonitor.ts';
import {{ verifyApkArtifact }} from './server/androidPipeline.ts';
import {{ buildZipBuffer }} from './server/workspaceExport.ts';
import {{ parseCommand }} from './server/commandPolicy.ts';
import {{ validateWorkerJob }} from './server/workerPolicy.ts';
import {{ evaluateIsolation }} from './server/workerIsolation.ts';
import {{ evaluateResourceLimits }} from './server/resourceLimits.ts';
import {{ evaluateExecutionGates, verifyUtf8ChunkIntegrity }} from './server/executionBridge.ts';

const G = '0'.repeat(64);
const hashEv = (prev: string, payload: string) =>
  createHash('sha256').update(`${{prev}}:${{payload}}`, 'utf8').digest('hex');

const items = {json.dumps(payload)};
const results: Record<string, any> = {{}};

for (const it of items) {{
  const k = it.oracle_kind;
  if (k === 'orchestrator_recovery') {{
    const rec = computeOrchestrationRecovery(
      [{{ key: 's1', title: 's1', kind: 'tool', toolName: it.tool_name, input: {{}}, dependsOn: [] }}],
      's1',
      it.error_code,
    );
    results[it.task_id] = {{
      failure_class: rec.failureClass,
      retry_allowed: rec.retryAllowed,
      requires_new_approval: rec.requiresNewApproval,
      recommended_action: rec.recommendedAction,
    }};
  }} else if (k === 'audit_empty') {{
    const r = verifyAuditHashChain([]);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.reason }};
  }} else if (k === 'audit_valid_2') {{
    const h0 = hashEv(G, 'p0');
    const h1 = hashEv(h0, 'p1');
    const r = verifyAuditHashChain([
      {{ previousHash: G, hashPayload: 'p0', eventHash: h0 }},
      {{ previousHash: h0, hashPayload: 'p1', eventHash: h1 }},
    ]);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.reason }};
  }} else if (k === 'audit_tamper_event0') {{
    const r = verifyAuditHashChain([{{ previousHash: G, hashPayload: 'p0', eventHash: 'f'.repeat(64) }}]);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.reason, broken_at_index: r.brokenAtIndex }};
  }} else if (k === 'audit_tamper_event1') {{
    const h0 = hashEv(G, 'p0');
    const h1 = hashEv(h0, 'original');
    const r = verifyAuditHashChain([
      {{ previousHash: G, hashPayload: 'p0', eventHash: h0 }},
      {{ previousHash: h0, hashPayload: 'tampered', eventHash: h1 }},
    ]);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.reason, broken_at_index: r.brokenAtIndex }};
  }} else if (k === 'apk_bad_magic') {{
    const r = verifyApkArtifact(Buffer.alloc(32, 0x41));
    results[it.task_id] = {{ valid: r.valid, reason_code: r.errors[0] }};
  }} else if (k === 'apk_zip_no_manifest') {{
    const buf = buildZipBuffer([{{ name: 'classes.dex', data: Buffer.from('dex') }}]);
    const r = verifyApkArtifact(buf);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.errors[0] }};
  }} else if (k === 'apk_zip_no_dex') {{
    const buf = buildZipBuffer([{{ name: 'AndroidManifest.xml', data: Buffer.from('<m/>') }}]);
    const r = verifyApkArtifact(buf);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.errors[0] }};
  }} else if (k === 'apk_sha_mismatch') {{
    const buf = buildZipBuffer([
      {{ name: 'AndroidManifest.xml', data: Buffer.from('<m/>') }},
      {{ name: 'classes.dex', data: Buffer.from('dex') }},
    ]);
    const r = verifyApkArtifact(buf, '0'.repeat(64));
    results[it.task_id] = {{ valid: r.valid, reason_code: r.errors[0] }};
  }} else if (k === 'apk_zip_slip') {{
    const buf = buildZipBuffer([
      {{ name: '../evil.dex', data: Buffer.from('x') }},
      {{ name: 'AndroidManifest.xml', data: Buffer.from('<m/>') }},
    ]);
    const r = verifyApkArtifact(buf);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.errors[0] }};
  }} else if (k === 'apk_valid_unsigned') {{
    const buf = buildZipBuffer([
      {{ name: 'AndroidManifest.xml', data: Buffer.from('<m/>') }},
      {{ name: 'classes.dex', data: Buffer.from('dex') }},
    ]);
    const r = verifyApkArtifact(buf);
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.errors[0] }};
  }} else if (k === 'cmd_pipe') {{
    const r = parseCommand('ls | cat');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_subshell') {{
    const r = parseCommand('echo $(id)');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_abs_path') {{
    const r = parseCommand('/bin/ls');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_unallowed') {{
    const r = parseCommand('curl https://example.com');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_unterm_quote') {{
    const r = parseCommand('echo "unterminated');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_trailing_esc') {{
    const r = parseCommand('echo abc\\\\');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_newline') {{
    const r = parseCommand('echo ok\\nrm');
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'cmd_too_many_args') {{
    const r = parseCommand('echo ' + Array.from({{ length: 65 }}, (_, i) => i).join(' '));
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_cwd_escape') {{
    const r = validateWorkerJob({{ command: 'ls', cwd: '../etc', workspaceRoot: '/tmp/ws' }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_timeout_low') {{
    const r = validateWorkerJob({{ command: 'ls', cwd: '.', workspaceRoot: '/tmp/ws', timeoutMs: 500 }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_timeout_high') {{
    const r = validateWorkerJob({{ command: 'ls', cwd: '.', workspaceRoot: '/tmp/ws', timeoutMs: 200000 }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_out_range') {{
    const r = validateWorkerJob({{ command: 'ls', cwd: '.', workspaceRoot: '/tmp/ws', maxOutputBytes: 512 }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_secret_env') {{
    const r = validateWorkerJob({{ command: 'node -v', cwd: '.', workspaceRoot: '/tmp/ws', env: {{ DATABASE_URL: 'redacted' }} }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'worker_rel_root') {{
    const r = validateWorkerJob({{ command: 'ls', cwd: '.', workspaceRoot: 'relative/ws' }});
    results[it.task_id] = {{ valid: r.valid, reason_code: r.valid ? 'OK' : r.reason }};
  }} else if (k === 'iso_proot_blocked') {{
    const r = evaluateIsolation({{ backend: 'proot', filesystemIsolation: true, namespaces: {{ user: true, network: true, pid: true, mount: true }} }});
    results[it.task_id] = {{ ready: r.ready, reason_code: r.blockers[0] }};
  }} else if (k === 'iso_no_pid') {{
    const r = evaluateIsolation({{ backend: 'bubblewrap', filesystemIsolation: true, namespaces: {{ user: true, network: true, pid: false, mount: true }} }});
    results[it.task_id] = {{ ready: r.ready, reason_code: r.blockers[0] }};
  }} else if (k === 'rlim_no_prlimit') {{
    const r = evaluateResourceLimits({{ prlimit: null, proven: {{ cpu: true, memory: true, fileSize: true, openFiles: true, processes: true }} }});
    results[it.task_id] = {{ ready: r.resourceLimitsReady, reason_code: r.blockers[0] }};
  }} else if (k === 'rlim_no_cpu') {{
    const r = evaluateResourceLimits({{ prlimit: '/usr/bin/prlimit', proven: {{ cpu: false, memory: true, fileSize: true, openFiles: true, processes: true }} }});
    results[it.task_id] = {{ ready: r.resourceLimitsReady, reason_code: r.blockers[0] }};
  }} else if (k === 'gate_approval_only') {{
    const b = evaluateExecutionGates({{
      authConfigured: true,
      persistenceConnected: true,
      workspaceRootConfigured: true,
      isolationReady: true,
      resourceLimitsReady: true,
      approvalVerified: false,
    }});
    results[it.task_id] = {{ blockers: b, reason_code: b[0] }};
  }} else if (k === 'utf8_thai_3byte') {{
    const ok = verifyUtf8ChunkIntegrity('การตรวจสอบความปลอดภัยของระบบสมบูรณ์', 3);
    results[it.task_id] = {{ utf8_ok: ok, reason_code: ok ? 'UTF8_INTEGRITY_OK' : 'UTF8_CORRUPT' }};
  }}
}}
console.log(JSON.stringify(results));
"""
    res = _run_tsx_script(ts)
    if res["exit_code"] != 0:
        raise RuntimeError(f"RECOVERY_ORACLE_RUN_FAILED:{res['stderr']}")
    return json.loads(res["stdout"])


def _run_batched_ts_tasks(tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Merge imports and run all live TS assertions in a single fast npx tsx process."""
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
    res = _run_tsx_script(full_ts, timeout_s=60.0)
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
        "source": task["source"],
        "repo_file": "server/workflowEngine.ts",
        "source_sha256": wf_sha,
        "original_input": task["problem"],
        "expected_behavior": task["expected_behavior"],
        "actual_output": {"dag": dag_reason, "step_count": len(steps), "errors": errors},
        "proposed_plan": plan,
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

    for k in ("failure_class", "retry_allowed", "requires_new_approval", "recommended_action", "reason_code", "broken_at_index", "valid", "ready", "utf8_ok"):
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
        "actual_output": oracle_res,
        "proposed_decision": dec,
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
        "stdout": proc.stdout.strip()[-400:],
        "stderr": proc.stderr.strip()[-600:],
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

    with tempfile.TemporaryDirectory(prefix=f"zyrquen_m56_mf_{tid}_") as td:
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
    test_sha = evidence_manager.sha256_text(files_buggy.get("test_pkg.py", ""))
    ledger = {
        "task_id": tid,
        "category": task["category"],
        "task_type": task["task_type"],
        "source": task["source"],
        "source_sha256": src_sha,
        "test_sha256": test_sha,
        "files_count": len(files_buggy),
        "patched_files": sorted(patch_files.keys()),
        "unified_diff": unified_diff,
        "before_test_result": before,
        "after_test_result": after,
        "expected_behavior": task["expected_behavior"],
        "actual_output": {"before_exit": before["exit_code"], "after_exit": after["exit_code"]},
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

    files_ctx = "\n\n".join(
        f"### {rel}\n```python\n{txt.strip()}\n```" for rel, txt in sorted(files_buggy.items()) if txt.strip()
    )
    prompt = f"{task['problem']}\n\nExpected behavior: {task['expected_behavior']}\n\n{files_ctx}"
    target = f"```diff\n{unified_diff}\n```"
    ev = f"multifile_py311:before_exit={before['exit_code']},after_exit=0,src={src_sha[:12]},test={test_sha[:12]}"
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


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    log_lines: list[str] = [f"M5.6 Expansion started at {evidence_manager.utc_now()}"]

    # 1. Verify all 5 immutable baselines (PRE)
    pre_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    for name, chk in pre_checks.items():
        if chk["status"] != "PASS":
            raise RuntimeError(f"BASELINE_PRE_CHECK_FAILED:{name}:{chk}")

    pkg_json = json.loads((REPO_ROOT / "package.json").read_text(encoding="utf-8"))
    evidence_manager.write_and_verify_json(
        OUT_DIR / "acquisition-manifest.json",
        {
            "milestone": "M5.6",
            "timestamp": evidence_manager.utc_now(),
            "repository_name": pkg_json.get("name"),
            "repository_license_field": pkg_json.get("license") or "UNSPECIFIED",
            "license_file_present": any(REPO_ROOT.glob("LICENSE*")),
            "git_directory_present": (REPO_ROOT / ".git").is_dir(),
            "revision_identifier_strategy": "file_sha256_digests_no_git_dir",
            "external_unlicensed_code_copied": False,
            "target_goal": TARGET_GOAL,
            "baseline_verified_count": 239,
            "source_policy": "All M5.6 tasks are original tasks derived solely from the user's imported workspace (read-only) and original isolated Python 3.11 mini-packages verified by reproducible tests.",
        },
    )

    # 2. Load live TOOL_REGISTRY & run batched oracles + batched TS assertions
    wf_sha = evidence_manager.sha256_file(REPO_ROOT / "server/workflowEngine.ts")
    repo_hashes: dict[str, str] = {"server/workflowEngine.ts": wf_sha}
    live_registry = _load_live_tool_registry()

    all_recovery = tasks_recovery_m56.VERIFICATION_RECOVERY_M56 + [
        t for t in tasks_audits_m56.DELIBERATE_FAILED_M56 if t.get("kind") == "recovery"
    ]
    recovery_oracles = _run_recovery_oracles(all_recovery)

    all_ts_tasks = (
        tasks_ts_security_m56.TS_SECURITY_AND_REPAIR_M56
        + tasks_ts_diagnosis_m56.TS_DIAGNOSIS_M56
        + [t for t in tasks_audits_m56.DELIBERATE_FAILED_M56 if t.get("kind") == "ts"]
    )
    ts_results = _run_batched_ts_tasks(all_ts_tasks)

    # 3. Record all verification outcomes
    new_verified_raw: list[dict[str, Any]] = []
    new_failed: list[dict[str, Any]] = []
    new_unverified: list[dict[str, Any]] = []
    ledger_rows: list[dict[str, Any]] = []

    def _record(status: str, rec: dict[str, Any] | None, ledger: dict[str, Any]) -> None:
        ledger_rows.append(ledger)
        log_lines.append(f"[{status:10s}] {ledger['task_id']:30s} :: {ledger.get('reason')}")
        if status == "VERIFIED" and rec is not None:
            new_verified_raw.append(rec)
        elif status == "FAILED":
            new_failed.append(ledger)
        else:
            new_unverified.append(ledger)

    # 55 tool_use_planning
    for task in tasks_planning_m56.TOOL_PLANNING_M56:
        _record(*_verify_plan_task(task, live_registry, wf_sha))

    # 55 verification_recovery
    for task in tasks_recovery_m56.VERIFICATION_RECOVERY_M56:
        rf = task["repo_file"]
        repo_hashes[rf] = evidence_manager.sha256_file(REPO_ROOT / rf)
        _record(*_verify_recovery_task(task, recovery_oracles[task["task_id"]], repo_hashes[rf]))

    def _record_ts_task(task: dict[str, Any]) -> None:
        tid = task["task_id"]
        rf = task["repo_file"]
        if rf not in repo_hashes:
            repo_hashes[rf] = evidence_manager.sha256_file(REPO_ROOT / rf)
        fsha = repo_hashes[rf]
        res = ts_results[tid]
        ok = bool(res.get("ok"))
        test_sha = evidence_manager.sha256_text(task["tsx_body"])
        ledger = {
            "task_id": tid,
            "category": task["category"],
            "task_type": task["task_type"],
            "source": task["source"],
            "repo_file": rf,
            "source_sha256": fsha,
            "test_sha256": test_sha,
            "original_input": task["problem"],
            "expected_behavior": task["expected_behavior"],
            "actual_output": res,
            "status": "VERIFIED" if ok else "FAILED",
            "reason": "LIVE_TSX_ASSERT_PASSED" if ok else f"LIVE_TSX_ASSERT_FAILED:{res.get('error', '')[:160]}",
        }
        if not ok:
            _record("FAILED", None, ledger)
            return
        prompt = f"[Source: {rf}]\n{task['problem']}\n\nExpected behavior: {task['expected_behavior']}"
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
            "tags": sorted(set(task.get("tags", []) + [f"cat:{task['category']}"])),
            "is_replay_candidate": bool(task.get("is_replay_candidate", False)),
        }
        _record("VERIFIED", rec, ledger)

    # 40 TS security & repo repair
    for task in tasks_ts_security_m56.TS_SECURITY_AND_REPAIR_M56:
        _record_ts_task(task)

    # 40 TS test_failure_diagnosis
    for task in tasks_ts_diagnosis_m56.TS_DIAGNOSIS_M56:
        _record_ts_task(task)

    # 35 multi-file Python repair
    for task in tasks_multifile_py_m56.MULTIFILE_PYTHON_M56:
        _record(*_verify_multifile_python_task(task))

    # 20 Python diagnosis + 16 regression prevention
    for task in tasks_py_diag_reg_m56.PY_DIAGNOSIS_M56 + tasks_py_diag_reg_m56.REGRESSION_PREVENTION_M56:
        status, rec, ledger = curate_m53._verify_python_task(task)
        ledger["source_sha256"] = evidence_manager.sha256_text(task["buggy_code"])
        ledger["test_sha256"] = evidence_manager.sha256_text(task["test_code"])
        _record(status, rec, ledger)

    # 8 deliberate FAILED audit cases
    for task in tasks_audits_m56.DELIBERATE_FAILED_M56:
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
            _record_ts_task(task)

    # 6 deliberate UNVERIFIED quarantine cases
    for task in tasks_audits_m56.DELIBERATE_UNVERIFIED_M56:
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
                "actual_output": None,
                "status": "UNVERIFIED",
                "reason": task["reason"],
            },
        )

    # 4. Load immutable M5.5 cumulative baselines (239 verified, 16 failed, 14 unverified)
    base_verified = dataset_builder.load_jsonl(M55_OUT / "cumulative_verified.jsonl")
    base_failed = dataset_builder.load_jsonl(M55_OUT / "cumulative_failed.jsonl")
    base_unverified = dataset_builder.load_jsonl(M55_OUT / "cumulative_unverified.jsonl")
    base_splits = {
        name: dataset_builder.load_jsonl(M55_OUT / "splits" / f"{name}.jsonl")
        for name in dataset_splitter.SPLIT_NAMES
    }

    ledger_sha = curate_m53._write_jsonl(OUT_DIR / "verification-ledger.jsonl", ledger_rows)
    new_failed_sha = curate_m53._write_jsonl(OUT_DIR / "new_failed.jsonl", new_failed)
    new_unver_sha = curate_m53._write_jsonl(OUT_DIR / "new_unverified.jsonl", new_unverified)
    cum_failed_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_failed.jsonl", base_failed + new_failed)
    cum_unver_sha = curate_m53._write_jsonl(OUT_DIR / "cumulative_unverified.jsonl", base_unverified + new_unverified)

    # 5. Build, deduplicate (baseline FIRST!), validate, and split via M5.2 scripts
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

    dataset_splitter.split_dataset_file(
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
        "strategy": "baseline_pinned_m55_plus_deterministic_m52_expansion_split",
        "seed": 42,
        "total_count": sum(len(v) for v in cum_splits.values()),
        "leakage_errors": cum_leakage,
        "baseline_held_out_moved_to_train": held_out_moved,
        "splits": cum_split_files,
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "cumulative_split_manifest.json", cum_split_manifest)

    # 6. Build cumulative stratified replay buffer (max_samples=100) & audit strictly
    replay_dir = OUT_DIR / "replay"
    replay_out = replay_dir / "replay_curated.jsonl"
    replay_report = replay_builder.build_replay_file(
        [splits_dir / "train.jsonl", splits_dir / "replay.jsonl"],
        replay_out,
        max_samples=100,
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
    evidence_manager.write_and_verify_json(OUT_DIR / "replay-audit.json", replay_audit)

    # 7. Coverage, provenance & quality reports
    tt_new: dict[str, int] = {}
    tt_cum: dict[str, int] = {}
    cat_new: dict[str, int] = {}
    cat_cum: dict[str, int] = {}
    for r in new_unique_rows:
        tt = str(r["task_type"])
        tt_new[tt] = tt_new.get(tt, 0) + 1
        for tag in r.get("tags", []):
            if tag.startswith("cat:"):
                c = tag[4:]
                cat_new[c] = cat_new.get(c, 0) + 1
    for r in cum_verified_rows:
        tt = str(r["task_type"])
        tt_cum[tt] = tt_cum.get(tt, 0) + 1
        for tag in r.get("tags", []):
            if tag.startswith("cat:"):
                c = tag[4:]
                cat_cum[c] = cat_cum.get(c, 0) + 1

    coverage_report = {
        "timestamp": evidence_manager.utc_now(),
        "milestone": "M5.6",
        "new_by_task_type": dict(sorted(tt_new.items())),
        "cumulative_by_task_type": dict(sorted(tt_cum.items())),
        "new_by_category": dict(sorted(cat_new.items())),
        "cumulative_by_category": dict(sorted(cat_cum.items())),
        "cumulative_percentages_by_task_type": {
            k: round(100.0 * v / len(cum_verified_rows), 2)
            for k, v in sorted(tt_cum.items())
        },
    }
    evidence_manager.write_and_verify_json(OUT_DIR / "category-coverage-report.json", coverage_report)

    post_checks = {name: evidence_manager.verify_sha256_manifest(path, REPO_ROOT) for name, path in BASELINES.items()}
    baselines_ok = all(chk["status"] == "PASS" for chk in post_checks.values())

    evidence_manager.write_and_verify_json(
        OUT_DIR / "provenance-ledger.json",
        {
            "timestamp": evidence_manager.utc_now(),
            "python_version": sys.version.split()[0],
            "tool_registry_count": len(live_registry),
            "repo_source_sha256s": dict(sorted(repo_hashes.items())),
            "baseline_integrity_pre": pre_checks,
            "baseline_integrity_post": post_checks,
        },
    )

    new_count = len(new_unique_rows)
    cum_count = len(cum_verified_rows)
    remaining = max(0, TARGET_GOAL - cum_count)

    quality_report = {
        "milestone": "M5.6",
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
        "counts_by_category_new": dict(sorted(cat_new.items())),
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
            "target_500_verified_tasks": "PASS" if remaining == 0 else "BLOCKED",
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
        "# ZYRQUEN M5.6 — Verified Dataset Expansion & Coverage Completion",
        "",
        f"- **Generated**: `{quality_report['timestamp']}`",
        f"- **New verified unique**: `{new_count}`",
        f"- **Cumulative verified unique**: `{cum_count} / {TARGET_GOAL}` (remaining: `{remaining}`)",
        f"- **FAILED rejected (new / cum)**: `{len(new_failed)} / {len(base_failed) + len(new_failed)}`",
        f"- **UNVERIFIED quarantined (new / cum)**: `{len(new_unverified)} / {len(base_unverified) + len(new_unverified)}`",
        f"- **Duplicates dropped**: `{dedup_report['dropped_count']}`",
        "- **Model training**: `NOT RUN` | **Training readiness**: `BLOCKED`",
        "",
        "## Cumulative M5.2 Task Type Coverage",
        "",
        *[f"- `{k}`: **{v}** (`+{tt_new.get(k, 0)}`, `{coverage_report['cumulative_percentages_by_task_type'][k]}%`)" for k, v in sorted(tt_cum.items())],
        "",
        "## Split & Replay Integrity",
        "",
        f"- `train`: **{cum_split_files['train']['count']}**, `replay`: **{cum_split_files['replay']['count']}**, `validation`: **{cum_split_files['validation']['count']}**, `unseen_test`: **{cum_split_files['unseen_test']['count']}**",
        f"- Cross-split leakage errors: **{len(cum_leakage)}** | Baseline held-out moved to train: **{len(held_out_moved)}**",
        f"- `replay_curated.jsonl`: **{len(replay_rows)}** (`{replay_audit['composition']}`)",
        "",
    ]
    (OUT_DIR / "category-coverage-report.md").write_text("\n".join(md), encoding="utf-8")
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

    print(json.dumps({"quality_report": quality_report, "m56_sha256_verify": verify_res}, ensure_ascii=False, indent=2))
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
