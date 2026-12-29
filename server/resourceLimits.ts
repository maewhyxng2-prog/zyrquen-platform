import { execFile } from 'node:child_process';
import { accessSync, constants } from 'node:fs';
import { mkdtemp, rm, stat } from 'node:fs/promises';
import { tmpdir } from 'node:os';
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

export function didProcessFailForResourceLimit(
  error: { code?: string | number | null; signal?: string | null } | null,
): boolean {
  if (!error) return false;
  // A numeric exit code or terminating signal proves the child ran and failed.
  // Spawn errors (ENOENT), timeouts (ETIMEDOUT), and other string error codes do not.
  return (typeof error.code === 'number' && error.code !== 0) || Boolean(error.signal);
}

export interface LimitedRunResult {
  ok: boolean;
  code: number | null;
  signal: string | null;
  stdout: string;
  stderr: string;
  durationMs: number;
}

// A limit counts as proven only when the stress process demonstrably started
// (START marker), never finished (no DONE marker), and failed with the exact
// resource-exhaustion evidence for that limit. Any other failure is unproven.
export function isStressFailureProven(
  result: LimitedRunResult,
  evidence: RegExp,
): boolean {
  return !result.ok
    && result.stdout.includes('START')
    && !result.stdout.includes('DONE')
    && evidence.test(`${result.signal ?? ''}\n${result.stderr}`);
}

const PROBE_SCRIPTS = {
  cpu: [
    "print('START', flush=True)",
    'while True:',
    '    pass',
  ].join('\n'),
  memory: [
    "print('START', flush=True)",
    'chunks = []',
    'for _ in range(64):',
    '    chunk = bytearray(16 * 1024 * 1024)',
    '    for i in range(0, len(chunk), 4096):',
    '        chunk[i] = 1',
    '    chunks.append(chunk)',
    "print('DONE', flush=True)",
  ].join('\n'),
  fileSize: [
    'import sys',
    "print('START', flush=True)",
    "data = b'x' * 65536",
    "with open(sys.argv[1], 'wb') as handle:",
    '    for _ in range(64):',
    '        handle.write(data)',
    '        handle.flush()',
    "print('DONE', flush=True)",
  ].join('\n'),
  openFiles: [
    "print('START', flush=True)",
    'files = []',
    'for _ in range(500):',
    "    files.append(open('/dev/null', 'rb'))",
    "print('DONE', flush=True)",
  ].join('\n'),
  processes: [
    'import os, signal, time',
    "print('START', flush=True)",
    'children = []',
    'try:',
    '    for _ in range(64):',
    '        pid = os.fork()',
    '        if pid == 0:',
    '            time.sleep(2)',
    '            os._exit(0)',
    '        children.append(pid)',
    "    print('DONE', flush=True)",
    'finally:',
    '    for pid in children:',
    '        try:',
    '            os.kill(pid, signal.SIGKILL)',
    '        except ProcessLookupError:',
    '            pass',
    '    for pid in children:',
    '        try:',
    '            os.waitpid(pid, 0)',
    '        except ChildProcessError:',
    '            pass',
  ].join('\n'),
};

function runLimited(
  prlimit: string,
  policy: ResourceLimitPolicy,
  executable: string,
  args: string[],
): Promise<LimitedRunResult> {
  return new Promise((resolve) => {
    const started = Date.now();
    execFile(
      prlimit,
      buildPrlimitArgs(policy, executable, args),
      { timeout: 8_000, maxBuffer: 65_536, env: { PATH: process.env.PATH ?? '' } },
      (error, stdout, stderr) => {
        resolve({
          ok: !error,
          code: typeof error?.code === 'number' ? error.code : null,
          signal: error?.signal ?? null,
          stdout: String(stdout),
          stderr: String(stderr),
          durationMs: Date.now() - started,
        });
      },
    );
  });
}

async function probeResourceLimitsUncached() {
  const prlimit = findExecutableSync('prlimit');
  const python3 = findExecutableSync('python3');
  const proven: ResourceLimitProven = {
    cpu: false,
    memory: false,
    fileSize: false,
    openFiles: false,
    processes: false,
  };
  const uid = typeof process.getuid === 'function' ? process.getuid() : null;
  // Root bypasses RLIMIT_NPROC and Android/Termux cannot enforce these limits
  // the same way, so stress results there would not prove enforcement.
  if (
    !prlimit
    || !python3
    || process.platform !== 'linux'
    || isAndroidRuntime()
    || uid === null
    || uid === 0
  ) {
    return evaluateResourceLimits({ prlimit, proven });
  }

  // Probe with small limits through the same buildPrlimitArgs path the Worker
  // uses for DEFAULT_RESOURCE_LIMITS, so enforcement of the mechanism is what
  // gets proven, bounded to about a second of CPU and a few hundred MB.
  const base: ResourceLimitPolicy = {
    cpuSeconds: 10,
    memoryBytes: 2 * 1024 * 1024 * 1024,
    fileSizeBytes: 64 * 1024 * 1024,
    openFiles: 1024,
    processes: 1024,
  };
  let tempDir: string | null = null;
  try {
    tempDir = await mkdtemp(join(tmpdir(), 'zyrquen-resource-probe-'));
    const filePath = join(tempDir, 'fsize.bin');
    const [cpu, memory, fileSize, openFiles, processes] = await Promise.all([
      runLimited(prlimit, { ...base, cpuSeconds: 1 }, python3, ['-c', PROBE_SCRIPTS.cpu]),
      runLimited(
        prlimit,
        { ...base, memoryBytes: 256 * 1024 * 1024 },
        python3,
        ['-c', PROBE_SCRIPTS.memory],
      ),
      runLimited(
        prlimit,
        { ...base, fileSizeBytes: 1024 * 1024 },
        python3,
        ['-c', PROBE_SCRIPTS.fileSize, filePath],
      ),
      runLimited(prlimit, { ...base, openFiles: 64 }, python3, ['-c', PROBE_SCRIPTS.openFiles]),
      runLimited(prlimit, { ...base, processes: 1 }, python3, ['-c', PROBE_SCRIPTS.processes]),
    ]);
    const fileBytesOnDisk = await stat(filePath)
      .then((info) => info.size)
      .catch(() => Number.POSITIVE_INFINITY);

    proven.cpu = isStressFailureProven(cpu, /SIGXCPU/)
      || (!cpu.ok
        && cpu.stdout.includes('START')
        && !cpu.stdout.includes('DONE')
        && cpu.durationMs >= 900
        && Boolean(cpu.signal));
    proven.memory = isStressFailureProven(memory, /MemoryError|Cannot allocate memory/);
    proven.fileSize = isStressFailureProven(fileSize, /SIGXFSZ|File too large|Errno 27/)
      && fileBytesOnDisk <= 1024 * 1024 + 65_536;
    proven.openFiles = isStressFailureProven(openFiles, /Too many open files|Errno 24/);
    proven.processes = isStressFailureProven(
      processes,
      /BlockingIOError|Resource temporarily unavailable|Errno 11/,
    );
  } catch {
    // Fail closed: any probe infrastructure error leaves limits unproven.
  } finally {
    if (tempDir) await rm(tempDir, { recursive: true, force: true }).catch(() => {});
  }
  return evaluateResourceLimits({ prlimit, proven });
}

let cachedProbe: Promise<ReturnType<typeof evaluateResourceLimits>> | null = null;

export function probeResourceLimits() {
  // Host enforcement capability does not change during the process lifetime;
  // cache so status checks do not rerun the stress probes on every request.
  cachedProbe ??= probeResourceLimitsUncached();
  return cachedProbe;
}
