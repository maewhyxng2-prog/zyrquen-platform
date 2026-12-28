import test from 'node:test';
import assert from 'node:assert/strict';
import { terminalStatus, validatePreflightInput } from './terminalSecurity.ts';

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
  assert.equal(status.worker, 'NOT_CONNECTED');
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
