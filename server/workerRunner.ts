import { spawn, type ChildProcessByStdio } from 'node:child_process';
import type { Readable } from 'node:stream';
import type { NormalizedWorkerJob } from './workerPolicy.ts';

export const ALLOWED_EXECUTABLES = new Set([
  'node',
  'npm',
  'git',
  'ls',
  'pwd',
  'echo',
]);

const SHELL_OPERATORS = new Set([';', '&', '|', '>', '<', '`', '$', '(', ')']);
const MAX_ARGS = 64;
const KILL_GRACE_MS = 500;

export type CommandParse =
  | { valid: true; executable: string; args: string[] }
  | { valid: false; reason: string };

export interface WorkerRunResult {
  status:
    | 'COMPLETED'
    | 'FAILED'
    | 'TIMED_OUT'
    | 'OUTPUT_LIMIT_EXCEEDED'
    | 'SPAWN_ERROR'
    | 'REJECTED';
  exitCode: number | null;
  signal: NodeJS.Signals | null;
  stdout: string;
  stderr: string;
  outputBytes: number;
  truncated: boolean;
  durationMs: number;
  reason?: string;
}

export function parseCommand(command: string): CommandParse {
  if (typeof command !== 'string' || !command.trim()) {
    return { valid: false, reason: 'COMMAND_REQUIRED' };
  }
  if (command.includes('\0') || command.includes('\n') || command.includes('\r')) {
    return { valid: false, reason: 'COMMAND_INVALID' };
  }

  const tokens: string[] = [];
  let current = '';
  let quote: "'" | '"' | null = null;
  let escaped = false;
  let tokenStarted = false;

  for (const char of command) {
    if (escaped) {
      current += char;
      tokenStarted = true;
      escaped = false;
      continue;
    }
    if (char === '\\' && quote !== "'") {
      escaped = true;
      tokenStarted = true;
      continue;
    }
    if (quote) {
      if (char === quote) {
        quote = null;
      } else {
        current += char;
      }
      tokenStarted = true;
      continue;
    }
    if (char === "'" || char === '"') {
      quote = char;
      tokenStarted = true;
      continue;
    }
    if (/\s/.test(char)) {
      if (tokenStarted) {
        tokens.push(current);
        current = '';
        tokenStarted = false;
      }
      continue;
    }
    if (SHELL_OPERATORS.has(char)) {
      return { valid: false, reason: 'SHELL_OPERATOR_NOT_ALLOWED' };
    }
    current += char;
    tokenStarted = true;
  }

  if (escaped) return { valid: false, reason: 'TRAILING_ESCAPE' };
  if (quote) return { valid: false, reason: 'UNTERMINATED_QUOTE' };
  if (tokenStarted) tokens.push(current);
  if (tokens.length === 0) return { valid: false, reason: 'COMMAND_REQUIRED' };

  const executable = tokens[0];
  const args = tokens.slice(1);
  if (executable.includes('/') || executable.includes('\\')) {
    return { valid: false, reason: 'EXECUTABLE_PATH_NOT_ALLOWED' };
  }
  if (!ALLOWED_EXECUTABLES.has(executable)) {
    return { valid: false, reason: 'EXECUTABLE_NOT_ALLOWED' };
  }
  if (args.length > MAX_ARGS) {
    return { valid: false, reason: 'TOO_MANY_ARGS' };
  }

  return { valid: true, executable, args };
}

function rejected(startedAt: number, reason: string): WorkerRunResult {
  return {
    status: 'REJECTED',
    exitCode: null,
    signal: null,
    stdout: '',
    stderr: '',
    outputBytes: 0,
    truncated: false,
    durationMs: Date.now() - startedAt,
    reason,
  };
}

export async function runWorkerJob(job: NormalizedWorkerJob): Promise<WorkerRunResult> {
  const startedAt = Date.now();

  if (job.shell !== false || job.network !== 'disabled') {
    return rejected(startedAt, 'WORKER_POLICY_MISMATCH');
  }

  const parsed = parseCommand(job.command);
  if (!parsed.valid) return rejected(startedAt, parsed.reason);

  const env: NodeJS.ProcessEnv = { ...job.env };
  if (!env.PATH && process.env.PATH) env.PATH = process.env.PATH;

  return new Promise((resolve) => {
    let child: ChildProcessByStdio<null, Readable, Readable>;
    try {
      child = spawn(parsed.executable, parsed.args, {
        cwd: job.cwd,
        env,
        shell: false,
        detached: true,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch (error) {
      resolve({
        status: 'SPAWN_ERROR',
        exitCode: null,
        signal: null,
        stdout: '',
        stderr: '',
        outputBytes: 0,
        truncated: false,
        durationMs: Date.now() - startedAt,
        reason: error instanceof Error ? error.message : 'SPAWN_FAILED',
      });
      return;
    }

    const stdoutChunks: Buffer[] = [];
    const stderrChunks: Buffer[] = [];
    let outputBytes = 0;
    let truncated = false;
    let overflow = false;
    let timedOut = false;
    let settled = false;
    let killTimer: ReturnType<typeof setTimeout> | undefined;

    const killGroup = (signal: NodeJS.Signals) => {
      if (child.pid) {
        try {
          process.kill(-child.pid, signal);
          return;
        } catch {
          // Fall through to killing the direct child.
        }
      }
      try {
        child.kill(signal);
      } catch {
        // Process already exited.
      }
    };

    const terminate = () => {
      killGroup('SIGTERM');
      if (!killTimer) {
        killTimer = setTimeout(() => killGroup('SIGKILL'), KILL_GRACE_MS);
        killTimer.unref?.();
      }
    };

    const timeoutTimer = setTimeout(() => {
      timedOut = true;
      terminate();
    }, job.timeoutMs);

    const finish = (
      status: WorkerRunResult['status'],
      exitCode: number | null,
      signal: NodeJS.Signals | null,
      reason?: string,
    ) => {
      if (settled) return;
      settled = true;
      clearTimeout(timeoutTimer);
      if (killTimer) clearTimeout(killTimer);
      resolve({
        status,
        exitCode,
        signal,
        stdout: Buffer.concat(stdoutChunks).toString('utf8'),
        stderr: Buffer.concat(stderrChunks).toString('utf8'),
        outputBytes,
        truncated,
        durationMs: Date.now() - startedAt,
        ...(reason ? { reason } : {}),
      });
    };

    const append = (target: Buffer[], chunk: Buffer) => {
      if (overflow) {
        truncated = true;
        return;
      }
      const remaining = job.maxOutputBytes - outputBytes;
      if (chunk.length > remaining) {
        if (remaining > 0) target.push(chunk.subarray(0, remaining));
        outputBytes = job.maxOutputBytes;
        truncated = true;
        overflow = true;
        terminate();
        return;
      }
      target.push(chunk);
      outputBytes += chunk.length;
    };

    child.stdout.on('data', (chunk: Buffer) => append(stdoutChunks, chunk));
    child.stderr.on('data', (chunk: Buffer) => append(stderrChunks, chunk));

    child.on('error', (error) => {
      finish('SPAWN_ERROR', null, null, error.message);
    });

    child.on('close', (code, signal) => {
      const status = overflow
        ? 'OUTPUT_LIMIT_EXCEEDED'
        : timedOut
          ? 'TIMED_OUT'
          : code === 0
            ? 'COMPLETED'
            : 'FAILED';
      finish(status, code, signal);
    });
  });
}
