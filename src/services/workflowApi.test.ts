import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  cancelWorkflowRun,
  decideWorkflowApproval,
  listWorkflowApprovals,
  listWorkflowRunEvents,
  listWorkflowRuns,
  planWorkflowGoal,
  resumeWorkflowRun,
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
  reset({ runs: [{ id: 'r1', state: 'succeeded', goal: 'append files' }] });
  const runs = await listWorkflowRuns('token-1');
  assert.equal(runs[0].id, 'r1');
  assert.equal(calls[0].url, '/api/workflow/runs');
  assert.equal(calls[0].init.headers?.Authorization, 'Bearer token-1');
});
test('P192 approvals parse run and step keys', async () => {
  reset({ approvals: [{ runId: 'r1', stepKey: 'approve_write', projectId: 'p1' }] });
  const approvals = await listWorkflowApprovals('token-1');
  assert.equal(approvals[0].stepKey, 'approve_write');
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
test('P197 run events parse types', async () => {
  reset({ events: [{ type: 'approval_decided', stepKey: 'approve_write' }] });
  const events = await listWorkflowRunEvents('token-1', 'r1');
  assert.equal(events[0].type, 'approval_decided');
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
