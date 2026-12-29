import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildTerminalRelativeCwd,
  createExecutionId,
  createTerminalSession,
  decideTerminalApproval,
  executeTerminalCommand,
  preflightTerminalCommand,
  TerminalApiError,
  type TerminalTransport,
} from './terminalApi';

const SESSION_ID = '11111111-1111-4111-8111-111111111111';
const EXECUTION_ID = '22222222-2222-4222-8222-222222222222';
const SHA = 'a'.repeat(64);

function fakeTransport(responses: Array<{ status: number; data: unknown }>) {
  const calls: Array<{ path: string; init: unknown; options: unknown }> = [];
  const transport: TerminalTransport = async (path, init, options) => {
    calls.push({ path, init, options });
    const next = responses.shift();
    if (!next) throw new Error('no fake response left');
    return { status: next.status, ok: next.status >= 200 && next.status < 300, data: next.data };
  };
  return { calls, transport };
}

test('relative cwd mirrors the virtual project path and rejects traversal', () => {
  assert.equal(buildTerminalRelativeCwd('proj-1', 'documents'), 'projects/proj-1/documents');
  assert.equal(buildTerminalRelativeCwd('proj-1', null), 'projects/proj-1');
  assert.equal(buildTerminalRelativeCwd('../etc', null), null);
  assert.equal(buildTerminalRelativeCwd('a/b', null), null);
  assert.equal(buildTerminalRelativeCwd('..', null), null);
  assert.equal(buildTerminalRelativeCwd('proj-1', '../etc'), null);
});

test('execution id is a UUID', () => {
  assert.match(createExecutionId(), /^[0-9a-f-]{36}$/i);
});

test('session, preflight, approval and execution send auth and parse results', async () => {
  const { calls, transport } = fakeTransport([
    { status: 201, data: { ok: true, id: SESSION_ID, state: 'ACTIVE' } },
    { status: 200, data: { ok: true, executionAllowed: true, commandSha256: SHA, blockers: [] } },
    { status: 201, data: { ok: true, id: 'appr-1', decision: 'APPROVED' } },
    {
      status: 200,
      data: {
        ok: true,
        execution: {
          status: 'COMPLETED', exitCode: 0, signal: null, stdout: 'hi\n', stderr: '',
          outputBytes: 3, truncated: false, durationMs: 12,
        },
      },
    },
  ]);
  const input = {
    sessionId: SESSION_ID, executionId: EXECUTION_ID,
    workspaceProjectId: 'proj-1', command: 'echo hi', cwd: 'projects/proj-1',
  };
  const session = await createTerminalSession('token-1', 'proj-1', { transport });
  assert.equal(session.id, SESSION_ID);
  const preflight = await preflightTerminalCommand('token-1', input, { transport });
  assert.equal(preflight.commandSha256, SHA);
  assert.equal(preflight.executionAllowed, true);
  await decideTerminalApproval('token-1', {
    sessionId: SESSION_ID, executionId: EXECUTION_ID, workspaceProjectId: 'proj-1',
    commandSha256: SHA, decision: 'APPROVED', reason: 'ok',
  }, { transport });
  const execution = await executeTerminalCommand('token-1', input, { transport });
  assert.equal(execution.status, 'COMPLETED');
  assert.equal(execution.stdout, 'hi\n');
  assert.deepEqual(calls.map((c) => c.path), [
    '/api/terminal/sessions', '/api/terminal/preflight',
    '/api/terminal/approvals', '/api/terminal/executions',
  ]);
  for (const call of calls) {
    const init = call.init as { headers: Record<string, string> };
    assert.equal(init.headers.Authorization, 'Bearer token-1');
  }
  const execOptions = calls[3].options as { timeoutMs: number };
  assert.equal(execOptions.timeoutMs, 45000);
});

test('blocked preflight and approval errors keep blockers', async () => {
  const { transport } = fakeTransport([
    { status: 200, data: { ok: true, executionAllowed: false, commandSha256: SHA, blockers: ['WORKSPACE_ROOT_NOT_CONFIGURED'] } },
    { status: 409, data: { ok: false, code: 'APPROVAL_NOT_GRANTED', message: 'no', blockers: ['APPROVAL_EXPIRED'] } },
  ]);
  const input = {
    sessionId: SESSION_ID, executionId: EXECUTION_ID,
    workspaceProjectId: 'proj-1', command: 'echo hi', cwd: 'projects/proj-1',
  };
  const preflight = await preflightTerminalCommand(null, input, { transport });
  assert.equal(preflight.executionAllowed, false);
  assert.deepEqual(preflight.blockers, ['WORKSPACE_ROOT_NOT_CONFIGURED']);
  await assert.rejects(
    executeTerminalCommand('token-1', input, { transport }),
    (error: unknown) =>
      error instanceof TerminalApiError &&
      error.code === 'APPROVAL_NOT_GRANTED' &&
      error.status === 409 &&
      error.blockers[0] === 'APPROVAL_EXPIRED'
  );
});

test('missing token fails before any request', async () => {
  const { calls, transport } = fakeTransport([]);
  await assert.rejects(
    createTerminalSession(null, 'proj-1', { transport }),
    (error: unknown) => error instanceof TerminalApiError && error.code === 'AUTH_TOKEN_MISSING'
  );
  assert.equal(calls.length, 0);
});
