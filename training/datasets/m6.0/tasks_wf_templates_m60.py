"""M6.0 — 120 live-verified workflowEngine.ts tasks:
- 46 real planWorkflow(template, input) template architecture & approval-coverage checks
- 26 routeGoal(goal, input) Thai/English routing & missing-input guard checks
- 20 validateAgentSourceNames / validateAgentInputShape / validateAgentStepShape checks
- 18 evaluateCondition checks covering all 9 operators, nested dot-paths, and edge cases
- 10 orchestration contract, timeout, lock-key, and approval-dependency checks
"""
from __future__ import annotations

from typing import Any

# (template_name, difficulty, input_js_expr, problem_desc)
_TEMPLATES: list[tuple[str, str, str, str]] = [
    ("inspect_project", "easy", "{}", "Plan the read-only inspect_project workflow and verify approval coverage."),
    ("parallel_project_scan", "medium", "{}", "Plan the parallel_project_scan DAG and verify its waves have zero cycles."),
    ("conditional_project_scan", "medium", "{}", "Plan the conditional_project_scan workflow with conditional branch metadata."),
    ("repair_project", "hard", "{}", "Plan the repair_project workflow and prove write steps depend on approval."),
    ("create_workspace_file", "easy", "{ fileId: 'f1', name: 'hello.txt', content: 'hi' }", "Plan create_workspace_file workflow with approval gate coverage."),
    ("search_project", "easy", "{ query: 'auth' }", "Plan search_project read-only workflow."),
    ("patch_workspace_file", "medium", "{ fileId: 'f1', search: 'a', replace: 'b' }", "Plan patch_workspace_file workflow and verify approval precedes mutation."),
    ("scaffold_workspace_files", "hard", "{ files: [{ fileId: 'f1', name: 'a.ts', content: 'export {};' }] }", "Plan scaffold_workspace_files workflow and verify batch approval coverage."),
    ("validate_project", "easy", "{}", "Plan validate_project read-only workflow."),
    ("build_static_site", "expert", "{ title: 'Demo Site' }", "Plan build_static_site multi-step workflow and verify DAG acyclicity."),
    ("rollback_workspace_file", "medium", "{ fileId: 'f1', version: 1 }", "Plan rollback_workspace_file workflow with approval protection."),
    ("delete_workspace_file", "medium", "{ fileId: 'f1' }", "Plan delete_workspace_file workflow requiring approval before deletion."),
    ("restore_workspace_file", "medium", "{ fileId: 'f1' }", "Plan restore_workspace_file workflow requiring approval before restore."),
    ("rename_workspace_file", "medium", "{ fileId: 'f1', newName: 'b.ts' }", "Plan rename_workspace_file workflow with approval gate."),
    ("replace_in_project", "hard", "{ search: 'old', replace: 'new' }", "Plan replace_in_project workflow ensuring preview precedes approved replace."),
    ("copy_workspace_file", "medium", "{ fileId: 'f1', newFileId: 'f2', newName: 'copy.ts' }", "Plan copy_workspace_file workflow with approval gate."),
    ("move_workspace_file", "medium", "{ fileId: 'f1', folder: 'archive' }", "Plan move_workspace_file workflow with approval gate."),
    ("create_files_batch", "hard", "{ files: [{ fileId: 'f1', name: 'a.ts', content: '' }] }", "Plan create_files_batch workflow with preview and approval coverage."),
    ("delete_files_batch", "hard", "{ fileIds: ['f1'] }", "Plan delete_files_batch workflow with preview and approval coverage."),
    ("snapshot_project", "easy", "{}", "Plan snapshot_project read-only workflow."),
    ("verify_project_snapshot", "easy", "{}", "Plan verify_project_snapshot read-only workflow."),
    ("clone_project", "hard", "{ targetProjectId: 'proj-clone' }", "Plan clone_project workflow ensuring preview precedes approved clone."),
    ("patch_files_batch", "hard", "{ patches: [{ fileId: 'f1', search: 'a', replace: 'b' }] }", "Plan patch_files_batch workflow with preview and approval coverage."),
    ("export_project_bundle", "easy", "{}", "Plan export_project_bundle read-only workflow."),
    ("import_project_bundle", "hard", "{ files: [{ fileId: 'f1', name: 'x.ts', content: '' }] }", "Plan import_project_bundle workflow with preview and approval coverage."),
    ("archive_project", "medium", "{}", "Plan archive_project workflow with status preview and approval."),
    ("restore_project", "medium", "{}", "Plan restore_project workflow with status preview and approval."),
    ("update_project_metadata", "medium", "{ title: 'Updated' }", "Plan update_project_metadata workflow with preview and approval."),
    ("project_analytics", "easy", "{}", "Plan project_analytics read-only metrics and file-count aggregation workflow."),
    ("verify_project_integrity", "easy", "{}", "Plan verify_project_integrity read-only SHA-256 checksum and corruption audit workflow."),
    ("diff_project_bundle", "medium", "{ bundleFiles: [] }", "Plan diff_project_bundle read-only comparison workflow."),
    ("restore_project_bundle", "expert", "{ files: [{ fileId: 'f1', name: 'r.ts', content: '' }] }", "Plan restore_project_bundle workflow with preview and approval coverage."),
    ("append_file_content", "medium", "{ fileId: 'f1', content: 'tail' }", "Plan append_file_content workflow with preview and approval."),
    ("prepend_file_content", "medium", "{ fileId: 'f1', content: 'head' }", "Plan prepend_file_content workflow with preview and approval."),
    ("insert_file_lines", "medium", "{ fileId: 'f1', line: 1, content: 'x' }", "Plan insert_file_lines workflow with preview and approval."),
    ("replace_file_lines", "medium", "{ fileId: 'f1', startLine: 1, endLine: 2, content: 'y' }", "Plan replace_file_lines workflow with preview and approval."),
    ("delete_file_lines", "medium", "{ fileId: 'f1', startLine: 1, endLine: 2 }", "Plan delete_file_lines workflow with preview and approval."),
    ("duplicate_file", "medium", "{ fileId: 'f1', newFileId: 'f2', newName: 'dup.ts' }", "Plan duplicate_file workflow with preview and approval."),
    ("update_files_batch", "hard", "{ files: [{ fileId: 'f1', name: 'u.ts', content: '1' }] }", "Plan update_files_batch workflow with preview and approval."),
    ("rename_files_batch", "hard", "{ renames: [{ fileId: 'f1', newName: 'n.ts' }] }", "Plan rename_files_batch workflow with preview and approval."),
    ("copy_files_batch", "hard", "{ fileIds: ['f1'], folder: 'copy' }", "Plan copy_files_batch workflow with preview and approval."),
    ("append_files_batch", "hard", "{ fileIds: ['f1'], content: 'end' }", "Plan append_files_batch workflow with preview and approval."),
    ("prepend_files_batch", "hard", "{ fileIds: ['f1'], content: 'start' }", "Plan prepend_files_batch workflow with preview and approval."),
    ("move_files_batch", "hard", "{ fileIds: ['f1'], folder: 'moved' }", "Plan move_files_batch workflow with preview and approval."),
    ("copy_files_to_project", "expert", "{ fileIds: ['f1'], targetProjectId: 'dest-p' }", "Plan copy_files_to_project cross-project workflow with preview and approval."),
    ("replace_text_batch", "hard", "{ search: 'foo', replace: 'bar' }", "Plan replace_text_batch workflow with preview and approval."),
]

