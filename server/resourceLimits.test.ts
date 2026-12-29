import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildPrlimitArgs,
  DEFAULT_RESOURCE_LIMITS,
  didProcessFailForResourceLimit,
  evaluateResourceLimits,
  isAndroidRuntime,
} from './resourceLimits.ts';

test('prlimit args bind every resource limit before the executable', () => {
  const args = buildPrlimitArgs(DEFAULT_RESOURCE_LIMITS, 'node', ['-v']);
  assert.deepEqual(args.slice(-3), ['--', 'node', '-v']);
  assert.ok(args.some((arg) => arg.startsWith('--cpu=')));
  if (isAndroidRuntime()) {
    assert.ok(!args.some((arg) => arg.startsWith('--as=')));
  } else {
    assert.ok(args.some((arg) => arg.startsWith('--as=')));
  }
  assert.ok(args.some((arg) => arg.startsWith('--fsize=')));
  assert.ok(args.some((arg) => arg.startsWith('--nofile=')));
  assert.ok(args.some((arg) => arg.startsWith('--nproc=')));
});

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


test('resource failure probe rejects spawn errors and timeouts as proof', () => {
  assert.equal(didProcessFailForResourceLimit(null), false);
  assert.equal(didProcessFailForResourceLimit({ code: 'ENOENT' }), false);
  assert.equal(didProcessFailForResourceLimit({ code: 'ETIMEDOUT' }), false);
  assert.equal(didProcessFailForResourceLimit({ code: 0 }), false);
});

test('resource failure probe accepts a nonzero child exit or terminating signal', () => {
  assert.equal(didProcessFailForResourceLimit({ code: 1 }), true);
  assert.equal(didProcessFailForResourceLimit({ signal: 'SIGKILL' }), true);
});
