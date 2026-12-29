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
