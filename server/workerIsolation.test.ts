import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildBubblewrapArgs,
  evaluateIsolation,
  findExecutable,
  isPidNamespaceProven,
} from './workerIsolation';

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
    backend: 'bubblewrap',
    filesystemIsolation: false,
    namespaces: { user: true, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['FILESYSTEM_ISOLATION_NOT_PROVEN']);
});

test('isolation evaluation rejects a missing user namespace even when other gates pass', () => {
  const result = evaluateIsolation({
    backend: 'bubblewrap',
    filesystemIsolation: true,
    namespaces: { user: false, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['USER_NAMESPACE_NOT_PROVEN']);
});

test('isolation evaluation rejects a missing mount namespace even when filesystem is claimed', () => {
  const result = evaluateIsolation({
    backend: 'bubblewrap',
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

test('isolation evaluation rejects unshare even when every namespace is claimed', () => {
  const result = evaluateIsolation({
    backend: 'unshare',
    filesystemIsolation: true,
    namespaces: { user: true, network: true, pid: true, mount: true },
  });
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, ['ISOLATION_BACKEND_INSUFFICIENT']);
});

test('bubblewrap profile binds only the workspace and drops host access', () => {
  const args = buildBubblewrapArgs({
    workspaceRoot: '/srv/workspaces/owner/repo',
    cwd: '/srv/workspaces/owner/repo/packages/app',
    env: { NODE_ENV: 'test', LD_PRELOAD: '/evil.so', PATH: '/evil' },
    executable: '/usr/local/bin/node',
    args: ['-e', 'console.log(1)'],
  });

  for (let i = 0; i < args.length; i += 1) {
    assert.ok(
      !(args[i] === '--ro-bind' && args[i + 1] === '/' && args[i + 2] === '/'),
      'profile must not bind the host root',
    );
  }
  assert.ok(args.includes('--unshare-user'));
  assert.ok(args.includes('--unshare-net'));
  assert.ok(args.includes('--unshare-pid'));
  assert.ok(args.includes('--clearenv'));
  const capDrop = args.indexOf('--cap-drop');
  assert.equal(args[capDrop + 1], 'ALL');
  const bind = args.indexOf('--bind');
  assert.equal(args[bind + 1], '/srv/workspaces/owner/repo');
  assert.equal(args[bind + 2], '/workspace');
  const chdir = args.indexOf('--chdir');
  assert.equal(args[chdir + 1], '/workspace/packages/app');
  assert.ok(!args.includes('/evil.so'));
  assert.ok(!args.includes('/evil'));
  assert.deepEqual(args.slice(-4), ['--', '/usr/local/bin/node', '-e', 'console.log(1)']);
});

test('bubblewrap profile binds a non-/usr runtime prefix read-only', () => {
  const args = buildBubblewrapArgs({
    workspaceRoot: '/srv/workspaces/owner/repo',
    cwd: '/srv/workspaces/owner/repo',
    env: {},
    executable: '/opt/hostedtoolcache/node/20.0.0/x64/bin/node',
    args: ['--version'],
  });
  const bind = args.indexOf('/opt/hostedtoolcache/node/20.0.0/x64');
  assert.ok(bind > 0);
  assert.equal(args[bind - 1], '--ro-bind');
  assert.equal(args[bind + 1], '/opt/hostedtoolcache/node/20.0.0/x64');
});

test('pid namespace proof requires a different ns inode than the host', () => {
  assert.equal(isPidNamespaceProven('pid:[4026531836]', 'pid:[4026532001]\n'), true);
  assert.equal(isPidNamespaceProven('pid:[4026531836]', 'pid:[4026531836]'), false);
  assert.equal(isPidNamespaceProven(null, 'pid:[4026532001]'), false);
  assert.equal(isPidNamespaceProven('pid:[4026531836]', 'not-a-namespace'), false);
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
test('sandbox PATH includes the bound runtime bin directory for tools outside /usr', () => {
  const base = {
    workspaceRoot: '/srv/workspaces/owner/repo',
    cwd: '/srv/workspaces/owner/repo',
    env: {},
    args: ['--version'],
  };
  const pathOf = (args: string[]) => {
    const idx = args.findIndex((v, i) => v === '--setenv' && args[i + 1] === 'PATH');
    assert.ok(idx >= 0);
    return args[idx + 2];
  };
  assert.equal(
    pathOf(buildBubblewrapArgs({ ...base, executable: '/tools/node/bin/node' })),
    '/tools/node/bin:/usr/local/bin:/usr/bin:/bin',
  );
  assert.equal(
    pathOf(buildBubblewrapArgs({ ...base, executable: '/usr/local/bin/node' })),
    '/usr/local/bin:/usr/bin:/bin',
  );
  assert.equal(
    pathOf(buildBubblewrapArgs({ ...base, executable: '/bin/cat' })),
    '/usr/local/bin:/usr/bin:/bin',
  );
});
