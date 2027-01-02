import { requestJson as requestJsonTransport } from './httpJson';
type JsonRecord = Record<string, unknown>;

export type WorkspaceStatus = JsonRecord & {
  ok: boolean;
  state?: string;
  code?: string;
  approved?: boolean;
  executionAllowed?: boolean;
  blockers?: string[];
  dataSource?: string;
  persistence?: { configured?: boolean; connected?: boolean; reason?: string };
};

export interface WorkspaceSnapshot {
  projects: JsonRecord[];
  files: JsonRecord[];
  activities: JsonRecord[];
  resources: JsonRecord[];
  preferences: JsonRecord | null;
}

export class WorkspaceApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status: number, message = code) {
    super(message);
    this.name = 'WorkspaceApiError';
    this.code = code;
    this.status = status;
  }
}

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function parseWorkspaceStatus(data: unknown): WorkspaceStatus {
  if (!isRecord(data) || typeof data.ok !== 'boolean') {
    throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
  }
  for (const key of ['state', 'code'] as const) {
    if (data[key] !== undefined && typeof data[key] !== 'string') {
      throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
    }
  }
  for (const key of ['approved', 'executionAllowed'] as const) {
    if (data[key] !== undefined && typeof data[key] !== 'boolean') {
      throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
    }
  }
  if (
    data.blockers !== undefined &&
    (!Array.isArray(data.blockers) ||
      data.blockers.some((blocker) => typeof blocker !== 'string'))
  ) {
    throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
  }
  if (data.dataSource !== undefined && typeof data.dataSource !== 'string') {
    throw new WorkspaceApiError('WORKSPACE_STATUS_INVALID', 0);
  }
  return data as WorkspaceStatus;
}

function parseRecordArray(data: JsonRecord, key: string): JsonRecord[] {
  const value = data[key];
  if (!Array.isArray(value) || !value.every(isRecord)) {
    throw new WorkspaceApiError('WORKSPACE_SNAPSHOT_INVALID', 0);
  }
  return value;
}

export function parseWorkspaceSnapshot(data: unknown): WorkspaceSnapshot {
  if (!isRecord(data)) {
    throw new WorkspaceApiError('WORKSPACE_SNAPSHOT_INVALID', 0);
  }
  const preferences = data.preferences;
  if (preferences !== null && !isRecord(preferences)) {
    throw new WorkspaceApiError('WORKSPACE_SNAPSHOT_INVALID', 0);
  }
  return {
    projects: parseRecordArray(data, 'projects'),
    files: parseRecordArray(data, 'files'),
    activities: parseRecordArray(data, 'activities'),
    resources: parseRecordArray(data, 'resources'),
    preferences,
  };
}

interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

async function requestJson(
  path: string,
  init: RequestInit,
  options: RequestOptions,
): Promise<unknown> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeoutMs ?? 5000);
  const onAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onAbort, { once: true });

  try {
    const result = await requestJsonTransport(
      path,
      {
        method: init.method ?? 'GET',
        headers: { ...((init.headers ?? {}) as Record<string, string>) },
        body: typeof init.body === 'string' ? init.body : undefined,
      },
      { signal: controller.signal, timeoutMs: options.timeoutMs ?? 5000 },
    );
    const response = result;
    const data: unknown = result.data;
    if (!response.ok) {
      const code =
        isRecord(data) && typeof data.code === 'string'
          ? data.code
          : `WORKSPACE_HTTP_${response.status}`;
      const message =
        isRecord(data) && typeof data.message === 'string' ? data.message : code;
      throw new WorkspaceApiError(code, response.status, message);
    }
    return data;
  } catch (error) {
    if (timedOut) {
      throw new WorkspaceApiError('WORKSPACE_REQUEST_TIMEOUT', 0);
    }
    throw error;
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', onAbort);
  }
}

export async function fetchWorkspaceStatus(
  options: RequestOptions = {},
): Promise<WorkspaceStatus> {
  return parseWorkspaceStatus(
    await requestJson('/api/workspace/status', { method: 'GET' }, { ...options, timeoutMs: options.timeoutMs ?? 15000 }),
  );
}

