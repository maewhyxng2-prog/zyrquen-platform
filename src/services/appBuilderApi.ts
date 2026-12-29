export interface PlannedFileSummary {
  path: string;
  bytes: number;
  sha256: string;
  language: string;
  action: 'create' | 'update';
}

export type AppFieldType = 'text' | 'number' | 'date' | 'select' | 'boolean';

export interface AppSpecField {
  name: string;
  label: string;
  type: AppFieldType;
  required?: boolean;
  options?: string[];
  summaryRole?: 'sum' | 'category' | 'none';
}

export interface AppSpecViews {
  dashboard: boolean;
  list: boolean;
  form: boolean;
  search: boolean;
}

export interface AppSpec {
  appName: string;
  workspaceId: string;
  entityName: string;
  entityLabel: string;
  fields: AppSpecField[];
  views: AppSpecViews;
  description?: string;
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

export type AppPlanResponse =
  | {
      status: 'NEEDS_SPEC';
      ambiguous: true;
      clarificationQuestions: string[];
      plan: null;
    }
  | {
      status: 'AWAITING_APPROVAL';
      ambiguous: false;
      clarificationQuestions: [];
      plan: AppBuilderPlan;
    };

export interface CodeVerifyFinding {
  path: string;
  rule: string;
  message: string;
  severity: 'error' | 'warning';
}

export interface WorkspaceVerifyReport {
  ok: boolean;
  workspaceId: string;
  filesChecked: number;
  parserBackend: 'esbuild.transform';
  syntaxErrors: CodeVerifyFinding[];
  dependencyViolations: CodeVerifyFinding[];
  secretFindings: CodeVerifyFinding[];
  dangerousFindings: CodeVerifyFinding[];
  checkedAt: string;
}

export interface SandboxWorkspaceSummary {
  workspaceId: string;
  fileCount: number;
  snapshotCount: number;
  updatedAt: string;
}

export interface FileDiffEntry {
  path: string;
  action: 'create' | 'update' | 'delete';
  beforeSha256: string | null;
  afterSha256: string | null;
  bytesAfter: number;
  unifiedDiff: string;
}

export interface SnapshotManifest {
  snapshotId: string;
  workspaceId: string;
  reason: string;
  createdAt: string;
  files: Array<{
    path: string;
    existed: boolean;
    sha256: string | null;
    backupKey: string | null;
  }>;
  manifestSha256: string;
}

export interface WorkspaceFileRecord {
  path: string;
  bytes: number;
  sha256: string;
  updatedAt: string;
}

export interface AppBuilderApplyResponse {
  ok: true;
  snapshot: SnapshotManifest;
  diffs: FileDiffEntry[];
  files: WorkspaceFileRecord[];
  approved: true;
  executionAllowed: true;
  appliedAt: string;
  buildGate: {
    ready: boolean;
    state: 'READY' | 'BLOCKED';
    blockers: string[];
    android: {
      ready: boolean;
      blockers: string[];
    };
  };
}

export interface AppBuilderStatusResponse {
  ok: true;
  storage: {
    dataDir: string;
    sandboxRoot: string;
    workspaceRootConfigured: boolean;
    dataDirWritable: boolean;
    persistentWarning: string | null;
  };
  android: {
    ready: boolean;
    java: boolean;
    gradle: boolean;
    adb: boolean;
    sdkmanager: boolean;
    androidHomeSet: boolean;
    blockers: string[];
  };
  worker: {
    controlPlane: string;
    execution: string;
    executionAllowed: boolean;
    blockers: string[];
  };
  allowedWebDependencies: string[];
  approved: false;
  executionAllowed: false;
}

async function jsonRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    const code = typeof data.code === 'string' ? data.code : `HTTP_${res.status}`;
    const blockers = Array.isArray(data.blockers)
      ? data.blockers.filter((b): b is string => typeof b === 'string')
      : [];
    const err = new Error(code) as Error & { status?: number; blockers?: string[]; payload?: Record<string, unknown> };
    err.status = res.status;
    err.blockers = blockers;
    err.payload = data;
    throw err;
  }
  return data as unknown as T;
}

