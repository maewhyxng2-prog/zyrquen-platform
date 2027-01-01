import { AsyncLocalStorage } from 'node:async_hooks';
import { createHash, randomBytes } from 'node:crypto';
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import {
  generateCrudAppFiles,
  parsePromptToSpec,
  type AppSpec,
} from './appSpec.ts';
import { ownerNamespaceSegment } from './terminalEvidence.ts';

export type { AppSpec, AppSpecField, AppFieldType, AppSpecViews } from './appSpec.ts';

export interface AppTemplateFile {
  path: string;
  content: string;
  language: string;
}

export interface PlannedFileSummary {
  path: string;
  bytes: number;
  sha256: string;
  language: string;
  action: 'create' | 'update';
}

export interface AppBuilderPlan {
  planId: string;
  planSha256: string;
  workspaceId: string;
  appName: string;
  templateId: 'expense_tracker_web' | 'inventory_web' | 'custom_spec_web' | 'starter_web_app';
  templateLabel: string;
  target: 'web';
  capacitorScaffoldIncluded: boolean;
  planSource: 'deterministic_template';
  isAiGenerated: false;
  goal: string;
  createdAt: string;
  approved: false;
  executionAllowed: false;
  status: 'AWAITING_APPROVAL';
  appSpec?: AppSpec;
  files: PlannedFileSummary[];
  notes: string[];
}

export type AppPlanPromptResult =
  | {
      ambiguous: true;
      clarificationQuestions: string[];
      plan: null;
      files: [];
    }
  | {
      ambiguous: false;
      clarificationQuestions: [];
      plan: AppBuilderPlan;
      files: AppTemplateFile[];
    };

export interface FileDiffEntry {
  path: string;
  action: 'create' | 'update' | 'delete';
  beforeSha256: string | null;
  afterSha256: string | null;
  bytesAfter: number;
  unifiedDiff: string;
}

export interface SnapshotManifestEntry {
  path: string;
  existed: boolean;
  sha256: string | null;
  backupKey: string | null;
}

export interface SnapshotManifest {
  snapshotId: string;
  workspaceId: string;
  reason: string;
  createdAt: string;
  files: SnapshotManifestEntry[];
  manifestSha256: string;
}

export interface WorkspaceFileRecord {
  path: string;
  bytes: number;
  sha256: string;
  updatedAt: string;
}

export interface AndroidToolchainStatus {
  ready: boolean;
  java: boolean;
  gradle: boolean;
  adb: boolean;
  sdkmanager: boolean;
  androidHomeSet: boolean;
  blockers: string[];
}

export interface SandboxStorageStatus {
  dataDir: string;
  sandboxRoot: string;
  workspaceRootConfigured: boolean;
  dataDirWritable: boolean;
  filesystemType: string;
  persistentWarning: string | null;
}

const WORKSPACE_ID_RE = /^[a-z0-9][a-z0-9_-]{1,63}$/i;
const SNAPSHOT_ID_RE = /^[a-z0-9][a-z0-9_-]{3,80}$/i;
const PLAN_ID_RE = /^[a-z0-9][a-z0-9_-]{3,80}$/i;
const MAX_FILE_BYTES = 512 * 1024;
const MAX_FILES_LIST = 200;

export const ALLOWED_WEB_DEPENDENCIES = [
  'react',
  'react-dom',
  'vite',
  '@vitejs/plugin-react',
  'typescript',
  '@types/react',
  '@types/react-dom',
] as const;

export function sha256Text(text: string): string {
  return createHash('sha256').update(text, 'utf8').digest('hex');
}

export function sha256Buffer(buf: Buffer): string {
  return createHash('sha256').update(buf).digest('hex');
}

export function getDataDir(): string {
  const configured = process.env.DATA_DIR?.trim();
  if (configured) return path.resolve(configured);
  const wsRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim();
  if (wsRoot) return path.resolve(wsRoot);
  return path.resolve(process.cwd(), 'data');
}

const ownerStorage = new AsyncLocalStorage<string>();

export function runWithWorkspaceOwner<T>(ownerSubject: string, fn: () => T): T {
  const trimmed = typeof ownerSubject === 'string' ? ownerSubject.trim() : '';
  if (!trimmed) {
    throw new Error('AUTH_IDENTITY_MISSING');
  }
  return ownerStorage.run(trimmed, fn);
}

export function getCurrentWorkspaceOwner(): string | null {
  return ownerStorage.getStore() ?? null;
}

export function getSandboxRoot(): string {
  return path.join(getDataDir(), 'sandbox_workspaces');
}

export function probeSandboxStorage(): SandboxStorageStatus {
  const dataDir = getDataDir();
  const sandboxRoot = getSandboxRoot();
  const workspaceRootConfigured = Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim());
  let dataDirWritable = false;
  try {
    fsSync.mkdirSync(sandboxRoot, { recursive: true });
    const probeFile = path.join(sandboxRoot, `.write_probe_${process.pid}_${Date.now()}`);
    fsSync.writeFileSync(probeFile, 'ok', 'utf8');
    fsSync.unlinkSync(probeFile);
    dataDirWritable = true;
  } catch {
    dataDirWritable = false;
  }
  const persistentWarning = workspaceRootConfigured
    ? null
    : 'ยังไม่ได้ตั้งค่า ZYRQUEN_WORKSPACE_ROOT/DATA_DIR ถาวร — ไฟล์ถูกเขียนลง ./data บน filesystem ของคอนเทนเนอร์นี้';
  return {
    dataDir,
    sandboxRoot,
    workspaceRootConfigured,
    dataDirWritable,
    filesystemType: 'local-host-fs',
    persistentWarning,
  };
}

