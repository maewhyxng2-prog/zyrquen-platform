import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { workflowRunLockKeys, projectWriteLockKeys, withToolTimeout } from './workflowEngine.ts';

const workflowSource = readFileSync(new URL('./workflow.ts', import.meta.url), 'utf8');

test('P181 run lock keys use workflow namespace', () => {
  assert.deepEqual(workflowRunLockKeys('run-1'), ['zyrquen:workflow-run', 'run-1']);
});
test('P182 recovery rechecks lease expiry atomically', () => {
  const hits = workflowSource.match(/lease_expires_at IS NULL OR lease_expires_at < now\(\)\) RETURNING id/g) ?? [];
  assert.equal(hits.length, 2);
});
test('P183 recovery counts only actual transitions', () => {
  assert.ok(workflowSource.includes('if (recoveredRead.rowCount) reset++;'));
  assert.ok(workflowSource.includes('if (recoveredWrite.rowCount)'));
});
test('P184 write tools acquire project mutex', () => {
  assert.ok(workflowSource.includes('acquireProjectWriteMutex(writeLockKeys[1])'));
  assert.ok(workflowSource.includes('if (!contract.readOnly)'));
});
test('P185 write tools hold database advisory lock', () => {
  assert.ok(workflowSource.includes("'SELECT pg_advisory_lock(hashtext($1), hashtext($2))', writeLockKeys"));
});
test('P186 lock wait bounded and released in finally', () => {
  assert.ok(workflowSource.includes("set_config('lock_timeout', $1, false)"));
  assert.ok(workflowSource.includes("throw new Error('WRITE_LOCK_TIMEOUT')"));
  assert.ok(workflowSource.includes('releaseWriteMutex?.();'));
  assert.ok(workflowSource.includes('max: 10,'));
});
test('P187 lock keys isolate owner project and run', () => {
  assert.notDeepEqual(projectWriteLockKeys('a', 'p1'), projectWriteLockKeys('b', 'p1'));
  assert.notDeepEqual(projectWriteLockKeys('a', 'p1'), projectWriteLockKeys('a', 'p2'));
  assert.notEqual(workflowRunLockKeys('x')[0], projectWriteLockKeys('x', 'y')[0]);
});
test('P188 run lock uses two-key advisory form', () => {
  assert.ok(workflowSource.includes('pg_try_advisory_lock(hashtext($1), hashtext($2))'));
  assert.ok(workflowSource.includes('workflowRunLockKeys(runId)'));
});
test('P189 tool timeout rejects with stable code', async () => {
  await assert.rejects(
    withToolTimeout(new Promise(() => {}), 5, 'workspace.append_file'),
    /TOOL_TIMEOUT:workspace\.append_file/);
});
test('P190 write lock acquired before ledger claim', () => {
  const lockAt = workflowSource.indexOf('acquireProjectWriteMutex(writeLockKeys[1])');
  const ledgerAt = workflowSource.indexOf('INSERT INTO workflow_tool_executions');
  assert.ok(lockAt > -1 && ledgerAt > lockAt);
});
