export interface LiveTerminalStatusResponse {
  ok: boolean;
  available: boolean;
  backend: 'pty' | 'spawn' | 'none';
  ptySupported: boolean;
  workspaceRoot: string;
  workspaceSource: 'env' | 'project-root';
  authConfigured: boolean;
  persistenceConnected: boolean;
  isAdmin: boolean;
  executionAllowed: boolean;
  reason: string | null;
}

export interface LiveTerminalSessionInfo {
  ok: boolean;
  sessionId: string;
  cwd: string;
  workspaceRoot: string;
  workspaceSource: 'env' | 'project-root';
  backend: 'pty' | 'spawn' | 'none';
  ptySupported: boolean;
  cols: number;
  rows: number;
  createdAt: string;
}

export interface LiveTerminalExitPayload {
  executionId: string;
  exitCode: number | null;
  signal: string | null;
  cancelled: boolean;
  timedOut: boolean;
  truncated: boolean;
  cwd: string;
  durationMs: number;
  command: string;
  auditSaved: boolean;
  error?: string;
}

export interface LiveTerminalHistoryRecord {
  executionId: string;
  command: string;
  cwd: string;
  exitCode: number | null;
  signal: string | null;
  timedOut: boolean;
  durationMs: number;
  startedAt: string;
  endedAt: string;
  backend: 'pty' | 'spawn' | 'none';
}

export class LiveTerminalApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status: number, message = code) {
    super(message);
    this.name = 'LiveTerminalApiError';
    this.code = code;
    this.status = status;
  }
}

export function describeTerminalReasonThai(reason: string | null): string {
  switch (reason) {
    case 'AUTH_NOT_CONFIGURED':
      return 'ระบบ Auth0 OIDC ยังไม่ได้ตั้งค่า จึงปิดการใช้งาน Terminal แบบ fail-closed';
    case 'ADMIN_AUTH_REQUIRED':
    case 'BEARER_TOKEN_REQUIRED':
      return 'กรุณาเข้าสู่ระบบด้วย Auth0 ที่หน้า "ตั้งค่า" ก่อนใช้งาน Terminal';
    case 'INVALID_OR_EXPIRED_TOKEN':
      return 'Token การเข้าสู่ระบบไม่ถูกต้องหรือหมดอายุ กรุณาเข้าสู่ระบบใหม่ที่หน้า "ตั้งค่า"';
    case 'ADMIN_ROLE_REQUIRED':
      return 'บัญชีนี้ไม่มีสิทธิ์ permission: admin จึงไม่สามารถเปิดหรือรันคำสั่งใน Terminal ได้';
    case 'PERSISTENCE_NOT_CONNECTED':
    case 'PERSISTENCE_UNAVAILABLE':
      return 'ฐานข้อมูล Audit (Cloud SQL) ยังไม่พร้อมใช้งาน จึงระงับการรันคำสั่งเพื่อความปลอดภัย';
    case 'WORKSPACE_ROOT_UNAVAILABLE':
      return 'ไม่พบโฟลเดอร์ Workspace ที่กำหนดไว้';
    case 'WORKSPACE_ROOT_NOT_DIRECTORY':
      return 'ZYRQUEN_WORKSPACE_ROOT ไม่ใช่โฟลเดอร์ที่ใช้งานได้';
    case 'BASH_NOT_AVAILABLE':
      return 'ไม่พบ /bin/bash ใน runtime นี้';
    case 'RATE_LIMITED':
      return 'ส่งคำขอ Terminal ถี่เกินไป กรุณารอสักครู่แล้วลองใหม่';
    default:
      return reason ? `ไม่สามารถเชื่อมต่อ Terminal ได้ (${reason})` : 'ยังไม่พร้อมเชื่อมต่อ Terminal';
  }
}

function authHeaders(accessToken: string | null, withJson = false): Record<string, string> {
  const headers: Record<string, string> = {};
  if (withJson) headers['Content-Type'] = 'application/json';
  if (accessToken?.trim()) headers['Authorization'] = `Bearer ${accessToken.trim()}`;
  return headers;
}

export async function fetchLiveTerminalStatus(
  accessToken: string | null,
  signal?: AbortSignal,
): Promise<LiveTerminalStatusResponse> {
  const res = await fetch('/api/live-terminal/status', {
    method: 'GET',
    headers: authHeaders(accessToken),
    signal,
  });
  if (!res.ok) {
    throw new LiveTerminalApiError(`HTTP_${res.status}`, res.status);
  }
  return (await res.json()) as LiveTerminalStatusResponse;
}

export async function createLiveTerminalSessionApi(
  accessToken: string,
): Promise<LiveTerminalSessionInfo> {
  const res = await fetch('/api/live-terminal/sessions', {
    method: 'POST',
    headers: authHeaders(accessToken, true),
    body: JSON.stringify({}),
  });
  const data = (await res.json().catch(() => ({}))) as {
    code?: string;
    message?: string;
  } & Partial<LiveTerminalSessionInfo>;
  if (!res.ok || !data.sessionId) {
    throw new LiveTerminalApiError(
      data.code || `HTTP_${res.status}`,
      res.status,
      data.message || data.code || 'SESSION_CREATE_FAILED',
    );
  }
  return data as LiveTerminalSessionInfo;
}

