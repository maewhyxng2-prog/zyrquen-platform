import assert from 'node:assert/strict';
import test from 'node:test';
import { validateWorkerJob, type WorkerJobInput } from './workerPolicy';
import { parseCommand, runWorkerJob } from './workerRunner';

function makeJob(command: string, overrides: Partial<WorkerJobInput> = {}) {
  const result = validateWorkerJob({
    command,
    cwd: '.',
    workspaceRoot: process.cwd(),
    ...overrides,
  });
  if (!result.valid) throw new Error(result.reason);
  return result.value;
}

test('command parser accepts quoted args and rejects shell operators', () => {
  const parsed = parseCommand(`node -e "console.log('ok')"`);
  assert.equal(parsed.valid, true);
  if (parsed.valid) {
    assert.equal(parsed.executable, 'node');
    assert.deepEqual(parsed.args, ['-e', "console.log('ok')"]);
  }

  const chained = parseCommand(`node -e "console.log(1)" && echo hacked`);
  assert.equal(chained.valid, false);
  if (!chained.valid) assert.equal(chained.reason, 'SHELL_OPERATOR_NOT_ALLOWED');
});

test('worker runner completes an allowed command without shell', async () => {
  const result = await runWorkerJob(makeJob(`node -e "console.log('ok')"`));
  assert.equal(result.status, 'COMPLETED');
  assert.equal(result.exitCode, 0);
  assert.equal(result.stdout.trim(), 'ok');
  assert.equal(result.truncated, false);
});

test('worker runner rejects executables outside the allowlist', async () => {
  const result = await runWorkerJob({
    command: 'rm some-file',
    cwd: process.cwd(),
    workspaceRoot: process.cwd(),
    timeoutMs: 30_000,
    maxOutputBytes: 262_144,
    env: {},
    shell: false,
    network: 'disabled',
  });
  assert.equal(result.status, 'REJECTED');
  assert.equal(result.reason, 'EXECUTABLE_NOT_ALLOWED');
});

test('worker runner does not pass server secrets through env', async () => {
  const previous = process.env.DATABASE_URL;
  process.env.DATABASE_URL = 'secret-for-test';
  try {
    const result = await runWorkerJob(
      makeJob('node -e "console.log(process.env.DATABASE_URL)"'),
    );
    assert.equal(result.status, 'COMPLETED');
    assert.equal(result.stdout.trim(), 'undefined');
  } finally {
    if (previous === undefined) {
      delete process.env.DATABASE_URL;
    } else {
      process.env.DATABASE_URL = previous;
    }
  }
});

test('worker runner kills the process group on timeout', async () => {
  const result = await runWorkerJob(
    makeJob('node -e "setInterval(() => {}, 1000)"', { timeoutMs: 1_000 }),
  );
  assert.equal(result.status, 'TIMED_OUT');
  assert.ok(result.durationMs >= 900);
  assert.ok(result.durationMs < 4_000);
});

test('worker runner caps combined output bytes', async () => {
  const result = await runWorkerJob(
    makeJob(`node -e "process.stdout.write('x'.repeat(100000))"`, {
      maxOutputBytes: 1_024,
    }),
  );
  assert.equal(result.status, 'OUTPUT_LIMIT_EXCEEDED');
  assert.equal(result.truncated, true);
  assert.equal(result.outputBytes, 1_024);
  assert.ok(Buffer.byteLength(result.stdout) + Buffer.byteLength(result.stderr) <= 1_024);
});