function commandExists(cmd: string): boolean {
  const pathEnv = process.env.PATH || '';
  for (const dir of pathEnv.split(path.delimiter)) {
    if (!dir) continue;
    const candidate = path.join(dir, cmd);
    try {
      fsSync.accessSync(candidate, fsSync.constants.X_OK);
      return true;
    } catch {
      // continue
    }
  }
  return false;
}

export function probeAndroidToolchain(): AndroidToolchainStatus {
  const java = commandExists('java');
  const gradle = commandExists('gradle');
  const adb = commandExists('adb');
  const sdkmanager = commandExists('sdkmanager');
  const androidHomeSet = Boolean(
    process.env.ANDROID_HOME?.trim() || process.env.ANDROID_SDK_ROOT?.trim(),
  );
  const blockers: string[] = [];
  if (!java) blockers.push('JAVA_MISSING');
  if (!gradle) blockers.push('GRADLE_MISSING');
  if (!sdkmanager) blockers.push('ANDROID_SDKMANAGER_MISSING');
  if (!adb) blockers.push('ANDROID_ADB_MISSING');
  if (!androidHomeSet) blockers.push('ANDROID_HOME_NOT_CONFIGURED');
  return {
    ready: blockers.length === 0,
    java,
    gradle,
    adb,
    sdkmanager,
    androidHomeSet,
    blockers,
  };
}

export function validateWorkspaceId(workspaceId: string): string {
  const trimmed = String(workspaceId ?? '').trim();
  if (!WORKSPACE_ID_RE.test(trimmed) || trimmed === '.' || trimmed === '..') {
    throw new Error('INVALID_WORKSPACE_ID');
  }
  return trimmed;
}

export function validateRelativePath(relPath: string): string {
  if (typeof relPath !== 'string' || !relPath.trim()) {
    throw new Error('INVALID_PATH');
  }
  if (relPath.includes('\0') || relPath.includes('\\')) {
    throw new Error('INVALID_PATH');
  }
  if (path.isAbsolute(relPath)) {
    throw new Error('PATH_TRAVERSAL_BLOCKED');
  }
  const normalized = path.posix.normalize(relPath.trim());
  if (
    normalized === '.' ||
    normalized === '..' ||
    normalized.startsWith('../') ||
    normalized.startsWith('/') ||
    normalized === '.zyrquen' ||
    normalized.startsWith('.zyrquen/')
  ) {
    throw new Error('PATH_TRAVERSAL_BLOCKED');
  }
  return normalized;
}

function isInsideRoot(rootReal: string, targetPath: string): boolean {
  const rel = path.relative(rootReal, targetPath);
  return rel === '' || (rel !== '..' && !rel.startsWith('..' + path.sep) && !path.isAbsolute(rel));
}

export async function resolveWorkspaceDir(
  workspaceIdRaw: string,
  createIfMissing = false,
): Promise<string> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const sandboxRoot = getSandboxRoot();
  if (createIfMissing) {
    await fs.mkdir(sandboxRoot, { recursive: true });
  }
  let sandboxReal: string;
  try {
    sandboxReal = await fs.realpath(sandboxRoot);
  } catch {
    throw new Error('WORKSPACE_NOT_FOUND');
  }

  // If explicit ZYRQUEN_WORKSPACE_ROOT is configured, ensure sandbox root stays confined inside it
  const configuredRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim();
  if (configuredRoot) {
    const configuredReal = await fs.realpath(path.resolve(configuredRoot));
    if (!isInsideRoot(configuredReal, sandboxReal)) {
      throw new Error('WORKSPACE_OUTSIDE_ROOT');
    }
  }

  let effectiveRootReal = sandboxReal;
  const owner = getCurrentWorkspaceOwner();
  if (owner) {
    const ownersDir = path.join(sandboxReal, 'owners');
    const ownerDir = path.join(ownersDir, ownerNamespaceSegment(owner));
    if (createIfMissing) {
      await fs.mkdir(ownersDir, { recursive: true });
      await fs.mkdir(ownerDir, { recursive: true });
    }
    const ownersStat = await fs.lstat(ownersDir).catch(() => null);
    if (!ownersStat) throw new Error('WORKSPACE_NOT_FOUND');
    if (ownersStat.isSymbolicLink()) throw new Error('SYMLINK_ESCAPE_BLOCKED');
    if (!ownersStat.isDirectory()) throw new Error('WORKSPACE_INVALID');

    const ownerStat = await fs.lstat(ownerDir).catch(() => null);
    if (!ownerStat) throw new Error('WORKSPACE_NOT_FOUND');
    if (ownerStat.isSymbolicLink()) throw new Error('SYMLINK_ESCAPE_BLOCKED');
    if (!ownerStat.isDirectory()) throw new Error('WORKSPACE_INVALID');

    const ownerReal = await fs.realpath(ownerDir);
    if (!isInsideRoot(sandboxReal, ownerReal) || ownerReal === sandboxReal) {
      throw new Error('PATH_TRAVERSAL_BLOCKED');
    }
    effectiveRootReal = ownerReal;
  }

  const wsPath = path.join(effectiveRootReal, workspaceId);
  if (createIfMissing) {
    await fs.mkdir(wsPath, { recursive: true });
    await fs.mkdir(path.join(wsPath, '.zyrquen', 'plans'), { recursive: true });
    await fs.mkdir(path.join(wsPath, '.zyrquen', 'snapshots'), { recursive: true });
    await fs.mkdir(path.join(wsPath, '.zyrquen', 'diffs'), { recursive: true });
  }
  const stat = await fs.lstat(wsPath).catch(() => null);
  if (!stat) throw new Error('WORKSPACE_NOT_FOUND');
  if (stat.isSymbolicLink()) throw new Error('SYMLINK_ESCAPE_BLOCKED');
  if (!stat.isDirectory()) throw new Error('WORKSPACE_INVALID');

  const wsReal = await fs.realpath(wsPath);
  if (!isInsideRoot(effectiveRootReal, wsReal) || wsReal === effectiveRootReal) {
    throw new Error('PATH_TRAVERSAL_BLOCKED');
  }
  return wsReal;
}