_ROUTES: list[tuple[str, str, str, str, str | None, str]] = [
    # (tid, difficulty, goal, input_js, expected_template, expected_reason)
    ("m60_wf_rt_01", "easy", "ตรวจความสมบูรณ์ไฟล์ในโปรเจกต์", "{}", "verify_project_integrity", "GOAL_VERIFY_INTEGRITY"),
    ("m60_wf_rt_02", "easy", "Check project checksum integrity", "{}", "verify_project_integrity", "GOAL_VERIFY_INTEGRITY"),
    ("m60_wf_rt_03", "easy", "สร้าง snapshot สำรองข้อมูล", "{}", "snapshot_project", "GOAL_SNAPSHOT_PROJECT"),
    ("m60_wf_rt_04", "easy", "Create a backup before edits", "{}", "snapshot_project", "GOAL_SNAPSHOT_PROJECT"),
    ("m60_wf_rt_05", "easy", "ส่งออก bundle โปรเจกต์", "{}", "export_project_bundle", "GOAL_EXPORT_BUNDLE"),
    ("m60_wf_rt_06", "easy", "archive โปรเจกต์นี้", "{}", "archive_project", "GOAL_ARCHIVE_PROJECT"),
    ("m60_wf_rt_07", "easy", "ดูสถิติ analytics ของโปรเจกต์", "{}", "project_analytics", "GOAL_PROJECT_ANALYTICS"),
    ("m60_wf_rt_08", "medium", "โคลนโปรเจกต์นี้", "{}", None, "CLONE_TARGET_MISSING"),
    ("m60_wf_rt_09", "medium", "clone project now", "{ targetProjectId: 'dest-1' }", "clone_project", "GOAL_CLONE_PROJECT"),
    ("m60_wf_rt_10", "easy", "สร้างเว็บไซต์ landing page", "{}", "build_static_site", "GOAL_BUILD_SITE"),
    ("m60_wf_rt_11", "medium", "เติมท้ายไฟล์นี้", "{}", None, "APPEND_INPUT_MISSING"),
    ("m60_wf_rt_12", "medium", "append footer", "{ fileId: 'f1', content: 'end' }", "append_file_content", "GOAL_APPEND_FILE"),
    ("m60_wf_rt_13", "medium", "แทนที่ข้อความทั้งหมด", "{}", None, "REPLACE_INPUT_MISSING"),
    ("m60_wf_rt_14", "medium", "replace deprecated api", "{ search: 'old', replace: 'new' }", "replace_text_batch", "GOAL_REPLACE_TEXT"),
    ("m60_wf_rt_15", "medium", "สร้างไฟล์ config ใหม่", "{}", None, "CREATE_FILE_INPUT_MISSING"),
    ("m60_wf_rt_16", "medium", "create file readme", "{ name: 'README.md' }", "create_workspace_file", "GOAL_CREATE_FILE"),
    ("m60_wf_rt_17", "easy", "ช่วยซ่อมและแก้ปัญหาโปรเจกต์", "{}", "repair_project", "GOAL_REPAIR_PROJECT"),
    ("m60_wf_rt_18", "easy", "fix issues in workspace", "{}", "repair_project", "GOAL_REPAIR_PROJECT"),
    ("m60_wf_rt_19", "easy", "ตรวจสอบโปรเจกต์ทั้งหมด", "{}", "validate_project", "GOAL_VALIDATE_PROJECT"),
    ("m60_wf_rt_20", "easy", "run validation check project", "{}", "validate_project", "GOAL_VALIDATE_PROJECT"),
    ("m60_wf_rt_21", "medium", "ค้นหาคำว่า token", "{}", None, "SEARCH_QUERY_MISSING"),
    ("m60_wf_rt_22", "medium", "find all routes", "{ query: 'router' }", "search_project", "GOAL_SEARCH_PROJECT"),
    ("m60_wf_rt_23", "easy", "ขอดูภาพรวมโปรเจกต์", "{}", "inspect_project", "GOAL_INSPECT_DEFAULT"),
    ("m60_wf_rt_24", "hard", "check integrity and backup", "{}", "verify_project_integrity", "GOAL_VERIFY_INTEGRITY"),
    ("m60_wf_rt_25", "hard", "export archive analytics", "{}", "export_project_bundle", "GOAL_EXPORT_BUNDLE"),
    ("m60_wf_rt_26", "medium", "replace with empty replacement string", "{ search: 'dead', replace: '' }", "replace_text_batch", "GOAL_REPLACE_TEXT"),
]

