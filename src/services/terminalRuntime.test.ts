import test from 'node:test';
import assert from 'node:assert/strict';
import { parseBackendTerminalStatus } from './terminalRuntime.ts';

function validStatus() {
  return {
    ok: true,
    controlPlane: 'BLOCKED',
    authentication: 'NOT_CONFIGURED',
    worker: 'NOT_CONNECTED',
    execution: 'DISABLED',
    executionAllowed: false,
    approved: false,
    resourceLimitsEnforced: false,
    capabilities: {
      sessions: false,
      preflight: true,
      approvals: false,
      execution: false,
      cancellation: false,
      stdoutStreaming: false,
      processIsolation: false,
    },
    blockers: [
      'AUTH_NOT_CONFIGURED',
      'PERSISTENCE_NOT_CONFIGURED',
      'ISOLATED_WORKER_NOT_CONFIGURED',
      'RESOURCE_LIMITS_NOT_ENFORCED',
    ],
    persistence: { configured: false, connected: false },
  };
}

test('parser accepts the real blocked status shape', () => {
  const status = parseBackendTerminalStatus(validStatus());
  assert.equal(status.controlPlane, 'BLOCKED');
  assert.equal(status.executionAllowed, false);
  assert.deepEqual(status.blockers, validStatus().blockers);
});

test('parser rejects blockers that are not a string array', () => {
  assert.throws(
    () => parseBackendTerminalStatus({ ...validStatus(), blockers: 'AUTH_NOT_CONFIGURED' }),
    /BACKEND_STATUS_INVALID/
  );
  assert.throws(
    () => parseBackendTerminalStatus({ ...validStatus(), blockers: [42] }),
    /BACKEND_STATUS_INVALID/
  );
});

test('parser rejects non-boolean execution flags', () => {
  assert.throws(
    () => parseBackendTerminalStatus({ ...validStatus(), executionAllowed: 'true' }),
    /BACKEND_STATUS_INVALID/
  );
  assert.throws(
    () => parseBackendTerminalStatus({ ...validStatus(), approved: 1 }),
    /BACKEND_STATUS_INVALID/
  );
});

test('parser rejects missing persistence and bad capabilities', () => {
  const noPersistence: Record<string, unknown> = { ...validStatus() };
  delete noPersistence.persistence;
  assert.throws(() => parseBackendTerminalStatus(noPersistence), /BACKEND_STATUS_INVALID/);
  assert.throws(
    () =>
      parseBackendTerminalStatus({
        ...validStatus(),
        capabilities: { execution: 'yes' },
      }),
    /BACKEND_STATUS_INVALID/
  );
  assert.throws(() => parseBackendTerminalStatus(null), /BACKEND_STATUS_INVALID/);
});
