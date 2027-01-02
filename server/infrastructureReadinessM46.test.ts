import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { readAuthConfig, readPublicAuthConfig } from './auth.ts';
import { persistenceHealth } from './persistence.ts';
import {
  applyApprovedPlan,
  listWorkspaces,
  planAppFromPrompt,
  probeAndroidToolchain,
  resolveSafeFilePath,
  resolveWorkspaceDir,
  rollbackSnapshot,
  runWithWorkspaceOwner,
  writeWorkspaceFileWithSnapshot,
} from './appBuilder.ts';
import {
  buildOwnerEvidenceRelativeCwd,
  inspectWorkspaceEvidence,
  ownerNamespaceSegment,
} from './terminalEvidence.ts';
import { exportWorkspaceZip } from './workspaceExport.ts';
import { probeIsolation, buildBubblewrapArgs } from './workerIsolation.ts';
import { probeResourceLimits } from './resourceLimits.ts';
import { validateWorkerJob } from './workerPolicy.ts';
import { runWorkerJob } from './workerRunner.ts';

async function withTempRoots<T>(fn: (dirs: { dataDir: string; outsideDir: string }) => Promise<T>): Promise<T> {
  const dataDir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m46-data-'));
  const outsideDir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m46-outside-'));
  const prevDataDir = process.env.DATA_DIR;
  const prevWsRoot = process.env.ZYRQUEN_WORKSPACE_ROOT;
  process.env.DATA_DIR = dataDir;
  process.env.ZYRQUEN_WORKSPACE_ROOT = dataDir;
  try {
    return await fn({ dataDir, outsideDir });
  } finally {
    if (prevDataDir === undefined) delete process.env.DATA_DIR;
    else process.env.DATA_DIR = prevDataDir;
    if (prevWsRoot === undefined) delete process.env.ZYRQUEN_WORKSPACE_ROOT;
    else process.env.ZYRQUEN_WORKSPACE_ROOT = prevWsRoot;
    await fs.rm(dataDir, { recursive: true, force: true });
    await fs.rm(outsideDir, { recursive: true, force: true });
  }
}

test('M4.6 auth config fails closed when OIDC env vars are missing and rejects insecure HTTP in production', () => {
  assert.equal(readAuthConfig({ NODE_ENV: 'production' }), null);
  const pub = readPublicAuthConfig({ NODE_ENV: 'production' });
  assert.equal(pub.configured, false);
  if (!pub.configured) {
    assert.ok(pub.blockers.includes('AUTH_JWKS_URL_NOT_CONFIGURED'));
    assert.ok(pub.blockers.includes('AUTH_ISSUER_NOT_CONFIGURED'));
    assert.ok(pub.blockers.includes('AUTH_AUDIENCE_NOT_CONFIGURED'));
    assert.ok(pub.blockers.includes('AUTH_CLIENT_ID_NOT_CONFIGURED'));
  }
  assert.equal(
    readAuthConfig({
      NODE_ENV: 'production',
      ZYRQUEN_AUTH_JWKS_URL: 'http://localhost:3100/.well-known/jwks.json',
      ZYRQUEN_AUTH_ISSUER: 'http://localhost:3100',
      ZYRQUEN_AUTH_AUDIENCE: 'https://api.example.com',
    }),
    null,
  );
});

test('M4.6 workspace and workflow routers enforce requireAuth and owner_subject isolation', async () => {
  const [wsSource, wfSource] = await Promise.all([
    fs.readFile(new URL('./workspace.ts', import.meta.url), 'utf8'),
    fs.readFile(new URL('./workflow.ts', import.meta.url), 'utf8'),
  ]);
  assert.ok(wsSource.includes('router.use(requireAuth())'));
  assert.ok(wsSource.includes('WHERE owner_subject=$1'));
  assert.ok(wfSource.includes('router.use(requireAuth())'));
  assert.ok(wfSource.includes('requireAdmin()'));
  assert.ok(wfSource.includes('owner_subject=$1'));
});

test('M4.6 persistence reports honest unconfigured state when DATABASE_URL and Cloud SQL are absent', async () => {
  const keys = ['DATABASE_URL', 'SQL_HOST', 'SQL_USER', 'SQL_PASSWORD', 'SQL_DB_NAME'] as const;
  const saved = new Map<string, string | undefined>();
  for (const key of keys) {
    saved.set(key, process.env[key]);
    delete process.env[key];
  }
  try {
    assert.deepEqual(await persistenceHealth(), { configured: false, connected: false });
  } finally {
    for (const key of keys) {
      const prev = saved.get(key);
      if (prev !== undefined) process.env[key] = prev;
    }
  }
});