_VALIDATION_CASES: list[tuple[str, str, str, str, str]] = [
    # (tid, difficulty, problem, target, tsx_body)
    ("m60_wf_val_01", "easy", "Reject non-array sourceNames in validateAgentSourceNames.", "Returns AGENT_BATCH_INVALID_NAME.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames('a.ts'); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_NAME'); return r;"),
    ("m60_wf_val_02", "easy", "Reject empty sourceNames array in validateAgentSourceNames.", "Returns AGENT_BATCH_EMPTY.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames([]); assert.equal(r?.invalidCode, 'AGENT_BATCH_EMPTY'); return r;"),
    ("m60_wf_val_03", "medium", "Reject sourceNames exceeding 50 entries in validateAgentSourceNames.", "Returns AGENT_BATCH_LIMIT_EXCEEDED.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(Array.from({ length: 51 }, (_, i) => `f${i}.ts`)); assert.equal(r?.invalidCode, 'AGENT_BATCH_LIMIT_EXCEEDED'); return r;"),
    ("m60_wf_val_04", "medium", "Reject whitespace-only filename inside sourceNames.", "Returns AGENT_BATCH_INVALID_NAME.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(['ok.ts', '   ']); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_NAME'); return r;"),
    ("m60_wf_val_05", "medium", "Reject filename containing NUL byte inside sourceNames.", "Returns AGENT_BATCH_INVALID_NAME.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(['bad\\0name.ts']); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_NAME'); return r;"),
    ("m60_wf_val_06", "medium", "Reject filename longer than 255 chars inside sourceNames.", "Returns AGENT_BATCH_INVALID_NAME.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(['x'.repeat(256)]); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_NAME'); return r;"),
    ("m60_wf_val_07", "medium", "Reject duplicate names inside sourceNames.", "Returns AGENT_BATCH_DUPLICATE_NAME listing the duplicate.",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(['a.ts', 'b.ts', 'a.ts']); assert.equal(r?.invalidCode, 'AGENT_BATCH_DUPLICATE_NAME'); assert.deepEqual(r?.invalidNames, ['a.ts']); return r;"),
    ("m60_wf_val_08", "easy", "Accept valid unique sourceNames list of 3 filenames.", "Returns null (no error).",
     "import { validateAgentSourceNames } from './server/workflowEngine.ts'; const r = validateAgentSourceNames(['a.ts', 'b.ts', 'c.ts']); assert.equal(r, null); return { valid: true };"),
    ("m60_wf_val_09", "medium", "Reject non-array agentStepInputs in validateAgentInputShape.", "Returns AGENT_STEP_INPUTS_INVALID.",
     "import { validateAgentInputShape } from './server/workflowEngine.ts'; const r = validateAgentInputShape({ agentStepInputs: 'bad' }); assert.equal(r?.invalidCode, 'AGENT_STEP_INPUTS_INVALID'); return r;"),
    ("m60_wf_val_10", "medium", "Reject more than 8 entries in agentStepInputs.", "Returns AGENT_STEP_INPUTS_TOO_MANY.",
     "import { validateAgentInputShape } from './server/workflowEngine.ts'; const r = validateAgentInputShape({ agentStepInputs: Array.from({ length: 9 }, () => ({})) }); assert.equal(r?.invalidCode, 'AGENT_STEP_INPUTS_TOO_MANY'); return r;"),
    ("m60_wf_val_11", "medium", "Reject array item inside agentStepInputs.", "Returns AGENT_STEP_INPUTS_INVALID.",
     "import { validateAgentInputShape } from './server/workflowEngine.ts'; const r = validateAgentInputShape({ agentStepInputs: [[]] }); assert.equal(r?.invalidCode, 'AGENT_STEP_INPUTS_INVALID'); return r;"),
    ("m60_wf_val_12", "easy", "Accept valid validateAgentInputShape with 2 step objects and unique sourceNames.", "Returns null.",
     "import { validateAgentInputShape } from './server/workflowEngine.ts'; const r = validateAgentInputShape({ sourceNames: ['x.ts', 'y.ts'], agentStepInputs: [{}, {}] }); assert.equal(r, null); return { valid: true };"),
    ("m60_wf_val_13", "hard", "Enforce tighter batch limit (20) on scaffold_workspace_files in validateAgentStepShape.", "Returns AGENT_BATCH_LIMIT_EXCEEDED for 21 files.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ files: Array.from({ length: 21 }, () => ({})) }, 'scaffold_workspace_files'); assert.equal(r?.invalidCode, 'AGENT_BATCH_LIMIT_EXCEEDED'); return r;"),
    ("m60_wf_val_14", "hard", "Allow 25 valid file entries on import_project_bundle (limit 500) in validateAgentStepShape.", "Returns null for 25 valid file entries.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ files: Array.from({ length: 25 }, (_, i) => ({ name: 'f' + i + '.ts' })) }, 'import_project_bundle'); assert.equal(r, null); return { valid: true };"),
    ("m60_wf_val_15", "medium", "Reject non-array files field in validateAgentStepShape.", "Returns AGENT_BATCH_INVALID_FILE.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ files: {} }, 'create_files_batch'); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_FILE'); return r;"),
    ("m60_wf_val_16", "medium", "Reject non-array fileIds field in validateAgentStepShape.", "Returns AGENT_BATCH_INVALID_FILE_ID.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ fileIds: 'f1' }, 'delete_files_batch'); assert.equal(r?.invalidCode, 'AGENT_BATCH_INVALID_FILE_ID'); return r;"),
    ("m60_wf_val_17", "medium", "Reject non-array patches field in validateAgentStepShape.", "Returns AGENT_PATCHES_INVALID.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ patches: 'bad' }, 'patch_files_batch'); assert.equal(r?.invalidCode, 'AGENT_PATCHES_INVALID'); return r;"),
    ("m60_wf_val_18", "hard", "Reject short idempotencyKey (<8 chars) in validateAgentStepShape.", "Returns AGENT_IDEMPOTENCY_KEY_INVALID.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ idempotencyKey: 'short' }, 'create_workspace_file'); assert.equal(r?.invalidCode, 'AGENT_IDEMPOTENCY_KEY_INVALID'); return r;"),
    ("m60_wf_val_19", "hard", "Reject idempotencyKey containing illegal spaces in validateAgentStepShape.", "Returns AGENT_IDEMPOTENCY_KEY_INVALID.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ idempotencyKey: 'bad key value' }, 'create_workspace_file'); assert.equal(r?.invalidCode, 'AGENT_IDEMPOTENCY_KEY_INVALID'); return r;"),
    ("m60_wf_val_20", "medium", "Accept valid idempotencyKey 'req_2026:abc-1' in validateAgentStepShape.", "Returns null.",
     "import { validateAgentStepShape } from './server/workflowEngine.ts'; const r = validateAgentStepShape({ idempotencyKey: 'req_2026:abc-1' }, 'create_workspace_file'); assert.equal(r, null); return { valid: true };"),
]

_COND_CASES: list[tuple[str, str, str, str, str]] = [
    ("m60_wf_cnd_01", "easy", "Evaluate equals operator matching string output field.", "Returns true.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'status', operator: 'equals', value: 'ok' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { status: 'ok' } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_02", "easy", "Evaluate equals operator returning false on mismatch.", "Returns false.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'status', operator: 'equals', value: 'ok' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { status: 'err' } }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_03", "easy", "Evaluate not_equals operator on differing numbers.", "Returns true.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'code', operator: 'not_equals', value: 0 }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { code: 2 } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_04", "easy", "Evaluate truthy operator on non-empty array output.", "Returns true.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'issues', operator: 'truthy' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { issues: ['x'] } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_05", "easy", "Evaluate falsy operator on 0 count output.", "Returns true.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'errors', operator: 'falsy' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { errors: 0 } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_06", "easy", "Evaluate gt operator strictly greater than threshold.", "Returns true for 10 > 5 and false for 5 > 5.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const s = [{ key: 's1', state: 'succeeded' as const, dependsOn: [], output: { n: 5 } }]; assert.equal(evaluateCondition({ stepKey: 's1', path: 'n', operator: 'gt', value: 4 }, s), true); assert.equal(evaluateCondition({ stepKey: 's1', path: 'n', operator: 'gt', value: 5 }, s), false); return { ok: true };"),
    ("m60_wf_cnd_07", "easy", "Evaluate gte operator at exact boundary.", "Returns true for 5 >= 5.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'n', operator: 'gte', value: 5 }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { n: 5 } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_08", "easy", "Evaluate lt operator strictly less than threshold.", "Returns true for 3 < 5 and false for 5 < 5.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const s = [{ key: 's1', state: 'succeeded' as const, dependsOn: [], output: { n: 5 } }]; assert.equal(evaluateCondition({ stepKey: 's1', path: 'n', operator: 'lt', value: 6 }, s), true); assert.equal(evaluateCondition({ stepKey: 's1', path: 'n', operator: 'lt', value: 5 }, s), false); return { ok: true };"),
    ("m60_wf_cnd_09", "easy", "Evaluate lte operator at exact boundary.", "Returns true for 5 <= 5.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'n', operator: 'lte', value: 5 }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { n: 5 } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_10", "easy", "Evaluate contains operator on matching substring.", "Returns true when substring exists.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'msg', operator: 'contains', value: 'PASS' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { msg: 'BUILD PASS' } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_11", "medium", "Evaluate contains operator rejecting non-string output.", "Returns false when field is numeric.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'msg', operator: 'contains', value: '1' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { msg: 123 } }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_12", "medium", "Evaluate gt operator rejecting string number comparison.", "Returns false for '10' > 5.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'n', operator: 'gt', value: 5 }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { n: '10' } }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_13", "medium", "Evaluate deep nested dot-path a.b.c safely.", "Returns true matching nested value.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'a.b.c', operator: 'equals', value: 42 }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: { a: { b: { c: 42 } } } }]); assert.equal(r, true); return { r };"),
    ("m60_wf_cnd_14", "medium", "Evaluate missing intermediate dot-path returning false without throwing.", "Returns false when output is null.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'a.b.c', operator: 'truthy' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: null }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_15", "medium", "Evaluate condition when source step is running instead of succeeded.", "Returns false.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'ok', operator: 'truthy' }, [{ key: 's1', state: 'running', dependsOn: [], output: { ok: true } }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_16", "medium", "Evaluate condition when source step is skipped.", "Returns false.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'ok', operator: 'truthy' }, [{ key: 's1', state: 'skipped', dependsOn: [], output: { ok: true } }]); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_17", "medium", "Evaluate condition referencing nonexistent stepKey.", "Returns false.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 'missing', path: 'ok', operator: 'truthy' }, []); assert.equal(r, false); return { r };"),
    ("m60_wf_cnd_18", "hard", "Evaluate falsy on missing nested property resolves undefined as falsy.", "Returns true.",
     "import { evaluateCondition } from './server/workflowEngine.ts'; const r = evaluateCondition({ stepKey: 's1', path: 'missing.key', operator: 'falsy' }, [{ key: 's1', state: 'succeeded', dependsOn: [], output: {} }]); assert.equal(r, true); return { r };"),
]

_EXTRA_WF: list[tuple[str, str, str, str, str]] = [
    ("m60_wf_ex_01", "hard", "Verify validateToolRegistry catches forbidden tool class containing 'shell'.", "Returns error containing FORBIDDEN_TOOL_CLASS.",
     "import { validateToolRegistry } from './server/workflowEngine.ts'; const errs = validateToolRegistry({ 'workspace.shell_run': { readOnly: true, permission: 'read', timeoutMs: 5000, idempotencyClass: 'safe_replay', approvalRequired: false } }); assert.ok(errs.some((e) => e.includes('FORBIDDEN_TOOL_CLASS'))); return { errs };"),
    ("m60_wf_ex_02", "hard", "Verify validateToolRegistry catches preview tool marked readOnly=false.", "Returns error containing PREVIEW_MUST_BE_READ_ONLY.",
     "import { validateToolRegistry } from './server/workflowEngine.ts'; const errs = validateToolRegistry({ 'workspace.preview_bad': { readOnly: false, permission: 'write', timeoutMs: 5000, idempotencyClass: 'ledger_required', approvalRequired: true } }); assert.ok(errs.some((e) => e.includes('PREVIEW_MUST_BE_READ_ONLY'))); return { errs };"),
    ("m60_wf_ex_03", "hard", "Verify validateToolRegistry catches write tool with approvalRequired=false.", "Returns error containing APPROVAL_MISMATCH.",
     "import { validateToolRegistry } from './server/workflowEngine.ts'; const errs = validateToolRegistry({ 'workspace.custom_write': { readOnly: false, permission: 'write', timeoutMs: 5000, idempotencyClass: 'ledger_required', approvalRequired: false } }); assert.ok(errs.some((e) => e.includes('APPROVAL_MISMATCH'))); return { errs };"),
    ("m60_wf_ex_04", "hard", "Verify validateToolRegistry catches timeout below 1000ms.", "Returns error containing TIMEOUT_INVALID.",
     "import { validateToolRegistry } from './server/workflowEngine.ts'; const errs = validateToolRegistry({ 'workspace.fast_read': { readOnly: true, permission: 'read', timeoutMs: 500, idempotencyClass: 'safe_replay', approvalRequired: false } }); assert.ok(errs.some((e) => e.includes('TIMEOUT_INVALID'))); return { errs };"),
    ("m60_wf_ex_05", "hard", "Verify validateToolRegistry catches idempotencyClass mismatch on read tool.", "Returns error containing IDEMPOTENCY_MISMATCH.",
     "import { validateToolRegistry } from './server/workflowEngine.ts'; const errs = validateToolRegistry({ 'workspace.bad_idem': { readOnly: true, permission: 'read', timeoutMs: 5000, idempotencyClass: 'ledger_required', approvalRequired: false } }); assert.ok(errs.some((e) => e.includes('IDEMPOTENCY_MISMATCH'))); return { errs };"),
    ("m60_wf_ex_06", "medium", "Verify getToolContract returns null for unregistered tool names.", "Returns null.",
     "import { getToolContract } from './server/workflowEngine.ts'; assert.equal(getToolContract('workspace.does_not_exist'), null); return { ok: true };"),
    ("m60_wf_ex_07", "hard", "Verify approvalDependencyKeys handles cycles in dependsOn without infinite looping.", "Terminates and returns visited dependency keys.",
     "import { approvalDependencyKeys } from './server/workflowEngine.ts'; const s = approvalDependencyKeys([{ key: 'a', kind: 'tool', state: 'pending', dependsOn: ['b'] }, { key: 'b', kind: 'tool', state: 'pending', dependsOn: ['a'] }], 'a'); assert.ok(s.has('b')); return { size: s.size };"),
    ("m60_wf_ex_08", "hard", "Verify hasApprovedApprovalDependency rejects succeeded approval lacking approvedBy.", "Returns false when approvedBy is null/empty.",
     "import { hasApprovedApprovalDependency } from './server/workflowEngine.ts'; const ok = hasApprovedApprovalDependency([{ key: 'ap', kind: 'approval', state: 'succeeded', approvedBy: '' }, { key: 'wr', kind: 'tool', state: 'pending', dependsOn: ['ap'] }], 'wr'); assert.equal(ok, false); return { ok };"),
    ("m60_wf_ex_09", "expert", "Verify withToolTimeout resolves fast promises and rejects stalled promises with TOOL_TIMEOUT.", "Fast resolves 'done'; slow rejects with TOOL_TIMEOUT:workspace.list_files.",
     "import { withToolTimeout } from './server/workflowEngine.ts'; const fast = await withToolTimeout(Promise.resolve('done'), 500, 'workspace.list_files'); assert.equal(fast, 'done'); let slowTimer: ReturnType<typeof setTimeout> | undefined; const slow = new Promise((res) => { slowTimer = setTimeout(() => res('late'), 500); }); let errMsg = ''; try { await withToolTimeout(slow, 25, 'workspace.list_files'); } catch (e) { errMsg = e instanceof Error ? e.message : String(e); } finally { if (slowTimer) clearTimeout(slowTimer); } assert.equal(errMsg, 'TOOL_TIMEOUT:workspace.list_files'); return { fast, errMsg };"),
    ("m60_wf_ex_10", "expert", "Verify createOrchestrationPlan never pre-grants approval or executionAllowed on repair_project.", "approved=false, executionAllowed=false, hasCycle=false, approvalCoverageErrors=[].",
     "import { createOrchestrationPlan } from './server/agentOrchestrator.ts'; const p = createOrchestrationPlan('repair_project', {}, 'owner-1', 'proj-1'); assert.equal(p.approved, false); assert.equal(p.executionAllowed, false); assert.equal(p.hasCycle, false); assert.deepEqual(p.approvalCoverageErrors, []); return { steps: p.steps.length, waves: p.executionWaves.length };"),
]

WF_ENGINE_TASKS_M60: list[dict[str, Any]] = []

for i, (tpl, diff, inp_js, prob) in enumerate(_TEMPLATES):
    WF_ENGINE_TASKS_M60.append({
        "task_id": f"m60_wf_tpl_{i+1:02d}",
        "group_id": f"m60_tpl_{tpl}",
        "task_type": "tool_use_planning",
        "category": "workflow_orchestration" if i % 2 == 0 else "approval_and_authorization",
        "difficulty": diff,
        "source": "zyrquen_workflow_engine_live_m60",
        "repo_file": "server/workflowEngine.ts",
        "problem": prob,
        "expected_behavior": f"planWorkflow('{tpl}', {inp_js}) returns a non-empty acyclic DAG with zero validatePlannedApprovalCoverage errors.",
        "target": f"Generate acyclic DAG for template '{tpl}' where every approvalRequired tool step transitively depends on an approval node and passes validatePlannedApprovalCoverage().",
        "tsx_body": (
            f"import {{ planWorkflow, validatePlannedApprovalCoverage }} from './server/workflowEngine.ts'; "
            f"import {{ computeExecutionWaves }} from './server/agentOrchestrator.ts'; "
            f"const steps = planWorkflow('{tpl}', {inp_js}); "
            f"assert.ok(steps.length > 0, 'empty steps for {tpl}'); "
            f"const cov = validatePlannedApprovalCoverage(steps); "
            f"assert.deepEqual(cov, [], 'approval coverage failed for {tpl}'); "
            f"const waves = computeExecutionWaves(steps); "
            f"assert.equal(waves.hasCycle, false, 'cycle in {tpl}'); "
            f"return {{ template: '{tpl}', steps: steps.length, waves: waves.waves.length, coverageErrors: cov.length }};"
        ),
        "tags": ["m60", "workflow_engine", "template", tpl, f"diff:{diff}"],
        "is_replay_candidate": (i % 5 == 0),
    })

for i, (tid, diff, goal, inp_js, exp_tpl, exp_reason) in enumerate(_ROUTES):
    WF_ENGINE_TASKS_M60.append({
        "task_id": tid,
        "group_id": f"m60_route_{i+1:02d}",
        "task_type": "tool_use_planning",
        "category": "tool_selection_registry",
        "difficulty": diff,
        "source": "zyrquen_workflow_engine_live_m60",
        "repo_file": "server/workflowEngine.ts",
        "problem": f"Route goal '{goal}' with input {inp_js} using routeGoal().",
        "expected_behavior": f"Returns template={exp_tpl!r} and reason={exp_reason!r}.",
        "target": f"routeGoal returns {{ template: {exp_tpl!r}, reason: {exp_reason!r} }}.",
        "tsx_body": (
            f"import {{ routeGoal }} from './server/workflowEngine.ts'; "
            f"const r = routeGoal({goal!r}, {inp_js}); "
            f"assert.equal(r.template, {'null' if exp_tpl is None else repr(exp_tpl)}); "
            f"assert.equal(r.reason, {exp_reason!r}); "
            f"return r;"
        ),
        "tags": ["m60", "workflow_engine", "route_goal", f"diff:{diff}"],
        "is_replay_candidate": (i % 5 == 0),
    })

for i, (tid, diff, prob, tgt, body) in enumerate(_VALIDATION_CASES):
    WF_ENGINE_TASKS_M60.append({
        "task_id": tid,
        "group_id": f"m60_val_{i+1:02d}",
        "task_type": "test_failure_diagnosis",
        "category": "error_handling_edge_cases",
        "difficulty": diff,
        "source": "zyrquen_workflow_engine_live_m60",
        "repo_file": "server/workflowEngine.ts",
        "problem": prob,
        "expected_behavior": tgt,
        "target": tgt,
        "tsx_body": body,
        "tags": ["m60", "workflow_engine", "validation", f"diff:{diff}"],
        "is_replay_candidate": (i % 5 == 0),
    })

for i, (tid, diff, prob, tgt, body) in enumerate(_COND_CASES):
    WF_ENGINE_TASKS_M60.append({
        "task_id": tid,
        "group_id": f"m60_cnd_{i+1:02d}",
        "task_type": "verification_recovery",
        "category": "workflow_orchestration",
        "difficulty": diff,
        "source": "zyrquen_workflow_engine_live_m60",
        "repo_file": "server/workflowEngine.ts",
        "problem": prob,
        "expected_behavior": tgt,
        "target": tgt,
        "tsx_body": body,
        "tags": ["m60", "workflow_engine", "condition", f"diff:{diff}"],
        "is_replay_candidate": (i % 5 == 0),
    })

for i, (tid, diff, prob, tgt, body) in enumerate(_EXTRA_WF):
    WF_ENGINE_TASKS_M60.append({
        "task_id": tid,
        "group_id": f"m60_wfx_{i+1:02d}",
        "task_type": "verification_recovery",
        "category": "approval_and_authorization",
        "difficulty": diff,
        "source": "zyrquen_workflow_engine_live_m60",
        "repo_file": "server/workflowEngine.ts",
        "problem": prob,
        "expected_behavior": tgt,
        "target": tgt,
        "tsx_body": body,
        "tags": ["m60", "workflow_engine", "contract", f"diff:{diff}"],
        "is_replay_candidate": (i % 4 == 0),
    })
