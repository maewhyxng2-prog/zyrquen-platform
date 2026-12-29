import assert from 'node:assert/strict';
import test from 'node:test';
import { deriveRunState, planWorkflow, readyStepKeys, TOOL_REGISTRY, planAgentGoal, extractAgentInput, validateAgentInputShape, validateAgentStepShape } from './workflowEngine.ts';

test('inspect planner chains analyze after list', () => {
  const steps = planWorkflow('inspect_project');
  assert.deepEqual(steps.map((s) => s.key), ['list_files', 'analyze_files']);
  assert.deepEqual(steps[1].dependsOn, ['list_files']);
  assert.equal(TOOL_REGISTRY[steps[0].toolName!].readOnly, true);
});

test('write planner puts approval before write tool', () => {
  const steps = planWorkflow('create_workspace_file', { name: 'README.md', content: 'x' });
  assert.deepEqual(steps.map((s) => s.key), ['list_files', 'approval', 'write_file']);
  assert.equal(steps[1].kind, 'approval');
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.write_file'].readOnly, false);
});

test('unknown template is rejected, not improvised', () => {
  assert.throws(() => planWorkflow('build_anything'), /UNSUPPORTED_WORKFLOW_TEMPLATE/);
});

test('ready steps respect dependencies and run state derives from steps', () => {
  const steps = [
    { key: 'a', state: 'succeeded' as const, dependsOn: [] },
    { key: 'b', state: 'pending' as const, dependsOn: ['a'] },
    { key: 'c', state: 'pending' as const, dependsOn: ['b'] },
  ];
  assert.deepEqual(readyStepKeys(steps), ['b']);
  assert.equal(deriveRunState(steps), 'queued');
  assert.equal(deriveRunState([{ key: 'a', state: 'waiting_approval', dependsOn: [] }]), 'waiting_approval');
  assert.equal(deriveRunState([{ key: 'a', state: 'succeeded', dependsOn: [] }]), 'succeeded');
});

