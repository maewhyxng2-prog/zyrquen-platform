import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  applyApprovedPlan,
  createAppTemplatePlan,
  listSnapshots,
  listWorkspaceFiles,
  probeAndroidToolchain,
  probeSandboxStorage,
  readWorkspaceFile,
  resolveSafeFilePath,
  resolveWorkspaceDir,
  rollbackSnapshot,
  validateRelativePath,
  validateWorkspaceId,
  writeWorkspaceFileWithSnapshot,
} from './appBuilder.ts';

async function withTempDataDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-appbuilder-test-'));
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

test('rejects invalid workspace ids and path traversal attempts', () => {
  assert.throws(() => validateWorkspaceId('../escape'), /INVALID_WORKSPACE_ID/);
  assert.throws(() => validateWorkspaceId('a/b'), /INVALID_WORKSPACE_ID/);
  assert.throws(() => validateRelativePath('../secret.txt'), /PATH_TRAVERSAL_BLOCKED/);
  assert.throws(() => validateRelativePath('/etc/passwd'), /PATH_TRAVERSAL_BLOCKED/);
  assert.throws(() => validateRelativePath('.zyrquen/plans/x.json'), /PATH_TRAVERSAL_BLOCKED/);
  assert.throws(() => validateRelativePath('src/../../outside'), /PATH_TRAVERSAL_BLOCKED/);
});

test('blocks symlink escape outside sandbox workspace', async () => {
  await withTempDataDir(async (dir) => {
    const wsReal = await resolveWorkspaceDir('symlink-test', true);
    const outsideFile = path.join(dir, 'outside-secret.txt');
    await fs.writeFile(outsideFile, 'secret', 'utf8');
    const linkPath = path.join(wsReal, 'escape-link.txt');
    await fs.symlink(outsideFile, linkPath);

    await assert.rejects(
      () => resolveSafeFilePath(wsReal, 'escape-link.txt'),
      /SYMLINK_ESCAPE_BLOCKED/,
    );
  });
});

test('generates deterministic template plan with approval=false and enforces ApprovalGate', async () => {
  await withTempDataDir(async () => {
    const { plan } = await createAppTemplatePlan(
      'สร้างแอปจัดการรายรับรายจ่าย มีหน้า Dashboard เพิ่มรายการ ค้นหา และบันทึกข้อมูล',
      'demo-expense-app',
    );
    assert.equal(plan.planSource, 'deterministic_template');
    assert.equal(plan.isAiGenerated, false);
    assert.equal(plan.approved, false);
    assert.equal(plan.executionAllowed, false);
    assert.equal(plan.templateId, 'expense_tracker_web');
    assert.equal(plan.capacitorScaffoldIncluded, true);
    assert.ok(plan.files.some((f) => f.path === 'src/App.tsx'));
    assert.ok(plan.files.some((f) => f.path === 'capacitor.config.ts'));

    // Reject unapproved apply
    await assert.rejects(
      () =>
        applyApprovedPlan({
          workspaceId: plan.workspaceId,
          planId: plan.planId,
          planSha256: plan.planSha256,
          confirmedByButton: false,
        }),
      /APPROVAL_REQUIRED/,
    );

    // Reject tampered hash
    await assert.rejects(
      () =>
        applyApprovedPlan({
          workspaceId: plan.workspaceId,
          planId: plan.planId,
          planSha256: '0'.repeat(64),
          confirmedByButton: true,
        }),
      /PLAN_HASH_MISMATCH/,
    );
  });
});

test('applies approved plan, creates snapshots/diffs/SHA-256, edits, and rolls back atomically', async () => {
  await withTempDataDir(async () => {
    const { plan } = await createAppTemplatePlan(
      'สร้างแอปจัดการรายรับรายจ่าย มีหน้า Dashboard เพิ่มรายการ ค้นหา และบันทึกข้อมูล',
      'expense-full-flow',
    );
    const applied = await applyApprovedPlan({
      workspaceId: plan.workspaceId,
      planId: plan.planId,
      planSha256: plan.planSha256,
      confirmedByButton: true,
    });
    assert.equal(applied.approved, true);
    assert.ok(applied.files.length >= 10);
    assert.ok(applied.diffs.some((d) => d.path === 'src/App.tsx' && d.unifiedDiff.includes('+export default function App')));

    const originalReadme = await readWorkspaceFile(plan.workspaceId, 'README.md');
    assert.match(originalReadme.content, /จัดการรายรับรายจ่าย/);

    // Edit existing file -> produces new snapshot + unified diff
    const edited = await writeWorkspaceFileWithSnapshot(
      plan.workspaceId,
      'README.md',
      '# Modified by test\nLine 2\n',
      'test_edit',
    );
    assert.notEqual(edited.diff.beforeSha256, edited.diff.afterSha256);
    assert.match(edited.diff.unifiedDiff, /\+# Modified by test/);

    // Atomic rollback of the edit restores exact original README bytes
    const rolledBackEdit = await rollbackSnapshot(plan.workspaceId, edited.snapshot.snapshotId);
    assert.deepEqual(rolledBackEdit.restored, ['README.md']);
    const afterRollback = await readWorkspaceFile(plan.workspaceId, 'README.md');
    assert.equal(afterRollback.sha256, originalReadme.sha256);

    // Atomic rollback of initial apply removes all newly created files
    const rolledBackApply = await rollbackSnapshot(plan.workspaceId, applied.snapshot.snapshotId);
    assert.ok(rolledBackApply.removed.includes('src/App.tsx'));
    const remainingFiles = await listWorkspaceFiles(plan.workspaceId);
    assert.equal(remainingFiles.length, 0);

    const snaps = await listSnapshots(plan.workspaceId);
    assert.ok(snaps.length >= 2);
  });
});

test('probes sandbox storage writability and reports Android toolchain honestly', async () => {
  await withTempDataDir(async () => {
    const storage = probeSandboxStorage();
    assert.equal(storage.dataDirWritable, true);
    assert.ok(storage.sandboxRoot.endsWith(path.join('sandbox_workspaces')));

    const android = probeAndroidToolchain();
    assert.equal(typeof android.ready, 'boolean');
    assert.ok(Array.isArray(android.blockers));
  });
});