/**
 * Resolves a relative file path inside wsReal while rejecting traversal AND symlinks
 * at every existing path component (preventing symlink escape attacks).
 */
export async function resolveSafeFilePath(
  wsReal: string,
  relPathRaw: string,
): Promise<{ safeRel: string; fullPath: string }> {
  const safeRel = validateRelativePath(relPathRaw);
  const parts = safeRel.split('/');
  let cursor = wsReal;
  for (let i = 0; i < parts.length; i += 1) {
    cursor = path.join(cursor, parts[i]);
    const st = await fs.lstat(cursor).catch(() => null);
    if (st && st.isSymbolicLink()) {
      throw new Error('SYMLINK_ESCAPE_BLOCKED');
    }
    if (st) {
      const real = await fs.realpath(cursor);
      if (!isInsideRoot(wsReal, real)) {
        throw new Error('PATH_TRAVERSAL_BLOCKED');
      }
    }
  }
  const resolved = path.resolve(wsReal, safeRel);
  if (!isInsideRoot(wsReal, resolved)) {
    throw new Error('PATH_TRAVERSAL_BLOCKED');
  }
  return { safeRel, fullPath: resolved };
}

export function computeUnifiedDiff(
  filePath: string,
  before: string | null,
  after: string | null,
): string {
  if (before === after) return `--- a/${filePath}\n+++ b/${filePath}\n(no changes)`;
  const beforeLines = before === null ? [] : before.replace(/\r\n/g, '\n').split('\n');
  const afterLines = after === null ? [] : after.replace(/\r\n/g, '\n').split('\n');

  const header = `--- ${before === null ? '/dev/null' : `a/${filePath}`}\n+++ ${
    after === null ? '/dev/null' : `b/${filePath}`
  }\n@@ -${before === null ? 0 : 1},${beforeLines.length} +${after === null ? 0 : 1},${afterLines.length} @@`;

  const body: string[] = [];
  const maxShow = 160;
  let shown = 0;

  if (before === null) {
    for (const line of afterLines) {
      if (shown >= maxShow) {
        body.push(`... (+${afterLines.length - shown} more lines)`);
        break;
      }
      body.push(`+${line}`);
      shown += 1;
    }
    return `${header}\n${body.join('\n')}`;
  }
  if (after === null) {
    for (const line of beforeLines) {
      if (shown >= maxShow) {
        body.push(`... (-${beforeLines.length - shown} more lines)`);
        break;
      }
      body.push(`-${line}`);
      shown += 1;
    }
    return `${header}\n${body.join('\n')}`;
  }

  let start = 0;
  while (
    start < beforeLines.length &&
    start < afterLines.length &&
    beforeLines[start] === afterLines[start]
  ) {
    start += 1;
  }
  let endBefore = beforeLines.length - 1;
  let endAfter = afterLines.length - 1;
  while (
    endBefore >= start &&
    endAfter >= start &&
    beforeLines[endBefore] === afterLines[endAfter]
  ) {
    endBefore -= 1;
    endAfter -= 1;
  }

  for (let i = Math.max(0, start - 2); i < start; i += 1) {
    body.push(` ${beforeLines[i]}`);
  }
  for (let i = start; i <= endBefore && shown < maxShow; i += 1, shown += 1) {
    body.push(`-${beforeLines[i]}`);
  }
  for (let i = start; i <= endAfter && shown < maxShow; i += 1, shown += 1) {
    body.push(`+${afterLines[i]}`);
  }
  const tailStart = endBefore + 1;
  for (let i = tailStart; i < Math.min(beforeLines.length, tailStart + 2); i += 1) {
    body.push(` ${beforeLines[i]}`);
  }
  return `${header}\n${body.join('\n')}`;
}

