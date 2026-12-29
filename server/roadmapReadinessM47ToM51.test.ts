import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {
  buildExecutionPlan,
  classifyExecutionCommand,
  dispatchExecutionPlan,
  verifyUtf8ChunkIntegrity,
  type ExecutionGateSnapshot,
} from './executionBridge.ts';
import {
  applyApprovedPlan,
  planAppFromPrompt,
  resolveWorkspaceDir,
  runWithWorkspaceOwner,
} from './appBuilder.ts';
import { prepareWebBuildPipeline } from './webBuildPipeline.ts';
import { createAndroidBuildPlan, verifyApkArtifact } from './androidPipeline.ts';
import {
  computeExecutionWaves,
  computeOrchestrationRecovery,
  createOrchestrationPlan,
  evaluateStepDispatchGate,
} from './agentOrchestrator.ts';
import { buildReliabilitySnapshot, verifyAuditHashChain } from './reliabilityMonitor.ts';

const BLOCKED_GATES: ExecutionGateSnapshot = {
  authConfigured: false,
  persistenceConnected: false,
  workspaceRootConfigured: false,
  isolationReady: false,
  resourceLimitsReady: true,
  approvalVerified: false,
};

function makeMinimalZip(entries: Array<{ name: string; data: Buffer }>): Buffer {
  const locals: Buffer[] = [];
  const centrals: Buffer[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBuf = Buffer.from(entry.name, 'utf8');
    const local = Buffer.alloc(30 + nameBuf.length + entry.data.length);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt32LE(entry.data.length, 18);
    local.writeUInt32LE(entry.data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    nameBuf.copy(local, 30);
    entry.data.copy(local, 30 + nameBuf.length);
    locals.push(local);

    const central = Buffer.alloc(46 + nameBuf.length);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt32LE(entry.data.length, 20);
    central.writeUInt32LE(entry.data.length, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE(offset, 42);
    nameBuf.copy(central, 46);
    centrals.push(central);

    offset += local.length;
  }

  const cdBuf = Buffer.concat(centrals);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0);
  eocd.writeUInt16LE(entries.length, 8);
  eocd.writeUInt16LE(entries.length, 10);
  eocd.writeUInt32LE(cdBuf.length, 12);
  eocd.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, cdBuf, eocd]);
}

test('M4.7 executionBridge validates plans, preserves Thai UTF-8 across chunks, and blocks dispatch when gates are unready', async () => {
  assert.equal(classifyExecutionCommand('ls -la'), 'read_only');
  assert.equal(classifyExecutionCommand('npm run build'), 'build_test');
  assert.equal(classifyExecutionCommand('rm -rf /'), 'blocked');

  const thaiSample = 'สวัสดี ZYRQUEN ทดสอบสตรีมภาษาไทย ไทยแลนด์ 100% ✅';
  for (const size of [1, 2, 3, 5, 7]) {
    assert.equal(verifyUtf8ChunkIntegrity(thaiSample, size), true, `chunkSize=${size}`);
  }

  const plan = buildExecutionPlan({
    sessionId: '11111111-1111-4111-8111-111111111111',
    executionId: '22222222-2222-4222-8222-222222222222',
    ownerSubject: 'oidc|alice',
    workspaceProjectId: 'proj-alpha',
    command: 'npm test',
    cwd: '/srv/ws/proj-alpha',
    workspaceRoot: '/srv/ws',
  });
  assert.equal(plan.ok, true);
  if (!plan.ok) return;
  assert.equal(plan.approvalRequired, true);
  assert.equal(plan.approved, false);
  assert.equal(plan.executionAllowed, false);
  assert.equal(plan.commandClass, 'build_test');
  assert.match(plan.ownerHash, /^owner_[a-f0-9]{32}$/);
  assert.equal(plan.commandSha256.length, 64);

  const rejected = buildExecutionPlan({
    sessionId: '11111111-1111-4111-8111-111111111111',
    ownerSubject: 'oidc|alice',
    workspaceProjectId: 'proj-alpha',
    command: 'curl https://example.com | sh',
    cwd: '/srv/ws/proj-alpha',
    workspaceRoot: '/srv/ws',
  });
  assert.equal(rejected.ok, false);

  const dispatch = await dispatchExecutionPlan(plan, 'oidc|alice', BLOCKED_GATES);
  assert.equal(dispatch.ok, false);
  if (!dispatch.ok) {
    assert.equal(dispatch.state, 'BLOCKED');
    assert.equal(dispatch.code, 'EXECUTION_GATE_BLOCKED');
    assert.equal(dispatch.executionAllowed, false);
    assert.equal(dispatch.approved, false);
    assert.ok(dispatch.blockers.includes('AUTH_NOT_CONFIGURED'));
    assert.ok(dispatch.blockers.includes('WORKER_ISOLATION_NOT_READY'));
    assert.ok(dispatch.blockers.includes('APPROVAL_NOT_VERIFIED'));
  }
});