test('M4.6 workspace blocks path traversal, symlink escape, allows ..prefixed safe filenames, and recovers snapshots', async () => {
  await withTempRoots(async ({ dataDir, outsideDir }) => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    const applied = await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });
    assert.ok(applied.snapshot.snapshotId);

    const wsReal = await resolveWorkspaceDir(planRes.plan.workspaceId, false);
    assert.ok(wsReal.startsWith(dataDir + path.sep));

    // Legitimate filename starting with .. stays inside root
    const safeDotDot = await resolveSafeFilePath(wsReal, 'src/..notes.txt');
    assert.equal(safeDotDot.safeRel, 'src/..notes.txt');

    // Path traversal blocked
    await assert.rejects(() => resolveSafeFilePath(wsReal, '../escape.txt'));
    await assert.rejects(() => resolveWorkspaceDir('../escape', false));

    // Symlink escape blocked
    const secretFile = path.join(outsideDir, 'secret.txt');
    await fs.writeFile(secretFile, 'SECRET_DATA');
    await fs.symlink(secretFile, path.join(wsReal, 'leak.txt'));
    await assert.rejects(() => resolveSafeFilePath(wsReal, 'leak.txt'), /SYMLINK_ESCAPE_BLOCKED/);

    // Write + rollback recovery test
    await writeWorkspaceFileWithSnapshot(planRes.plan.workspaceId, 'src/persist.txt', 'v1\n', 'm46_create');
    const v2 = await writeWorkspaceFileWithSnapshot(planRes.plan.workspaceId, 'src/persist.txt', 'v2\n', 'm46_edit');
    assert.equal(
      await fs.readFile(path.join(wsReal, 'src/persist.txt'), 'utf8'),
      'v2\n',
    );
    await rollbackSnapshot(planRes.plan.workspaceId, v2.snapshot.snapshotId);
    assert.equal(
      await fs.readFile(path.join(wsReal, 'src/persist.txt'), 'utf8'),
      'v1\n',
    );

    // Export skips symlinks and .env secrets
    await fs.writeFile(path.join(wsReal, '.env'), 'DATABASE_URL=postgres://user:pass@host/db');
    const exported = await exportWorkspaceZip(planRes.plan.workspaceId);
    assert.ok(exported.skippedFiles.some((f) => f.path === 'leak.txt' && f.reason === 'SYMLINK_EXCLUDED'));
    assert.ok(exported.skippedFiles.some((f) => f.path === '.env' && f.reason === 'SECRET_FILE_EXCLUDED'));
    assert.equal(exported.sha256.length, 64);
  });
});

test('M4.6 worker isolation stays fail-closed without bubblewrap and hardens bwrap profile', async () => {
  const [iso, res] = await Promise.all([probeIsolation(), probeResourceLimits()]);
  assert.equal(typeof iso.isolationReady, 'boolean');
  assert.equal(typeof res.resourceLimitsReady, 'boolean');
  if (!iso.executables.bubblewrap) {
    assert.equal(iso.isolationReady, false);
    assert.ok(iso.blockers.includes('ISOLATION_BACKEND_INSUFFICIENT'));
    const job = validateWorkerJob({ command: 'echo test', cwd: '.', workspaceRoot: process.cwd() });
    assert.equal(job.valid, true);
    if (job.valid) {
      const result = await runWorkerJob(job.value);
      assert.equal(result.status, 'REJECTED');
      assert.equal(result.reason, 'WORKER_SECURITY_GATES_NOT_PROVEN');
    }
  }
  const bwrapArgs = buildBubblewrapArgs({
    workspaceRoot: '/srv/ws/u1',
    cwd: '/srv/ws/u1/proj',
    env: { LD_PRELOAD: '/evil.so', NODE_OPTIONS: '--inspect', NODE_ENV: 'production' },
    executable: '/usr/local/bin/node',
    args: ['-v'],
  });
  assert.ok(bwrapArgs.includes('--cap-drop'));
  assert.ok(bwrapArgs.includes('--unshare-user'));
  assert.ok(bwrapArgs.includes('--unshare-net'));
  assert.ok(bwrapArgs.includes('--unshare-pid'));
  assert.ok(bwrapArgs.includes('--clearenv'));
  assert.ok(!bwrapArgs.includes('/evil.so'));
  assert.ok(!bwrapArgs.includes('--inspect'));
});

test('M4.6 android toolchain probe accurately reflects host availability', () => {
  const status = probeAndroidToolchain();
  assert.equal(status.ready, status.blockers.length === 0);
  if (!status.java) assert.ok(status.blockers.includes('JAVA_MISSING'));
  if (!status.gradle) assert.ok(status.blockers.includes('GRADLE_MISSING'));
  if (!status.adb) assert.ok(status.blockers.includes('ANDROID_ADB_MISSING'));
});

