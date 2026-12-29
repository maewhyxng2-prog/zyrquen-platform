import { spawn, type ChildProcessByStdio } from 'node:child_process';
import { mkdir, realpath } from 'node:fs/promises';
import path from 'node:path';
import type { Readable } from 'node:stream';
import type { NormalizedWorkerJob } from './workerPolicy.ts';
import { parseCommand } from './commandPolicy.ts';
export { ALLOWED_EXECUTABLES, parseCommand, type CommandParse } from './commandPolicy.ts';
import { buildPrlimitArgs, DEFAULT_RESOURCE_LIMITS, findExecutableSync, probeResourceLimits } from './resourceLimits.ts';
import { buildBubblewrapArgs, probeIsolation } from './workerIsolation.ts';
import { registerProcess, unregisterProcess } from './processRegistry.ts';

const KILL_GRACE_MS = 500;
const SECURITY_READINESS_CACHE_MS = 5_000;

type SecurityReadiness = Awaited<ReturnType<typeof probeIsolation>> & {
  resourceLimitsReady: boolean;
};
let securityReadinessCache: { value: SecurityReadiness; expiresAt: number } | null = null;
let securityReadinessInFlight: Promise<SecurityReadiness> | null = null;

async function getSecurityReadiness(): Promise<SecurityReadiness> {
  const now = Date.now();
  if (securityReadinessCache && securityReadinessCache.expiresAt > now) return securityReadinessCache.value;
  if (securityReadinessInFlight) return securityReadinessInFlight;
  securityReadinessInFlight = Promise.all([probeIsolation(), probeResourceLimits()]).then(([isolation, resources]) => {
    const value = { ...isolation, resourceLimitsReady: resources.resourceLimitsReady };
    if (value.isolationReady && value.resourceLimitsReady) {
      securityReadinessCache = { value, expiresAt: Date.now() + SECURITY_READINESS_CACHE_MS };
    }
    return value;
  }).finally(() => {
    securityReadinessInFlight = null;
  });
  return securityReadinessInFlight;
}

export function clearWorkerSecurityReadinessCacheForTests(): void {
  securityReadinessCache = null;
  securityReadinessInFlight = null;
}

export interface WorkerRunResult {
  status:
    | 'COMPLETED'
    | 'FAILED'
    | 'TIMED_OUT'
    | 'CANCELLED'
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

function isInsideRoot(rootReal: string, targetReal: string): boolean {
  const relative = path.relative(rootReal, targetReal);
  return relative === '' || (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative));
}

/** Ensure a workspace cwd exists without following a symlink outside the workspace root. */
export async function ensureWorkspaceCwd(
  workspaceRoot: string,
  cwd: string,
): Promise<{ ok: true } | { ok: false; reason: string }> {
  try {
    const rootReal = await realpath(workspaceRoot);
    let ancestor = cwd;
    let ancestorReal: string;
    for (;;) {
      try {
        ancestorReal = await realpath(ancestor);
        break;
      } catch {
        const parent = path.dirname(ancestor);
        if (parent === ancestor) return { ok: false, reason: 'WORKSPACE_CWD_UNAVAILABLE' };
        ancestor = parent;
      }
    }
    if (!isInsideRoot(rootReal, ancestorReal)) return { ok: false, reason: 'CWD_OUTSIDE_WORKSPACE' };
    await mkdir(cwd, { recursive: true });
    const cwdReal = await realpath(cwd);
    if (!isInsideRoot(rootReal, cwdReal)) return { ok: false, reason: 'CWD_OUTSIDE_WORKSPACE' };
    return { ok: true };
  } catch {
    return { ok: false, reason: 'WORKSPACE_CWD_UNAVAILABLE' };
  }
}

export interface WorkerExecutionContext {
  executionId: string;
  ownerSubject: string;
  isCancellationRequested?: () => Promise<boolean>;
  onOutputChunk?: (stream: 'stdout' | 'stderr', chunk: Buffer) => void;
  onFinished?: (status: WorkerRunResult['status']) => Promise<void> | void;
}