test('search planner is read-only and patch planner gates behind approval', () => {
  const search = planWorkflow('search_project', { query: 'TODO' });
  assert.deepEqual(search.map((s) => s.key), ['list_files', 'search_files']);
  assert.equal(TOOL_REGISTRY['workspace.search_files'].readOnly, true);
  const patch = planWorkflow('patch_workspace_file', { fileId: 'f1', find: 'a', replace: 'b' });
  assert.deepEqual(patch.map((s) => s.key), ['read_file', 'approval', 'patch_file']);
  assert.deepEqual(patch[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.patch_file'].readOnly, false);
});

test('scaffold gates batch write and validate stays read-only', () => {
  const scaffold = planWorkflow('scaffold_workspace_files', {
    files: [{ fileId: 'a', name: 'a.md', content: 'x' }],
  });
  assert.deepEqual(scaffold.map((s) => s.key), ['list_files', 'approval', 'write_files']);
  assert.deepEqual(scaffold[2].dependsOn, ['approval']);
  const validate = planWorkflow('validate_project');
  assert.deepEqual(validate.map((s) => s.key), ['list_files', 'validate_files']);
  assert.equal(TOOL_REGISTRY['workspace.validate_files'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.write_files'].readOnly, false);
});

test('static site builder plans approval write then validate with escaping', () => {
  const steps = planWorkflow('build_static_site', {
    title: '<Proof & Co>', heading: 'Hello <script>', body: 'Body', filePrefix: 'proof-site',
  });
  assert.deepEqual(steps.map((s) => s.key),
    ['list_files', 'approval', 'write_files', 'validate_files']);
  assert.deepEqual(steps[3].dependsOn, ['write_files']);
  const files = (steps[2].input as { files: { fileId: string; content: string }[] }).files;
  assert.equal(files[0].fileId, 'proof-site-index');
  assert.match(files[0].content, /&lt;Proof &amp; Co&gt;/);
  assert.doesNotMatch(files[0].content, /<script>/);
});

test('goal router maps Thai and English goals without inventing missing input', async () => {
  const { routeGoal } = await import('./workflowEngine.ts');
  assert.equal(routeGoal('สร้างเว็บไซต์ร้านกาแฟ').template, 'build_static_site');
  assert.equal(routeGoal('ตรวจโปรเจกต์ให้หน่อย').template, 'validate_project');
  assert.equal(routeGoal('search TODO', { query: 'TODO' }).template, 'search_project');
  assert.equal(routeGoal('ค้นหาให้หน่อย').template, null);
  assert.equal(routeGoal('ค้นหาให้หน่อย').reason, 'SEARCH_QUERY_MISSING');
  assert.equal(routeGoal('ดูโปรเจกต์นี้').template, 'inspect_project');
});

test('condition-skipped steps do not cancel a succeeded run', () => {
  assert.equal(deriveRunState([
    { key: 'a', state: 'succeeded', dependsOn: [] },
    { key: 'b', state: 'skipped', dependsOn: ['a'] },
  ]), 'succeeded');
  assert.equal(deriveRunState([
    { key: 'a', state: 'skipped', dependsOn: [] },
    { key: 'b', state: 'skipped', dependsOn: ['a'] },
  ]), 'cancelled');
});

test('rollback planner gates restore behind approval', () => {
  const steps = planWorkflow('rollback_workspace_file', { fileId: 'f1' });
  assert.deepEqual(steps.map((s) => s.key), ['read_file', 'approval', 'rollback_file']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.rollback_file'].readOnly, false);
});

test('delete and restore planners gate writes behind approval', () => {
  const del = planWorkflow('delete_workspace_file', { fileId: 'f1' });
  assert.deepEqual(del.map((s) => s.key), ['read_file', 'approval', 'delete_file']);
  assert.deepEqual(del[2].dependsOn, ['approval']);
  const restore = planWorkflow('restore_workspace_file', { fileId: 'f1' });
  assert.deepEqual(restore.map((s) => s.key), ['approval', 'restore_file']);
  assert.deepEqual(restore[1].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.delete_file'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.restore_file'].readOnly, false);
});

test('rename planner gates rename behind approval', () => {
  const steps = planWorkflow('rename_workspace_file', { fileId: 'f1', newName: 'NEW.md' });
  assert.deepEqual(steps.map((s) => s.key), ['read_file', 'approval', 'rename_file']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.rename_file'].readOnly, false);
});

test('project replace planner previews before approval', () => {
  const steps = planWorkflow('replace_in_project', { find: 'old', replace: 'new' });
  assert.deepEqual(steps.map((s) => s.key),
    ['preview_replace', 'approval', 'replace_in_project']);
  assert.deepEqual(steps[1].dependsOn, ['preview_replace']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_replace'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.replace_in_project'].readOnly, false);
});

test('copy planner gates copy behind approval', () => {
  const steps = planWorkflow('copy_workspace_file', { fileId: 'f1', newFileId: 'f2' });
  assert.deepEqual(steps.map((s) => s.key), ['read_file', 'approval', 'copy_file']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.copy_file'].readOnly, false);
});

test('move planner gates move behind approval', () => {
  const steps = planWorkflow('move_workspace_file',
    { fileId: 'f1', targetProjectId: 'p2' });
  assert.deepEqual(steps.map((s) => s.key), ['read_file', 'approval', 'move_file']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.move_file'].readOnly, false);
});

test('batch create planner previews before approval', () => {
  const steps = planWorkflow('create_files_batch',
    { files: [{ fileId: 'f1', name: 'A.md', content: 'a' }] });
  assert.deepEqual(steps.map((s) => s.key),
    ['preview_create_batch', 'approval', 'create_files_batch']);
  assert.deepEqual(steps[1].dependsOn, ['preview_create_batch']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_create_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.create_files_batch'].readOnly, false);
});

test('batch delete planner previews before approval', () => {
  const steps = planWorkflow('delete_files_batch', { fileIds: ['f1', 'f2'] });
  assert.deepEqual(steps.map((s) => s.key),
    ['preview_delete_batch', 'approval', 'delete_files_batch']);
  assert.deepEqual(steps[1].dependsOn, ['preview_delete_batch']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_delete_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.delete_files_batch'].readOnly, false);
});

test('snapshot planners are read-only single steps', () => {
  const snapshot = planWorkflow('snapshot_project', {});
  assert.deepEqual(snapshot.map((s) => s.key), ['snapshot_project']);
  const verify = planWorkflow('verify_project_snapshot', { manifest: [] });
  assert.deepEqual(verify.map((s) => s.key), ['verify_snapshot']);
  assert.equal(TOOL_REGISTRY['workspace.snapshot_project'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.verify_snapshot'].readOnly, true);
});

test('clone planner previews before approval', () => {
  const steps = planWorkflow('clone_project', { targetProjectId: 'p2' });
  assert.deepEqual(steps.map((s) => s.key),
    ['preview_clone_project', 'approval', 'clone_project']);
  assert.deepEqual(steps[1].dependsOn, ['preview_clone_project']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_clone_project'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.clone_project'].readOnly, false);
});

test('batch patch planner previews before approval', () => {
  const steps = planWorkflow('patch_files_batch',
    { patches: [{ fileId: 'f1', find: 'old', replace: 'new' }] });
  assert.deepEqual(steps.map((s) => s.key),
    ['preview_patch_batch', 'approval', 'patch_files_batch']);
  assert.deepEqual(steps[1].dependsOn, ['preview_patch_batch']);
  assert.deepEqual(steps[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_patch_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.patch_files_batch'].readOnly, false);
});

test('bundle planners gate import behind approval', () => {
  const exported = planWorkflow('export_project_bundle', {});
  assert.deepEqual(exported.map((s) => s.key), ['export_bundle']);
  const imported = planWorkflow('import_project_bundle', { bundle: { version: 1, files: [] } });
  assert.deepEqual(imported.map((s) => s.key),
    ['preview_import_bundle', 'approval', 'import_bundle']);
  assert.deepEqual(imported[1].dependsOn, ['preview_import_bundle']);
  assert.deepEqual(imported[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.export_bundle'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.preview_import_bundle'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.import_bundle'].readOnly, false);
});

test('lifecycle and bundle restore planners gate writes behind approval', () => {
  const archive = planWorkflow('archive_project', { targetStatus: 'active' });
  assert.deepEqual(archive.map((s) => s.key),
    ['preview_project_status', 'approval', 'set_project_status']);
  assert.equal(archive[0].input.targetStatus, 'archived');
  assert.equal(archive[2].input.targetStatus, 'archived');
  const restoreProject = planWorkflow('restore_project', {});
  assert.equal(restoreProject[0].input.targetStatus, 'active');
  const metadata = planWorkflow('update_project_metadata', { name: 'New name' });
  assert.deepEqual(metadata.map((s) => s.key),
    ['preview_update_project_metadata', 'approval', 'update_project_metadata']);
  assert.deepEqual(planWorkflow('project_analytics', {}).map((s) => s.key),
    ['project_analytics']);
  assert.deepEqual(planWorkflow('verify_project_integrity', {}).map((s) => s.key),
    ['verify_project_integrity']);
  assert.deepEqual(planWorkflow('diff_project_bundle', {}).map((s) => s.key),
    ['diff_project_bundle']);
  const restore = planWorkflow('restore_project_bundle', { bundle: { version: 1, files: [] } });
  assert.deepEqual(restore.map((s) => s.key),
    ['preview_restore_bundle', 'approval', 'restore_bundle']);
  assert.deepEqual(restore[1].dependsOn, ['preview_restore_bundle']);
  assert.deepEqual(restore[2].dependsOn, ['approval']);
  assert.equal(TOOL_REGISTRY['workspace.preview_project_status'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.set_project_status'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.project_analytics'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.verify_project_integrity'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.diff_project_bundle'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.preview_restore_bundle'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.restore_bundle'].readOnly, false);
});

test('line editing planners gate writes behind approval', () => {
  const append = planWorkflow('append_file_content', { fileId: 'f1', content: 'x' });
  assert.deepEqual(append.map((s) => s.key),
    ['preview_append_file', 'approval', 'append_file']);
  assert.deepEqual(append[1].dependsOn, ['preview_append_file']);
  assert.deepEqual(append[2].dependsOn, ['approval']);
  assert.deepEqual(planWorkflow('prepend_file_content', { fileId: 'f1' }).map((s) => s.key),
    ['preview_prepend_file', 'approval', 'prepend_file']);
  assert.deepEqual(planWorkflow('insert_file_lines', { fileId: 'f1' }).map((s) => s.key),
    ['preview_insert_lines', 'approval', 'insert_lines']);
  assert.deepEqual(planWorkflow('replace_file_lines', { fileId: 'f1' }).map((s) => s.key),
    ['preview_replace_lines', 'approval', 'replace_lines']);
  assert.deepEqual(planWorkflow('delete_file_lines', { fileId: 'f1' }).map((s) => s.key),
    ['preview_delete_lines', 'approval', 'delete_lines']);
  assert.deepEqual(planWorkflow('duplicate_file', { fileId: 'f1' }).map((s) => s.key),
    ['preview_duplicate_file', 'approval', 'duplicate_file']);
  assert.equal(TOOL_REGISTRY['workspace.preview_append_file'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.append_file'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_insert_lines'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.insert_lines'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_duplicate_file'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.duplicate_file'].readOnly, false);
});

test('project batch planners gate writes behind approval', () => {
  const update = planWorkflow('update_files_batch', { files: [] });
  assert.deepEqual(update.map((s) => s.key),
    ['preview_update_files_batch', 'approval', 'update_files_batch']);
  assert.deepEqual(update[1].dependsOn, ['preview_update_files_batch']);
  assert.deepEqual(update[2].dependsOn, ['approval']);
  assert.deepEqual(planWorkflow('rename_files_batch', { renames: [] }).map((s) => s.key),
    ['preview_rename_files_batch', 'approval', 'rename_files_batch']);
  assert.equal(TOOL_REGISTRY['workspace.preview_update_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.update_files_batch'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_rename_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.rename_files_batch'].readOnly, false);
});

test('action plan planner previews all actions before one approval', () => {
  const plan = planWorkflow('execute_action_plan', { actions: [
    { operation: 'append_file', input: { fileId: 'f1', content: 'x' } },
    { operation: 'duplicate_file',
      input: { fileId: 'f2', newFileId: 'f3', newName: 'copy.md' } },
    { operation: 'rename_files_batch',
      input: { renames: [{ fileId: 'f4', newName: 'new.md' }] } },
  ] });
  assert.deepEqual(plan.map((s) => s.key),
    ['preview_1', 'preview_2', 'preview_3', 'approval', 'apply_1', 'apply_2', 'apply_3']);
  assert.deepEqual(plan[3].dependsOn, ['preview_1', 'preview_2', 'preview_3']);
  assert.deepEqual(plan[4].dependsOn, ['approval']);
  assert.deepEqual(plan[5].dependsOn, ['apply_1']);
  assert.deepEqual(plan[6].dependsOn, ['apply_2']);
  assert.equal(plan[0].toolName, 'workspace.preview_append_file');
  assert.equal(plan[4].toolName, 'workspace.append_file');
  assert.equal(plan[1].toolName, 'workspace.preview_duplicate_file');
  assert.equal(plan[5].toolName, 'workspace.duplicate_file');
  assert.throws(() => planWorkflow('execute_action_plan', { actions: [] }),
    /INVALID_ACTION_PLAN/);
  assert.throws(() => planWorkflow('execute_action_plan', { actions: [
    { operation: 'run_shell', input: {} },
  ] }), /INVALID_ACTION_PLAN/);
  assert.throws(() => planWorkflow('execute_action_plan', { actions: [
    { operation: 'append_file', input: 'not-an-object' },
  ] }), /INVALID_ACTION_PLAN/);
});

test('file batch planners gate writes behind approval', () => {
  assert.deepEqual(planWorkflow('copy_files_batch', { copies: [] }).map((s) => s.key),
    ['preview_copy_files_batch', 'approval', 'copy_files_batch']);
  assert.deepEqual(planWorkflow('append_files_batch', { fileIds: [] }).map((s) => s.key),
    ['preview_append_files_batch', 'approval', 'append_files_batch']);
  assert.deepEqual(planWorkflow('prepend_files_batch', { fileIds: [] }).map((s) => s.key),
    ['preview_prepend_files_batch', 'approval', 'prepend_files_batch']);
  assert.equal(TOOL_REGISTRY['workspace.preview_copy_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.copy_files_batch'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_append_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.append_files_batch'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_prepend_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.prepend_files_batch'].readOnly, false);
  const plan = planWorkflow('execute_action_plan', { actions: [
    { operation: 'copy_files_batch', input: { copies: [] } },
    { operation: 'append_files_batch', input: { fileIds: [], content: 'x' } },
  ] });
  assert.equal(plan[0].toolName, 'workspace.preview_copy_files_batch');
  assert.equal(plan[3].toolName, 'workspace.copy_files_batch');
  assert.equal(plan[1].toolName, 'workspace.preview_append_files_batch');
  assert.equal(plan[4].toolName, 'workspace.append_files_batch');
});

test('cross-project batch planners gate writes behind approval', () => {
  assert.deepEqual(planWorkflow('move_files_batch', { moves: [] }).map((s) => s.key),
    ['preview_move_files_batch', 'approval', 'move_files_batch']);
  assert.deepEqual(planWorkflow('copy_files_to_project', { copies: [] }).map((s) => s.key),
    ['preview_copy_files_to_project', 'approval', 'copy_files_to_project']);
  assert.deepEqual(planWorkflow('replace_text_batch', { replacements: [] }).map((s) => s.key),
    ['preview_replace_text_batch', 'approval', 'replace_text_batch']);
  assert.equal(TOOL_REGISTRY['workspace.preview_move_files_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.move_files_batch'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_copy_files_to_project'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.copy_files_to_project'].readOnly, false);
  assert.equal(TOOL_REGISTRY['workspace.preview_replace_text_batch'].readOnly, true);
  assert.equal(TOOL_REGISTRY['workspace.replace_text_batch'].readOnly, false);
  const plan = planWorkflow('execute_action_plan', { actions: [
    { operation: 'replace_text_batch', input: { replacements: [] } },
    { operation: 'move_files_batch', input: { moves: [] } },
    { operation: 'copy_files_to_project', input: { copies: [] } },
  ] });
  assert.equal(plan[0].toolName, 'workspace.preview_replace_text_batch');
  assert.equal(plan[4].toolName, 'workspace.replace_text_batch');
  assert.equal(plan[1].toolName, 'workspace.preview_move_files_batch');
  assert.equal(plan[5].toolName, 'workspace.move_files_batch');
  assert.equal(plan[2].toolName, 'workspace.preview_copy_files_to_project');
  assert.equal(plan[6].toolName, 'workspace.copy_files_to_project');
});

test('agent segment inputs stay isolated and batch files normalize', () => {
  const route = planAgentGoal(
    'แทรกบรรทัดไฟล์ p12.txt ที่บรรทัด 2 เนื้อหา "INSERTED" แล้วเติมท้ายหลายไฟล์ เนื้อหา "BATCHED"',
    { agentStepInputs: [{ fileId: 'f1' },
      { files: [{ fileId: 'f1' }, { fileId: 'f2' }] }] });
  assert.equal(route?.template, 'agent_task');
  const stepInputs = (route as any).input.agentStepInputs;
  assert.deepEqual(stepInputs[1].fileIds, ['f1', 'f2']);
  assert.equal(stepInputs[0].files, undefined);
  const steps = planWorkflow('agent_task',
    { ...(route as any).input, atLine: 2, files: [{ fileId: 'f1' }] });
  const s1 = steps.find((x) => x.key.startsWith('s1_'));
  const s2 = steps.find((x) => x.key.startsWith('s2_'));
  assert.equal((s1?.input as any).files, undefined);
  assert.equal((s2?.input as any).atLine, undefined);
});

test('unquoted content and extra segment separators plan as agent task', () => {
  const route = planAgentGoal(
    'แทรกบรรทัดไฟล์ p12.txt ที่บรรทัด 2 เนื้อหา INSERTED ต่อด้วยลบหลายไฟล์',
    { agentStepInputs: [{ fileId: 'f1' },
      { files: [{ fileId: 'f2' }] }] });
  assert.equal(route?.template, 'agent_task');
  const stepInputs = (route as any).input.agentStepInputs;
  assert.equal(stepInputs[0].content, 'INSERTED');
  assert.deepEqual(stepInputs[1].fileIds, ['f2']);
  const route2 = planAgentGoal(
    'แทรกบรรทัดไฟล์ p12.txt ที่บรรทัด 2 เนื้อหา INSERTED จากนั้นก็ลบหลายไฟล์',
    { agentStepInputs: [{ fileId: 'f1' }, { fileIds: ['f2'] }] });
  assert.equal(route2?.template, 'agent_task');
});

test('batch source names extract from goal text', () => {
  const input = extractAgentInput(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt เนื้อหา BATCHED', {});
  assert.deepEqual(input.sourceNames, ['p12.txt', 'p12b.txt']);
  assert.equal(input.content, 'BATCHED');
  const single = extractAgentInput(
    'แทรกบรรทัดไฟล์ p12.txt ที่บรรทัด 2 เนื้อหา INSERTED', {});
  assert.equal(single.sourceNames, undefined);
});

test('single batch goal routes as agent task', () => {
  const route = planAgentGoal(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt เนื้อหา BATCHED',
    { agentStepInputs: [{ files: [{ fileId: 'f1' }, { fileId: 'f2' }],
      fileIds: ['f1', 'f2'] }] });
  assert.equal(route?.template, 'agent_task');
  const stepInputs = (route as any).input.agentStepInputs;
  assert.deepEqual(stepInputs[0].fileIds, ['f1', 'f2']);
  assert.equal(stepInputs[0].content, 'BATCHED');
  const missing = planAgentGoal(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt เนื้อหา BATCHED', {});
  assert.equal(missing?.template, null);
  assert.equal((missing as any).input.agentMissing[0].template,
    'append_files_batch');
});

test('batch source names cover single and dotted names', () => {
  const single = extractAgentInput(
    'เติมท้ายหลายไฟล์ p12.txt เนื้อหา BATCHED', {});
  assert.deepEqual(single.sourceNames, ['p12.txt']);
  const dotted = extractAgentInput(
    'เติมท้ายหลายไฟล์ my.file.txt notes-2.md เนื้อหา BATCHED', {});
  assert.deepEqual(dotted.sourceNames, ['my.file.txt', 'notes-2.md']);
  const prepend = planAgentGoal(
    'เติมหัวหลายไฟล์ p12.txt p12b.txt เนื้อหา HEAD',
    { agentStepInputs: [{ files: [{ fileId: 'f1' }, { fileId: 'f2' }] }] });
  assert.equal(prepend?.template, 'agent_task');
  assert.deepEqual((prepend as any).input.agentStepInputs[0].fileIds,
    ['f1', 'f2']);
  assert.equal((prepend as any).input.agentStepInputs[0].content, 'HEAD');
  const del = planAgentGoal(
    'ลบหลายไฟล์ p12.txt p12b.txt',
    { agentStepInputs: [{ fileIds: ['f1', 'f2'] }] });
  assert.equal(del?.template, 'agent_task');
  assert.deepEqual((del as any).input.agentStepInputs[0].fileIds,
    ['f1', 'f2']);
});

test('batch source names dedupe and ignore quoted content', () => {
  const input = extractAgentInput(
    'เติมท้ายหลายไฟล์ p12.txt p12.txt p12b.txt เนื้อหา "see notes.md"', {});
  assert.deepEqual(input.sourceNames, ['p12.txt', 'p12b.txt']);
  assert.equal(input.content, 'see notes.md');
  const missing = planAgentGoal(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt',
    { agentStepInputs: [{ files: [{ fileId: 'f1' }, { fileId: 'f2' }] }] });
  assert.equal(missing?.template, null);
  assert.ok((missing as any).input.agentMissing[0].fields.includes('content'));
});

test('batch names ignore unquoted content and ids dedupe', () => {
  const input = extractAgentInput(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt เนื้อหา notes.md', {});
  assert.deepEqual(input.sourceNames, ['p12.txt', 'p12b.txt']);
  assert.equal(input.content, 'notes.md');
  const append = planAgentGoal(
    'เติมท้ายหลายไฟล์ p12.txt p12b.txt เนื้อหา BATCHED',
    { agentStepInputs: [{ files: [{ fileId: 'f1' }, { fileId: 'f1' },
      { fileId: 'f2' }] }] });
  assert.deepEqual((append as any).input.agentStepInputs[0].fileIds,
    ['f1', 'f2']);
  const del = planAgentGoal(
    'ลบหลายไฟล์ p12.txt p12b.txt',
    { agentStepInputs: [{ fileIds: ['f1', 'f1', 'f2'] }] });
  assert.deepEqual((del as any).input.agentStepInputs[0].files,
    [{ fileId: 'f1' }, { fileId: 'f2' }]);
});


test('agent input shape rejects non-array step inputs', () => {
  assert.equal(validateAgentInputShape({ agentStepInputs: 'bad' })?.invalidCode,
    'AGENT_STEP_INPUTS_INVALID');
  assert.equal(validateAgentInputShape({ agentStepInputs: [123] })?.invalidCode,
    'AGENT_STEP_INPUTS_INVALID');
});

test('agent input shape rejects too many step inputs', () => {
  const input = { agentStepInputs: Array.from({ length: 9 }, () => ({})) };
  assert.equal(validateAgentInputShape(input)?.invalidCode,
    'AGENT_STEP_INPUTS_TOO_MANY');
});

test('top-level source names validation covers duplicate invalid empty limit', () => {
  assert.equal(validateAgentInputShape(
    { sourceNames: ['a.txt', 'a.txt'] })?.invalidCode,
    'AGENT_BATCH_DUPLICATE_NAME');
  assert.equal(validateAgentInputShape(
    { sourceNames: [123] })?.invalidCode, 'AGENT_BATCH_INVALID_NAME');
  assert.equal(validateAgentInputShape(
    { sourceNames: [] })?.invalidCode, 'AGENT_BATCH_EMPTY');
  assert.equal(validateAgentInputShape({ sourceNames:
    Array.from({ length: 51 }, (_, i) => 'f' + i + '.txt') })?.invalidCode,
    'AGENT_BATCH_LIMIT_EXCEEDED');
});

test('step source names validation covers non-array empty invalid duplicate limit', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape({ sourceNames: 'a.txt' }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_NAME');
  assert.equal(validateAgentStepShape({ sourceNames: [] }, t)?.invalidCode,
    'AGENT_BATCH_EMPTY');
  assert.equal(validateAgentStepShape(
    { sourceNames: ['a.txt', 123] }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_NAME');
  assert.equal(validateAgentStepShape(
    { sourceNames: ['a.txt', 'a.txt'] }, t)?.invalidCode,
    'AGENT_BATCH_DUPLICATE_NAME');
  assert.equal(validateAgentStepShape({ sourceNames:
    Array.from({ length: 51 }, (_, i) => 'f' + i + '.txt') }, t)?.invalidCode,
    'AGENT_BATCH_LIMIT_EXCEEDED');
});

test('step files validation rejects empty and invalid entries', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape({ files: [] }, t)?.invalidCode,
    'AGENT_BATCH_EMPTY');
  assert.equal(validateAgentStepShape({ files: [123, {}] }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ files: [{ fileId: 'f1' },
    { sourceName: 'a.txt' }, { name: 'new.txt', content: 'x' }] },
    'create_files_batch'), null);
});

test('step fileIds validation rejects empty and invalid ids', () => {
  const t = 'delete_files_batch';
  assert.equal(validateAgentStepShape({ fileIds: [] }, t)?.invalidCode,
    'AGENT_BATCH_EMPTY');
  assert.equal(validateAgentStepShape(
    { fileIds: ['bad id!', 123] }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE_ID');
  assert.equal(validateAgentStepShape({ fileIds: ['f1', 'file-2'] }, t), null);
});

test('step patches validation rejects empty invalid and too many', () => {
  const t = 'patch_files_batch';
  assert.equal(validateAgentStepShape({ patches: [] }, t)?.invalidCode,
    'AGENT_PATCHES_INVALID');
  assert.equal(validateAgentStepShape({ patches:
    [{ fileId: 'bad id!', find: 'x', replace: 'y' }] }, t)?.invalidCode,
    'AGENT_PATCHES_INVALID');
  assert.equal(validateAgentStepShape({ patches: Array.from(
    { length: 51 }, () => ({ fileId: 'f1', find: 'x', replace: 'y' })) },
    t)?.invalidCode, 'AGENT_PATCHES_INVALID');
  assert.equal(validateAgentStepShape({ patches:
    [{ fileId: 'f1', find: 'x', replace: 'y' }] }, t), null);
});

test('append content validation enforces type empty and limit', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape({ content: 123 }, t)?.invalidCode,
    'AGENT_CONTENT_INVALID');
  assert.equal(validateAgentStepShape({ content: '' }, t)?.invalidCode,
    'AGENT_CONTENT_EMPTY');
  assert.equal(validateAgentStepShape(
    { content: 'x'.repeat(10001) }, t)?.invalidCode,
    'AGENT_CONTENT_TOO_LARGE');
  assert.equal(validateAgentStepShape({ content: 'x'.repeat(10000) }, t), null);
});

test('step name fields reject invalid values', () => {
  const t = 'append_file_content';
  assert.deepEqual(validateAgentStepShape({ sourceName: 123 }, t),
    { invalidCode: 'AGENT_FILE_NAME_INVALID', invalidNames: ['sourceName'] });
  assert.deepEqual(validateAgentStepShape({ newName: '' }, t),
    { invalidCode: 'AGENT_FILE_NAME_INVALID', invalidNames: ['newName'] });
  assert.deepEqual(validateAgentStepShape({ name: 'x'.repeat(256) }, t),
    { invalidCode: 'AGENT_FILE_NAME_INVALID', invalidNames: ['name'] });
});

test('step id fields reject invalid values', () => {
  const t = 'append_file_content';
  assert.deepEqual(validateAgentStepShape({ fileId: 'bad id!' }, t),
    { invalidCode: 'AGENT_INVALID_ID', invalidNames: ['fileId'] });
  assert.deepEqual(validateAgentStepShape({ newFileId: 123 }, t),
    { invalidCode: 'AGENT_INVALID_ID', invalidNames: ['newFileId'] });
  assert.deepEqual(validateAgentStepShape({ targetProjectId: '' }, t),
    { invalidCode: 'AGENT_INVALID_ID', invalidNames: ['targetProjectId'] });
});

test('valid agent input and step shapes pass', () => {
  assert.equal(validateAgentInputShape(
    { sourceNames: ['a.txt'], agentStepInputs: [{}] }), null);
  assert.equal(validateAgentStepShape({ sourceNames: ['a.txt', 'b.txt'],
    files: [{ fileId: 'f1' }], fileIds: ['f1'], content: 'hello' },
    'append_files_batch'), null);
});

test('content limit only applies to append and prepend templates', () => {
  assert.equal(validateAgentStepShape(
    { name: 'big.txt', content: 'x'.repeat(20000) },
    'create_workspace_file'), null);
  assert.equal(validateAgentStepShape(
    { content: 'x'.repeat(10001) }, 'prepend_file_content')?.invalidCode,
    'AGENT_CONTENT_TOO_LARGE');
});


test('step query validation enforces limit', () => {
  const t = 'search_project';
  assert.equal(validateAgentStepShape({ query: '' }, t)?.invalidCode,
    'AGENT_QUERY_INVALID');
  assert.equal(validateAgentStepShape(
    { query: 'x'.repeat(201) }, t)?.invalidCode, 'AGENT_QUERY_INVALID');
  assert.equal(validateAgentStepShape({ query: 'TODO' }, t), null);
});

test('step find replace validation follows template limits', () => {
  assert.equal(validateAgentStepShape({ find: '' },
    'replace_in_project')?.invalidCode, 'AGENT_FIND_INVALID');
  assert.equal(validateAgentStepShape({ find: 'x'.repeat(501) },
    'replace_in_project')?.invalidCode, 'AGENT_FIND_INVALID');
  assert.equal(validateAgentStepShape({ find: 'x'.repeat(501) },
    'patch_workspace_file'), null);
  assert.equal(validateAgentStepShape({ replace: 'x'.repeat(5001) },
    'replace_in_project')?.invalidCode, 'AGENT_REPLACE_INVALID');
  assert.equal(validateAgentStepShape({ replacement: 123 },
    'replace_in_project')?.invalidCode, 'AGENT_REPLACE_INVALID');
});

test('step replacements validation rejects empty invalid and too many', () => {
  const t = 'replace_text_batch';
  assert.equal(validateAgentStepShape({ replacements: [] }, t)?.invalidCode,
    'AGENT_REPLACEMENTS_INVALID');
  assert.equal(validateAgentStepShape({ replacements:
    [{ find: '', replace: 'y' }] }, t)?.invalidCode,
    'AGENT_REPLACEMENTS_INVALID');
  assert.equal(validateAgentStepShape({ replacements: Array.from(
    { length: 101 }, () => ({ find: 'x', replace: 'y' })) },
    t)?.invalidCode, 'AGENT_REPLACEMENTS_INVALID');
  assert.equal(validateAgentStepShape({ replacements:
    [{ find: 'x', replace: 'y' }] }, t), null);
});

test('step renames validation rejects empty and invalid entries', () => {
  const t = 'rename_files_batch';
  assert.equal(validateAgentStepShape({ renames: [] }, t)?.invalidCode,
    'AGENT_RENAMES_INVALID');
  assert.equal(validateAgentStepShape({ renames:
    [{ fileId: 'bad id!', newName: 'x.txt' }] }, t)?.invalidCode,
    'AGENT_RENAMES_INVALID');
  assert.equal(validateAgentStepShape({ renames:
    [{ fileId: 'f1', newName: 'x.txt' }] }, t), null);
});

test('step copies validation rejects empty and invalid entries', () => {
  const t = 'copy_files_batch';
  assert.equal(validateAgentStepShape({ copies: [] }, t)?.invalidCode,
    'AGENT_COPIES_INVALID');
  assert.equal(validateAgentStepShape({ copies:
    [{ fileId: 'f1', newName: '' }] }, t)?.invalidCode,
    'AGENT_COPIES_INVALID');
  assert.equal(validateAgentStepShape({ copies:
    [{ fileId: 'f1', newName: 'x.txt' }] }, t), null);
});

test('step moves validation rejects empty and invalid entries', () => {
  const t = 'move_files_batch';
  assert.equal(validateAgentStepShape({ moves: [] }, t)?.invalidCode,
    'AGENT_MOVES_INVALID');
  assert.equal(validateAgentStepShape({ moves:
    [{ fileId: 'f1', toName: '' }] }, t)?.invalidCode,
    'AGENT_MOVES_INVALID');
  assert.equal(validateAgentStepShape({ moves:
    [{ fileId: 'f1', toName: 'x.txt' }] }, t), null);
});

test('project metadata validation enforces field limits', () => {
  const t = 'update_project_metadata';
  assert.deepEqual(validateAgentStepShape(
    { description: 'x'.repeat(1001) }, t),
    { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['description'] });
  assert.deepEqual(validateAgentStepShape(
    { category: 'x'.repeat(61) }, t),
    { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['category'] });
  assert.deepEqual(validateAgentStepShape(
    { name: 'x'.repeat(121) }, t),
    { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['name'] });
  assert.equal(validateAgentStepShape(
    { name: 'Project', description: 'desc', category: 'core' }, t), null);
});

test('target name and manifest validation enforces shape', () => {
  assert.equal(validateAgentStepShape(
    { targetName: 'x'.repeat(121) }, 'clone_project')?.invalidCode,
    'AGENT_TARGET_NAME_INVALID');
  assert.equal(validateAgentStepShape({ manifest: [123] },
    'verify_project_snapshot')?.invalidCode, 'AGENT_MANIFEST_INVALID');
  assert.equal(validateAgentStepShape({ manifest: Array.from(
    { length: 501 }, () => ({ fileId: 'f1', name: 'a.txt' })) },
    'verify_project_snapshot')?.invalidCode, 'AGENT_MANIFEST_INVALID');
  assert.equal(validateAgentStepShape({ manifest:
    [{ fileId: 'f1', name: 'a.txt', bytes: 3,
       sha256: 'a'.repeat(64) }] }, 'verify_project_snapshot'), null);
});


test('batch fields reject non-array values', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape({ files: 'bad' }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ fileIds: 'f1' }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE_ID');
  assert.equal(validateAgentStepShape({ patches: {} }, t)?.invalidCode,
    'AGENT_PATCHES_INVALID');
});

test('files entries validate id name and content deeply', () => {
  const t = 'create_files_batch';
  assert.equal(validateAgentStepShape({ files:
    [{ fileId: 'bad id!', name: 'x.txt', content: 'x' }] },
    t)?.invalidCode, 'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ files:
    [{ name: '', content: 'x' }] }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ files:
    [{ name: 'x.txt', content: 123 }] }, t)?.invalidCode,
    'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ files:
    [{ sourceName: 123 }] }, t)?.invalidCode, 'AGENT_BATCH_INVALID_FILE');
});

test('batch limit follows template', () => {
  const files21 = Array.from({ length: 21 },
    (_, i) => ({ name: 'f' + i + '.txt', content: 'x' }));
  assert.equal(validateAgentStepShape({ files: files21 },
    'scaffold_workspace_files')?.invalidCode, 'AGENT_BATCH_LIMIT_EXCEEDED');
  const files100 = Array.from({ length: 100 },
    (_, i) => ({ fileId: 'f' + i, name: 'f' + i + '.txt', content: 'x' }));
  assert.equal(validateAgentStepShape({ files: files100 },
    'import_project_bundle'), null);
  assert.equal(validateAgentStepShape({ files: files100 },
    'create_files_batch')?.invalidCode, 'AGENT_BATCH_LIMIT_EXCEEDED');
});

test('files content limit follows template', () => {
  assert.equal(validateAgentStepShape({ files:
    [{ name: 'x.txt', content: 'x'.repeat(200001) }] },
    'scaffold_workspace_files')?.invalidCode, 'AGENT_BATCH_INVALID_FILE');
  assert.equal(validateAgentStepShape({ files:
    [{ name: 'x.txt', content: 'x'.repeat(200001) }] },
    'create_files_batch'), null);
  assert.equal(validateAgentStepShape({ files:
    [{ name: 'x.txt', content: 'x'.repeat(1000001) }] },
    'create_files_batch')?.invalidCode, 'AGENT_BATCH_INVALID_FILE');
});

test('line fields must be positive integers in order', () => {
  const t = 'replace_file_lines';
  assert.deepEqual(validateAgentStepShape({ startLine: 0 }, t),
    { invalidCode: 'AGENT_LINE_INVALID', invalidNames: ['startLine'] });
  assert.deepEqual(validateAgentStepShape(
    { startLine: 5, endLine: 4 }, t),
    { invalidCode: 'AGENT_LINE_INVALID', invalidNames: ['endLine'] });
  assert.equal(validateAgentStepShape(
    { startLine: 2, endLine: 4 }, t), null);
});

test('actions shape validation rejects invalid entries', () => {
  const t = 'execute_action_plan';
  assert.equal(validateAgentStepShape({ actions: 'bad' }, t)?.invalidCode,
    'AGENT_ACTIONS_INVALID');
  assert.equal(validateAgentStepShape({ actions: [] }, t)?.invalidCode,
    'AGENT_ACTIONS_INVALID');
  assert.equal(validateAgentStepShape({ actions: [123] }, t)?.invalidCode,
    'AGENT_ACTIONS_INVALID');
  assert.equal(validateAgentStepShape({ actions:
    [{ toolName: 'workspace.read_file', input: { fileId: 'f1' } }] },
    t), null);
});

test('sha fields must be sha256 hex', () => {
  const t = 'patch_workspace_file';
  assert.deepEqual(validateAgentStepShape({ expectedSha: 'bad' }, t),
    { invalidCode: 'AGENT_SHA_INVALID', invalidNames: ['expectedSha'] });
  assert.equal(validateAgentStepShape(
    { expectedSha: 'a'.repeat(64) }, t), null);
});

test('status boolean and numeric fields validate shape', () => {
  const t = 'archive_project';
  assert.equal(validateAgentStepShape(
    { status: 'BAD STATUS' }, t)?.invalidCode, 'AGENT_STATUS_INVALID');
  assert.equal(validateAgentStepShape(
    { dryRun: 'yes' }, t)?.invalidCode, 'AGENT_BOOLEAN_INVALID');
  assert.equal(validateAgentStepShape(
    { limit: 0 }, t)?.invalidCode, 'AGENT_NUMERIC_INVALID');
  assert.equal(validateAgentStepShape(
    { timeoutMs: 50 }, t)?.invalidCode, 'AGENT_NUMERIC_INVALID');
  assert.equal(validateAgentStepShape(
    { status: 'archived', dryRun: true, limit: 10,
      timeoutMs: 1000 }, t), null);
});

test('step input rejects too many keys', () => {
  const step: Record<string, number> = {};
  for (let i = 0; i < 51; i++) step['k' + i] = i;
  assert.equal(validateAgentStepShape(step,
    'append_files_batch')?.invalidCode, 'AGENT_STEP_INPUT_TOO_LARGE');
});


test('step path fields reject traversal', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { path: '../secret.txt' }, t)?.invalidCode, 'AGENT_PATH_INVALID');
  assert.equal(validateAgentStepShape(
    { path: '/etc/passwd' }, t)?.invalidCode, 'AGENT_PATH_INVALID');
  assert.equal(validateAgentStepShape(
    { targetPath: 'a/../b.txt' }, t)?.invalidCode, 'AGENT_PATH_INVALID');
  assert.equal(validateAgentStepShape({ path: 123 }, t)?.invalidCode,
    'AGENT_PATH_INVALID');
  assert.equal(validateAgentStepShape({ path: 'src/a.txt' }, t), null);
});

test('language and mime fields validate shape', () => {
  const t = 'create_files_batch';
  assert.equal(validateAgentStepShape(
    { language: 'bad language!' }, t)?.invalidCode,
    'AGENT_LANGUAGE_INVALID');
  assert.equal(validateAgentStepShape(
    { mimeType: 'not a mime' }, t)?.invalidCode,
    'AGENT_MIME_TYPE_INVALID');
  assert.equal(validateAgentStepShape(
    { language: 'typescript',
      mimeType: 'text/plain; charset=utf-8' }, t), null);
});

test('encoding field must be supported', () => {
  const t = 'import_project_bundle';
  assert.equal(validateAgentStepShape(
    { encoding: 'rot13' }, t)?.invalidCode, 'AGENT_ENCODING_INVALID');
  assert.equal(validateAgentStepShape(
    { encoding: 123 }, t)?.invalidCode, 'AGENT_ENCODING_INVALID');
  assert.equal(validateAgentStepShape({ encoding: 'utf-8' }, t), null);
  assert.equal(validateAgentStepShape({ encoding: 'base64' }, t), null);
});

test('date fields must be iso dates', () => {
  const t = 'archive_project';
  assert.deepEqual(validateAgentStepShape({ expiresAt: 'not-a-date' }, t),
    { invalidCode: 'AGENT_DATE_INVALID', invalidNames: ['expiresAt'] });
  assert.equal(validateAgentStepShape(
    { expiresAt: '2026-13-40' }, t)?.invalidCode, 'AGENT_DATE_INVALID');
  assert.equal(validateAgentStepShape(
    { expiresAt: '2026-12-29T00:00:00.000Z' }, t), null);
});

test('url fields must be http or https', () => {
  const t = 'import_project_bundle';
  assert.equal(validateAgentStepShape(
    { callbackUrl: 'file:///etc/passwd' }, t)?.invalidCode,
    'AGENT_URL_INVALID');
  assert.equal(validateAgentStepShape(
    { sourceUrl: 'not a url' }, t)?.invalidCode, 'AGENT_URL_INVALID');
  assert.equal(validateAgentStepShape(
    { callbackUrl: 'https://example.com/hook' }, t), null);
});

test('extended id fields validate shape', () => {
  const t = 'clone_project';
  assert.deepEqual(validateAgentStepShape(
    { sourceProjectId: 'bad id!' }, t),
    { invalidCode: 'AGENT_INVALID_ID', invalidNames: ['sourceProjectId'] });
  assert.equal(validateAgentStepShape(
    { ownerId: 'bad id!' }, t)?.invalidCode, 'AGENT_INVALID_ID');
  assert.equal(validateAgentStepShape(
    { sourceProjectId: 'proj-1', ownerId: 'owner-1' }, t), null);
});

test('tags and labels reject duplicates and overflow', () => {
  const t = 'update_project_metadata';
  assert.equal(validateAgentStepShape(
    { tags: ['a', 'a'] }, t)?.invalidCode, 'AGENT_TAGS_INVALID');
  assert.equal(validateAgentStepShape(
    { tags: 'core' }, t)?.invalidCode, 'AGENT_TAGS_INVALID');
  assert.equal(validateAgentStepShape({ labels: Array.from(
    { length: 21 }, (_, i) => 'l' + i) }, t)?.invalidCode,
    'AGENT_LABELS_INVALID');
  assert.equal(validateAgentStepShape(
    { tags: ['core', 'workflow'] }, t), null);
});

test('metadata must be flat primitive object', () => {
  const t = 'update_project_metadata';
  assert.equal(validateAgentStepShape(
    { metadata: { nested: { x: 1 } } }, t)?.invalidCode,
    'AGENT_METADATA_INVALID');
  assert.equal(validateAgentStepShape(
    { metadata: [1, 2] }, t)?.invalidCode, 'AGENT_METADATA_INVALID');
  assert.equal(validateAgentStepShape(
    { metadata: { owner: 'maew', count: 2, flag: true,
      note: null } }, t), null);
});

test('priority and retry fields stay in range', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { priority: 'urgent!!' }, t)?.invalidCode, 'AGENT_PRIORITY_INVALID');
  assert.equal(validateAgentStepShape(
    { priority: 99 }, t)?.invalidCode, 'AGENT_PRIORITY_INVALID');
  assert.equal(validateAgentStepShape(
    { maxRetries: 99 }, t)?.invalidCode, 'AGENT_RETRY_INVALID');
  assert.equal(validateAgentStepShape(
    { delayMs: -1 }, t)?.invalidCode, 'AGENT_RETRY_INVALID');
  assert.equal(validateAgentStepShape(
    { priority: 'high', maxRetries: 3, delayMs: 1000 }, t), null);
});


test('tool name validation blocks terminal tools', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { toolName: 'terminal.exec' }, t)?.invalidCode, 'AGENT_TOOL_BLOCKED');
  assert.equal(validateAgentStepShape(
    { toolName: 'shell' }, t)?.invalidCode, 'AGENT_TOOL_INVALID');
  assert.equal(validateAgentStepShape(
    { tool: 'Bad Tool!' }, t)?.invalidCode, 'AGENT_TOOL_INVALID');
  assert.equal(validateAgentStepShape(
    { toolName: 'workspace.append_file' }, t), null);
});

test('template validation blocks terminal templates', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { template: 'terminal_exec' }, t)?.invalidCode, 'AGENT_TOOL_BLOCKED');
  assert.equal(validateAgentStepShape(
    { template: 'Bad Template!' }, t)?.invalidCode,
    'AGENT_TEMPLATE_INVALID');
  assert.equal(validateAgentStepShape(
    { template: 'execute_action_plan' }, t), null);
});

test('actions tool names reject blocked tools', () => {
  const t = 'execute_action_plan';
  assert.equal(validateAgentStepShape({ actions:
    [{ toolName: 'terminal.exec', input: {} }] }, t)?.invalidCode,
    'AGENT_ACTIONS_INVALID');
  assert.equal(validateAgentStepShape({ actions:
    [{ toolName: 'workspace.read_file', input: { fileId: 'f1' } }] },
    t), null);
});

test('tool arguments must be plain objects', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { arguments: [1, 2] }, t)?.invalidCode, 'AGENT_TOOL_INPUT_INVALID');
  assert.equal(validateAgentStepShape(
    { toolInput: 'bad' }, t)?.invalidCode, 'AGENT_TOOL_INPUT_INVALID');
  assert.equal(validateAgentStepShape(
    { arguments: { fileId: 'f1' } }, t), null);
});

