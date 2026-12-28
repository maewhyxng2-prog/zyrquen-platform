import assert from 'node:assert/strict';
import test from 'node:test';
import { validateWorkerJob } from './workerPolicy.ts';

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
