import { spawn, type ChildProcessByStdio } from 'node:child_process';
import { mkdir, realpath } from 'node:fs/promises';
import path from 'node:path';
import type { Readable } from 'node:stream';
import { StringDecoder } from 'node:string_decoder';
import type { NormalizedWorkerJob } from './workerPolicy.ts';
import { parseCommand } from './commandPolicy.ts';
export { ALLOWED_EXECUTABLES, parseCommand, type CommandParse } from './commandPolicy.ts';
import { buildPrlimitArgs, DEFAULT_RESOURCE_LIMITS, findExecutableSync, probeResourceLimits } from './resourceLimits.ts';
import { buildBubblewrapArgs, probeIsolation } from './workerIsolation.ts';
import { activeProcessCount, cancelProcess, PROCESS_CONCURRENCY_LIMITS, registerProcess, unregisterProcess } from './processRegistry.ts';

const KILL_GRACE_MS = 500;
const SECURITY_READINESS_CACHE_MS = 5_000;
const NEGATIVE_SECURITY_READINESS_CACHE_MS = 2_000;
const EXECUTION_RECORD_TTL_MS = 10 * 60 * 1_000;

type SecurityReadiness = Awaited<ReturnType<typeof probeIsolation>> & {
  resourceLimitsReady: boolean;
};
let securityReadinessCache: { value: SecurityReadiness; expiresAt: number } | null = null;
let securityReadinessInFlight: Promise<SecurityReadiness> | null = null;
let readinessCacheHits = 0;
let readinessCacheMisses = 0;

async function getSecurityReadiness(): Promise<SecurityReadiness> {
  const now = Date.now();
  if (securityReadinessCache && securityReadinessCache.expiresAt > now) {
    readinessCacheHits += 1;
    return securityReadinessCache.value;
  }
  if (securityReadinessInFlight) {
    readinessCacheHits += 1;
    return securityReadinessInFlight;
  }
  readinessCacheMisses += 1;
  securityReadinessInFlight = Promise.all([probeIsolation(), probeResourceLimits()]).then(([isolation, resources]) => {
    const value = { ...isolation, resourceLimitsReady: resources.resourceLimitsReady };
    const ttlMs = value.isolationReady && value.resourceLimitsReady
      ? SECURITY_READINESS_CACHE_MS
      : NEGATIVE_SECURITY_READINESS_CACHE_MS;
    securityReadinessCache = { value, expiresAt: Date.now() + ttlMs };
    return value;
  }).finally(() => {
    securityReadinessInFlight = null;
  });
  return securityReadinessInFlight;
}

export function clearWorkerSecurityReadinessCacheForTests(): void {
  securityReadinessCache = null;
  securityReadinessInFlight = null;
  readinessCacheHits = 0;
  readinessCacheMisses = 0;
}

