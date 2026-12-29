import assert from 'node:assert/strict';
import test from 'node:test';
import {
  activeProcessCount,
  cancelProcess,
  clearProcessRegistryForTests,
  registerProcess,
  unregisterProcess,
} from './processRegistry.ts';

test.afterEach(() => {
  clearProcessRegistryForTests();
});

test('owner can request cancellation and a second request is idempotent', () => {
  let cancelCalls = 0;
  registerProcess('execution-owner', 'user-1', () => {
    cancelCalls += 1;
  });

  assert.equal(cancelProcess('execution-owner', 'user-1', false), 'CANCELLATION_REQUESTED');
  assert.equal(cancelProcess('execution-owner', 'user-1', false), 'ALREADY_STOPPING');
  assert.equal(cancelCalls, 1);
  assert.equal(activeProcessCount(), 1);
});

test('another user cannot cancel an active process, but an admin can', () => {
  let cancelCalls = 0;
  registerProcess('execution-admin', 'user-1', () => {
    cancelCalls += 1;
  });

  assert.equal(cancelProcess('execution-admin', 'user-2', false), 'FORBIDDEN');
  assert.equal(cancelCalls, 0);
  assert.equal(cancelProcess('execution-admin', 'admin-1', true), 'CANCELLATION_REQUESTED');
  assert.equal(cancelCalls, 1);
});

test('unregister removes a completed process from the registry', () => {
  registerProcess('execution-cleanup', 'user-1', () => undefined);
  assert.equal(activeProcessCount(), 1);
  unregisterProcess('execution-cleanup');
  assert.equal(activeProcessCount(), 0);
  assert.equal(cancelProcess('execution-cleanup', 'user-1', false), 'NOT_FOUND');
});

test('duplicate execution IDs are rejected', () => {
  registerProcess('execution-duplicate', 'user-1', () => undefined);
  assert.throws(
    () => registerProcess('execution-duplicate', 'user-1', () => undefined),
    /EXECUTION_ALREADY_RUNNING/,
  );
});