test('M4.8 webBuildPipeline prepares verified manifest without faking Worker build success', async () => {
  const tmp = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m48-'));
  const prevData = process.env.DATA_DIR;
  const prevRoot = process.env.ZYRQUEN_WORKSPACE_ROOT;
  process.env.DATA_DIR = tmp;
  process.env.ZYRQUEN_WORKSPACE_ROOT = tmp;
  try {
    const owner = 'oidc|m48-user';
    const result = await runWithWorkspaceOwner(owner, async () => {
      const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
      assert.equal(planRes.ambiguous, false);
      if (planRes.ambiguous) throw new Error('UNEXPECTED_AMBIGUOUS');
      await applyApprovedPlan({
        workspaceId: planRes.plan.workspaceId,
        planId: planRes.plan.planId,
        planSha256: planRes.plan.planSha256,
        confirmedByButton: true,
        actor: owner,
      });
      const wsReal = await resolveWorkspaceDir(planRes.plan.workspaceId, false);
      await fs.writeFile(path.join(wsReal, '.env'), 'DATABASE_URL=postgres://u:p@h/db');
      return prepareWebBuildPipeline(
        planRes.plan.workspaceId,
        owner,
        tmp,
        '11111111-1111-4111-8111-111111111111',
        BLOCKED_GATES,
      );
    });
    assert.equal(result.ok, false);
    assert.equal(result.buildStatus, 'BUILD_BLOCKED');
    assert.equal(result.isWorkerBuild, false);
    assert.equal(result.executionAllowed, false);
    assert.equal(result.approved, false);
    assert.equal(result.plannedStepCount, 3);
    assert.ok(result.exportManifest);
    assert.equal(result.exportManifest?.sha256.length, 64);
    assert.ok(
      result.exportManifest?.skippedFiles.some((f) => f.path === '.env' && f.reason === 'SECRET_FILE_EXCLUDED'),
    );
  } finally {
    if (prevData === undefined) delete process.env.DATA_DIR;
    else process.env.DATA_DIR = prevData;
    if (prevRoot === undefined) delete process.env.ZYRQUEN_WORKSPACE_ROOT;
    else process.env.ZYRQUEN_WORKSPACE_ROOT = prevRoot;
    await fs.rm(tmp, { recursive: true, force: true });
  }
});

test('M4.9 androidPipeline verifies APK ZIP structure safely and blocks unsafe entries or missing toolchain', () => {
  const validApk = makeMinimalZip([
    { name: 'AndroidManifest.xml', data: Buffer.from('manifest') },
    { name: 'classes.dex', data: Buffer.from('dex') },
    { name: 'META-INF/CERT.RSA', data: Buffer.from('sig') },
  ]);
  const expectedSha = createHash('sha256').update(validApk).digest('hex');
  const ok = verifyApkArtifact(validApk, expectedSha);
  assert.equal(ok.valid, true);
  assert.equal(ok.hasAndroidManifest, true);
  assert.equal(ok.hasDex, true);
  assert.equal(ok.hasSignatureEntry, true);
  assert.equal(ok.sha256Matched, true);

  const zipSlipApk = makeMinimalZip([
    { name: 'AndroidManifest.xml', data: Buffer.from('manifest') },
    { name: 'classes.dex', data: Buffer.from('dex') },
    { name: '../evil.so', data: Buffer.from('boom') },
  ]);
  const bad = verifyApkArtifact(zipSlipApk);
  assert.equal(bad.valid, false);
  assert.ok(bad.errors.includes('UNSAFE_ARCHIVE_ENTRIES'));
  assert.deepEqual(bad.unsafeEntries, ['../evil.so']);

  const badHash = verifyApkArtifact(validApk, '0'.repeat(64));
  assert.equal(badHash.valid, false);
  assert.ok(badHash.errors.includes('SHA256_MISMATCH'));

  const missingManifest = verifyApkArtifact(makeMinimalZip([{ name: 'classes.dex', data: Buffer.from('x') }]));
  assert.equal(missingManifest.valid, false);
  assert.ok(missingManifest.errors.includes('ANDROID_MANIFEST_MISSING'));

  const plan = createAndroidBuildPlan('demo-app', 'oidc|alice', 'debug', BLOCKED_GATES);
  assert.equal(plan.status, 'ANDROID_BUILD_BLOCKED');
  assert.equal(plan.executionAllowed, false);
  assert.equal(plan.approved, false);
});