export async function fetchWorkspaceSnapshot(
  accessToken: string,
  options: RequestOptions = {},
): Promise<WorkspaceSnapshot> {
  if (!accessToken.trim()) {
    throw new WorkspaceApiError(
      'AUTH_NOT_CONFIGURED',
      0,
      'AUTH_NOT_CONFIGURED: ไม่มี access token สำหรับ Workspace API',
    );
  }
  return parseWorkspaceSnapshot(
    await requestJson(
      '/api/workspace/snapshot',
      {
        method: 'GET',
        headers: { Authorization: `Bearer ${accessToken}` },
      },
      options,
    ),
  );
}

function requireToken(accessToken: string): string {
  if (!accessToken.trim()) {
    throw new WorkspaceApiError(
      'AUTH_NOT_CONFIGURED',
      0,
      'AUTH_NOT_CONFIGURED: ไม่มี access token สำหรับ Workspace API',
    );
  }
  return accessToken;
}

function requireId(id: string): string {
  if (!id.trim()) {
    throw new WorkspaceApiError('WORKSPACE_ID_INVALID', 0);
  }
  return encodeURIComponent(id);
}

function requireBody(body: JsonRecord): JsonRecord {
  if (!isRecord(body)) {
    throw new WorkspaceApiError('WORKSPACE_BODY_INVALID', 0);
  }
  return body;
}

function parseWriteResult(data: unknown): JsonRecord {
  if (data === null) return { ok: true };
  if (!isRecord(data)) {
    throw new WorkspaceApiError('WORKSPACE_RESPONSE_INVALID', 0);
  }
  return data;
}

async function authorizedWrite(
  path: string,
  accessToken: string,
  init: RequestInit,
  options: RequestOptions,
): Promise<JsonRecord> {
  return parseWriteResult(
    await requestJson(
      path,
      {
        ...init,
        headers: {
          Authorization: `Bearer ${requireToken(accessToken)}`,
          ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        },
      },
      options,
    ),
  );
}

export async function createWorkspaceProject(
  accessToken: string,
  project: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    '/api/workspace/projects',
    accessToken,
    { method: 'POST', body: JSON.stringify(requireBody(project)) },
    options,
  );
}

export async function updateWorkspaceProject(
  accessToken: string,
  projectId: string,
  project: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/projects/${requireId(projectId)}`,
    accessToken,
    { method: 'PATCH', body: JSON.stringify(requireBody(project)) },
    options,
  );
}

export async function deleteWorkspaceProject(
  accessToken: string,
  projectId: string,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/projects/${requireId(projectId)}`,
    accessToken,
    { method: 'DELETE' },
    options,
  );
}

export async function saveWorkspaceFile(
  accessToken: string,
  fileId: string,
  file: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/files/${requireId(fileId)}`,
    accessToken,
    { method: 'PUT', body: JSON.stringify(requireBody(file)) },
    options,
  );
}

export async function deleteWorkspaceFile(
  accessToken: string,
  fileId: string,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/files/${requireId(fileId)}`,
    accessToken,
    { method: 'DELETE' },
    options,
  );
}

export async function saveWorkspaceResource(
  accessToken: string,
  resourceId: string,
  resource: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/resources/${requireId(resourceId)}`,
    accessToken,
    { method: 'PUT', body: JSON.stringify(requireBody(resource)) },
    options,
  );
}

export async function deleteWorkspaceResource(
  accessToken: string,
  resourceId: string,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    `/api/workspace/resources/${requireId(resourceId)}`,
    accessToken,
    { method: 'DELETE' },
    options,
  );
}

export async function saveWorkspacePreferences(
  accessToken: string,
  preferences: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    '/api/workspace/preferences',
    accessToken,
    { method: 'PUT', body: JSON.stringify(requireBody(preferences)) },
    options,
  );
}

export async function createWorkspaceActivity(
  accessToken: string,
  activity: JsonRecord,
  options: RequestOptions = {},
): Promise<JsonRecord> {
  return authorizedWrite(
    '/api/workspace/activities',
    accessToken,
    { method: 'POST', body: JSON.stringify(requireBody(activity)) },
    options,
  );
}
