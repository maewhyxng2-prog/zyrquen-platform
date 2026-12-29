import { spawn, type ChildProcessByStdio } from 'node:child_process';
import { mkdir, realpath } from 'node:fs/promises';
import path from 'node:path';
import type { Readable } from 'node:stream';
import type { NormalizedWorkerJob } from './workerPolicy.ts';
import { parseCommand } from './commandPolicy.ts';
export { ALLOWED_EXECUTABLES, parseCommand, type CommandParse } from './commandPolicy.ts';
import { buildPrlimitArgs, DEFAULT_RESOURCE_LIMITS, findExecutableSync, probeResourceLimits } from './resourceLimits.ts';
import { buildBubblewrapArgs, probeIsolation } from './workerIsolation.ts';

const KILL_GRACE_MS = 500;

export interface WorkerRunResult {
  status:
    | 'COMPLETED'
    | 'FAILED'
    | 'STOPPED'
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

export interface WorkerOutputChunk {
  stream: 'stdout' | 'stderr';
  text: string;
  bytes: number;
  timestamp: string;
}

export interface WorkerRunHooks {
  executionId?: string;
  ownerSubject?: string;
  sessionId?: string;
  workspaceProjectId?: string;
  onStart?: (info: { executionId: string; startedAt: string; pid: number | null }) => void;
  onChunk?: (chunk: WorkerOutputChunk) => void;
}

export type ActiveExecutionState =
  | 'QUEUED'
  | 'RUNNING'
  | 'STOPPING'
  | WorkerRunResult['status'];

export interface ActiveExecutionSnapshot {
  executionId: string;
  sessionId: string | null;
  workspaceProjectId: string | null;
  state: ActiveExecutionState;
  startedAt: string;
  endedAt: string | null;
  exitCode: number | null;
  signal: NodeJS.Signals | null;
  outputBytes: number;
  stopRequested: boolean;
}

interface ActiveExecutionRecord extends ActiveExecutionSnapshot {
  ownerSubject: string;
  stop: () => void;
  exitPromise: Promise<WorkerRunResult>;
}

const activeExecutions = new Map<string, ActiveExecutionRecord>();
const FINISHED_RETENTION_MS = 60_000;

function pruneFinishedExecutions() {
  const cutoff = Date.now() - FINISHED_RETENTION_MS;
  for (const [id, record] of activeExecutions) {
    if (record.endedAt && Date.parse(record.endedAt) < cutoff) {
      activeExecutions.delete(id);
    }
  }
}

export function getExecutionSnapshot(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
): { ok: true; execution: ActiveExecutionSnapshot } | { ok: false; code: 'NOT_FOUND' | 'FORBIDDEN' } {
  pruneFinishedExecutions();
  const record = activeExecutions.get(executionId);
  if (!record) return { ok: false, code: 'NOT_FOUND' };
  if (!isAdmin && record.ownerSubject !== requesterSubject) return { ok: false, code: 'FORBIDDEN' };
  return {
    ok: true,
    execution: {
      executionId: record.executionId,
      sessionId: record.sessionId,
      workspaceProjectId: record.workspaceProjectId,
      state: record.state,
      startedAt: record.startedAt,
      endedAt: record.endedAt,
      exitCode: record.exitCode,
      signal: record.signal,
      outputBytes: record.outputBytes,
      stopRequested: record.stopRequested,
    },
  };
}

export async function stopWorkerExecution(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
  waitMs = 2_000,
): Promise<
  | { ok: true; confirmed: boolean; execution: ActiveExecutionSnapshot }
  | { ok: false; code: 'NOT_FOUND' | 'FORBIDDEN' }
> {
  pruneFinishedExecutions();
  const record = activeExecutions.get(executionId);
  if (!record) return { ok: false, code: 'NOT_FOUND' };
  if (!isAdmin && record.ownerSubject !== requesterSubject) return { ok: false, code: 'FORBIDDEN' };

  if (record.endedAt) {
    return {
      ok: true,
      confirmed: true,
      execution: {
        executionId: record.executionId,
        sessionId: record.sessionId,
        workspaceProjectId: record.workspaceProjectId,
        state: record.state,
        startedAt: record.startedAt,
        endedAt: record.endedAt,
        exitCode: record.exitCode,
        signal: record.signal,
        outputBytes: record.outputBytes,
        stopRequested: record.stopRequested,
      },
    };
  }

  record.stopRequested = true;
  record.state = 'STOPPING';
  record.stop();

  const confirmed = await Promise.race([
    record.exitPromise.then(() => true),
    new Promise<boolean>((resolve) => {
      const timer = setTimeout(() => resolve(false), Math.max(200, waitMs));
      timer.unref?.();
    }),
  ]);

  return {
    ok: true,
    confirmed,
    execution: {
      executionId: record.executionId,
      sessionId: record.sessionId,
      workspaceProjectId: record.workspaceProjectId,
      state: record.state,
      startedAt: record.startedAt,
      endedAt: record.endedAt,
      exitCode: record.exitCode,
      signal: record.signal,
      outputBytes: record.outputBytes,
      stopRequested: record.stopRequested,
    },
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

/**
 * cwd ของโปรเจกต์ (projects/{id}[/folder]) อาจยังไม่มีบนดิสก์ สร้างให้ใต้ workspace root
 * แต่ต้องพิสูจน์ก่อนสร้างว่า ancestor ที่มีอยู่จริงไม่ชี้ออกนอก root ผ่าน symlink
 */
export async function ensureWorkspaceCwd(
  workspaceRoot: string,
  cwd: string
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

export async function runWorkerJob(
  job: NormalizedWorkerJob,
  hooks: WorkerRunHooks = {},
): Promise<WorkerRunResult> {
  const startedAt = Date.now();
  const startedAtIso = new Date(startedAt).toISOString();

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

  const cwdReady = await ensureWorkspaceCwd(job.workspaceRoot, job.cwd);
  if (!cwdReady.ok) return rejected(startedAt, cwdReady.reason);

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
      const bubblewrap = isolation.executables.bubblewrap;
      if (isolation.backend !== 'bubblewrap' || !bubblewrap) {
        resolve(rejected(startedAt, 'WORKER_SECURITY_GATES_NOT_PROVEN'));
        return;
      }
      const sandboxArgs = buildBubblewrapArgs({
        workspaceRoot: job.workspaceRoot,
        cwd: job.cwd,
        env: job.env,
        executable: executablePath,
        args: parsed.args,
      });
      const limitedArgs = buildPrlimitArgs(
        {
          ...DEFAULT_RESOURCE_LIMITS,
          cpuSeconds: Math.max(1, Math.ceil(job.timeoutMs / 1000) + 2),
        },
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
    let stopRequested = false;
    let settled = false;
    let killTimer: ReturnType<typeof setTimeout> | undefined;
    let resolveExit!: (result: WorkerRunResult) => void;
    const exitPromise = new Promise<WorkerRunResult>((res) => {
      resolveExit = res;
    });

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

    const executionId = hooks.executionId;
    let registryRecord: ActiveExecutionRecord | null = null;
    if (executionId && hooks.ownerSubject) {
      pruneFinishedExecutions();
      registryRecord = {
        executionId,
        sessionId: hooks.sessionId ?? null,
        workspaceProjectId: hooks.workspaceProjectId ?? null,
        ownerSubject: hooks.ownerSubject,
        state: 'RUNNING',
        startedAt: startedAtIso,
        endedAt: null,
        exitCode: null,
        signal: null,
        outputBytes: 0,
        stopRequested: false,
        stop: () => {
          stopRequested = true;
          terminate();
        },
        exitPromise,
      };
      activeExecutions.set(executionId, registryRecord);
    }

    hooks.onStart?.({
      executionId: executionId ?? '',
      startedAt: startedAtIso,
      pid: child.pid ?? null,
    });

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
      const result: WorkerRunResult = {
        status,
        exitCode,
        signal,
        stdout: Buffer.concat(stdoutChunks).toString('utf8'),
        stderr: Buffer.concat(stderrChunks).toString('utf8'),
        outputBytes,
        truncated,
        durationMs: Date.now() - startedAt,
        ...(reason ? { reason } : {}),
      };
      if (registryRecord) {
        registryRecord.state = status;
        registryRecord.endedAt = new Date().toISOString();
        registryRecord.exitCode = exitCode;
        registryRecord.signal = signal;
        registryRecord.outputBytes = outputBytes;
      }
      resolveExit(result);
      resolve(result);
    };

    const append = (stream: 'stdout' | 'stderr', target: Buffer[], chunk: Buffer) => {
      if (overflow) {
        truncated = true;
        return;
      }
      const remaining = job.maxOutputBytes - outputBytes;
      if (chunk.length > remaining) {
        if (remaining > 0) {
          const slice = chunk.subarray(0, remaining);
          target.push(slice);
          hooks.onChunk?.({
            stream,
            text: slice.toString('utf8'),
            bytes: slice.length,
            timestamp: new Date().toISOString(),
          });
        }
        outputBytes = job.maxOutputBytes;
        if (registryRecord) registryRecord.outputBytes = outputBytes;
        truncated = true;
        overflow = true;
        terminate();
        return;
      }
      target.push(chunk);
      outputBytes += chunk.length;
      if (registryRecord) registryRecord.outputBytes = outputBytes;
      hooks.onChunk?.({
        stream,
        text: chunk.toString('utf8'),
        bytes: chunk.length,
        timestamp: new Date().toISOString(),
      });
    };

    child.stdout.on('data', (chunk: Buffer) => append('stdout', stdoutChunks, chunk));
    child.stderr.on('data', (chunk: Buffer) => append('stderr', stderrChunks, chunk));

    child.on('error', (error) => {
      finish('SPAWN_ERROR', null, null, error.message);
    });

    child.on('close', (code, signal) => {
      const status = overflow
        ? 'OUTPUT_LIMIT_EXCEEDED'
        : stopRequested || registryRecord?.stopRequested
          ? 'STOPPED'
          : timedOut
            ? 'TIMED_OUT'
            : code === 0
              ? 'COMPLETED'
              : 'FAILED';
      finish(status, code, signal);
    });
  });
}
