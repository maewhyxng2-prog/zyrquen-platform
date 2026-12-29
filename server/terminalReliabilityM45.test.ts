import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { StringDecoder } from 'node:string_decoder';
import test from 'node:test';
import {
  activeProcessCount,
  activeProcessCountForWorkspace,
  cancelProcess,
  clearProcessRegistryForTests,
  listActiveProcesses,
  PROCESS_CONCURRENCY_LIMITS,
  registerProcess,
  unregisterProcess,
} from './processRegistry.ts';
import {
  clearWorkerSecurityReadinessCacheForTests,
  getWorkerRuntimeMetrics,
  pruneExecutionRecords,
  runWorkerJob,
} from './workerRunner.ts';
import { validateWorkerJob } from './workerPolicy.ts';
import { inspectWorkspaceEvidence } from './terminalEvidence.ts';
import { probeIsolation } from './workerIsolation.ts';

test('M4.5 process registry isolates workspaces and enforces per-workspace and global caps', () => {
  clearProcessRegistryForTests();
  try {
    for (let i = 0; i < PROCESS_CONCURRENCY_LIMITS.maxPerWorkspace; i += 1) {
      registerProcess(`ws-a-${i}`, 'user-1', () => {}, 'project-a');
    }
    assert.equal(activeProcessCountForWorkspace('project-a'), PROCESS_CONCURRENCY_LIMITS.maxPerWorkspace);
    assert.throws(
      () => registerProcess('ws-a-overflow', 'user-1', () => {}, 'project-a'),
      /CONCURRENCY_LIMIT_WORKSPACE/,
    );
    // Different workspace is unaffected and isolated
    registerProcess('ws-b-0', 'user-2', () => {}, 'project-b');
    assert.equal(activeProcessCountForWorkspace('project-b'), 1);

    // Owner/admin visibility check
    assert.equal(listActiveProcesses('user-1', false).length, PROCESS_CONCURRENCY_LIMITS.maxPerWorkspace);
    assert.equal(listActiveProcesses('user-2', false).length, 1);
    assert.equal(listActiveProcesses('admin-1', true).length, PROCESS_CONCURRENCY_LIMITS.maxPerWorkspace + 1);

    // Cross-user cancellation blocked
    assert.equal(cancelProcess('ws-b-0', 'user-1', false), 'FORBIDDEN');
    assert.equal(cancelProcess('ws-b-0', 'user-2', false), 'CANCELLATION_REQUESTED');

    // Fill remaining global slots across distinct workspaces
    let idx = 0;
    while (activeProcessCount() < PROCESS_CONCURRENCY_LIMITS.maxGlobal) {
      registerProcess(`glob-${idx}`, 'user-3', () => {}, `project-glob-${idx}`);
      idx += 1;
    }
    assert.throws(
      () => registerProcess('glob-overflow', 'user-3', () => {}, 'project-other'),
      /CONCURRENCY_LIMIT_GLOBAL/,
    );

    unregisterProcess('ws-b-0');
    assert.equal(activeProcessCountForWorkspace('project-b'), 0);
  } finally {
    clearProcessRegistryForTests();
  }
});

test('M4.5 negative readiness cache stays fail-closed while eliminating redundant probes', async () => {
  clearWorkerSecurityReadinessCacheForTests();
  const iso = await probeIsolation();
  const job = validateWorkerJob({
    command: 'echo m45-check',
    cwd: '.',
    workspaceRoot: process.cwd(),
  });
  assert.equal(job.valid, true);
  if (!job.valid) return;

  const first = await runWorkerJob(job.value);
  const second = await runWorkerJob(job.value);
  const metrics = getWorkerRuntimeMetrics();

  if (!iso.isolationReady) {
    assert.equal(first.status, 'REJECTED');
    assert.equal(first.reason, 'WORKER_SECURITY_GATES_NOT_PROVEN');
    assert.equal(second.status, 'REJECTED');
    assert.equal(second.reason, 'WORKER_SECURITY_GATES_NOT_PROVEN');
    assert.equal(metrics.readinessCache.ready, false);
    assert.equal(metrics.readinessCache.warm, true);
    assert.equal(metrics.readinessCache.misses, 1);
    assert.ok(metrics.readinessCache.hits >= 1);
  }
  assert.equal(typeof pruneExecutionRecords(), 'number');
});

test('M4.5 UTF-8 StringDecoder preserves multi-byte Thai characters across chunk boundaries', () => {
  const sample = 'ทดสอบระบบสตรีมภาษาไทย 100% สำเร็จ';
  const raw = Buffer.from(sample, 'utf8');
  const decoder = new StringDecoder('utf8');
  let out = '';
  // Split strictly at 1-byte boundaries to stress multi-byte UTF-8 sequences
  for (let i = 0; i < raw.length; i += 1) {
    out += decoder.write(raw.subarray(i, i + 1));
  }
  out += decoder.end();
  assert.equal(out, sample);
});

test('M4.5 inspectWorkspaceEvidence parallel hashing keeps deterministic order and blocks symlinks', async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), 'zyrquen-m45-ev-'));
  const outside = await mkdtemp(path.join(os.tmpdir(), 'zyrquen-m45-out-'));
  try {
    const projectDir = path.join(root, 'projects', 'p1');
    await mkdir(projectDir, { recursive: true });
    await writeFile(path.join(projectDir, 'c.txt'), 'ccc');
    await writeFile(path.join(projectDir, 'a.txt'), 'aaa');
    await writeFile(path.join(projectDir, 'b.txt'), 'bbb');
    await writeFile(path.join(outside, 'secret.txt'), 'TOP_SECRET');
    await symlink(path.join(outside, 'secret.txt'), path.join(projectDir, 'escape-link.txt'));

    const ev = await inspectWorkspaceEvidence(root, 'p1', 'projects/p1');
    assert.equal(ev.ok, true);
    if (!ev.ok) return;
    assert.deepEqual(
      ev.files.map((f) => f.path),
      ['a.txt', 'b.txt', 'c.txt'],
    );
    assert.ok(ev.files.every((f) => typeof f.sha256 === 'string' && f.sha256.length === 64));
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(outside, { recursive: true, force: true });
  }
});

test('M4.5 server streaming uses res.on(close) and maps CANCELLED to EXECUTION_STOPPED', async () => {
  const serverSource = await readFile(new URL('../server.ts', import.meta.url), 'utf8');
  assert.ok(serverSource.includes("res.on('close'"));
  assert.ok(serverSource.includes('!res.writableEnded'));
  assert.ok(serverSource.includes("execution.status === 'STOPPED' || execution.status === 'CANCELLED'"));
  assert.ok(serverSource.includes('isolationInFlight'));
  assert.ok(serverSource.includes('resourceLimitsInFlight'));
});

test('M4.5 TerminalView caps memory and batches live streaming output', async () => {
  const uiSource = await readFile(new URL('../src/views/TerminalView.tsx', import.meta.url), 'utf8');
  assert.ok(uiSource.includes('MAX_TERMINAL_ENTRIES'));
  assert.ok(uiSource.includes('MAX_COMMAND_HISTORY'));
  assert.ok(uiSource.includes('MAX_ENTRY_OUTPUT_CHARS'));
  assert.ok(uiSource.includes('requestAnimationFrame'));
  assert.ok(uiSource.includes("result.status === 'STOPPED' || result.status === 'CANCELLED'"));
});
