import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  hasApprovalDependency,
  hasApprovedApprovalDependency,
  planWorkflow,
  validatePlannedApprovalCoverage,
} from './workflowEngine.ts';

test('direct approved approval allows write step', () => {
  const steps = [
    { key: 'approval', kind: 'approval', state: 'succeeded',
      approvedBy: 'owner', dependsOn: [] },
    { key: 'write', kind: 'tool', state: 'pending',
      dependsOn: ['approval'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'write'), true);
});

test('transitive approved approval allows later write step', () => {
  const steps = [
    { key: 'approval', kind: 'approval', state: 'succeeded',
      approvedBy: 'owner', dependsOn: [] },
    { key: 'apply_1', kind: 'tool', state: 'succeeded',
      dependsOn: ['approval'] },
    { key: 'apply_2', kind: 'tool', state: 'pending',
      dependsOn: ['apply_1'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'apply_2'), true);
});

test('write without approval dependency is blocked', () => {
  const steps = [
    { key: 'preview', kind: 'tool', state: 'succeeded', dependsOn: [] },
    { key: 'write', kind: 'tool', state: 'pending',
      dependsOn: ['preview'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'write'), false);
});

test('waiting approval does not allow write step', () => {
  const steps = [
    { key: 'approval', kind: 'approval', state: 'waiting_approval',
      approvedBy: null, dependsOn: [] },
    { key: 'write', kind: 'tool', state: 'pending',
      dependsOn: ['approval'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'write'), false);
});

test('succeeded approval without approver is blocked', () => {
  const steps = [
    { key: 'approval', kind: 'approval', state: 'succeeded',
      approvedBy: null, dependsOn: [] },
    { key: 'write', kind: 'tool', state: 'pending',
      dependsOn: ['approval'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'write'), false);
});

test('rejected approval does not allow write step', () => {
  const steps = [
    { key: 'approval', kind: 'approval', state: 'failed',
      approvedBy: 'owner', dependsOn: [] },
    { key: 'write', kind: 'tool', state: 'pending',
      dependsOn: ['approval'] },
  ];
  assert.equal(hasApprovedApprovalDependency(steps, 'write'), false);
});

test('planned write without approval fails coverage', () => {
  const steps = [{
    key: 'write', title: 'Write', kind: 'tool' as const,
    toolName: 'workspace.write_file', input: {}, dependsOn: [],
  }];
  assert.deepEqual(validatePlannedApprovalCoverage(steps),
    ['write:APPROVAL_COVERAGE_MISSING']);
});

test('planned read needs no approval and unknown tool fails', () => {
  const readSteps = [{
    key: 'list', title: 'List', kind: 'tool' as const,
    toolName: 'workspace.list_files', input: {}, dependsOn: [],
  }];
  const unknownSteps = [{
    key: 'bad', title: 'Bad', kind: 'tool' as const,
    toolName: 'workspace.not_real', input: {}, dependsOn: [],
  }];
  assert.deepEqual(validatePlannedApprovalCoverage(readSteps), []);
  assert.deepEqual(validatePlannedApprovalCoverage(unknownSteps),
    ['bad:TOOL_NOT_REGISTERED']);
});

test('repair and action plans have approval coverage', () => {
  const repair = planWorkflow('repair_project', {});
  const actionPlan = planWorkflow('execute_action_plan', {
    actions: [
      { operation: 'append_file',
        input: { fileId: 'file-1', content: 'x' } },
      { operation: 'prepend_file',
        input: { fileId: 'file-1', content: 'y' } },
    ],
  });
  assert.deepEqual(validatePlannedApprovalCoverage(repair), []);
  assert.deepEqual(validatePlannedApprovalCoverage(actionPlan), []);
  assert.equal(hasApprovalDependency(actionPlan, 'apply_2'), true);
});

test('executor gate runs before ledger and create validates coverage', () => {
  const source = readFileSync(
    new URL('./workflow.ts', import.meta.url), 'utf8');
  const gate = source.indexOf(
    'hasApprovedApprovalDependency(runSteps, step.key)');
  const ledger = source.indexOf('INSERT INTO workflow_tool_executions');
  const coverage = source.indexOf(
    'validatePlannedApprovalCoverage(steps)');
  const insertRun = source.indexOf('INSERT INTO workflow_runs');
  assert.ok(gate > -1 && ledger > gate);
  assert.ok(coverage > -1 && insertRun > coverage);
  assert.ok(source.includes('attempts ?? 0, loaded.steps'));
});
