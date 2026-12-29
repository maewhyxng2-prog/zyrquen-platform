import {
  requestJson as requestJsonTransport,
  type HttpJsonInit,
  type HttpJsonOptions,
  type HttpJsonResult,
} from './httpJson';

export type TerminalTransport = (
  path: string,
  init?: HttpJsonInit,
  options?: HttpJsonOptions
) => Promise<HttpJsonResult>;

export interface TerminalApiOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
  transport?: TerminalTransport;
}

export class TerminalApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly blockers: string[];

  constructor(code: string, status: number, message = code, blockers: string[] = []) {
    super(message);
    this.name = 'TerminalApiError';
    this.code = code;
    this.status = status;
    this.blockers = blockers;
  }
}

export interface TerminalSession {
  id: string;
  state: string;
}

export interface TerminalExecutionInput {
  sessionId: string;
  executionId: string;
  workspaceProjectId: string;
  command: string;
  cwd: string;
}

export interface TerminalPreflight {
  executionAllowed: boolean;
  commandSha256: string;
  blockers: string[];
}

export interface TerminalApprovalInput {
  sessionId: string;
  executionId: string;
  workspaceProjectId: string;
  commandSha256: string;
  decision: 'APPROVED' | 'REJECTED';
  reason: string;
}

export interface TerminalWorkerExecution {
  status: string;
  exitCode: number | null;
  signal: string | null;
  stdout: string;
  stderr: string;
  outputBytes: number;
  truncated: boolean;
  durationMs: number;
  reason?: string;
}

const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const SHA256_RE = /^[a-f0-9]{64}$/i;
const PROJECT_ID_RE = /^[A-Za-z0-9._:-]{1,128}$/;
const FOLDER_RE = /^[a-z][a-z-]*$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function stringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string') : [];
}

function requireToken(accessToken: string | null): string {
  const token = accessToken?.trim();
  if (!token) {
    throw new TerminalApiError('AUTH_TOKEN_MISSING', 0, 'ต้องเข้าสู่ระบบก่อนใช้ Backend Terminal');
  }
  return token;
}

async function postTerminal(
  path: string,
  accessToken: string | null,
  body: Record<string, unknown>,
  options: TerminalApiOptions,
  defaultTimeoutMs = 15000
): Promise<Record<string, unknown>> {
  const transport = options.transport ?? requestJsonTransport;
  const result = await transport(
    path,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
      },
      body: JSON.stringify(body),
    },
    { signal: options.signal, timeoutMs: options.timeoutMs ?? defaultTimeoutMs }
  );
  const data: unknown = result.data;
  if (!result.ok || (isRecord(data) && data.ok === false)) {
    const code = isRecord(data) && typeof data.code === 'string' ? data.code : `TERMINAL_HTTP_${result.status}`;
    const message = isRecord(data) && typeof data.message === 'string' ? data.message : code;
    throw new TerminalApiError(code, result.status, message, isRecord(data) ? stringArray(data.blockers) : []);
  }
  if (!isRecord(data)) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', result.status);
  }
  return data;
}

/** cwd ฝั่ง UI เป็น /projects/{id}[/folder] แต่ worker รับ relative path ใต้ ZYRQUEN_WORKSPACE_ROOT เท่านั้น */
export function buildTerminalRelativeCwd(projectId: string, folder?: string | null): string | null {
  if (!PROJECT_ID_RE.test(projectId) || projectId === '.' || projectId === '..') return null;
  if (folder && !FOLDER_RE.test(folder)) return null;
  return folder ? `projects/${projectId}/${folder}` : `projects/${projectId}`;
}

