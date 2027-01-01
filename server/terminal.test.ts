import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { validateWorkerJob } from './workerPolicy.ts';

import { getExecutionSnapshot, stopWorkerExecution } from './workerRunner.ts';

test('terminal execute rejects invalid command (shell operator)', () => {
  const r = validateWorkerJob({
    command: 'rm -rf / ; echo hi',
    cwd: '.',
    workspaceRoot: process.cwd(),
  });
  assert.equal(r.valid, false);
});

test('terminal execute accepts allowlisted command', () => {
  const r = validateWorkerJob({
    command: 'node -v',
    cwd: '.',
    workspaceRoot: process.cwd(),
  });
  assert.equal(r.valid, true);
});

test('execution registry lookup and stop fail closed when no process is active', async () => {
  const id = '99999999-9999-4999-8999-999999999999';
  assert.deepEqual(getExecutionSnapshot(id, 'user-1', false), { ok: false, code: 'NOT_FOUND' });
  assert.deepEqual(await stopWorkerExecution(id, 'user-1', false, 200), { ok: false, code: 'NOT_FOUND' });
});

test('terminal execution requires successful start and completion audit writes', () => {
  const source = readFileSync(new URL('../server.ts', import.meta.url), 'utf8');
  const startGuard = source.indexOf('if (!startAuditRecorded)');
  const workerStart = source.indexOf('const execution = await runWorkerJob');
  const completionGuard = source.indexOf('if (!completionAuditRecorded)');
  const successResponse = source.indexOf("code: 'EXECUTED'");
  assert.ok(startGuard > -1 && workerStart > startGuard,
    'worker must not start unless EXECUTION_STARTED audit is persisted');
  assert.ok(completionGuard > workerStart && successResponse > completionGuard,
    'success must not be returned unless the terminal audit event is persisted');
  assert.match(source, /async function safeRecordExecutionAudit[\s\S]*?Promise<boolean>/);
});
