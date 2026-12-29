import assert from 'node:assert/strict';
import test from 'node:test';
import {
  DEFAULT_RESOURCE_LIMITS,
  evaluateResourceLimits,
  isAndroidRuntime,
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



test('runtime probe never treats a configured prlimit binary as enforcement proof', async () => {
  const report = await probeResourceLimits();
  assert.equal(report.resourceLimitsReady, false);
  assert.deepEqual(report.proven, {
    cpu: false,
    memory: false,
    fileSize: false,
    openFiles: false,
    processes: false,
  });
  assert.ok(report.blockers.some((blocker) => blocker.endsWith('_NOT_PROVEN')));
});
