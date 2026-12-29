import { spawn, type ChildProcessByStdio } from 'node:child_process';
import type { Readable } from 'node:stream';
import type { NormalizedWorkerJob } from './workerPolicy.ts';
import { parseCommand } from './commandPolicy.ts';
export { ALLOWED_EXECUTABLES, parseCommand, type CommandParse } from './commandPolicy.ts';
import { buildPrlimitArgs, DEFAULT_RESOURCE_LIMITS, findExecutableSync, probeResourceLimits } from './resourceLimits.ts';
import { probeIsolation } from './workerIsolation.ts';

const KILL_GRACE_MS = 500;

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

  // Policy flags are not enforcement. Refuse to spawn until the actual host
  // proves every required isolation and resource-limit control.
  const [isolation, resources] = await Promise.all([
    probeIsolation(),
    probeResourceLimits(),
  ]);
  if (!isolation.isolationReady || !resources.resourceLimitsReady) {
    return rejected(startedAt, 'WORKER_SECURITY_GATES_NOT_PROVEN');
  }

  const env: NodeJS.ProcessEnv = { ...job.env };
  if (!env.PATH && process.env.PATH) env.PATH = process.env.PATH;
  const isTermux = Boolean(
    process.env.TERMUX_VERSION || process.env.PREFIX?.includes('com.termux'),
  );
  if (isTermux) {
    for (const key of ['LD_PRELOAD', 'LD_LIBRARY_PATH'] as const) {
      if (!env[key] && process.env[key]) env[key] = process.env[key];
    }
  }

  return new Promise((resolve) => {
    let child: ChildProcessByStdio<null, Readable, Readable>;
    try {
      const prlimit = findExecutableSync('prlimit');
      if (!prlimit) {
        resolve(rejected(startedAt, 'RESOURCE_LIMITS_NOT_ENFORCED'));
        return;
      }
      const executablePath = parsed.executable.includes('/')
        ? parsed.executable
        : findExecutableSync(parsed.executable);
      if (!executablePath) {
        resolve(rejected(startedAt, 'EXECUTABLE_NOT_FOUND'));
        return;
      }
      const limitedArgs = buildPrlimitArgs(
        {
          ...DEFAULT_RESOURCE_LIMITS,
          cpuSeconds: Math.max(1, Math.ceil(job.timeoutMs / 1000) + 2),
        },
        executablePath,
        parsed.args,
      );
      child = spawn(prlimit, limitedArgs, {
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
