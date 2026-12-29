import assert from 'node:assert/strict';
import test from 'node:test';
import {
  DEFAULT_RESOURCE_LIMITS,
  evaluateResourceLimits,
  isAndroidRuntime,
  isStressFailureProven,
  probeResourceLimits,
} from './resourceLimits.ts';

test('resource limit evaluation fails closed without prlimit', () => {
  const report = evaluateResourceLimits({
    prlimit: null,
    proven: { cpu: false, memory: false, fileSize: false, openFiles: false, processes: false },
  });
  assert.equal(report.resourceLimitsReady, false);
  assert.equal(report.backend, 'none');
  assert.ok(report.blockers.includes('RESOURCE_LIMIT_BACKEND_NOT_FOUND'));
  assert.ok(report.blockers.includes('MEMORY_LIMIT_NOT_PROVEN'));
});

test('resource limit evaluation accepts only fully proven prlimit', () => {
  const report = evaluateResourceLimits({
    prlimit: '/usr/bin/prlimit',
    proven: { cpu: true, memory: true, fileSize: true, openFiles: true, processes: true },
  });
  assert.equal(report.resourceLimitsReady, true);
  assert.equal(report.backend, 'prlimit');
  assert.deepEqual(report.blockers, []);
});

test('android runtime detection uses Termux markers', () => {
  assert.equal(isAndroidRuntime('android', {}), true);
  assert.equal(isAndroidRuntime('linux', { TERMUX_VERSION: '0.118.0' }), true);
  assert.equal(isAndroidRuntime('linux', { PREFIX: '/data/data/com.termux/files/usr' }), true);
  assert.equal(isAndroidRuntime('linux', {}), false);
});



test('stress proof requires start marker, no done marker, and exact evidence', () => {
  const base = { ok: false, code: 1, signal: null, stdout: 'START\n', stderr: '', durationMs: 10 };
  assert.equal(
    isStressFailureProven({ ...base, stderr: 'MemoryError' }, /MemoryError/),
    true,
  );
  assert.equal(
    isStressFailureProven({ ...base, stdout: 'START\nDONE\n', stderr: 'MemoryError' }, /MemoryError/),
    false,
  );
  assert.equal(isStressFailureProven({ ...base, stderr: 'SyntaxError' }, /MemoryError/), false);
  assert.equal(
    isStressFailureProven({ ...base, stdout: '', stderr: 'MemoryError' }, /MemoryError/),
    false,
  );
  assert.equal(
    isStressFailureProven({ ...base, ok: true, code: 0, stderr: 'MemoryError' }, /MemoryError/),
    false,
  );
});

test('runtime probe proves limits only through bounded stress failures', async () => {
  const report = await probeResourceLimits();
  const values = Object.values(report.proven);
  assert.equal(
    report.resourceLimitsReady,
    Boolean(report.executables.prlimit) && values.every(Boolean),
  );
  assert.equal(report.blockers.length === 0, report.resourceLimitsReady);
  if (typeof process.getuid === 'function' && process.getuid() === 0) {
    assert.deepEqual(report.proven, {
      cpu: false,
      memory: false,
      fileSize: false,
      openFiles: false,
      processes: false,
    });
  }
});
