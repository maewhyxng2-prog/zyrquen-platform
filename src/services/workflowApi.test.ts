import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  cancelWorkflowRun,
  decideWorkflowApproval,
  fetchAuthMe,
  getWorkflowProjectStatus,
  getWorkflowRun,
  listWorkflowApprovals,
  listWorkflowFileVersions,
  listWorkflowRunEvents,
  listWorkflowRuns,
  listWorkflowTools,
  mapRunStateToDisplay,
  planWorkflowGoal,
  resumeWorkflowRun,
  retryWorkflowStep,
  submitWorkflowGoal,
  WorkflowApiError,
} from './workflowApi.ts';

interface Call { url: string; init: { method?: string; headers?: Record<string, string>; body?: string } }
let calls: Call[] = [];
let nextData: unknown = {};
let nextStatus = 200;
globalThis.fetch = (async (url: string, init: Call['init'] = {}) => {
  calls.push({ url: String(url), init });
  return {
    ok: nextStatus >= 200 && nextStatus < 300,
    status: nextStatus,
    json: async () => nextData,
  };
}) as unknown as typeof fetch;

function reset(data: unknown, status = 200) {
  calls = [];
  nextData = data;
  nextStatus = status;
}

test('P191 list runs parses and sends auth header', async () => {
  reset({ runs: [{ id: 'r1', state: 'succeeded', goal: 'append files', steps: { total: 2, succeeded: 2, failed: 0, waitingApproval: 0 } }] });
  const runs = await listWorkflowRuns('token-1');
  assert.equal(runs[0].id, 'r1');
  assert.equal(runs[0].steps?.succeeded, 2);
  assert.equal(calls[0].url, '/api/workflow/runs');
  assert.equal(calls[0].init.headers?.Authorization, 'Bearer token-1');
});
test('P192 approvals parse run and step keys', async () => {
  reset({ approvals: [{ runId: 'r1', stepKey: 'approve_write', projectId: 'p1', goal: 'write', template: 'agent_task' }] });
  const approvals = await listWorkflowApprovals('token-1');
  assert.equal(approvals[0].stepKey, 'approve_write');
  assert.equal(approvals[0].goal, 'write');
  assert.equal(calls[0].url, '/api/workflow/approvals');
});
test('P193 decision posts to run step decision path', async () => {
  reset({ ok: true });
  await decideWorkflowApproval('token-1', 'r1', 'approve_write', 'approved');
  assert.ok(calls[0].url.endsWith('/runs/r1/steps/approve_write/decision'));
  assert.deepEqual(JSON.parse(calls[0].init.body ?? '{}'), { decision: 'approved' });
});
test('P194 cancel and resume use run action paths', async () => {
  reset({ ok: true });
  await cancelWorkflowRun('token-1', 'r1');
  await resumeWorkflowRun('token-1', 'r1');
  assert.ok(calls[0].url.endsWith('/runs/r1/cancel'));
  assert.ok(calls[1].url.endsWith('/runs/r1/resume'));
});
test('P195 goal submit carries idempotency key', async () => {
  reset({ ok: true, run: { id: 'r2' } });
  await submitWorkflowGoal('token-1', {
    projectId: 'p1', goal: 'append files',
    input: { files: [{ fileId: 'f1' }], content: 'x\n' },
    idempotencyKey: 'ui-1',
  });
  const body = JSON.parse(calls[0].init.body ?? '{}');
  assert.equal(calls[0].url, '/api/workflow/goal');
  assert.equal(body.idempotencyKey, 'ui-1');
});
test('P196 plan preview returns routed template', async () => {
  reset({ ok: true, routedTemplate: 'agent_task' });
  const plan = await planWorkflowGoal('token-1', {
    projectId: 'p1', goal: 'append files', input: {},
  });
  assert.equal(plan.routedTemplate, 'agent_task');
  assert.equal(calls[0].url, '/api/workflow/agent/plan');
});
test('P197 run events parse types and actor', async () => {
  reset({ events: [{ type: 'approval_decided', stepKey: 'approve_write', actor: 'admin-1' }] });
  const events = await listWorkflowRunEvents('token-1', 'r1');
  assert.equal(events[0].type, 'approval_decided');
  assert.equal(events[0].actor, 'admin-1');
});
test('P198 error code and status are preserved', async () => {
  reset({ error: 'APPROVAL_ALREADY_DECIDED' }, 409);
  await assert.rejects(
    decideWorkflowApproval('token-1', 'r1', 's1', 'approved'),
    (error: unknown) => error instanceof WorkflowApiError
      && error.message === 'APPROVAL_ALREADY_DECIDED' && error.status === 409);
});
test('P199 empty token fails before any fetch', async () => {
  reset({ ok: true });
  await assert.rejects(listWorkflowRuns('  '), /AUTH_NOT_CONFIGURED/);
  assert.equal(calls.length, 0);
});
test('P200 UI route nav and real workspace guard are wired', () => {
  const app = readFileSync(new URL('../App.tsx', import.meta.url), 'utf8');
  const sidebar = readFileSync(
    new URL('../components/layout/Sidebar.tsx', import.meta.url), 'utf8');
  const view = readFileSync(
    new URL('../views/AgentWorkflowView.tsx', import.meta.url), 'utf8');
  assert.ok(app.includes("activeRoute === 'agent'"));
  assert.ok(app.includes('<AgentWorkflowView'));
  assert.ok(sidebar.includes("key: 'agent', label: 'เวิร์กโฟลว์ Agent'"));
  assert.ok(view.includes('!project.isDemoData'));
  assert.ok(view.includes("dataMode !== 'remote'"));
});
test('P201 blocked code field and 422 planner details are preserved', async () => {
  reset({ ok: false, state: 'BLOCKED', code: 'PERSISTENCE_UNAVAILABLE' }, 503);
  await assert.rejects(
    listWorkflowRuns('token-1'),
    (err: unknown) => err instanceof WorkflowApiError
      && err.message === 'PERSISTENCE_UNAVAILABLE' && err.status === 503,
  );
  reset({
    ok: false,
    error: 'AGENT_FILE_NAME_NOT_FOUND',
    needsInput: true,
    missingNames: ['missing.md'],
    missing: [{ template: 'agent', fields: ['fileName'] }],
    approved: false,
    executionAllowed: false,
  }, 422);
  await assert.rejects(
    planWorkflowGoal('token-1', { projectId: 'p1', goal: 'read missing.md', input: {} }),
    (err: unknown) => err instanceof WorkflowApiError
      && err.status === 422
      && err.details.needsInput === true
      && err.details.missingNames?.[0] === 'missing.md'
      && err.details.approved === false
      && err.details.executionAllowed === false,
  );
});
test('P202 run detail, step retry, project status, file versions, tools, and auth/me wire real endpoints', async () => {
  reset({
    ok: true,
    approved: false,
    executionAllowed: false,
    run: {
      id: 'r9',
      projectId: 'p1',
      goal: 'inspect project',
      template: 'inspect_project',
      state: 'waiting_approval',
      steps: [{
        key: 'list',
        title: 'List files',
        kind: 'tool',
        toolName: 'workspace.list_files',
        state: 'succeeded',
        attempts: 1,
        dependsOn: [],
        output: { fileCount: 3 },
      }],
    },
  });
  const detail = await getWorkflowRun('token-1', 'r9');
  assert.equal(detail.id, 'r9');
  assert.equal(detail.approved, false);
  assert.equal(detail.executionAllowed, false);
  assert.equal(detail.steps[0].toolName, 'workspace.list_files');
  assert.equal(calls[0].url, '/api/workflow/runs/r9');

  reset({ ok: true });
  await retryWorkflowStep('token-1', 'r9', 'list');
  assert.equal(calls[0].url, '/api/workflow/runs/r9/steps/list/retry');

  reset({
    ok: true,
    project: { id: 'p1', name: 'Core' },
    fileCount: 4,
    pendingApprovals: 1,
    activeRuns: 1,
    latestRun: null,
    blockers: [{ type: 'approval_required', count: 1 }],
    approved: false,
    executionAllowed: false,
  });
  const status = await getWorkflowProjectStatus('token-1', 'p1');
  assert.equal(status.fileCount, 4);
  assert.equal(status.pendingApprovals, 1);

  reset({
    ok: true,
    versions: [{ id: 'v1', projectId: 'p1', fileId: 'f1', contentSha256: 'abc', sourceTool: 'workspace.write_file', runId: 'r9' }],
  });
  const versions = await listWorkflowFileVersions('token-1', 'f1');
  assert.equal(versions[0].contentSha256, 'abc');

  reset({
    ok: true,
    summary: { total: 67, readOnly: 34, writeApprovalRequired: 33 },
    tools: [{ name: 'workspace.read_file', readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false }],
    approved: false,
    executionAllowed: false,
  });
  const tools = await listWorkflowTools('token-1');
  assert.equal(tools.summary.total, 67);
  assert.equal(tools.approved, false);
  assert.equal(tools.executionAllowed, false);

  reset({ ok: true, subject: 'user-1', isAdmin: true });
  const me = await fetchAuthMe('token-1');
  assert.equal(me.isAdmin, true);
  assert.equal(calls[0].url, '/api/auth/me');
});
test('P203 canonical display status mapping reflects real backend states', () => {
  assert.equal(mapRunStateToDisplay('running'), 'RUNNING');
  assert.equal(mapRunStateToDisplay('waiting_approval'), 'BLOCKED');
  assert.equal(mapRunStateToDisplay('succeeded'), 'COMPLETED');
  assert.equal(mapRunStateToDisplay('failed'), 'FAILED');
  assert.equal(mapRunStateToDisplay('queued'), 'QUEUED');
  assert.equal(mapRunStateToDisplay('cancelled'), 'CANCELLED');
});
