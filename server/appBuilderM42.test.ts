import test from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {
  applyApprovedPlan,
  listWorkspaces,
  planAppFromPrompt,
  resolveWorkspaceDir,
  writeWorkspaceFileWithSnapshot,
} from './appBuilder.ts';
import { verifyWorkspaceCode } from './appVerify.ts';
import { exportWorkspaceZip } from './workspaceExport.ts';

async function withTempDataDir<T>(fn: (dir: string) => Promise<T>): Promise<T> {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'zyrquen-m42-test-'));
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

test('ambiguous prompt asks clarification questions and creates zero files or workspaces', async () => {
  await withTempDataDir(async () => {
    const res = await planAppFromPrompt('สร้างแอป');
    assert.equal(res.ambiguous, true);
    assert.equal(res.plan, null);
    assert.ok(res.clarificationQuestions.length >= 2);

    const workspaces = await listWorkspaces();
    assert.equal(workspaces.length, 0);
  });
});

test('generates two genuinely distinct CRUD apps plus custom AppSpec', async () => {
  await withTempDataDir(async () => {
    const expenseRes = await planAppFromPrompt('สร้างแอปจัดการรายรับรายจ่าย');
    const invRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    const customRes = await planAppFromPrompt('custom clinic tracker', 'clinic-queue-web', {
      appName: 'คิวคลินิก',
      workspaceId: 'clinic-queue-web',
      entityName: 'PatientQueue',
      entityLabel: 'คิวผู้ป่วย',
      views: { dashboard: true, list: true, form: true, search: true },
      fields: [
        { name: 'patientName', label: 'ชื่อผู้ป่วย', type: 'text', required: true },
        { name: 'queueNo', label: 'เลขคิว', type: 'number', required: true },
        { name: 'priority', label: 'ความเร่งด่วน', type: 'select', required: true, options: ['ปกติ', 'ด่วน'] },
        { name: 'called', label: 'เรียกแล้ว', type: 'boolean', required: false },
      ],
    });

    assert.equal(expenseRes.ambiguous, false);
    assert.equal(invRes.ambiguous, false);
    assert.equal(customRes.ambiguous, false);

    assert.equal(expenseRes.plan.templateId, 'expense_tracker_web');
    assert.equal(invRes.plan.templateId, 'inventory_web');
    assert.equal(customRes.plan.templateId, 'custom_spec_web');

    const getFile = (files: Array<{ path: string; content: string }>, target: string) =>
      files.find((f) => f.path === target)?.content ?? '';

    const expenseTypes = getFile(expenseRes.files, 'src/types.ts');
    const invTypes = getFile(invRes.files, 'src/types.ts');
    const customTypes = getFile(customRes.files, 'src/types.ts');

    assert.match(expenseTypes, /export interface CashflowEntry/);
    assert.match(expenseTypes, /amount: number;/);
    assert.match(invTypes, /export interface ProductItem/);
    assert.match(invTypes, /sku: string;/);
    assert.match(invTypes, /stock: number;/);
    assert.match(invTypes, /available: boolean;/);
    assert.match(customTypes, /export interface PatientQueue/);
    assert.match(customTypes, /patientName: string;/);

    const expenseStorage = getFile(expenseRes.files, 'src/storage.ts');
    const invStorage = getFile(invRes.files, 'src/storage.ts');
    assert.notEqual(expenseStorage, invStorage);
  });
});

