import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  applyApprovedPlan,
  createWorkspaceFileWithSnapshot,
  deleteWorkspaceFileWithSnapshot,
  planAppFromPrompt,
  readWorkspaceFile,
  resolveWorkspaceDir,
  rollbackSnapshot,
  searchWorkspaceFiles,
  writeWorkspaceFileWithSnapshot,
} from './appBuilder.ts';
import { buildSandboxPreviewHtml, diagnoseAndProposeRepairs } from './appPreview.ts';

async function withTempDataDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m43-test-'));
  const prevDataDir = process.env.DATA_DIR;
  const prevWsRoot = process.env.ZYRQUEN_WORKSPACE_ROOT;
  process.env.DATA_DIR = dir;
  delete process.env.ZYRQUEN_WORKSPACE_ROOT;
  try {
    return await fn(dir);
  } finally {
    if (prevDataDir === undefined) delete process.env.DATA_DIR;
    else process.env.DATA_DIR = prevDataDir;
    if (prevWsRoot === undefined) delete process.env.ZYRQUEN_WORKSPACE_ROOT;
    else process.env.ZYRQUEN_WORKSPACE_ROOT = prevWsRoot;
    await fs.rm(dir, { recursive: true, force: true });
  }
}

test('buildSandboxPreviewHtml bundles clean React app with strict CSP and refuses unsafe code', async () => {
  await withTempDataDir(async () => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    const preview = await buildSandboxPreviewHtml(planRes.plan.workspaceId);
    assert.equal(preview.ok, true);
    assert.equal(preview.mode, 'client_sandbox_esbuild');
    assert.equal(preview.isWorkerBuild, false);
    assert.ok(preview.bundleBytes > 10_000);
    assert.match(preview.html, /default-src 'none'/);
    assert.match(preview.html, /จัดการสินค้าในร้านค้า/);

    // Clean diagnose passes
    const diagClean = await diagnoseAndProposeRepairs(planRes.plan.workspaceId);
    assert.equal(diagClean.ok, true);
    assert.equal(diagClean.previewReady, true);
    assert.equal(diagClean.repairProposals.length, 0);

    // Inject broken dangerous file -> preview must FAIL CLOSED with repair proposals
    await writeWorkspaceFileWithSnapshot(
      planRes.plan.workspaceId,
      'src/unsafe.ts',
      'const x = { ;\neval("alert(1)");\n',
      'inject_bad',
    );
    await assert.rejects(
      () => buildSandboxPreviewHtml(planRes.plan.workspaceId),
      /PREVIEW_BLOCKED_BY_VERIFY/,
    );

    const diagBad = await diagnoseAndProposeRepairs(planRes.plan.workspaceId);
    assert.equal(diagBad.ok, false);
    assert.equal(diagBad.previewReady, false);
    assert.ok(diagBad.repairProposals.some((p) => p.rule === 'PARSE_ERROR' && p.path === 'src/unsafe.ts'));
    assert.ok(diagBad.repairProposals.some((p) => p.rule === 'EVAL_CALL' && p.path === 'src/unsafe.ts'));
  });
});

test('create/delete file take Snapshots, emit Unified Diffs, and rollback atomically', async () => {
  await withTempDataDir(async () => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการรายรับรายจ่าย');
    assert.equal(planRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    const created = await createWorkspaceFileWithSnapshot(
      planRes.plan.workspaceId,
      'src/helper.ts',
      'export const currency = "THB";\n',
      'test_create',
    );
    assert.equal(created.diff.action, 'create');
    assert.match(created.diff.unifiedDiff, /\+export const currency = "THB";/);

    await assert.rejects(
      () =>
        createWorkspaceFileWithSnapshot(
          planRes.plan.workspaceId,
          'src/helper.ts',
          'duplicate',
          'dup_create',
        ),
      /FILE_ALREADY_EXISTS/,
    );

    const originalHelper = await readWorkspaceFile(planRes.plan.workspaceId, 'src/helper.ts');
    const deleted = await deleteWorkspaceFileWithSnapshot(
      planRes.plan.workspaceId,
      'src/helper.ts',
      'test_delete',
    );
    assert.equal(deleted.diff.action, 'delete');
    assert.match(deleted.diff.unifiedDiff, /-export const currency = "THB";/);
    await assert.rejects(
      () => readWorkspaceFile(planRes.plan.workspaceId, 'src/helper.ts'),
      /FILE_NOT_FOUND/,
    );

    // Atomic rollback of delete restores exact original bytes
    await rollbackSnapshot(planRes.plan.workspaceId, deleted.snapshot.snapshotId);
    const restored = await readWorkspaceFile(planRes.plan.workspaceId, 'src/helper.ts');
    assert.equal(restored.sha256, originalHelper.sha256);

    // Atomic rollback of create removes the file again
    await rollbackSnapshot(planRes.plan.workspaceId, created.snapshot.snapshotId);
    await assert.rejects(
      () => readWorkspaceFile(planRes.plan.workspaceId, 'src/helper.ts'),
      /FILE_NOT_FOUND/,
    );
  });
});

test('searchWorkspaceFiles finds matching lines and excludes secrets and symlinks', async () => {
  await withTempDataDir(async (tmpDir) => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    const wsReal = await resolveWorkspaceDir(planRes.plan.workspaceId, false);
    const outside = path.join(tmpDir, 'outside.txt');
    await fs.writeFile(outside, 'ProductItem outside leak\n', 'utf8');
    await fs.symlink(outside, path.join(wsReal, 'escape-search.txt'));
    await fs.writeFile(path.join(wsReal, '.env'), 'ProductItem=secret_value\n', 'utf8');

    const res = await searchWorkspaceFiles(planRes.plan.workspaceId, 'ProductItem');
    assert.ok(res.matches.length >= 2);
    assert.ok(res.matches.some((m) => m.path === 'src/types.ts'));
    assert.ok(res.matches.every((m) => m.path !== '.env' && m.path !== 'escape-search.txt'));
  });
});