export function isAppBuildPrompt(prompt: string): boolean {
  return /(สร้างแอป|create\s+app|build\s+app|app\s+builder|สร้างเว็บแอป|สร้างแอพ)/i.test(
    prompt.trim(),
  );
}

function templateLabelFor(
  templateId: 'expense_tracker_web' | 'inventory_web' | 'custom_spec_web',
  spec: AppSpec,
): string {
  switch (templateId) {
    case 'expense_tracker_web':
      return `Web App ${spec.appName} (Spec CRUD · React + Vite + TypeScript)`;
    case 'inventory_web':
      return `Web App ${spec.appName} (Spec CRUD · React + Vite + TypeScript)`;
    default:
      return `Web App ${spec.appName} (Custom Spec CRUD · React + Vite + TypeScript)`;
  }
}

export async function listWorkspaces(): Promise<
  Array<{ workspaceId: string; fileCount: number; snapshotCount: number; updatedAt: string }>
> {
  const baseSandboxRoot = getSandboxRoot();
  const owner = getCurrentWorkspaceOwner();
  let effectiveRoot = baseSandboxRoot;
  if (owner) {
    const ownersDir = path.join(baseSandboxRoot, 'owners');
    const ownerDir = path.join(ownersDir, ownerNamespaceSegment(owner));
    const ownersStat = await fs.lstat(ownersDir).catch(() => null);
    if (!ownersStat) return [];
    if (ownersStat.isSymbolicLink()) throw new Error('SYMLINK_ESCAPE_BLOCKED');
    if (!ownersStat.isDirectory()) return [];
    const ownerStat = await fs.lstat(ownerDir).catch(() => null);
    if (!ownerStat) return [];
    if (ownerStat.isSymbolicLink()) throw new Error('SYMLINK_ESCAPE_BLOCKED');
    if (!ownerStat.isDirectory()) return [];
    const baseReal = await fs.realpath(baseSandboxRoot);
    const ownerReal = await fs.realpath(ownerDir);
    if (!isInsideRoot(baseReal, ownerReal) || ownerReal === baseReal) {
      throw new Error('PATH_TRAVERSAL_BLOCKED');
    }
    effectiveRoot = ownerReal;
  } else {
    await fs.mkdir(baseSandboxRoot, { recursive: true });
  }
  const entries = await fs.readdir(effectiveRoot, { withFileTypes: true }).catch(() => []);
  const result: Array<{
    workspaceId: string;
    fileCount: number;
    snapshotCount: number;
    updatedAt: string;
  }> = [];

  for (const entry of entries) {
    if (!entry.isDirectory() || entry.name.startsWith('.')) continue;
    if (!WORKSPACE_ID_RE.test(entry.name)) continue;
    try {
      const wsReal = await resolveWorkspaceDir(entry.name, false);
      const files = await listWorkspaceFiles(entry.name);
      const snaps = await listSnapshots(entry.name);
      const st = await fs.stat(wsReal);
      result.push({
        workspaceId: entry.name,
        fileCount: files.length,
        snapshotCount: snaps.length,
        updatedAt: st.mtime.toISOString(),
      });
    } catch {
      // skip invalid workspace
    }
  }
  return result.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
}

export async function planAppFromPrompt(
  goalRaw: string,
  requestedWorkspaceId?: string,
  explicitSpec?: unknown,
): Promise<AppPlanPromptResult> {
  const goal = String(goalRaw ?? '').trim();
  if (!goal && explicitSpec === undefined) throw new Error('GOAL_REQUIRED');

  const parsed = parsePromptToSpec(goal, requestedWorkspaceId, explicitSpec);
  if (parsed.ambiguous || !parsed.spec) {
    // NEVER guess or create workspace directories/files on ambiguous prompts
    return {
      ambiguous: true,
      clarificationQuestions: parsed.clarificationQuestions,
      plan: null,
      files: [],
    };
  }

  const spec = parsed.spec;
  const templateId =
    parsed.detectedTemplate === 'ambiguous' ? 'custom_spec_web' : parsed.detectedTemplate;
  const workspaceId = validateWorkspaceId(requestedWorkspaceId?.trim() || spec.workspaceId);
  const effectiveSpec: AppSpec = { ...spec, workspaceId };
  const templateLabel = templateLabelFor(templateId, effectiveSpec);

  const wsReal = await resolveWorkspaceDir(workspaceId, true);
  const templateFiles = generateCrudAppFiles(effectiveSpec);
  const plannedFiles: PlannedFileSummary[] = [];

  for (const file of templateFiles) {
    const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, file.path);
    const exists = Boolean(await fs.lstat(fullPath).catch(() => null));
    plannedFiles.push({
      path: safeRel,
      bytes: Buffer.byteLength(file.content, 'utf8'),
      sha256: sha256Text(file.content),
      language: file.language,
      action: exists ? 'update' : 'create',
    });
  }

  const planId = `plan_${Date.now()}_${randomBytes(3).toString('hex')}`;
  const planSha256 = sha256Text(
    JSON.stringify({
      version: 2,
      workspaceId,
      templateId,
      appSpec: effectiveSpec,
      files: plannedFiles.map((f) => ({ path: f.path, sha256: f.sha256 })),
    }),
  );

  const plan: AppBuilderPlan = {
    planId,
    planSha256,
    workspaceId,
    appName: effectiveSpec.appName,
    templateId,
    templateLabel,
    target: 'web',
    capacitorScaffoldIncluded: true,
    planSource: 'deterministic_template',
    isAiGenerated: false,
    goal: goal || effectiveSpec.appName,
    createdAt: new Date().toISOString(),
    approved: false,
    executionAllowed: false,
    status: 'AWAITING_APPROVAL',
    appSpec: effectiveSpec,
    files: plannedFiles,
    notes: [
      'แผนนี้สร้างจาก Spec และกฎที่กำหนดไว้ชัดเจน (deterministic_template, isAiGenerated: false)',
      `ข้อมูลหลัก: ${effectiveSpec.entityName} (${effectiveSpec.fields.length} ฟิลด์) · CRUD ครบ + Dashboard + ค้นหา + ตรวจฟอร์ม`,
      'ต้องกดปุ่มอนุมัติผ่าน ApprovalGate ก่อนสร้างไฟล์จริงทุกครั้ง (พิมพ์ "อนุมัติ" ในแชทแทนไม่ได้)',
      'ไม่ติดตั้ง dependency นอก allowlist และไม่มี Secret ฝังในไฟล์ที่สร้าง',
      'รองรับโครง capacitor.config.ts ไว้สำหรับขั้นตอน Android APK (ยังไม่ออก APK จนกว่าจะพร้อม)',
    ],
  };

  const planFile = path.join(wsReal, '.zyrquen', 'plans', `${planId}.json`);
  await atomicWriteFile(planFile, JSON.stringify({ plan, files: templateFiles }, null, 2));
  return {
    ambiguous: false,
    clarificationQuestions: [],
    plan,
    files: templateFiles,
  };
}

