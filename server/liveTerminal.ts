import { spawn, spawnSync, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export type LiveTerminalBackend = 'pty' | 'spawn' | 'none';
export type TerminalSignalName = 'SIGINT' | 'SIGTERM' | 'SIGKILL';

export interface LiveTerminalCapabilities {
  available: boolean;
  backend: LiveTerminalBackend;
  ptySupported: boolean;
  pythonAvailable: boolean;
  bashAvailable: boolean;
  workspaceRoot: string;
  workspaceSource: 'env' | 'project-root';
  reason: string | null;
}

export interface LiveTerminalHistoryItem {
  executionId: string;
  command: string;
  cwd: string;
  exitCode: number | null;
  signal: string | null;
  timedOut: boolean;
  durationMs: number;
  startedAt: string;
  endedAt: string;
  backend: LiveTerminalBackend;
}

export interface ActiveExecutionHandle {
  executionId: string;
  command: string;
  startedAt: string;
  sendSignal: (sig: TerminalSignalName) => boolean;
  resize: (cols: number, rows: number) => boolean;
  wasCancelled: () => boolean;
  wasTimedOut: () => boolean;
}

export interface LiveTerminalSession {
  id: string;
  ownerSubject: string;
  workspaceRoot: string;
  cwd: string;
  cols: number;
  rows: number;
  createdAt: string;
  lastActiveAt: string;
  history: LiveTerminalHistoryItem[];
  activeExecution: ActiveExecutionHandle | null;
}

export interface ExecutionStreamEvent {
  type: 'stdout' | 'stderr' | 'notice';
  data: string;
}

export interface ExecutionResult {
  executionId: string;
  backend: LiveTerminalBackend;
  command: string;
  redactedCommand: string;
  commandSha256: string;
  previousCwd: string;
  nextCwd: string;
  exitCode: number | null;
  signal: string | null;
  cancelled: boolean;
  timedOut: boolean;
  truncated: boolean;
  durationMs: number;
  startedAt: string;
  endedAt: string;
  stdoutBytes: number;
  stderrBytes: number;
}

const HERE = path.dirname(fileURLToPath(import.meta.url));
const PTY_BRIDGE_PATH = path.resolve(HERE, 'ptyBridge.py');

const MAX_SESSIONS = 24;
const MAX_HISTORY_PER_SESSION = 100;
const MAX_COMMAND_LENGTH = 4096;
const MAX_OUTPUT_BYTES = 2 * 1024 * 1024;
const DEFAULT_TIMEOUT_MS = 30_000;
const MAX_TIMEOUT_MS = 120_000;
const MIN_TIMEOUT_MS = 1_000;
const KILL_GRACE_MS = 2_000;

const sessions = new Map<string, LiveTerminalSession>();
let cachedCaps: { checkedAt: number; value: LiveTerminalCapabilities } | null = null;
const CAPS_TTL_MS = 30_000;

export function resolveWorkspaceRoot(env: NodeJS.ProcessEnv = process.env): {
  root: string;
  source: 'env' | 'project-root';
  valid: boolean;
  error: string | null;
} {
  const configured = env.ZYRQUEN_WORKSPACE_ROOT?.trim();
  const source: 'env' | 'project-root' = configured ? 'env' : 'project-root';
  const candidate = path.resolve(configured || process.cwd());
  try {
    const real = fs.realpathSync(candidate);
    const stat = fs.statSync(real);
    if (!stat.isDirectory()) {
      return { root: real, source, valid: false, error: 'WORKSPACE_ROOT_NOT_DIRECTORY' };
    }
    return { root: real, source, valid: true, error: null };
  } catch {
    return { root: candidate, source, valid: false, error: 'WORKSPACE_ROOT_UNAVAILABLE' };
  }
}

export function probeLiveTerminalCapabilities(
  env: NodeJS.ProcessEnv = process.env,
  forceRefresh = false,
): LiveTerminalCapabilities {
  if (
    !forceRefresh &&
    env === process.env &&
    cachedCaps &&
    Date.now() - cachedCaps.checkedAt < CAPS_TTL_MS
  ) {
    return cachedCaps.value;
  }

  const ws = resolveWorkspaceRoot(env);
  const bashCheck = spawnSync('/bin/bash', ['-c', 'echo ok'], { encoding: 'utf8', timeout: 2000 });
  const bashAvailable = bashCheck.status === 0;

  let pythonAvailable = false;
  let ptySupported = false;
  if (fs.existsSync(PTY_BRIDGE_PATH)) {
    const pyCheck = spawnSync(
      'python3',
      ['-c', 'import pty, os; m, s = pty.openpty(); os.close(m); os.close(s); print("OK")'],
      { encoding: 'utf8', timeout: 2000 },
    );
    pythonAvailable = pyCheck.status === 0;
    ptySupported = pythonAvailable && (pyCheck.stdout || '').includes('OK');
  }

  let backend: LiveTerminalBackend = 'none';
  let available = false;
  let reason: string | null = null;

  if (!ws.valid) {
    reason = ws.error;
  } else if (!bashAvailable) {
    reason = 'BASH_NOT_AVAILABLE';
  } else if (ptySupported) {
    backend = 'pty';
    available = true;
  } else {
    backend = 'spawn';
    available = true;
  }

  const value: LiveTerminalCapabilities = {
    available,
    backend,
    ptySupported,
    pythonAvailable,
    bashAvailable,
    workspaceRoot: ws.root,
    workspaceSource: ws.source,
    reason,
  };

  if (env === process.env) {
    cachedCaps = { checkedAt: Date.now(), value };
  }
  return value;
}

/** Strict allowlist environment for child processes: zero secrets can leak. */
export function buildSanitizedChildEnv(
  cwd: string,
  workspaceRoot: string,
  cols: number,
  rows: number,
  hostEnv: NodeJS.ProcessEnv = process.env,
): NodeJS.ProcessEnv {
  const safePath =
    hostEnv.PATH?.trim() || '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin';
  return {
    PATH: safePath,
    HOME: workspaceRoot,
    USER: 'workspace',
    LOGNAME: 'workspace',
    SHELL: '/bin/bash',
    TERM: 'xterm-256color',
    LANG: 'C.UTF-8',
    LC_ALL: 'C.UTF-8',
    PWD: cwd,
    TMPDIR: os.tmpdir(),
    COLUMNS: String(clampInt(cols, 20, 500, 80)),
    LINES: String(clampInt(rows, 5, 200, 24)),
  };
}

export function redactSecretsForAudit(command: string): string {
  return command
    .replace(/postgres(?:ql)?:\/\/[^\s'"]+/gi, 'postgresql://[REDACTED]')
    .replace(/\bBearer\s+[A-Za-z0-9._~+/-]+=*/gi, 'Bearer [REDACTED]')
    .replace(/\b(sk|pk|ghp|gho|AIza|xoxb|xoxp)[A-Za-z0-9_-]{12,}/g, '[REDACTED_TOKEN]')
    .replace(
      /\b([A-Z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASS|API_KEY|PRIVATE_KEY|DATABASE_URL|SQL_PASSWORD|COOKIE|AUTH)[A-Z0-9_]*)=([^\s'"]+|"[^"]*"|'[^']*')/gi,
      '$1=[REDACTED]',
    );
}

export function clampInt(value: unknown, min: number, max: number, fallback: number): number {
  const num = typeof value === 'number' ? value : Number(value);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(min, Math.min(max, Math.trunc(num)));
}

export function isPathInsideRoot(candidate: string, root: string): boolean {
  try {
    const realRoot = fs.realpathSync(root);
    const realCandidate = fs.realpathSync(candidate);
    return realCandidate === realRoot || realCandidate.startsWith(realRoot + path.sep);
  } catch {
    return false;
  }
}

export function createLiveTerminalSession(ownerSubject: string): LiveTerminalSession {
  const caps = probeLiveTerminalCapabilities();
  if (!caps.available) {
    throw new Error(caps.reason || 'TERMINAL_UNAVAILABLE');
  }

  // Evict oldest inactive session when cap is reached.
  while (sessions.size >= MAX_SESSIONS) {
    const oldest = Array.from(sessions.values()).sort((a, b) =>
      a.lastActiveAt.localeCompare(b.lastActiveAt),
    )[0];
    if (!oldest) break;
    if (oldest.activeExecution) oldest.activeExecution.sendSignal('SIGKILL');
    sessions.delete(oldest.id);
  }

  const now = new Date().toISOString();
  const session: LiveTerminalSession = {
    id: randomUUID(),
    ownerSubject,
    workspaceRoot: caps.workspaceRoot,
    cwd: caps.workspaceRoot,
    cols: 100,
    rows: 28,
    createdAt: now,
    lastActiveAt: now,
    history: [],
    activeExecution: null,
  };
  sessions.set(session.id, session);
  return session;
}

export function getLiveTerminalSession(
  sessionId: string,
  ownerSubject: string,
): LiveTerminalSession | null {
  const session = sessions.get(sessionId);
  if (!session || session.ownerSubject !== ownerSubject) return null;
  return session;
}

export function closeLiveTerminalSession(sessionId: string, ownerSubject: string): boolean {
  const session = getLiveTerminalSession(sessionId, ownerSubject);
  if (!session) return false;
  if (session.activeExecution) {
    session.activeExecution.sendSignal('SIGTERM');
    const active = session.activeExecution;
    setTimeout(() => active.sendSignal('SIGKILL'), 1000).unref();
  }
  return sessions.delete(session.id);
}

export function resizeLiveTerminalSession(
  session: LiveTerminalSession,
  cols: unknown,
  rows: unknown,
): { cols: number; rows: number; liveUpdated: boolean } {
  session.cols = clampInt(cols, 20, 500, session.cols);
  session.rows = clampInt(rows, 5, 200, session.rows);
  session.lastActiveAt = new Date().toISOString();
  const liveUpdated = session.activeExecution
    ? session.activeExecution.resize(session.cols, session.rows)
    : false;
  return { cols: session.cols, rows: session.rows, liveUpdated };
}

export function executeInLiveTerminal(
  session: LiveTerminalSession,
  input: {
    executionId?: string;
    command: string;
    cols?: unknown;
    rows?: unknown;
    timeoutMs?: unknown;
  },
  onEvent: (event: ExecutionStreamEvent) => void,
): { executionId: string; promise: Promise<ExecutionResult> } {
  if (session.activeExecution) {
    throw new Error('EXECUTION_ALREADY_RUNNING');
  }
  const command = input.command.trim();
  if (!command) throw new Error('COMMAND_REQUIRED');
  if (command.length > MAX_COMMAND_LENGTH) throw new Error('COMMAND_TOO_LONG');

  const caps = probeLiveTerminalCapabilities();
  if (!caps.available) throw new Error(caps.reason || 'TERMINAL_UNAVAILABLE');

  session.cols = clampInt(input.cols, 20, 500, session.cols);
  session.rows = clampInt(input.rows, 5, 200, session.rows);
  const timeoutMs = clampInt(input.timeoutMs, MIN_TIMEOUT_MS, MAX_TIMEOUT_MS, DEFAULT_TIMEOUT_MS);

  const executionId = input.executionId?.trim() || randomUUID();
  const startedMs = Date.now();
  const startedAt = new Date(startedMs).toISOString();
  const previousCwd = session.cwd;
  const redactedCommand = redactSecretsForAudit(command);
  const commandSha256 = createHash('sha256').update(command, 'utf8').digest('hex');
  const cwdFile = path.join(os.tmpdir(), `zyrquen-cwd-${executionId}.txt`);
  const childEnv = buildSanitizedChildEnv(
    session.cwd,
    session.workspaceRoot,
    session.cols,
    session.rows,
  );

  let cancelled = false;
  let timedOut = false;
  let truncated = false;
  let stdoutBytes = 0;
  let stderrBytes = 0;
  let totalBytes = 0;
  let exitCode: number | null = null;
  let exitSignal: string | null = null;
  let settled = false;
  let killTimer: NodeJS.Timeout | null = null;

  const backend = caps.backend;

  let child: ChildProcessWithoutNullStreams;
  const sendSignalToChild = (sig: TerminalSignalName): boolean => {
    if (sig === 'SIGINT' || sig === 'SIGTERM') cancelled = true;
    if (settled) return false;
    try {
      if (backend === 'pty') {
        child.stdin.write(JSON.stringify({ t: 'signal', name: sig }) + '\n');
        return true;
      }
      if (child.pid) {
        process.kill(-child.pid, sig);
        return true;
      }
    } catch {
      try {
        return child.kill(sig);
      } catch {
        return false;
      }
    }
    return false;
  };

  const resizeChild = (cols: number, rows: number): boolean => {
    if (settled || backend !== 'pty') return false;
    try {
      child.stdin.write(JSON.stringify({ t: 'resize', cols, rows }) + '\n');
      return true;
    } catch {
      return false;
    }
  };

  const handleOutputChunk = (stream: 'stdout' | 'stderr', buf: Buffer) => {
    if (buf.length === 0) return;
    if (truncated) return;
    const remaining = MAX_OUTPUT_BYTES - totalBytes;
    if (remaining <= 0) {
      truncated = true;
      onEvent({
        type: 'notice',
        data: '\n[ตัดข้อความอัตโนมัติ: ผลลัพธ์เกินขีดจำกัด 2 MB]\n',
      });
      sendSignalToChild('SIGTERM');
      return;
    }
    const slice = buf.length > remaining ? buf.subarray(0, remaining) : buf;
    totalBytes += slice.length;
    if (stream === 'stdout') stdoutBytes += slice.length;
    else stderrBytes += slice.length;
    onEvent({ type: stream, data: slice.toString('utf8') });
    if (buf.length > remaining) {
      truncated = true;
      onEvent({
        type: 'notice',
        data: '\n[ตัดข้อความอัตโนมัติ: ผลลัพธ์เกินขีดจำกัด 2 MB]\n',
      });
      sendSignalToChild('SIGTERM');
    }
  };

  if (backend === 'pty') {
    child = spawn('python3', [PTY_BRIDGE_PATH], {
      cwd: session.cwd,
      env: childEnv,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    child.stdin.write(
      JSON.stringify({
        command,
        cwd: session.cwd,
        cols: session.cols,
        rows: session.rows,
        cwdFile,
      }) + '\n',
    );
  } else {
    const wrapper = 'trap \'printf "%s" "$PWD" > "$1"\' EXIT; eval "$2"';
    child = spawn('/bin/bash', ['-c', wrapper, 'zyrquen-sh', cwdFile, command], {
      cwd: session.cwd,
      env: childEnv,
      detached: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
  }

  session.lastActiveAt = startedAt;
  session.activeExecution = {
    executionId,
    command: redactedCommand,
    startedAt,
    sendSignal: sendSignalToChild,
    resize: resizeChild,
    wasCancelled: () => cancelled,
    wasTimedOut: () => timedOut,
  };

  const timeoutHandle = setTimeout(() => {
    if (settled) return;
    timedOut = true;
    onEvent({
      type: 'notice',
      data: `\n[หมดเวลา ${Math.round(timeoutMs / 1000)} วินาที: กำลังหยุด process]\n`,
    });
    sendSignalToChild('SIGTERM');
    killTimer = setTimeout(() => {
      if (!settled) sendSignalToChild('SIGKILL');
    }, KILL_GRACE_MS);
    killTimer.unref();
  }, timeoutMs);
  timeoutHandle.unref();

  const promise = new Promise<ExecutionResult>((resolve) => {
    let stdoutLineBuf = '';

    const finish = () => {
      if (settled) return;
      settled = true;
      clearTimeout(timeoutHandle);
      if (killTimer) clearTimeout(killTimer);
      session.activeExecution = null;

      let nextCwd = session.cwd;
      try {
        if (fs.existsSync(cwdFile)) {
          const reported = fs.readFileSync(cwdFile, 'utf8').trim();
          fs.unlinkSync(cwdFile);
          if (reported) {
            if (isPathInsideRoot(reported, session.workspaceRoot)) {
              nextCwd = fs.realpathSync(reported);
              session.cwd = nextCwd;
            } else {
              onEvent({
                type: 'stderr',
                data: `\n[ถูกจำกัดขอบเขต cwd ให้อยู่ภายใน workspace: ${session.workspaceRoot}]\n`,
              });
            }
          }
        }
      } catch {
        // Leave cwd unchanged if marker missing/unreadable.
      }

      const endedAt = new Date().toISOString();
      const durationMs = Math.max(0, Date.now() - startedMs);
      session.lastActiveAt = endedAt;

      const finalCode = exitCode ?? (cancelled ? 130 : timedOut ? 124 : 1);
      const historyItem: LiveTerminalHistoryItem = {
        executionId,
        command: redactedCommand,
        cwd: previousCwd,
        exitCode: finalCode,
        signal: exitSignal,
        timedOut,
        durationMs,
        startedAt,
        endedAt,
        backend,
      };
      session.history.push(historyItem);
      if (session.history.length > MAX_HISTORY_PER_SESSION) {
        session.history.splice(0, session.history.length - MAX_HISTORY_PER_SESSION);
      }

      resolve({
        executionId,
        backend,
        command,
        redactedCommand,
        commandSha256,
        previousCwd,
        nextCwd,
        exitCode: finalCode,
        signal: exitSignal,
        cancelled,
        timedOut,
        truncated,
        durationMs,
        startedAt,
        endedAt,
        stdoutBytes,
        stderrBytes,
      });
    };

    if (backend === 'pty') {
      child.stdout.on('data', (chunk: Buffer) => {
        stdoutLineBuf += chunk.toString('utf8');
        let nlIdx = stdoutLineBuf.indexOf('\n');
        while (nlIdx !== -1) {
          const line = stdoutLineBuf.slice(0, nlIdx).trim();
          stdoutLineBuf = stdoutLineBuf.slice(nlIdx + 1);
          nlIdx = stdoutLineBuf.indexOf('\n');
          if (!line) continue;
          try {
            const frame = JSON.parse(line) as {
              t?: string;
              d?: string;
              code?: number | null;
              signal?: number | null;
            };
            if (frame.t === 'out' && typeof frame.d === 'string') {
              handleOutputChunk('stdout', Buffer.from(frame.d, 'base64'));
            } else if (frame.t === 'err' && typeof frame.d === 'string') {
              handleOutputChunk('stderr', Buffer.from(frame.d, 'base64'));
            } else if (frame.t === 'exit') {
              exitCode = typeof frame.code === 'number' ? frame.code : null;
              exitSignal =
                typeof frame.signal === 'number' ? `SIG${frame.signal}` : null;
            }
          } catch {
            // Ignore malformed bridge line.
          }
        }
      });
      child.stderr.on('data', (chunk: Buffer) => {
        handleOutputChunk('stderr', chunk);
      });
    } else {
      child.stdout.on('data', (chunk: Buffer) => handleOutputChunk('stdout', chunk));
      child.stderr.on('data', (chunk: Buffer) => handleOutputChunk('stderr', chunk));
    }

    child.on('error', (err) => {
      onEvent({ type: 'stderr', data: `ไม่สามารถเริ่มคำสั่งได้: ${err.message}\n` });
      exitCode = 127;
      finish();
    });

    child.on('close', (code, signal) => {
      if (exitCode === null) exitCode = code;
      if (!exitSignal && signal) exitSignal = signal;
      finish();
    });
  });

  return { executionId, promise };
}