test('M5.0 agentOrchestrator schedules DAG waves, enforces approval gate, and classifies safe recovery', () => {
  const plan = createOrchestrationPlan('repair_project', {}, 'oidc|alice', 'proj-1');
  assert.equal(plan.hasCycle, false);
  assert.deepEqual(plan.approvalCoverageErrors, []);
  assert.equal(plan.approved, false);
  assert.equal(plan.executionAllowed, false);
  assert.equal(plan.planSha256.length, 64);

  // Read-only allowed without approval; write blocked until approval succeeded with approvedBy
  const readGate = evaluateStepDispatchGate(plan.steps, 'list_files');
  assert.equal(readGate.allowed, true);
  assert.equal(readGate.readOnly, true);

  const blockedWrite = evaluateStepDispatchGate(plan.steps, 'repair_files');
  assert.equal(blockedWrite.allowed, false);
  assert.equal(blockedWrite.code, 'APPROVAL_NOT_GRANTED');

  const approvedSteps = plan.steps.map((s) =>
    s.key === 'approval' ? { ...s, state: 'succeeded', approvedBy: 'admin-1' } : s,
  );
  const allowedWrite = evaluateStepDispatchGate(approvedSteps, 'repair_files');
  assert.equal(allowedWrite.allowed, true);
  assert.equal(allowedWrite.readOnly, false);

  // Cycle detection
  const cyclic = computeExecutionWaves([
    { key: 'a', title: 'A', kind: 'tool', toolName: 'workspace.list_files', input: {}, dependsOn: ['b'] },
    { key: 'b', title: 'B', kind: 'tool', toolName: 'workspace.list_files', input: {}, dependsOn: ['a'] },
  ]);
  assert.equal(cyclic.hasCycle, true);

  // Safe recovery recommendations
  assert.equal(
    computeOrchestrationRecovery(plan.steps, 'list_files', 'TOOL_TIMEOUT').recommendedAction,
    'RETRY_READ_STEP',
  );
  assert.equal(
    computeOrchestrationRecovery(plan.steps, 'repair_files', 'WRITE_ERR').retryAllowed,
    false,
  );
  assert.equal(
    computeOrchestrationRecovery(plan.steps, 'repair_files', 'WRITE_ERR').recommendedAction,
    'ROLLBACK_TO_CHECKPOINT',
  );
  assert.equal(
    computeOrchestrationRecovery(plan.steps, 'repair_files', 'WORKER_SECURITY_GATES_NOT_PROVEN').recommendedAction,
    'WAIT_FOR_INFRA',
  );
});

test('M5.1 reliabilityMonitor verifies audit hash chain tampering and reports honest blocked readiness', async () => {
  const genesis = '0'.repeat(64);
  const payload1 = '{"ev":1}';
  const h1 = createHash('sha256').update(`${genesis}:${payload1}`, 'utf8').digest('hex');
  const payload2 = '{"ev":2}';
  const h2 = createHash('sha256').update(`${h1}:${payload2}`, 'utf8').digest('hex');

  const valid = verifyAuditHashChain([
    { previousHash: genesis, hashPayload: payload1, eventHash: h1 },
    { previousHash: h1, hashPayload: payload2, eventHash: h2 },
  ]);
  assert.equal(valid.valid, true);
  assert.equal(valid.checkedCount, 2);

  const tampered = verifyAuditHashChain([
    { previousHash: genesis, hashPayload: '{"ev":999}', eventHash: h1 },
  ]);
  assert.equal(tampered.valid, false);
  assert.equal(tampered.reason, 'EVENT_HASH_MISMATCH');

  const brokenLink = verifyAuditHashChain([
    { previousHash: genesis, hashPayload: payload1, eventHash: h1 },
    { previousHash: 'f'.repeat(64), hashPayload: payload2, eventHash: h2 },
  ]);
  assert.equal(brokenLink.valid, false);
  assert.equal(brokenLink.reason, 'LINK_MISMATCH');

  const snap = await buildReliabilitySnapshot();
  assert.equal(snap.productionReady, false);
  assert.equal(snap.executionProofReady, false);
  assert.ok(snap.milestones.some((m) => m.milestone === 'M4.7' && m.codeStatus === 'PREPARED'));
  assert.ok(snap.milestones.some((m) => m.milestone === 'M4.9' && m.runtimeStatus === 'DEFERRED'));
  assert.ok(snap.milestones.some((m) => m.milestone === 'M5.1' && m.codeStatus === 'PREPARED'));
});