export async function createAppTemplatePlan(
  goalRaw: string,
  requestedWorkspaceId?: string,
  explicitSpec?: unknown,
): Promise<{ plan: AppBuilderPlan; files: AppTemplateFile[] }> {
  const result = await planAppFromPrompt(goalRaw, requestedWorkspaceId, explicitSpec);
  if (result.ambiguous) {
    const err = new Error('SPEC_CLARIFICATION_REQUIRED') as Error & {
      clarificationQuestions?: string[];
    };
    err.clarificationQuestions = result.clarificationQuestions;
    throw err;
  }
  return { plan: result.plan, files: result.files };
}

async function atomicWriteFile(fullPath: string, content: string): Promise<void> {
  const dir = path.dirname(fullPath);
  await fs.mkdir(dir, { recursive: true });
  const tmpPath = path.join(
    dir,
    `.${path.basename(fullPath)}.zyrquen.tmp.${randomBytes(4).toString('hex')}`,
  );
  await fs.writeFile(tmpPath, content, 'utf8');
  try {
    await fs.rename(tmpPath, fullPath);
  } catch (err) {
    await fs.unlink(tmpPath).catch(() => {});
    throw err;
  }
}

async function createSnapshotInternal(
  wsReal: string,
  workspaceId: string,
  reason: string,
  relPaths: string[],
): Promise<SnapshotManifest> {
  const snapshotId = `snap_${Date.now()}_${randomBytes(3).toString('hex')}`;
  const snapDir = path.join(wsReal, '.zyrquen', 'snapshots', snapshotId);
  const backupDir = path.join(snapDir, 'files');
  await fs.mkdir(backupDir, { recursive: true });

  const entries: SnapshotManifestEntry[] = [];
  for (const rel of relPaths) {
    const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, rel);
    const st = await fs.lstat(fullPath).catch(() => null);
    if (!st) {
      entries.push({ path: safeRel, existed: false, sha256: null, backupKey: null });
      continue;
    }
    const buf = await fs.readFile(fullPath);
    const backupKey = sha256Text(safeRel);
    await fs.writeFile(path.join(backupDir, backupKey), buf);
    entries.push({
      path: safeRel,
      existed: true,
      sha256: sha256Buffer(buf),
      backupKey,
    });
  }

  const createdAt = new Date().toISOString();
  const manifestSha256 = sha256Text(
    JSON.stringify({ snapshotId, workspaceId, reason, createdAt, files: entries }),
  );
  const manifest: SnapshotManifest = {
    snapshotId,
    workspaceId,
    reason,
    createdAt,
    files: entries,
    manifestSha256,
  };
  await atomicWriteFile(path.join(snapDir, 'manifest.json'), JSON.stringify(manifest, null, 2));
  return manifest;
}