test('verifyWorkspaceCode passes clean generated apps and catches syntax, dep, secret, and dangerous violations', async () => {
  await withTempDataDir(async () => {
    const invRes = await planAppFromPrompt('สร้างแอปจัดการสินค้าในร้านค้า');
    assert.equal(invRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: invRes.plan.workspaceId,
      planId: invRes.plan.planId,
      planSha256: invRes.plan.planSha256,
      confirmedByButton: true,
    });

    const cleanReport = await verifyWorkspaceCode(invRes.plan.workspaceId);
    assert.equal(cleanReport.ok, true);
    assert.equal(cleanReport.parserBackend, 'esbuild.transform');
    assert.equal(cleanReport.syntaxErrors.length, 0);
    assert.equal(cleanReport.dependencyViolations.length, 0);
    assert.equal(cleanReport.secretFindings.length, 0);
    assert.equal(cleanReport.dangerousFindings.length, 0);

    // Inject syntax error, secret, and dangerous eval
    const fakeKey = 'AKIA' + 'IOSFODNN7EXAMPLE';
    await writeWorkspaceFileWithSnapshot(
      invRes.plan.workspaceId,
      'src/bad.ts',
      `const broken = { ;\nconst k = "${fakeKey}";\neval("1+1");\n`,
      'test_bad_file',
    );
    // Inject disallowed dependency
    const pkgBad = JSON.stringify({
      name: 'bad',
      dependencies: { react: '^19.0.1', 'evil-unlisted-pkg': '^1.0.0' },
    });
    await writeWorkspaceFileWithSnapshot(
      invRes.plan.workspaceId,
      'package.json',
      pkgBad,
      'test_bad_dep',
    );

    const badReport = await verifyWorkspaceCode(invRes.plan.workspaceId);
    assert.equal(badReport.ok, false);
    assert.ok(badReport.syntaxErrors.some((f) => f.path === 'src/bad.ts'));
    assert.ok(badReport.dependencyViolations.some((f) => f.message.includes('evil-unlisted-pkg')));
    assert.ok(badReport.secretFindings.some((f) => f.rule === 'AWS_ACCESS_KEY'));
    assert.ok(badReport.dangerousFindings.some((f) => f.rule === 'EVAL_CALL'));
  });
});

test('exportWorkspaceZip excludes secrets, .env, .zyrquen, symlinks and produces valid CRC-32 ZIP verified by unzip -t', async () => {
  await withTempDataDir(async (tmpDir) => {
    const expRes = await planAppFromPrompt('สร้างแอปจัดการรายรับรายจ่าย');
    assert.equal(expRes.ambiguous, false);
    await applyApprovedPlan({
      workspaceId: expRes.plan.workspaceId,
      planId: expRes.plan.planId,
      planSha256: expRes.plan.planSha256,
      confirmedByButton: true,
    });

    const wsReal = await resolveWorkspaceDir(expRes.plan.workspaceId, false);
    const outsideFile = path.join(tmpDir, 'outside.txt');
    await fs.writeFile(outsideFile, 'outside secret', 'utf8');
    await fs.symlink(outsideFile, path.join(wsReal, 'escape-link.txt'));
    await fs.writeFile(path.join(wsReal, '.env'), 'SECRET_TOKEN=123456\n', 'utf8');
    await fs.writeFile(
      path.join(wsReal, 'leak.txt'),
      `token=${'ghp_' + 'a'.repeat(36)}\n`,
      'utf8',
    );

    const exported = await exportWorkspaceZip(expRes.plan.workspaceId);
    const computedSha = createHash('sha256').update(exported.buffer).digest('hex');
    assert.equal(exported.sha256, computedSha);
    assert.ok(exported.skippedFiles.some((s) => s.path === '.env' && s.reason === 'SECRET_FILE_EXCLUDED'));
    assert.ok(exported.skippedFiles.some((s) => s.path === 'escape-link.txt' && s.reason === 'SYMLINK_EXCLUDED'));
    assert.ok(exported.skippedFiles.some((s) => s.path === 'leak.txt' && s.reason === 'SECRET_CONTENT_EXCLUDED'));

    const zipPath = path.join(tmpDir, exported.filename);
    await fs.writeFile(zipPath, exported.buffer);

    const unzipTest = execFileSync('unzip', ['-t', zipPath], { encoding: 'utf8' });
    assert.match(unzipTest, /No errors detected in compressed data/);

    const zipList = execFileSync('unzip', ['-Z1', zipPath], { encoding: 'utf8' });
    assert.match(zipList, /expense-tracker-web\/src\/App\.tsx/);
    assert.doesNotMatch(zipList, /\.env/);
    assert.doesNotMatch(zipList, /\.zyrquen/);
    assert.doesNotMatch(zipList, /escape-link\.txt/);
    assert.doesNotMatch(zipList, /leak\.txt/);
  });
});