export interface WorkerRunResult {
  status:
    | 'COMPLETED'
    | 'FAILED'
    | 'TIMED_OUT'
    | 'CANCELLED'
    | 'STOPPED'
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

export interface ExecutionSnapshot {
  executionId: string;
  ownerSubject: string;
  sessionId?: string;
  workspaceProjectId?: string;
  state: 'RUNNING' | 'STOPPING' | WorkerRunResult['status'];
  startedAt: string;
  endedAt?: string;
  exitCode?: number | null;
  outputBytes: number;
}

const executionRecords = new Map<string, { record: ExecutionSnapshot; done: Promise<void>; resolveDone: () => void; endedAtMs?: number }>();
const MAX_EXECUTION_RECORDS = 500;

export function pruneExecutionRecords(nowMs = Date.now()): number {
  let removed = 0;
  for (const [id, entry] of executionRecords) {
    if (entry.endedAtMs !== undefined && nowMs - entry.endedAtMs > EXECUTION_RECORD_TTL_MS) {
      executionRecords.delete(id);
      removed += 1;
    }
  }
  if (executionRecords.size > MAX_EXECUTION_RECORDS) {
    for (const [id, entry] of executionRecords) {
      if (entry.endedAtMs !== undefined) {
        executionRecords.delete(id);
        removed += 1;
        if (executionRecords.size <= MAX_EXECUTION_RECORDS) break;
      }
    }
  }
  return removed;
}

export function getWorkerRuntimeMetrics() {
  return {
    activeProcesses: activeProcessCount(),
    storedExecutionRecords: executionRecords.size,
    maxExecutionRecords: MAX_EXECUTION_RECORDS,
    recordTtlMs: EXECUTION_RECORD_TTL_MS,
    concurrencyLimits: PROCESS_CONCURRENCY_LIMITS,
    readinessCache: {
      hits: readinessCacheHits,
      misses: readinessCacheMisses,
      warm: Boolean(securityReadinessCache && securityReadinessCache.expiresAt > Date.now()),
      ready: Boolean(
        securityReadinessCache &&
        securityReadinessCache.expiresAt > Date.now() &&
        securityReadinessCache.value.isolationReady &&
        securityReadinessCache.value.resourceLimitsReady
      ),
    },
  };
}

function recordExecutionStart(context: WorkerExecutionContext, startedAtIso: string) {
  pruneExecutionRecords();
  let resolveDone!: () => void;
  const done = new Promise<void>((resolve) => {
    resolveDone = resolve;
  });
  executionRecords.set(context.executionId, {
    record: {
      executionId: context.executionId,
      ownerSubject: context.ownerSubject,
      ...(context.sessionId ? { sessionId: context.sessionId } : {}),
      ...(context.workspaceProjectId ? { workspaceProjectId: context.workspaceProjectId } : {}),
      state: 'RUNNING',
      startedAt: startedAtIso,
      outputBytes: 0,
    },
    done,
    resolveDone,
  });
}

export function getExecutionSnapshot(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
): { ok: true; execution: ExecutionSnapshot } | { ok: false; code: 'NOT_FOUND' | 'FORBIDDEN' } {
  const entry = executionRecords.get(executionId);
  if (!entry) return { ok: false, code: 'NOT_FOUND' };
  if (!isAdmin && entry.record.ownerSubject !== requesterSubject) return { ok: false, code: 'FORBIDDEN' };
  return { ok: true, execution: { ...entry.record } };
}

export async function stopWorkerExecution(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
  waitMs = 2_000,
): Promise<
  | { ok: true; confirmed: boolean; execution: ExecutionSnapshot }
  | { ok: false; code: 'NOT_FOUND' | 'FORBIDDEN' }
> {
  const entry = executionRecords.get(executionId);
  if (!entry) {
    const cancelRes = cancelProcess(executionId, requesterSubject, isAdmin);
    if (cancelRes === 'FORBIDDEN') return { ok: false, code: 'FORBIDDEN' };
    return { ok: false, code: 'NOT_FOUND' };
  }
  if (!isAdmin && entry.record.ownerSubject !== requesterSubject) return { ok: false, code: 'FORBIDDEN' };
  if (entry.record.endedAt) {
    return { ok: true, confirmed: true, execution: { ...entry.record } };
  }
  const cancelRes = cancelProcess(executionId, requesterSubject, isAdmin);
  if (cancelRes === 'CANCELLATION_REQUESTED' || cancelRes === 'ALREADY_STOPPING') {
    entry.record.state = 'STOPPING';
  }
  await Promise.race([
    entry.done,
    new Promise<void>((resolve) => {
      const t = setTimeout(resolve, waitMs);
      t.unref?.();
    }),
  ]);
  return {
    ok: true,
    confirmed: Boolean(entry.record.endedAt),
    execution: { ...entry.record },
  };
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
  sessionId?: string;
  workspaceProjectId?: string;
  isCancellationRequested?: () => Promise<boolean>;
  onStart?: (info: { executionId: string; startedAt: string }) => void;
  onChunk?: (chunk: { stream: 'stdout' | 'stderr'; text: string; bytes: number; timestamp: string }) => void;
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
    const stdoutDecoder = new StringDecoder('utf8');
    const stderrDecoder = new StringDecoder('utf8');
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
      const startedAtIso = new Date(startedAt).toISOString();
      try {
        registerProcess(
          context.executionId,
          context.ownerSubject,
          () => { cancelled = true; terminate(); },
          context.workspaceProjectId ?? null,
        );
        recordExecutionStart(context, startedAtIso);
        context.onStart?.({ executionId: context.executionId, startedAt: startedAtIso });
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

    const flushDecoder = (stream: 'stdout' | 'stderr', decoder: StringDecoder) => {
      const tail = decoder.end();
      if (tail) {
        context?.onChunk?.({
          stream,
          text: tail,
          bytes: Buffer.byteLength(tail, 'utf8'),
          timestamp: new Date().toISOString(),
        });
      }
    };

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
      flushDecoder('stdout', stdoutDecoder);
      flushDecoder('stderr', stderrDecoder);
      const finalStatus = cancelled ? 'CANCELLED' : status;
      if (context) {
        unregisterProcess(context.executionId);
        const rec = executionRecords.get(context.executionId);
        if (rec) {
          const nowMs = Date.now();
          rec.record.state = finalStatus;
          rec.record.exitCode = exitCode;
          rec.record.outputBytes = outputBytes;
          rec.record.endedAt = new Date(nowMs).toISOString();
          rec.endedAtMs = nowMs;
          rec.resolveDone();
        }
      }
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

    const emitDecodedChunk = (stream: 'stdout' | 'stderr', decoder: StringDecoder, chunk: Buffer) => {
      const text = decoder.write(chunk);
      if (text) {
        context?.onChunk?.({
          stream,
          text,
          bytes: chunk.length,
          timestamp: new Date().toISOString(),
        });
      }
    };

    const append = (stream: 'stdout' | 'stderr', target: Buffer[], decoder: StringDecoder, chunk: Buffer) => {
      if (overflow) { truncated = true; return; }
      const remaining = job.maxOutputBytes - outputBytes;
      if (chunk.length > remaining) {
        if (remaining > 0) {
          const bounded = chunk.subarray(0, remaining);
          target.push(bounded);
          context?.onOutputChunk?.(stream, bounded);
          emitDecodedChunk(stream, decoder, bounded);
        }
        outputBytes = job.maxOutputBytes;
        truncated = true;
        overflow = true;
        terminate();
        return;
      }
      target.push(chunk);
      outputBytes += chunk.length;
      if (context) {
        const rec = executionRecords.get(context.executionId);
        if (rec) rec.record.outputBytes = outputBytes;
      }
      context?.onOutputChunk?.(stream, chunk);
      emitDecodedChunk(stream, decoder, chunk);
    };

    child.stdout.on('data', (chunk: Buffer) => append('stdout', stdoutChunks, stdoutDecoder, chunk));
    child.stderr.on('data', (chunk: Buffer) => append('stderr', stderrChunks, stderrDecoder, chunk));
    child.on('error', (error) => finish('SPAWN_ERROR', null, null, error.message));
    child.on('close', (code, signal) => {
      const status = overflow ? 'OUTPUT_LIMIT_EXCEEDED' : timedOut ? 'TIMED_OUT' : code === 0 ? 'COMPLETED' : 'FAILED';
      finish(status, code, signal);
    });
  });
}