export function createExecutionId(): string {
  const cryptoObj = globalThis.crypto;
  if (cryptoObj && typeof cryptoObj.randomUUID === 'function') return cryptoObj.randomUUID();
  const bytes = new Uint8Array(16);
  if (cryptoObj && typeof cryptoObj.getRandomValues === 'function') {
    cryptoObj.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export async function createTerminalSession(
  accessToken: string | null,
  workspaceProjectId: string,
  options: TerminalApiOptions = {}
): Promise<TerminalSession> {
  const data = await postTerminal(
    '/api/terminal/sessions',
    requireToken(accessToken),
    { workspaceProjectId },
    options
  );
  if (typeof data.id !== 'string' || !UUID_RE.test(data.id) || data.state !== 'ACTIVE') {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', 0, 'Backend ไม่ได้คืน Session ที่ใช้งานได้');
  }
  return { id: data.id, state: data.state };
}

export async function preflightTerminalCommand(
  accessToken: string | null,
  input: TerminalExecutionInput,
  options: TerminalApiOptions = {}
): Promise<TerminalPreflight> {
  const data = await postTerminal('/api/terminal/preflight', accessToken?.trim() || null, { ...input }, options);
  if (typeof data.commandSha256 !== 'string' || !SHA256_RE.test(data.commandSha256)) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', 0, 'Preflight ไม่ได้คืน command hash');
  }
  return {
    executionAllowed: data.executionAllowed === true,
    commandSha256: data.commandSha256,
    blockers: stringArray(data.blockers),
  };
}

export async function decideTerminalApproval(
  accessToken: string | null,
  input: TerminalApprovalInput,
  options: TerminalApiOptions = {}
): Promise<{ id: string; decision: string }> {
  const data = await postTerminal('/api/terminal/approvals', requireToken(accessToken), { ...input }, options);
  if (typeof data.id !== 'string' || typeof data.decision !== 'string' || data.decision !== input.decision) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', 0, 'Backend ไม่ได้ยืนยันคำตัดสิน Approval');
  }
  return { id: data.id, decision: data.decision };
}

export async function executeTerminalCommand(
  accessToken: string | null,
  input: TerminalExecutionInput,
  options: TerminalApiOptions = {}
): Promise<TerminalWorkerExecution> {
  const data = await postTerminal(
    '/api/terminal/executions',
    requireToken(accessToken),
    { ...input },
    options,
    45000
  );
  const execution = data.execution;
  if (
    !isRecord(execution) ||
    typeof execution.status !== 'string' ||
    typeof execution.stdout !== 'string' ||
    typeof execution.stderr !== 'string' ||
    typeof execution.durationMs !== 'number' ||
    typeof execution.truncated !== 'boolean'
  ) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', 0, 'Backend ไม่ได้คืนผล Execution ที่ตรวจสอบได้');
  }
  return {
    status: execution.status,
    exitCode: typeof execution.exitCode === 'number' ? execution.exitCode : null,
    signal: typeof execution.signal === 'string' ? execution.signal : null,
    stdout: execution.stdout,
    stderr: execution.stderr,
    outputBytes: typeof execution.outputBytes === 'number' ? execution.outputBytes : 0,
    truncated: execution.truncated,
    durationMs: execution.durationMs,
    reason: typeof execution.reason === 'string' ? execution.reason : undefined,
  };
}

export interface TerminalStreamHandlers {
  onQueued?: (info: { executionId: string; sessionId: string; commandSha256: string; timestamp: string }) => void;
  onStarted?: (info: { executionId: string; startedAt: string }) => void;
  onChunk?: (chunk: { stream: 'stdout' | 'stderr'; text: string; bytes: number; timestamp: string }) => void;
}

export interface TerminalStopResult {
  confirmed: boolean;
  state: string;
  message: string;
}

export interface TerminalHistoryRecord {
  eventId: string;
  actorSubject: string;
  eventType: string;
  targetId: string;
  details: Record<string, unknown>;
  eventHash: string;
  createdAt: string;
}

export interface WorkspaceEvidence {
  projectId: string;
  cwd: string;
  files: Array<{
    path: string;
    sizeBytes: number;
    sha256: string | null;
    skippedReason?: string;
  }>;
  truncated: boolean;
  git: {
    available: boolean;
    statusShort: string[];
    diff: string;
    diffTruncated: boolean;
    diffRedacted: boolean;
  };
  generatedAt: string;
}