export async function applyApprovedPlan(input: {
  workspaceId: string;
  planId: string;
  planSha256: string;
  confirmedByButton: boolean;
  actor?: string;
}): Promise<{
  snapshot: SnapshotManifest;
  diffs: FileDiffEntry[];
  files: WorkspaceFileRecord[];
  approved: true;
  executionAllowed: true;
  appliedAt: string;
}> {
  if (input.confirmedByButton !== true) {
    throw new Error('APPROVAL_REQUIRED');
  }
  const workspaceId = validateWorkspaceId(input.workspaceId);
  if (!PLAN_ID_RE.test(input.planId)) throw new Error('INVALID_PLAN_ID');
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const planPath = path.join(wsReal, '.zyrquen', 'plans', `${input.planId}.json`);
  const raw = await fs.readFile(planPath, 'utf8').catch(() => {
    throw new Error('PLAN_NOT_FOUND');
  });
  const stored = JSON.parse(raw) as { plan: AppBuilderPlan; files: AppTemplateFile[] };
  if (stored.plan.planSha256 !== input.planSha256) {
    throw new Error('PLAN_HASH_MISMATCH');
  }

  const targetPaths = stored.files.map((f) => f.path);
  const snapshot = await createSnapshotInternal(
    wsReal,
    workspaceId,
    `apply:${input.planId}`,
    targetPaths,
  );

  const diffs: FileDiffEntry[] = [];
  try {
    for (const file of stored.files) {
      const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, file.path);
      if (Buffer.byteLength(file.content, 'utf8') > MAX_FILE_BYTES) {
        throw new Error('FILE_TOO_LARGE');
      }
      const before = await fs.readFile(fullPath, 'utf8').catch(() => null);
      await atomicWriteFile(fullPath, file.content);
      diffs.push({
        path: safeRel,
        action: before === null ? 'create' : 'update',
        beforeSha256: before === null ? null : sha256Text(before),
        afterSha256: sha256Text(file.content),
        bytesAfter: Buffer.byteLength(file.content, 'utf8'),
        unifiedDiff: computeUnifiedDiff(safeRel, before, file.content),
      });
    }
  } catch (err) {
    // Automatic atomic rollback on any mid-batch failure
    await rollbackSnapshot(workspaceId, snapshot.snapshotId);
    throw err;
  }

  const appliedAt = new Date().toISOString();
  await atomicWriteFile(
    path.join(wsReal, '.zyrquen', 'diffs', `${snapshot.snapshotId}.json`),
    JSON.stringify({ snapshotId: snapshot.snapshotId, planId: input.planId, appliedAt, actor: input.actor ?? 'local-user', diffs }, null, 2),
  );
  await atomicWriteFile(
    path.join(wsReal, '.zyrquen', 'plans', `${input.planId}.approved.json`),
    JSON.stringify({ planId: input.planId, planSha256: input.planSha256, snapshotId: snapshot.snapshotId, approvedAt: appliedAt, actor: input.actor ?? 'local-user' }, null, 2),
  );

  const files = await listWorkspaceFiles(workspaceId);
  return {
    snapshot,
    diffs,
    files,
    approved: true,
    executionAllowed: true,
    appliedAt,
  };
}

export async function listWorkspaceFiles(workspaceIdRaw: string): Promise<WorkspaceFileRecord[]> {
  const wsReal = await resolveWorkspaceDir(workspaceIdRaw, false);
  const discovered: Array<{ full: string; rel: string }> = [];

  async function walk(dir: string, relBase: string) {
    if (discovered.length >= MAX_FILES_LIST) return;
    const entries = await fs.readdir(dir, { withFileTypes: true });
    for (const entry of entries) {
      if (discovered.length >= MAX_FILES_LIST) break;
      if (entry.name === '.zyrquen' || entry.name === 'node_modules' || entry.name === 'dist') {
        continue;
      }
      if (entry.isSymbolicLink()) continue;
      const full = path.join(dir, entry.name);
      const rel = relBase ? `${relBase}/${entry.name}` : entry.name;
      if (entry.isDirectory()) {
        await walk(full, rel);
      } else if (entry.isFile()) {
        discovered.push({ full, rel });
      }
    }
  }

  await walk(wsReal, '');
  const results = new Array<WorkspaceFileRecord>(discovered.length);
  let cursor = 0;
  const concurrency = Math.min(6, discovered.length);
  await Promise.all(
    Array.from({ length: concurrency }, async () => {
      for (;;) {
        const index = cursor;
        cursor += 1;
        if (index >= discovered.length) return;
        const { full, rel } = discovered[index];
        const [buf, st] = await Promise.all([fs.readFile(full), fs.stat(full)]);
        results[index] = {
          path: rel,
          bytes: buf.length,
          sha256: sha256Buffer(buf),
          updatedAt: st.mtime.toISOString(),
        };
      }
    }),
  );
  return results.sort((a, b) => a.path.localeCompare(b.path));
}

export async function readWorkspaceFile(
  workspaceIdRaw: string,
  relPathRaw: string,
): Promise<{ path: string; content: string; bytes: number; sha256: string }> {
  const wsReal = await resolveWorkspaceDir(workspaceIdRaw, false);
  const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, relPathRaw);
  const buf = await fs.readFile(fullPath).catch(() => {
    throw new Error('FILE_NOT_FOUND');
  });
  const content = buf.toString('utf8');
  return {
    path: safeRel,
    content,
    bytes: buf.length,
    sha256: sha256Buffer(buf),
  };
}