export async function fetchLiveTerminalHistoryApi(
  accessToken: string,
  sessionId: string,
): Promise<{ cwd: string; history: LiveTerminalHistoryRecord[] }> {
  const res = await fetch(
    `/api/live-terminal/sessions/${encodeURIComponent(sessionId)}/history`,
    {
      method: 'GET',
      headers: authHeaders(accessToken),
    },
  );
  if (!res.ok) {
    const data = (await res.json().catch(() => ({}))) as { code?: string };
    throw new LiveTerminalApiError(data.code || `HTTP_${res.status}`, res.status);
  }
  const data = (await res.json()) as {
    cwd: string;
    history: LiveTerminalHistoryRecord[];
  };
  return { cwd: data.cwd, history: Array.isArray(data.history) ? data.history : [] };
}

export async function resizeLiveTerminalApi(
  accessToken: string,
  sessionId: string,
  cols: number,
  rows: number,
): Promise<void> {
  await fetch(`/api/live-terminal/sessions/${encodeURIComponent(sessionId)}/resize`, {
    method: 'POST',
    headers: authHeaders(accessToken, true),
    body: JSON.stringify({ cols, rows }),
  });
}

export async function signalLiveTerminalApi(
  accessToken: string,
  sessionId: string,
  signalName: 'SIGINT' | 'SIGTERM' | 'SIGKILL',
): Promise<{ delivered: boolean }> {
  const res = await fetch(
    `/api/live-terminal/sessions/${encodeURIComponent(sessionId)}/signal`,
    {
      method: 'POST',
      headers: authHeaders(accessToken, true),
      body: JSON.stringify({ signal: signalName }),
    },
  );
  if (!res.ok) {
    const data = (await res.json().catch(() => ({}))) as { code?: string };
    throw new LiveTerminalApiError(data.code || `HTTP_${res.status}`, res.status);
  }
  const data = (await res.json()) as { delivered?: boolean };
  return { delivered: Boolean(data.delivered) };
}

export async function closeLiveTerminalApi(
  accessToken: string,
  sessionId: string,
): Promise<void> {
  await fetch(`/api/live-terminal/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    headers: authHeaders(accessToken),
  }).catch(() => {});
}

export interface StreamHandlers {
  onStart?: (payload: { executionId: string; cwd: string; backend: string }) => void;
  onStdout?: (chunk: string) => void;
  onStderr?: (chunk: string) => void;
  onNotice?: (chunk: string) => void;
  onExit?: (payload: LiveTerminalExitPayload) => void;
}

export async function execLiveTerminalStream(
  accessToken: string,
  sessionId: string,
  payload: { command: string; cols: number; rows: number; timeoutMs: number },
  handlers: StreamHandlers,
  abortSignal?: AbortSignal,
): Promise<LiveTerminalExitPayload | null> {
  const res = await fetch(
    `/api/live-terminal/sessions/${encodeURIComponent(sessionId)}/exec`,
    {
      method: 'POST',
      headers: authHeaders(accessToken, true),
      body: JSON.stringify(payload),
      signal: abortSignal,
    },
  );

  if (!res.ok) {
    const errBody = (await res.json().catch(() => ({}))) as {
      code?: string;
      message?: string;
    };
    throw new LiveTerminalApiError(
      errBody.code || `HTTP_${res.status}`,
      res.status,
      errBody.message || errBody.code || 'EXEC_FAILED',
    );
  }

  if (!res.body) {
    throw new LiveTerminalApiError('STREAM_UNAVAILABLE', 500, 'ไม่พบ response stream');
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let lastExit: LiveTerminalExitPayload | null = null;

  const dispatchBlock = (block: string) => {
    let eventName = 'message';
    const dataLines: string[] = [];
    for (const rawLine of block.split('\n')) {
      const line = rawLine.trimEnd();
      if (line.startsWith('event:')) eventName = line.slice(6).trim();
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim());
    }
    if (dataLines.length === 0) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(dataLines.join('\n')) as Record<string, unknown>;
    } catch {
      return;
    }

    if (eventName === 'start') {
      handlers.onStart?.({
        executionId: String(parsed.executionId || ''),
        cwd: String(parsed.cwd || ''),
        backend: String(parsed.backend || ''),
      });
    } else if (eventName === 'stdout' && typeof parsed.data === 'string') {
      handlers.onStdout?.(parsed.data);
    } else if (eventName === 'stderr' && typeof parsed.data === 'string') {
      handlers.onStderr?.(parsed.data);
    } else if (eventName === 'notice' && typeof parsed.data === 'string') {
      handlers.onNotice?.(parsed.data);
    } else if (eventName === 'exit') {
      const exitPayload = parsed as unknown as LiveTerminalExitPayload;
      lastExit = exitPayload;
      handlers.onExit?.(exitPayload);
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep = buffer.indexOf('\n\n');
    while (sep !== -1) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      if (block.trim()) dispatchBlock(block);
      sep = buffer.indexOf('\n\n');
    }
  }
  if (buffer.trim()) dispatchBlock(buffer);
  return lastExit;
}
