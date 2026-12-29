import assert from 'node:assert/strict';
import test from 'node:test';
import { validateWorkerJob, type WorkerJobInput } from './workerPolicy';
import { mkdtemp, rm, symlink } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ensureWorkspaceCwd, parseCommand, runWorkerJob } from './workerRunner';
import { probeIsolation } from './workerIsolation';
import { probeResourceLimits } from './resourceLimits';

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

test('worker runner executes only when host security gates are proven', async () => {
  const [isolation, resources] = await Promise.all([
    probeIsolation(),
    probeResourceLimits(),
  ]);
  const result = await runWorkerJob(makeJob(`node -e "console.log('sandbox-ran')"`));
  if (isolation.isolationReady && resources.resourceLimitsReady) {
    assert.equal(result.status, 'COMPLETED');
    assert.match(result.stdout, /sandbox-ran/);
    assert.equal(result.exitCode, 0);
  } else {
    assert.equal(result.status, 'REJECTED');
    assert.equal(result.reason, 'WORKER_SECURITY_GATES_NOT_PROVEN');
    assert.equal(result.stdout, '');
    assert.equal(result.stderr, '');
    assert.equal(result.exitCode, null);
  }
});

test('ensureWorkspaceCwd creates nested project cwd and rejects symlink escape', async () => {
  const root = await mkdtemp(join(tmpdir(), 'zyrquen-workspace-'));
  const outside = await mkdtemp(join(tmpdir(), 'zyrquen-outside-'));
  try {
    assert.deepEqual(
      await ensureWorkspaceCwd(root, join(root, 'projects', 'p1', 'documents')),
      { ok: true }
    );
    await symlink(outside, join(root, 'escape'), 'dir');
    assert.deepEqual(
      await ensureWorkspaceCwd(root, join(root, 'escape', 'nested')),
      { ok: false, reason: 'CWD_OUTSIDE_WORKSPACE' }
    );
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(outside, { recursive: true, force: true });
  }
});