export async function writeWorkspaceFileWithSnapshot(
  workspaceIdRaw: string,
  relPathRaw: string,
  content: string,
  reason = 'manual_edit',
): Promise<{
  snapshot: SnapshotManifest;
  diff: FileDiffEntry;
  file: WorkspaceFileRecord;
}> {
  if (typeof content !== 'string') throw new Error('CONTENT_REQUIRED');
  if (Buffer.byteLength(content, 'utf8') > MAX_FILE_BYTES) throw new Error('FILE_TOO_LARGE');

  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, relPathRaw);
  const before = await fs.readFile(fullPath, 'utf8').catch(() => null);
  const snapshot = await createSnapshotInternal(wsReal, workspaceId, reason, [safeRel]);

  try {
    await atomicWriteFile(fullPath, content);
  } catch (err) {
    await rollbackSnapshot(workspaceId, snapshot.snapshotId);
    throw err;
  }

  const afterSha = sha256Text(content);
  const diff: FileDiffEntry = {
    path: safeRel,
    action: before === null ? 'create' : 'update',
    beforeSha256: before === null ? null : sha256Text(before),
    afterSha256: afterSha,
    bytesAfter: Buffer.byteLength(content, 'utf8'),
    unifiedDiff: computeUnifiedDiff(safeRel, before, content),
  };
  await atomicWriteFile(
    path.join(wsReal, '.zyrquen', 'diffs', `${snapshot.snapshotId}.json`),
    JSON.stringify({ snapshotId: snapshot.snapshotId, reason, appliedAt: new Date().toISOString(), diffs: [diff] }, null, 2),
  );
  const st = await fs.stat(fullPath);
  return {
    snapshot,
    diff,
    file: {
      path: safeRel,
      bytes: Buffer.byteLength(content, 'utf8'),
      sha256: afterSha,
      updatedAt: st.mtime.toISOString(),
    },
  };
}

export async function createWorkspaceFileWithSnapshot(
  workspaceIdRaw: string,
  relPathRaw: string,
  content: string,
  reason = 'create_file',
): Promise<{
  snapshot: SnapshotManifest;
  diff: FileDiffEntry;
  file: WorkspaceFileRecord;
}> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const { fullPath } = await resolveSafeFilePath(wsReal, relPathRaw);
  const exists = await fs.lstat(fullPath).catch(() => null);
  if (exists) {
    throw new Error('FILE_ALREADY_EXISTS');
  }
  return writeWorkspaceFileWithSnapshot(workspaceId, relPathRaw, content, reason);
}

export async function deleteWorkspaceFileWithSnapshot(
  workspaceIdRaw: string,
  relPathRaw: string,
  reason = 'delete_file',
): Promise<{
  snapshot: SnapshotManifest;
  diff: FileDiffEntry;
  files: WorkspaceFileRecord[];
}> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, relPathRaw);
  const st = await fs.lstat(fullPath).catch(() => null);
  if (!st || !st.isFile()) {
    throw new Error('FILE_NOT_FOUND');
  }
  const before = await fs.readFile(fullPath, 'utf8');
  const snapshot = await createSnapshotInternal(wsReal, workspaceId, reason, [safeRel]);

  try {
    await fs.unlink(fullPath);
  } catch (err) {
    await rollbackSnapshot(workspaceId, snapshot.snapshotId);
    throw err;
  }

  const diff: FileDiffEntry = {
    path: safeRel,
    action: 'delete',
    beforeSha256: sha256Text(before),
    afterSha256: null,
    bytesAfter: 0,
    unifiedDiff: computeUnifiedDiff(safeRel, before, null),
  };
  await atomicWriteFile(
    path.join(wsReal, '.zyrquen', 'diffs', `${snapshot.snapshotId}.json`),
    JSON.stringify({ snapshotId: snapshot.snapshotId, reason, appliedAt: new Date().toISOString(), diffs: [diff] }, null, 2),
  );
  const files = await listWorkspaceFiles(workspaceId);
  return { snapshot, diff, files };
}

export interface WorkspaceSearchMatch {
  path: string;
  line: number;
  preview: string;
}

const SECRET_FILE_SKIP_RE = /(?:^|\/)(?:\.env(?:\..+)?|.*\.pem|.*\.key|credentials\.json|secrets\.json)$/i;

export async function searchWorkspaceFiles(
  workspaceIdRaw: string,
  queryRaw: string,
  maxResults = 60,
): Promise<{ query: string; matches: WorkspaceSearchMatch[]; truncated: boolean }> {
  const query = String(queryRaw ?? '').trim();
  if (!query) return { query: '', matches: [], truncated: false };
  const needle = query.toLowerCase();
  const files = await listWorkspaceFiles(workspaceIdRaw);
  const matches: WorkspaceSearchMatch[] = [];
  let truncated = false;

  for (const record of files) {
    if (matches.length >= maxResults) {
      truncated = true;
      break;
    }
    if (record.bytes > 256 * 1024 || SECRET_FILE_SKIP_RE.test(record.path)) continue;
    const { content } = await readWorkspaceFile(workspaceIdRaw, record.path);
    const lines = content.split(/\r?\n/);
    for (let i = 0; i < lines.length; i += 1) {
      if (lines[i].toLowerCase().includes(needle)) {
        matches.push({
          path: record.path,
          line: i + 1,
          preview: lines[i].trim().slice(0, 140),
        });
        if (matches.length >= maxResults) {
          truncated = true;
          break;
        }
      }
    }
  }

  return { query, matches, truncated };
}