test('tool arguments reject excessive depth', () => {
  const t = 'append_files_batch';
  const deep = { a: { b: { c: { d: { e: { f: 1 } } } } } };
  assert.equal(validateAgentStepShape(
    { arguments: deep }, t)?.invalidCode, 'AGENT_TOOL_INPUT_TOO_DEEP');
  assert.equal(validateAgentStepShape(
    { arguments: { a: { b: 1 } } }, t), null);
});

test('version and etag fields validate shape', () => {
  const t = 'patch_workspace_file';
  assert.equal(validateAgentStepShape(
    { expectedVersion: -1 }, t)?.invalidCode, 'AGENT_VERSION_INVALID');
  assert.equal(validateAgentStepShape(
    { etag: 'bad etag!' }, t)?.invalidCode, 'AGENT_VERSION_INVALID');
  assert.equal(validateAgentStepShape(
    { expectedVersion: 3, etag: 'abc-123' }, t), null);
});

test('checksum fields must match hex length', () => {
  const t = 'verify_project_snapshot';
  assert.equal(validateAgentStepShape(
    { md5: 'bad' }, t)?.invalidCode, 'AGENT_CHECKSUM_INVALID');
  assert.equal(validateAgentStepShape(
    { sha512: 'a'.repeat(64) }, t)?.invalidCode,
    'AGENT_CHECKSUM_INVALID');
  assert.equal(validateAgentStepShape(
    { md5: 'a'.repeat(32), sha1: 'b'.repeat(40) }, t), null);
});

test('extension fields validate shape', () => {
  const t = 'create_files_batch';
  assert.equal(validateAgentStepShape(
    { extension: '../txt' }, t)?.invalidCode, 'AGENT_EXTENSION_INVALID');
  assert.equal(validateAgentStepShape(
    { fileExtension: 'tar.gz!' }, t)?.invalidCode,
    'AGENT_EXTENSION_INVALID');
  assert.equal(validateAgentStepShape({ extension: '.txt' }, t), null);
});

test('idempotency key validates shape', () => {
  const t = 'append_files_batch';
  assert.equal(validateAgentStepShape(
    { idempotencyKey: 'short' }, t)?.invalidCode,
    'AGENT_IDEMPOTENCY_KEY_INVALID');
  assert.equal(validateAgentStepShape(
    { idempotencyKey: 'bad key with spaces' }, t)?.invalidCode,
    'AGENT_IDEMPOTENCY_KEY_INVALID');
  assert.equal(validateAgentStepShape(
    { idempotencyKey: 'run-123:step-1' }, t), null);
});