test('M4.6.1 terminal evidence isolates directories by owner and blocks cross-owner symlinks', async () => {
  await withTempRoots(async ({ dataDir }) => {
    const alice = 'oidc|alice@example.com';
    const bob = 'oidc|bob/../../escape';
    const aliceSeg = ownerNamespaceSegment(alice);
    const bobSeg = ownerNamespaceSegment(bob);
    assert.match(aliceSeg, /^owner_[a-f0-9]{32}$/);
    assert.match(bobSeg, /^owner_[a-f0-9]{32}$/);
    assert.notEqual(aliceSeg, bobSeg);
    assert.throws(() => ownerNamespaceSegment('   '), /AUTH_IDENTITY_MISSING/);

    const aliceRel = buildOwnerEvidenceRelativeCwd(alice, 'shared-proj');
    const bobRel = buildOwnerEvidenceRelativeCwd(bob, 'shared-proj');
    assert.equal(aliceRel, `owners/${aliceSeg}/projects/shared-proj`);
    assert.equal(bobRel, `owners/${bobSeg}/projects/shared-proj`);

    const aliceDir = path.join(dataDir, aliceRel);
    const bobDir = path.join(dataDir, bobRel);
    await fs.mkdir(aliceDir, { recursive: true });
    await fs.mkdir(bobDir, { recursive: true });
    await fs.writeFile(path.join(aliceDir, 'alice-only.txt'), 'alice-secret');
    await fs.writeFile(path.join(bobDir, 'bob-only.txt'), 'bob-secret');

    const aliceEv = await inspectWorkspaceEvidence(dataDir, 'shared-proj', aliceRel);
    const bobEv = await inspectWorkspaceEvidence(dataDir, 'shared-proj', bobRel);
    assert.equal(aliceEv.ok, true);
    assert.equal(bobEv.ok, true);
    if (aliceEv.ok && bobEv.ok) {
      assert.deepEqual(aliceEv.files.map((f) => f.path), ['alice-only.txt']);
      assert.deepEqual(bobEv.files.map((f) => f.path), ['bob-only.txt']);
    }

    // Cross-owner symlink inside same workspace root must be rejected
    const malloryRel = buildOwnerEvidenceRelativeCwd('oidc|mallory', 'shared-proj');
    const malloryOwnerDir = path.join(dataDir, 'owners', ownerNamespaceSegment('oidc|mallory'));
    await fs.mkdir(path.dirname(malloryOwnerDir), { recursive: true });
    await fs.symlink(path.join(dataDir, 'owners', aliceSeg), malloryOwnerDir, 'dir');
    const malloryEv = await inspectWorkspaceEvidence(dataDir, 'shared-proj', malloryRel);
    assert.equal(malloryEv.ok, false);
    if (!malloryEv.ok) assert.equal(malloryEv.code, 'CWD_OUTSIDE_WORKSPACE');
  });
});

test('M4.6.1 app builder isolates workspaces by owner, blocks cross-owner symlinks, and enforces requireAuth', async () => {
  await withTempRoots(async ({ dataDir }) => {
    const alice = 'sub-alice';
    const bob = 'sub-bob';

    const aliceWs = await runWithWorkspaceOwner(alice, async () => {
      const ws = await resolveWorkspaceDir('shared-app', true);
      await writeWorkspaceFileWithSnapshot('shared-app', 'src/owner.txt', 'alice', 'm461');
      return ws;
    });
    const bobWs = await runWithWorkspaceOwner(bob, async () => {
      const ws = await resolveWorkspaceDir('shared-app', true);
      await writeWorkspaceFileWithSnapshot('shared-app', 'src/owner.txt', 'bob', 'm461');
      return ws;
    });
    assert.notEqual(aliceWs, bobWs);
    assert.ok(aliceWs.startsWith(path.join(dataDir, 'sandbox_workspaces', 'owners', ownerNamespaceSegment(alice)) + path.sep));
    assert.ok(bobWs.startsWith(path.join(dataDir, 'sandbox_workspaces', 'owners', ownerNamespaceSegment(bob)) + path.sep));
    assert.equal(await fs.readFile(path.join(aliceWs, 'src/owner.txt'), 'utf8'), 'alice');
    assert.equal(await fs.readFile(path.join(bobWs, 'src/owner.txt'), 'utf8'), 'bob');

    // Unseen owner lists empty array without touching disk
    const charlieList = await runWithWorkspaceOwner('sub-charlie', () => listWorkspaces());
    assert.deepEqual(charlieList, []);

    // Symlinked owner directory must fail closed
    const malloryOwnerDir = path.join(
      dataDir,
      'sandbox_workspaces',
      'owners',
      ownerNamespaceSegment('sub-mallory'),
    );
    await fs.symlink(
      path.join(dataDir, 'sandbox_workspaces', 'owners', ownerNamespaceSegment(alice)),
      malloryOwnerDir,
      'dir',
    );
    await assert.rejects(
      () => runWithWorkspaceOwner('sub-mallory', () => resolveWorkspaceDir('shared-app', false)),
      /SYMLINK_ESCAPE_BLOCKED/,
    );
  });

  const serverSource = await fs.readFile(new URL('../server.ts', import.meta.url), 'utf8');
  assert.ok(serverSource.includes('buildOwnerEvidenceRelativeCwd(identity.subject, projectId, folder)'));
  assert.ok(serverSource.includes('appBuilderRouter.use(requireAuth())'));
  assert.ok(serverSource.includes('runWithWorkspaceOwner(identity.subject, () => next())'));
});
