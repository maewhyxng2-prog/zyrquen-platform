import test from 'node:test';
import assert from 'node:assert/strict';
import { terminalStatus, validatePreflightInput, executionRequestSha256 } from './terminalSecurity.ts';

test('preflight accepts only complete bounded request shapes', () => {
  const valid = validatePreflightInput({
    sessionId: 's1', executionId: 'e1', workspaceProjectId: 'p1',
    command: 'npm test', cwd: '/projects/p1',
  });
  assert.equal(valid.valid, true);
});

test('preflight rejects missing identifiers and malformed bodies', () => {
  assert.equal(validatePreflightInput(null).valid, false);
  assert.equal(validatePreflightInput({ command: 'ls' }).valid, false);
});

test('preflight rejects oversized command and path values', () => {
  const base = { sessionId: 's', executionId: 'e', workspaceProjectId: 'p', cwd: '/projects/p' };
  assert.equal(validatePreflightInput({ ...base, command: 'x'.repeat(4097) }).valid, false);
  assert.equal(validatePreflightInput({ ...base, command: 'ls', cwd: 'x'.repeat(1025) }).valid, false);
});

test('status never grants approval or execution before security dependencies exist', () => {
  const status = terminalStatus(false);
  assert.equal(status.controlPlane, 'BLOCKED');
  assert.equal(status.approved, false);
  assert.equal(status.executionAllowed, false);
  assert.equal(status.resourceLimitsEnforced, false);
  assert.equal(status.authentication, 'NOT_CONFIGURED');
  assert.equal(status.worker, 'NOT_READY');
});

test('configured but unreachable persistence reports NOT_CONNECTED, not NOT_CONFIGURED', () => {
  const status = terminalStatus(true, { configured: true, connected: false });
  assert.equal(status.authentication, 'CONFIGURED');
  assert.ok(status.blockers.includes('PERSISTENCE_NOT_CONNECTED'));
  assert.equal(status.blockers.includes('PERSISTENCE_NOT_CONFIGURED'), false);
  assert.equal(status.capabilities.sessions, false);
  assert.equal(status.capabilities.approvals, false);
});

test('auth and connected persistence clear only their own blockers', () => {
  const status = terminalStatus(true, { configured: true, connected: true });
  assert.deepEqual(status.blockers, [
    'WORKSPACE_ROOT_NOT_CONFIGURED',
    'ISOLATED_WORKER_NOT_CONFIGURED',
    'RESOURCE_LIMITS_NOT_ENFORCED',
  ]);
  assert.equal(status.capabilities.sessions, true);
  assert.equal(status.capabilities.approvals, true);
  assert.equal(status.approved, false);
  assert.equal(status.executionAllowed, false);
});

test('status surfaces isolation probe blockers without granting execution', () => {
  const status = terminalStatus(
    true,
    { configured: true, connected: true },
    { isolationReady: false, backend: 'none', blockers: ['ISOLATION_BACKEND_INSUFFICIENT', 'NETWORK_ISOLATION_NOT_PROVEN'] },
  );
  assert.equal(status.capabilities.processIsolation, false);
  assert.equal(status.executionAllowed, false);
  assert.ok(status.blockers.includes('ISOLATION_BACKEND_INSUFFICIENT'));
  assert.ok(!status.blockers.includes('ISOLATED_WORKER_NOT_CONFIGURED'));
});

test('proven isolation alone does not enable execution', () => {
  const status = terminalStatus(
    true,
    { configured: true, connected: true },
    { isolationReady: true, backend: 'bubblewrap', blockers: [] },
  );
  assert.equal(status.capabilities.processIsolation, true);
  assert.equal(status.executionAllowed, false);
  assert.ok(status.blockers.includes('RESOURCE_LIMITS_NOT_ENFORCED'));
});

test('execution request hash binds command and cwd', () => {
  const base = {
    sessionId: '11111111-1111-4111-8111-111111111111',
    executionId: '22222222-2222-4222-8222-222222222222',
    workspaceProjectId: 'project-1',
    command: 'npm test',
    cwd: '.',
  };
  assert.equal(executionRequestSha256(base), executionRequestSha256({ ...base }));
  assert.notEqual(executionRequestSha256(base), executionRequestSha256({ ...base, cwd: 'src' }));
  assert.notEqual(executionRequestSha256(base), executionRequestSha256({ ...base, command: 'npm run build' }));
  assert.notEqual(executionRequestSha256(base), executionRequestSha256({ ...base, executionId: '33333333-3333-4333-8333-333333333333' }));
});

test('status surfaces resource limit blockers without granting execution', () => {
  const status = terminalStatus(
    true,
    { configured: true, connected: true },
    { isolationReady: true, backend: 'bubblewrap', blockers: [] },
    { resourceLimitsReady: false, backend: 'none', blockers: ['RESOURCE_LIMIT_BACKEND_NOT_FOUND'] },
  );
  assert.equal(status.resourceLimitsEnforced, false);
  assert.equal(status.capabilities.resourceLimits, false);
  assert.equal(status.executionAllowed, false);
  assert.ok(status.blockers.includes('RESOURCE_LIMIT_BACKEND_NOT_FOUND'));
  assert.ok(!status.blockers.includes('RESOURCE_LIMITS_NOT_ENFORCED'));
});

test('status enables execution only when every system gate is ready, without pre-granting approval', () => {
  const status = terminalStatus(
    true,
    { configured: true, connected: true },
    { isolationReady: true, backend: 'bubblewrap', blockers: [] },
    { resourceLimitsReady: true, backend: 'prlimit', blockers: [] },
    true,
  );
  assert.equal(status.executionAllowed, true);
  assert.equal(status.approved, false);
  assert.equal(status.worker, 'READY');
  assert.equal(status.execution, 'ENABLED');
  assert.equal(status.controlPlane, 'READY');
  assert.equal(status.capabilities.execution, true);
  assert.equal(status.capabilities.cancellation, false);
  assert.equal(status.capabilities.stdoutStreaming, false);
  assert.deepEqual(status.blockers, []);
});

test('ready worker alone does not enable execution without a workspace root', () => {
  const status = terminalStatus(
    true,
    { configured: true, connected: true },
    { isolationReady: true, backend: 'bubblewrap', blockers: [] },
    { resourceLimitsReady: true, backend: 'prlimit', blockers: [] },
    false,
  );
  assert.equal(status.worker, 'READY');
  assert.equal(status.executionAllowed, false);
  assert.equal(status.execution, 'DISABLED');
  assert.ok(status.blockers.includes('WORKSPACE_ROOT_NOT_CONFIGURED'));
});