function parseWorkerExecutionObject(execution: unknown): TerminalWorkerExecution {
  if (
    !isRecord(execution) ||
    typeof execution.status !== 'string' ||
    typeof execution.stdout !== 'string' ||
    typeof execution.stderr !== 'string' ||
    typeof execution.durationMs !== 'number' ||
    typeof execution.truncated !== 'boolean'
  ) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', 0, 'Backend ไม่ได้คืนผล Execution ที่ตรวจสอบได้');
  }
  return {
    status: execution.status,
    exitCode: typeof execution.exitCode === 'number' ? execution.exitCode : null,
    signal: typeof execution.signal === 'string' ? execution.signal : null,
    stdout: execution.stdout,
    stderr: execution.stderr,
    outputBytes: typeof execution.outputBytes === 'number' ? execution.outputBytes : 0,
    truncated: execution.truncated,
    durationMs: execution.durationMs,
    reason: typeof execution.reason === 'string' ? execution.reason : undefined,
  };
}

export async function executeTerminalCommandStream(
  accessToken: string | null,
  input: TerminalExecutionInput,
  handlers: TerminalStreamHandlers = {},
  options: { signal?: AbortSignal; fetchImpl?: typeof fetch } = {},
): Promise<TerminalWorkerExecution> {
  const token = requireToken(accessToken);
  const fetchFn = options.fetchImpl ?? globalThis.fetch;
  const response = await fetchFn('/api/terminal/executions/stream', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ ...input }),
    signal: options.signal,
  });

  if (!response.ok) {
    let data: unknown = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    const code = isRecord(data) && typeof data.code === 'string' ? data.code : `TERMINAL_HTTP_${response.status}`;
    const message = isRecord(data) && typeof data.message === 'string' ? data.message : code;
    throw new TerminalApiError(code, response.status, message, isRecord(data) ? stringArray(data.blockers) : []);
  }

  if (!response.body) {
    throw new TerminalApiError('STREAM_UNAVAILABLE', response.status, 'Browser ไม่รองรับ streaming response');
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let finalResult: TerminalWorkerExecution | null = null;

  const processLine = (line: string) => {
    const trimmed = line.trim();
    if (!trimmed) return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(trimmed);
    } catch {
      return;
    }
    if (!isRecord(parsed) || typeof parsed.type !== 'string') return;
    if (parsed.type === 'queued' && typeof parsed.executionId === 'string') {
      handlers.onQueued?.({
        executionId: parsed.executionId,
        sessionId: typeof parsed.sessionId === 'string' ? parsed.sessionId : input.sessionId,
        commandSha256: typeof parsed.commandSha256 === 'string' ? parsed.commandSha256 : '',
        timestamp: typeof parsed.timestamp === 'string' ? parsed.timestamp : new Date().toISOString(),
      });
    } else if (parsed.type === 'started' && typeof parsed.executionId === 'string') {
      handlers.onStarted?.({
        executionId: parsed.executionId,
        startedAt: typeof parsed.startedAt === 'string' ? parsed.startedAt : new Date().toISOString(),
      });
    } else if (
      parsed.type === 'chunk' &&
      (parsed.stream === 'stdout' || parsed.stream === 'stderr') &&
      typeof parsed.text === 'string'
    ) {
      handlers.onChunk?.({
        stream: parsed.stream,
        text: parsed.text,
        bytes: typeof parsed.bytes === 'number' ? parsed.bytes : parsed.text.length,
        timestamp: typeof parsed.timestamp === 'string' ? parsed.timestamp : new Date().toISOString(),
      });
    } else if (parsed.type === 'result') {
      finalResult = parseWorkerExecutionObject(parsed.execution);
    } else if (parsed.type === 'error') {
      const code = typeof parsed.code === 'string' ? parsed.code : 'WORKER_EXECUTION_FAILED';
      const message = typeof parsed.message === 'string' ? parsed.message : code;
      throw new TerminalApiError(code, 500, message);
    }
  };

  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const line of lines) processLine(line);
    }
    buffer += decoder.decode();
    if (buffer.trim()) processLine(buffer);
  } finally {
    reader.releaseLock();
  }

  if (!finalResult) {
    throw new TerminalApiError(
      'STREAM_INTERRUPTED',
      0,
      'การเชื่อมต่อ streaming ขาดก่อน Worker ยืนยันผลลัพธ์สุดท้าย',
    );
  }
  return finalResult;
}

