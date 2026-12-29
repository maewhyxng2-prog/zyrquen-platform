import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  applyApprovedPlan,
  getSnapshotDiff,
  planAppFromPrompt,
  writeWorkspaceFileWithSnapshot,
} from './appBuilder.ts';

async function withTempDataDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m44-test-'));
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

test('getSnapshotDiff returns saved unified diff for single-file edit and multi-file apply', async () => {
  await withTempDataDir(async () => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    const applied = await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    const applyDiff = await getSnapshotDiff(
      planRes.plan.workspaceId,
      applied.snapshot.snapshotId,
    );
    assert.equal(applyDiff.snapshotId, applied.snapshot.snapshotId);
    assert.equal(applyDiff.diffs.length, applied.diffs.length);
    assert.ok(applyDiff.diffs.some((d) => d.path === 'src/App.tsx'));

    await writeWorkspaceFileWithSnapshot(
      planRes.plan.workspaceId,
      'src/note.txt',
      'line one\n',
      'ui_create',
    );
    const edited = await writeWorkspaceFileWithSnapshot(
      planRes.plan.workspaceId,
      'src/note.txt',
      'line one\n// updated for m44 diff check\n',
      'ui_edit',
    );
    const editDiff = await getSnapshotDiff(
      planRes.plan.workspaceId,
      edited.snapshot.snapshotId,
    );
    assert.equal(editDiff.snapshotId, edited.snapshot.snapshotId);
    assert.equal(editDiff.diffs.length, 1);
    assert.equal(editDiff.diffs[0]?.path, 'src/note.txt');
    assert.equal(editDiff.diffs[0]?.action, 'update');
    assert.match(editDiff.diffs[0]?.unifiedDiff ?? '', /\+\/\/ updated for m44 diff check/);
  });
});

test('getSnapshotDiff rejects invalid snapshot IDs and path traversal attempts', async () => {
  await withTempDataDir(async () => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    await assert.rejects(
      () => getSnapshotDiff(planRes.plan.workspaceId, '../secrets'),
      /INVALID_SNAPSHOT_ID/,
    );
    await assert.rejects(
      () => getSnapshotDiff(planRes.plan.workspaceId, 'snap_invalid/../../etc/passwd'),
      /INVALID_SNAPSHOT_ID/,
    );
  });
});

test('getSnapshotDiff throws DIFF_NOT_FOUND for valid format but missing snapshot', async () => {
  await withTempDataDir(async () => {
    const planRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(planRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: planRes.plan.workspaceId,
      planId: planRes.plan.planId,
      planSha256: planRes.plan.planSha256,
      confirmedByButton: true,
    });

    await assert.rejects(
      () => getSnapshotDiff(planRes.plan.workspaceId, 'snap_1700000000000_abcdef'),
      /DIFF_NOT_FOUND/,
    );
  });
});
