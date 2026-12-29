import assert from 'node:assert/strict';
import test from 'node:test';
import { evaluateIsolation, findExecutable } from './workerIsolation';

test('isolation evaluation rejects missing and proot-only backends', () => {
  const none = evaluateIsolation({
    backend: 'none',
    filesystemIsolation: false,
    namespaces: { user: false, network: false, pid: false, mount: false },
  });
  assert.equal(none.ready, false);
  assert.ok(none.blockers.includes('ISOLATION_BACKEND_INSUFFICIENT'));
  assert.ok(none.blockers.includes('FILESYSTEM_ISOLATION_NOT_PROVEN'));
  assert.ok(none.blockers.includes('NETWORK_ISOLATION_NOT_PROVEN'));

  const proot = evaluateIsolation({
    backend: 'proot',
    filesystemIsolation: false,
    namespaces: { user: false, network: false, pid: false, mount: false },
  });
  assert.equal(proot.ready, false);
  assert.ok(proot.blockers.includes('ISOLATION_BACKEND_INSUFFICIENT'));
});

test('isolation evaluation rejects namespaces without filesystem proof', () => {
  const result = evaluateIsolation({
    backend: 'unshare',
    filesystemIsolation: false,
    namespaces: { user: true, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['FILESYSTEM_ISOLATION_NOT_PROVEN']);
});

test('isolation evaluation rejects a missing user namespace even when other gates pass', () => {
  const result = evaluateIsolation({
    backend: 'unshare',
    filesystemIsolation: true,
    namespaces: { user: false, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['USER_NAMESPACE_NOT_PROVEN']);
});

test('isolation evaluation rejects a missing mount namespace even when filesystem is claimed', () => {
  const result = evaluateIsolation({
    backend: 'unshare',
    filesystemIsolation: true,
    namespaces: { user: true, network: true, pid: true, mount: false },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['MOUNT_NAMESPACE_NOT_PROVEN']);
});

test('isolation evaluation accepts proven bubblewrap isolation', () => {
  const result = evaluateIsolation({
    backend: 'bubblewrap',
    filesystemIsolation: true,
    namespaces: { user: true, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, true);
  assert.deepEqual(result.blockers, []);
});

test('findExecutable resolves PATH entries and rejects missing tools', async () => {
  const node = await findExecutable('node', process.env.PATH ?? '');
  assert.ok(node);
  assert.ok(node.endsWith('/node') || node.endsWith('\\node.exe'));

  const missing = await findExecutable(
    'zyrquen-no-such-tool',
    process.env.PATH ?? '',
  );
  assert.equal(missing, null);
});