export async function stopTerminalExecution(
  accessToken: string | null,
  executionId: string,
  options: TerminalApiOptions = {},
): Promise<TerminalStopResult> {
  const data = await postTerminal(
    `/api/terminal/executions/${encodeURIComponent(executionId)}/stop`,
    requireToken(accessToken),
    {},
    options,
    10_000,
  );
  return {
    confirmed: data.confirmed === true,
    state: typeof data.state === 'string' ? data.state : 'STOPPING',
    message: typeof data.message === 'string' ? data.message : 'ส่งคำขอหยุดแล้ว',
  };
}

export async function getTerminalExecutionStatus(
  accessToken: string | null,
  executionId: string,
  options: TerminalApiOptions = {},
): Promise<Record<string, unknown>> {
  const token = requireToken(accessToken);
  const transport = options.transport ?? requestJsonTransport;
  const result = await transport(
    `/api/terminal/executions/${encodeURIComponent(executionId)}`,
    { method: 'GET', headers: { Authorization: `Bearer ${token}` } },
    { signal: options.signal, timeoutMs: options.timeoutMs ?? 8_000 },
  );
  const data: unknown = result.data;
  if (!result.ok || (isRecord(data) && data.ok === false)) {
    const code = isRecord(data) && typeof data.code === 'string' ? data.code : `TERMINAL_HTTP_${result.status}`;
    const message = isRecord(data) && typeof data.message === 'string' ? data.message : code;
    throw new TerminalApiError(code, result.status, message);
  }
  if (!isRecord(data) || !isRecord(data.execution)) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', result.status);
  }
  return data.execution;
}

export async function fetchTerminalHistory(
  accessToken: string | null,
  query: { projectId?: string; sessionId?: string; limit?: number } = {},
  options: TerminalApiOptions = {},
): Promise<TerminalHistoryRecord[]> {
  const token = requireToken(accessToken);
  const params = new URLSearchParams();
  if (query.projectId) params.set('projectId', query.projectId);
  if (query.sessionId) params.set('sessionId', query.sessionId);
  if (query.limit) params.set('limit', String(query.limit));
  const qs = params.toString();
  const transport = options.transport ?? requestJsonTransport;
  const result = await transport(
    `/api/terminal/history${qs ? `?${qs}` : ''}`,
    { method: 'GET', headers: { Authorization: `Bearer ${token}` } },
    { signal: options.signal, timeoutMs: options.timeoutMs ?? 10_000 },
  );
  const data: unknown = result.data;
  if (!result.ok || (isRecord(data) && data.ok === false)) {
    const code = isRecord(data) && typeof data.code === 'string' ? data.code : `TERMINAL_HTTP_${result.status}`;
    const message = isRecord(data) && typeof data.message === 'string' ? data.message : code;
    throw new TerminalApiError(code, result.status, message);
  }
  if (!isRecord(data) || !Array.isArray(data.items)) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', result.status);
  }
  return data.items as TerminalHistoryRecord[];
}

export async function fetchTerminalEvidence(
  accessToken: string | null,
  projectId: string,
  folder?: string | null,
  options: TerminalApiOptions = {},
): Promise<WorkspaceEvidence> {
  const token = requireToken(accessToken);
  const params = new URLSearchParams({ projectId });
  if (folder) params.set('folder', folder);
  const transport = options.transport ?? requestJsonTransport;
  const result = await transport(
    `/api/terminal/evidence?${params.toString()}`,
    { method: 'GET', headers: { Authorization: `Bearer ${token}` } },
    { signal: options.signal, timeoutMs: options.timeoutMs ?? 10_000 },
  );
  const data: unknown = result.data;
  if (!result.ok || (isRecord(data) && data.ok === false)) {
    const code = isRecord(data) && typeof data.code === 'string' ? data.code : `TERMINAL_HTTP_${result.status}`;
    const message = isRecord(data) && typeof data.message === 'string' ? data.message : code;
    throw new TerminalApiError(code, result.status, message);
  }
  if (!isRecord(data) || !Array.isArray(data.files) || !isRecord(data.git)) {
    throw new TerminalApiError('TERMINAL_RESPONSE_INVALID', result.status);
  }
  return data as unknown as WorkspaceEvidence;
}
