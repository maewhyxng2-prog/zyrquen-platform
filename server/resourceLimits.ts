import { execFile } from 'node:child_process';
import { accessSync, constants } from 'node:fs';
import { join } from 'node:path';

export function findExecutableSync(name: string): string | null {
  const candidates = name.includes('/')
    ? [name]
    : (process.env.PATH ?? '').split(':').filter(Boolean).map((dir) => join(dir, name));
  for (const candidate of candidates) {
    try {
      accessSync(candidate, constants.X_OK);
      return candidate;
    } catch {
      // Keep searching PATH.
    }
  }
  return null;
}

export interface ResourceLimitPolicy {
  cpuSeconds: number;
  memoryBytes: number;
  fileSizeBytes: number;
  openFiles: number;
  processes: number;
}

export const DEFAULT_RESOURCE_LIMITS: ResourceLimitPolicy = {
  cpuSeconds: 32,
  memoryBytes: 3 * 1024 * 1024 * 1024,
  fileSizeBytes: 256 * 1024 * 1024,
  openFiles: 1024,
  processes: 1024,
};

export interface ResourceLimitProven {
  cpu: boolean;
  memory: boolean;
  fileSize: boolean;
  openFiles: boolean;
  processes: boolean;
}

export interface ResourceLimitProbe {
  prlimit: string | null;
  proven: ResourceLimitProven;
}

export function isAndroidRuntime(
  platform: string = process.platform,
  env: NodeJS.ProcessEnv = process.env,
): boolean {
  return platform === 'android'
    || Boolean(env.TERMUX_VERSION)
    || (env.PREFIX ?? '').includes('com.termux');
}

export function buildPrlimitArgs(
  policy: ResourceLimitPolicy,
  executable: string,
  args: string[],
): string[] {
  return [
    `--cpu=${policy.cpuSeconds}`,
    isAndroidRuntime() ? `--data=${policy.memoryBytes}` : `--as=${policy.memoryBytes}`,
    `--fsize=${policy.fileSizeBytes}`,
    `--nofile=${policy.openFiles}`,
    `--nproc=${policy.processes}`,
    '--',
    executable,
    ...args,
  ];
}

export function evaluateResourceLimits(probe: ResourceLimitProbe) {
  const blockers: string[] = [];
  if (!probe.prlimit) blockers.push('RESOURCE_LIMIT_BACKEND_NOT_FOUND');
  if (!probe.proven.cpu) blockers.push('CPU_LIMIT_NOT_PROVEN');
  if (!probe.proven.memory) blockers.push('MEMORY_LIMIT_NOT_PROVEN');
  if (!probe.proven.fileSize) blockers.push('FILE_SIZE_LIMIT_NOT_PROVEN');
  if (!probe.proven.openFiles) blockers.push('OPEN_FILES_LIMIT_NOT_PROVEN');
  if (!probe.proven.processes) blockers.push('PROCESS_LIMIT_NOT_PROVEN');

  return {
    resourceLimitsReady: blockers.length === 0,
    backend: probe.prlimit ? ('prlimit' as const) : ('none' as const),
    limits: DEFAULT_RESOURCE_LIMITS,
    proven: probe.proven,
    executables: { prlimit: probe.prlimit },
    platform: process.platform,
    arch: process.arch,
    blockers,
  };
}

function runProbe(prlimit: string, flag: string, executable: string, args: string[]): Promise<boolean> {
  return new Promise((resolve) => {
    execFile(prlimit, [flag, '--', executable, ...args], { timeout: 2000, maxBuffer: 64 * 1024 }, (error) => {
      resolve(!error);
    });
  });
}

export function didProcessFailForResourceLimit(
  error: { code?: string | number | null; signal?: string | null } | null,
): boolean {
  if (!error) return false;
  // A numeric exit code or terminating signal proves the child ran and failed.
  // Spawn errors (ENOENT), timeouts (ETIMEDOUT), and other string error codes do not.
  return (typeof error.code === 'number' && error.code !== 0) || Boolean(error.signal);
}

function runProbeExpectFailure(
  prlimit: string,
  flag: string,
  executable: string,
  args: string[],
): Promise<boolean> {
  return new Promise((resolve) => {
    execFile(prlimit, [flag, '--', executable, ...args], { timeout: 5000, maxBuffer: 64 * 1024 }, (error) => {
      resolve(didProcessFailForResourceLimit(error));
    });
  });
}

export async function probeResourceLimits() {
  const prlimit = findExecutableSync('prlimit');
  const truePath = findExecutableSync('true');
  const executable = truePath ?? process.execPath;
  const args = truePath ? [] : ['--version'];
  const limits = DEFAULT_RESOURCE_LIMITS;

  const proven: ResourceLimitProven = prlimit
    ? {
        cpu: await runProbe(prlimit, `--cpu=${limits.cpuSeconds}`, executable, args),
        memory: isAndroidRuntime()
          ? (await runProbe(prlimit, `--data=${limits.memoryBytes}`, process.execPath, ['--version']))
            && (await runProbeExpectFailure(
              prlimit,
              '--data=268435456',
              process.execPath,
              ['-e', 'Buffer.alloc(400 * 1024 * 1024, 1)'],
            ))
          : await runProbe(prlimit, `--as=${limits.memoryBytes}`, executable, args),
        fileSize: await runProbe(prlimit, `--fsize=${limits.fileSizeBytes}`, executable, args),
        openFiles: await runProbe(prlimit, `--nofile=${limits.openFiles}`, executable, args),
        processes: await runProbe(prlimit, `--nproc=${limits.processes}`, executable, args),
      }
    : { cpu: false, memory: false, fileSize: false, openFiles: false, processes: false };

  return evaluateResourceLimits({ prlimit, proven });
}