export function isAppBuildIntent(text: string): boolean {
  return /(สร้างแอป|create\s+app|build\s+app|app\s+builder|สร้างเว็บแอป|สร้างแอพ)/i.test(text.trim());
}

export function fetchAppBuilderStatus(): Promise<AppBuilderStatusResponse> {
  return jsonRequest<AppBuilderStatusResponse>('/api/app-builder/status');
}

export function listSandboxWorkspaces(): Promise<{
  ok: true;
  workspaces: SandboxWorkspaceSummary[];
  storage: AppBuilderStatusResponse['storage'];
}> {
  return jsonRequest('/api/app-builder/workspaces');
}

export async function createAppPlan(
  goal: string,
  workspaceId?: string,
  spec?: AppSpec,
): Promise<AppPlanResponse> {
  const data = await jsonRequest<{
    ok: true;
    status?: 'NEEDS_SPEC' | 'AWAITING_APPROVAL';
    ambiguous?: boolean;
    clarificationQuestions?: string[];
    plan: AppBuilderPlan | null;
  }>('/api/app-builder/plan', {
    method: 'POST',
    body: JSON.stringify({
      goal,
      ...(workspaceId ? { workspaceId } : {}),
      ...(spec ? { spec } : {}),
    }),
  });
  if (data.ambiguous || !data.plan) {
    return {
      status: 'NEEDS_SPEC',
      ambiguous: true,
      clarificationQuestions: Array.isArray(data.clarificationQuestions)
        ? data.clarificationQuestions
        : ['กรุณาระบุชื่อแอป ข้อมูลหลัก (Entity) และฟิลด์ที่ต้องการ'],
      plan: null,
    };
  }
  return {
    status: 'AWAITING_APPROVAL',
    ambiguous: false,
    clarificationQuestions: [],
    plan: data.plan,
  };
}

export function applyAppPlan(input: {
  workspaceId: string;
  planId: string;
  planSha256: string;
  confirmedByButton: true;
}): Promise<AppBuilderApplyResponse> {
  return jsonRequest<AppBuilderApplyResponse>('/api/app-builder/apply', {
    method: 'POST',
    body: JSON.stringify(input),
  });
}

export function fetchSandboxFiles(workspaceId: string): Promise<{
  ok: true;
  workspaceId: string;
  files: WorkspaceFileRecord[];
  snapshots: SnapshotManifest[];
}> {
  return jsonRequest(`/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/files`);
}

export function readSandboxFile(
  workspaceId: string,
  relPath: string,
): Promise<{ ok: true; workspaceId: string; file: { path: string; content: string; bytes: number; sha256: string } }> {
  return jsonRequest(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/file?path=${encodeURIComponent(relPath)}`,
  );
}

export function saveSandboxFile(
  workspaceId: string,
  relPath: string,
  content: string,
): Promise<{ ok: true; snapshot: SnapshotManifest; diff: FileDiffEntry; file: WorkspaceFileRecord }> {
  return jsonRequest(`/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/file`, {
    method: 'PUT',
    body: JSON.stringify({ path: relPath, content, reason: 'ui_edit' }),
  });
}

export function rollbackSandboxSnapshot(
  workspaceId: string,
  snapshotId: string,
): Promise<{ ok: true; snapshotId: string; restored: string[]; removed: string[]; files: WorkspaceFileRecord[] }> {
  return jsonRequest(`/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/rollback`, {
    method: 'POST',
    body: JSON.stringify({ snapshotId }),
  });
}

export function fetchSnapshotDiff(
  workspaceId: string,
  snapshotId: string,
): Promise<{
  ok: true;
  workspaceId: string;
  snapshotId: string;
  reason?: string;
  planId?: string;
  appliedAt: string;
  actor?: string;
  diffs: FileDiffEntry[];
}> {
  return jsonRequest(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/snapshots/${encodeURIComponent(snapshotId)}/diff`,
  );
}

