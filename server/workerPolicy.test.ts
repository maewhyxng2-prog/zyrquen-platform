import assert from 'node:assert/strict';
import test from 'node:test';
import { validateWorkerJob } from './workerPolicy';

const base = {
  command: 'npm test',
  cwd: 'project-a',
  workspaceRoot: '/data/workspace',
};

test('worker policy resolves cwd inside workspace with safe defaults', () => {
  const result = validateWorkerJob(base);
  assert.equal(result.valid, true);
  if (!result.valid) return;
  assert.equal(result.value.cwd, '/data/workspace/project-a');
  assert.equal(result.value.timeoutMs, 30_000);
  assert.equal(result.value.maxOutputBytes, 262_144);
  assert.equal(result.value.shell, false);
  assert.equal(result.value.network, 'disabled');
});

test('worker policy rejects cwd escaping the workspace root', () => {
  for (const cwd of ['../etc', '/etc', 'project-a/../../etc']) {
    const result = validateWorkerJob({ ...base, cwd });
    assert.equal(result.valid, false);
    if (!result.valid) assert.equal(result.reason, 'CWD_OUTSIDE_WORKSPACE');
  }
});

test('worker policy rejects timeout and output limits beyond caps', () => {
  const timeout = validateWorkerJob({ ...base, timeoutMs: 120_001 });
  assert.equal(timeout.valid, false);
  if (!timeout.valid) assert.equal(timeout.reason, 'TIMEOUT_OUT_OF_RANGE');

  const output = validateWorkerJob({ ...base, maxOutputBytes: 1_048_577 });
  assert.equal(output.valid, false);
  if (!output.valid) assert.equal(output.reason, 'OUTPUT_LIMIT_OUT_OF_RANGE');
});

test('worker policy rejects secret env keys and allows safe keys', () => {
  const secret = validateWorkerJob({
    ...base,
    env: { DATABASE_URL: 'postgresql://secret' },
  });
  assert.equal(secret.valid, false);
  if (!secret.valid) assert.equal(secret.reason, 'ENV_KEY_NOT_ALLOWED:DATABASE_URL');

  const safe = validateWorkerJob({ ...base, env: { LANG: 'th_TH.UTF-8', TERM: 'xterm' } });
  assert.equal(safe.valid, true);
  if (safe.valid) assert.deepEqual(safe.value.env, { LANG: 'th_TH.UTF-8', TERM: 'xterm' });
});

test('worker policy rejects relative workspace root and empty command', () => {
  const root = validateWorkerJob({ ...base, workspaceRoot: 'relative/root' });
  assert.equal(root.valid, false);
  if (!root.valid) assert.equal(root.reason, 'WORKSPACE_ROOT_INVALID');

  const command = validateWorkerJob({ ...base, command: '   ' });
  assert.equal(command.valid, false);
  if (!command.valid) assert.equal(command.reason, 'COMMAND_REQUIRED');
});