export async function runWorkerJob(
  job: NormalizedWorkerJob,
  context?: WorkerExecutionContext,
): Promise<WorkerRunResult> {
  const startedAt = Date.now();

  if (job.shell !== false || job.network !== 'disabled') return rejected(startedAt, 'WORKER_POLICY_MISMATCH');
  const parsed = parseCommand(job.command);
  if (!parsed.valid) return rejected(startedAt, parsed.reason);

  const readiness = await getSecurityReadiness();
  if (!readiness.isolationReady || !readiness.resourceLimitsReady) {
    return rejected(startedAt, 'WORKER_SECURITY_GATES_NOT_PROVEN');
  }
  const cwdReady = await ensureWorkspaceCwd(job.workspaceRoot, job.cwd);
  if (!cwdReady.ok) return rejected(startedAt, cwdReady.reason);

  return new Promise((resolve) => {
    let child: ChildProcessByStdio<null, Readable, Readable>;
    try {
      const prlimit = findExecutableSync('prlimit');
      if (!prlimit) return resolve(rejected(startedAt, 'RESOURCE_LIMITS_NOT_ENFORCED'));
      const executablePath = parsed.executable.includes('/') ? parsed.executable : findExecutableSync(parsed.executable);
      if (!executablePath) return resolve(rejected(startedAt, 'EXECUTABLE_NOT_FOUND'));
      const bubblewrap = readiness.executables.bubblewrap;
      if (readiness.backend !== 'bubblewrap' || !bubblewrap) {
        return resolve(rejected(startedAt, 'WORKER_SECURITY_GATES_NOT_PROVEN'));
      }
      const sandboxArgs = buildBubblewrapArgs({
        workspaceRoot: job.workspaceRoot,
        cwd: job.cwd,
        env: job.env,
        executable: executablePath,
        args: parsed.args,
      });
      const limitedArgs = buildPrlimitArgs(
        { ...DEFAULT_RESOURCE_LIMITS, cpuSeconds: Math.max(1, Math.ceil(job.timeoutMs / 1000) + 2) },
        bubblewrap,
        sandboxArgs,
      );
      child = spawn(prlimit, limitedArgs, {
        cwd: job.workspaceRoot,
        env: { PATH: process.env.PATH ?? '' },
        shell: false,
        detached: true,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe'],
      });
    } catch (error) {
      return resolve({
        status: 'SPAWN_ERROR', exitCode: null, signal: null, stdout: '', stderr: '', outputBytes: 0,
        truncated: false, durationMs: Date.now() - startedAt,
        reason: error instanceof Error ? error.message : 'SPAWN_FAILED',
      });
    }

    const stdoutChunks: Buffer[] = [];
    const stderrChunks: Buffer[] = [];
    let outputBytes = 0;
    let truncated = false;
    let overflow = false;
    let timedOut = false;
    let cancelled = false;
    let settled = false;
    let killTimer: ReturnType<typeof setTimeout> | undefined;
    let cancellationPoll: ReturnType<typeof setInterval> | undefined;

    const killGroup = (signal: NodeJS.Signals) => {
      if (child.pid) {
        try { process.kill(-child.pid, signal); return; } catch { /* fall through */ }
      }
      try { child.kill(signal); } catch { /* process already exited */ }
    };
    const terminate = () => {
      killGroup('SIGTERM');
      if (!killTimer) {
        killTimer = setTimeout(() => killGroup('SIGKILL'), KILL_GRACE_MS);
        killTimer.unref?.();
      }
    };

    if (context) {
      try {
        registerProcess(context.executionId, context.ownerSubject, () => { cancelled = true; terminate(); });
      } catch (error) {
        terminate();
        return resolve(rejected(startedAt, error instanceof Error ? error.message : 'EXECUTION_ALREADY_RUNNING'));
      }
    }

    const timeoutTimer = setTimeout(() => { timedOut = true; terminate(); }, job.timeoutMs);
    if (context?.isCancellationRequested) {
      cancellationPoll = setInterval(() => {
        void context.isCancellationRequested!().then((requested) => {
          if (requested && !settled) {
            cancelled = true;
            terminate();
          }
        }).catch(() => undefined);
      }, 250);
      cancellationPoll.unref?.();
    }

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
      if (cancellationPoll) clearInterval(cancellationPoll);
      if (context) unregisterProcess(context.executionId);
      const finalStatus = cancelled ? 'CANCELLED' : status;
      void Promise.resolve(context?.onFinished?.(finalStatus)).catch(() => undefined);
      resolve({
        status: finalStatus,
        exitCode,
        signal,
        stdout: Buffer.concat(stdoutChunks).toString('utf8'),
        stderr: Buffer.concat(stderrChunks).toString('utf8'),
        outputBytes, truncated, durationMs: Date.now() - startedAt,
        ...(reason ? { reason } : {}),
      });
    };

    const append = (stream: 'stdout' | 'stderr', target: Buffer[], chunk: Buffer) => {
      if (overflow) { truncated = true; return; }
      const remaining = job.maxOutputBytes - outputBytes;
      if (chunk.length > remaining) {
        if (remaining > 0) {
          const bounded = chunk.subarray(0, remaining);
          target.push(bounded);
          context?.onOutputChunk?.(stream, bounded);
        }
        outputBytes = job.maxOutputBytes;
        truncated = true;
        overflow = true;
        terminate();
        return;
      }
      target.push(chunk);
      outputBytes += chunk.length;
      context?.onOutputChunk?.(stream, chunk);
    };

    child.stdout.on('data', (chunk: Buffer) => append('stdout', stdoutChunks, chunk));
    child.stderr.on('data', (chunk: Buffer) => append('stderr', stderrChunks, chunk));
    child.on('error', (error) => finish('SPAWN_ERROR', null, null, error.message));
    child.on('close', (code, signal) => {
      const status = overflow ? 'OUTPUT_LIMIT_EXCEEDED' : timedOut ? 'TIMED_OUT' : code === 0 ? 'COMPLETED' : 'FAILED';
      finish(status, code, signal);
    });
  });
}