export function verifySandboxCode(workspaceId: string): Promise<WorkspaceVerifyReport> {
  return jsonRequest<WorkspaceVerifyReport>(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/verify`,
    { method: 'POST' },
  );
}

export interface RepairProposal {
  id: string;
  severity: 'error' | 'warning';
  path: string;
  rule: string;
  message: string;
  suggestion: string;
}

export interface SandboxPreviewResult {
  ok: true;
  workspaceId: string;
  mode: 'client_sandbox_esbuild';
  isWorkerBuild: false;
  html: string;
  bundleBytes: number;
  sha256: string;
  verifyReport: WorkspaceVerifyReport;
  builtAt: string;
}

export interface SandboxDiagnoseResult {
  ok: boolean;
  workspaceId: string;
  verifyReport: WorkspaceVerifyReport;
  previewReady: boolean;
  previewError: string | null;
  repairProposals: RepairProposal[];
  diagnosedAt: string;
}

export interface WorkspaceSearchMatch {
  path: string;
  line: number;
  preview: string;
}

export function createSandboxWorkspace(workspaceId: string): Promise<{ ok: true; workspaceId: string; path: string }> {
  return jsonRequest('/api/app-builder/workspaces', {
    method: 'POST',
    body: JSON.stringify({ workspaceId }),
  });
}

export function createSandboxFile(
  workspaceId: string,
  relPath: string,
  content: string,
): Promise<{ ok: true; snapshot: SnapshotManifest; diff: FileDiffEntry; file: WorkspaceFileRecord }> {
  return jsonRequest(`/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/file`, {
    method: 'POST',
    body: JSON.stringify({ path: relPath, content, reason: 'ui_create' }),
  });
}

export function deleteSandboxFile(
  workspaceId: string,
  relPath: string,
): Promise<{ ok: true; snapshot: SnapshotManifest; diff: FileDiffEntry; files: WorkspaceFileRecord[] }> {
  return jsonRequest(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/file?path=${encodeURIComponent(relPath)}`,
    { method: 'DELETE' },
  );
}

export function searchSandboxFiles(
  workspaceId: string,
  query: string,
): Promise<{ ok: true; workspaceId: string; query: string; matches: WorkspaceSearchMatch[]; truncated: boolean }> {
  return jsonRequest(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/search?q=${encodeURIComponent(query)}`,
  );
}

export function diagnoseSandboxWorkspace(workspaceId: string): Promise<SandboxDiagnoseResult> {
  return jsonRequest<SandboxDiagnoseResult>(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/diagnose`,
    { method: 'POST' },
  );
}

export async function fetchSandboxPreview(workspaceId: string): Promise<
  | SandboxPreviewResult
  | {
      ok: false;
      code: string;
      mode: 'client_sandbox_esbuild';
      isWorkerBuild: false;
      verifyReport: WorkspaceVerifyReport | null;
      repairProposals: RepairProposal[];
    }
> {
  const res = await fetch(
    `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/preview`,
    { headers: { Accept: 'application/json' } },
  );
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  if (!res.ok) {
    return {
      ok: false,
      code: typeof data.code === 'string' ? data.code : `HTTP_${res.status}`,
      mode: 'client_sandbox_esbuild',
      isWorkerBuild: false,
      verifyReport: (data.verifyReport as WorkspaceVerifyReport | null) ?? null,
      repairProposals: Array.isArray(data.repairProposals)
        ? (data.repairProposals as RepairProposal[])
        : [],
    };
  }
  return data as unknown as SandboxPreviewResult;
}

export function getSandboxExportZipUrl(workspaceId: string): string {
  return `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/export.zip`;
}

export function getSandboxExportShaUrl(workspaceId: string): string {
  return `/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/export.sha256`;
}

export async function triggerSandboxBuild(
  workspaceId: string,
  target: 'web' | 'android' = 'web',
): Promise<{ blockers: string[]; code: string; message: string }> {
  const res = await fetch(`/api/app-builder/workspaces/${encodeURIComponent(workspaceId)}/build`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ target }),
  });
  const data = (await res.json().catch(() => ({}))) as Record<string, unknown>;
  return {
    code: typeof data.code === 'string' ? data.code : `HTTP_${res.status}`,
    message: typeof data.message === 'string' ? data.message : 'BUILD_BLOCKED',
    blockers: Array.isArray(data.blockers)
      ? data.blockers.filter((b): b is string => typeof b === 'string')
      : [],
  };
}