export async function listSnapshots(workspaceIdRaw: string): Promise<SnapshotManifest[]> {
  const wsReal = await resolveWorkspaceDir(workspaceIdRaw, false);
  const snapsRoot = path.join(wsReal, '.zyrquen', 'snapshots');
  const entries = await fs.readdir(snapsRoot, { withFileTypes: true }).catch(() => []);
  const dirs = entries.filter((entry) => entry.isDirectory());
  const list: SnapshotManifest[] = [];
  let cursor = 0;
  const concurrency = Math.min(6, dirs.length);
  await Promise.all(
    Array.from({ length: concurrency }, async () => {
      for (;;) {
        const index = cursor;
        cursor += 1;
        if (index >= dirs.length) return;
        const raw = await fs
          .readFile(path.join(snapsRoot, dirs[index].name, 'manifest.json'), 'utf8')
          .catch(() => null);
        if (!raw) continue;
        try {
          list.push(JSON.parse(raw) as SnapshotManifest);
        } catch {
          // skip corrupt manifest
        }
      }
    }),
  );
  return list.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
}

export async function rollbackSnapshot(
  workspaceIdRaw: string,
  snapshotIdRaw: string,
): Promise<{
  snapshotId: string;
  restored: string[];
  removed: string[];
  files: WorkspaceFileRecord[];
}> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  if (!SNAPSHOT_ID_RE.test(snapshotIdRaw)) throw new Error('INVALID_SNAPSHOT_ID');
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const snapDir = path.join(wsReal, '.zyrquen', 'snapshots', snapshotIdRaw);
  const raw = await fs.readFile(path.join(snapDir, 'manifest.json'), 'utf8').catch(() => {
    throw new Error('SNAPSHOT_NOT_FOUND');
  });
  const manifest = JSON.parse(raw) as SnapshotManifest;
  const expectedHash = sha256Text(
    JSON.stringify({
      snapshotId: manifest.snapshotId,
      workspaceId: manifest.workspaceId,
      reason: manifest.reason,
      createdAt: manifest.createdAt,
      files: manifest.files,
    }),
  );
  if (expectedHash !== manifest.manifestSha256) {
    throw new Error('SNAPSHOT_INTEGRITY_FAILED');
  }

  const restored: string[] = [];
  const removed: string[] = [];

  for (const entry of manifest.files) {
    const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, entry.path);
    if (entry.existed && entry.backupKey) {
      const backupBuf = await fs.readFile(path.join(snapDir, 'files', entry.backupKey));
      if (entry.sha256 && sha256Buffer(backupBuf) !== entry.sha256) {
        throw new Error('SNAPSHOT_BACKUP_CORRUPT');
      }
      const dir = path.dirname(fullPath);
      await fs.mkdir(dir, { recursive: true });
      const tmp = path.join(dir, `.rollback.tmp.${randomBytes(4).toString('hex')}`);
      await fs.writeFile(tmp, backupBuf);
      await fs.rename(tmp, fullPath);
      restored.push(safeRel);
    } else {
      const exists = await fs.lstat(fullPath).catch(() => null);
      if (exists) {
        await fs.unlink(fullPath);
        removed.push(safeRel);
      }
    }
  }

  const files = await listWorkspaceFiles(workspaceId);
  return { snapshotId: manifest.snapshotId, restored, removed, files };
}

export async function getSnapshotDiff(
  workspaceIdRaw: string,
  snapshotIdRaw: string,
): Promise<{
  snapshotId: string;
  reason?: string;
  planId?: string;
  appliedAt: string;
  actor?: string;
  diffs: FileDiffEntry[];
}> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const snapshotIdMatch = snapshotIdRaw.match(SNAPSHOT_ID_RE);
  if (!snapshotIdMatch) throw new Error('INVALID_SNAPSHOT_ID');
  const snapshotId = snapshotIdMatch[0];
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const diffsDir = path.resolve(wsReal, '.zyrquen', 'diffs');
  const diffPath = path.resolve(diffsDir, `${snapshotId}.json`);
  if (!diffPath.startsWith(diffsDir + path.sep)) throw new Error('INVALID_SNAPSHOT_ID');
  const raw = await fs.readFile(diffPath, 'utf8').catch(() => {
    throw new Error('DIFF_NOT_FOUND');
  });
  const parsed = JSON.parse(raw) as {
    snapshotId?: string;
    reason?: string;
    planId?: string;
    appliedAt?: string;
    actor?: string;
    diffs?: FileDiffEntry[];
  };
  return {
    snapshotId: parsed.snapshotId ?? snapshotId,
    ...(parsed.reason ? { reason: parsed.reason } : {}),
    ...(parsed.planId ? { planId: parsed.planId } : {}),
    appliedAt: parsed.appliedAt ?? new Date(0).toISOString(),
    ...(parsed.actor ? { actor: parsed.actor } : {}),
    diffs: Array.isArray(parsed.diffs) ? parsed.diffs : [],
  };
}

