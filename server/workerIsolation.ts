import { execFile } from 'node:child_process';
import { constants } from 'node:fs';
import { access, mkdir, mkdtemp, readlink, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export type IsolationBackend = 'bubblewrap' | 'unshare' | 'proot' | 'none';

export interface IsolationNamespaces {
  user: boolean;
  network: boolean;
  pid: boolean;
  mount: boolean;
}

export interface IsolationFacts {
  backend: IsolationBackend;
  filesystemIsolation: boolean;
  namespaces: IsolationNamespaces;
}

export interface IsolationReport extends IsolationFacts {
  platform: string;
  arch: string;
  executables: {
    bubblewrap: string | null;
    unshare: string | null;
    proot: string | null;
  };
  isolationReady: boolean;
  blockers: string[];
}

export function evaluateIsolation(facts: IsolationFacts): {
  ready: boolean;
  blockers: string[];
} {
  const blockers: string[] = [];

  if (facts.backend !== 'bubblewrap') {
    blockers.push('ISOLATION_BACKEND_INSUFFICIENT');
  }
  if (!facts.filesystemIsolation) {
    blockers.push('FILESYSTEM_ISOLATION_NOT_PROVEN');
  }
  if (!facts.namespaces.user) {
    blockers.push('USER_NAMESPACE_NOT_PROVEN');
  }
  if (!facts.namespaces.network) {
    blockers.push('NETWORK_ISOLATION_NOT_PROVEN');
  }
  if (!facts.namespaces.pid) {
    blockers.push('PID_NAMESPACE_NOT_PROVEN');
  }
  if (!facts.namespaces.mount) {
    blockers.push('MOUNT_NAMESPACE_NOT_PROVEN');
  }

  return { ready: blockers.length === 0, blockers };
}

export async function findExecutable(
  name: string,
  pathValue: string = process.env.PATH ?? '',
): Promise<string | null> {
  const candidates = name.includes(path.sep)
    ? [name]
    : pathValue
        .split(path.delimiter)
        .filter(Boolean)
        .map((directory) => path.join(directory, name));

  for (const candidate of candidates) {
    try {
      const info = await stat(candidate);
      if (!info.isFile()) continue;
      await access(candidate, constants.X_OK);
      return candidate;
    } catch {
      // Keep searching PATH.
    }
  }
  return null;
}

interface FixedProbeResult {
  ok: boolean;
  stdout: string;
  stderr: string;
  error?: string;
}

function runFixed(
  executable: string,
  args: string[],
  env: NodeJS.ProcessEnv,
): Promise<FixedProbeResult> {
  return new Promise((resolve) => {
    execFile(
      executable,
      args,
      {
        timeout: 2_000,
        maxBuffer: 16_384,
        env: { PATH: env.PATH ?? '' },
      },
      (error, stdout, stderr) => {
        resolve({
          ok: !error,
          stdout: String(stdout),
          stderr: String(stderr),
          ...(error ? { error: error.message } : {}),
        });
      },
    );
  });
}

export const SANDBOX_WORKSPACE = '/workspace';

const BLOCKED_ENV_KEYS = new Set([
  'LD_PRELOAD',
  'LD_LIBRARY_PATH',
  'LD_AUDIT',
  'NODE_OPTIONS',
  'DYLD_INSERT_LIBRARIES',
  'DYLD_LIBRARY_PATH',
]);

export interface BubblewrapProfileInput {
  workspaceRoot: string;
  cwd: string;
  env: Record<string, string>;
  executable: string;
  args: string[];
}

function runtimePathDirs(executable: string): string[] {
  // Mirrors runtimeBinds: only a directory that is actually bound may go on PATH.
  if (executable.startsWith('/usr/')) return [];
  const prefix = path.posix.dirname(path.posix.dirname(executable));
  if (prefix === '/' || prefix === '.') return [];
  return [path.posix.dirname(executable)];
}

function runtimeBinds(executable: string): string[] {
  if (executable.startsWith('/usr/')) return [];
  const prefix = path.posix.dirname(path.posix.dirname(executable));
  if (prefix === '/' || prefix === '.') {
    return ['--ro-bind', executable, executable];
  }
  return ['--ro-bind', prefix, prefix];
}

export function buildBubblewrapArgs(input: BubblewrapProfileInput): string[] {
  const relative = path.relative(input.workspaceRoot, input.cwd);
  if (
    relative === '..' ||
    relative.startsWith('..' + path.sep) ||
    path.isAbsolute(relative)
  ) {
    throw new Error('CWD_OUTSIDE_WORKSPACE');
  }
  const sandboxCwd = relative
    ? SANDBOX_WORKSPACE + '/' + relative.split(path.sep).join('/')
    : SANDBOX_WORKSPACE;

  const envEntries = Object.entries(input.env)
    .filter(
      ([key]) =>
        !BLOCKED_ENV_KEYS.has(key) &&
        key !== 'PATH' &&
        key !== 'HOME' &&
        key !== 'TMPDIR',
    )
    .sort(([a], [b]) => a.localeCompare(b));
  const setenvArgs = [
    ...envEntries,
    [
      'PATH',
      [...runtimePathDirs(input.executable), '/usr/local/bin', '/usr/bin', '/bin'].join(':'),
    ],
    ['HOME', '/tmp'],
    ['TMPDIR', '/tmp'],
  ].flatMap(([key, value]) => ['--setenv', key, value]);

  return [
    '--unshare-user',
    '--uid', '0',
    '--gid', '0',
    '--cap-drop', 'ALL',
    '--unshare-net',
    '--unshare-pid',
    '--unshare-ipc',
    '--unshare-uts',
    '--die-with-parent',
    '--new-session',
    '--clearenv',
    ...setenvArgs,
    '--ro-bind', '/usr', '/usr',
    '--ro-bind-try', '/lib', '/lib',
    '--ro-bind-try', '/lib64', '/lib64',
    '--ro-bind-try', '/etc/ssl', '/etc/ssl',
    '--ro-bind-try', '/etc/passwd', '/etc/passwd',
    '--ro-bind-try', '/etc/group', '/etc/group',
    '--ro-bind-try', '/etc/gitconfig', '/etc/gitconfig',
    '--symlink', 'usr/bin', '/bin',
    '--symlink', 'usr/sbin', '/sbin',
    ...runtimeBinds(input.executable),
    '--proc', '/proc',
    '--dev', '/dev',
    '--tmpfs', '/tmp',
    '--tmpfs', '/run',
    '--bind', input.workspaceRoot, SANDBOX_WORKSPACE,
    '--chdir', sandboxCwd,
    '--',
    input.executable,
    ...input.args,
  ];
}

export function isPidNamespaceProven(
  hostNamespace: string | null,
  insideNamespace: string,
): boolean {
  const inside = insideNamespace.trim();
  return Boolean(
    hostNamespace && /^pid:\[\d+\]$/.test(inside) && inside !== hostNamespace,
  );
}

export async function probeIsolation(
  env: NodeJS.ProcessEnv = process.env,
): Promise<IsolationReport> {
  const pathValue = env.PATH ?? '';
  const hostUid =
    typeof process.getuid === 'function' ? process.getuid() : null;

  const bubblewrap = await findExecutable('bwrap', pathValue);

  const namespaces: IsolationNamespaces = {
    user: false,
    network: false,
    pid: false,
    mount: false,
  };
  let filesystemIsolation = false;
  let unshare: string | null = null;
  let proot: string | null = null;

  // The runner only ever spawns through bubblewrap, so only bubblewrap can
  // prove isolation. Short-circuit before resolving auxiliary tools when
  // bubblewrap is absent or running as root.
  if (bubblewrap && hostUid !== null && hostUid !== 0) {
    const [unshareBin, prootBin, cat, id, touch, readlinkTool] = await Promise.all([
      findExecutable('unshare', pathValue),
      findExecutable('proot', pathValue),
      findExecutable('cat', pathValue),
      findExecutable('id', pathValue),
      findExecutable('touch', pathValue),
      findExecutable('readlink', pathValue),
    ]);
    unshare = unshareBin;
    proot = prootBin;

    if (cat && id && touch && readlinkTool) {
      let tempRoot: string | null = null;
      try {
        tempRoot = await mkdtemp(path.join(os.tmpdir(), 'zyrquen-isolation-'));
      const workspace = path.join(tempRoot, 'workspace');
      await mkdir(workspace);
      const sentinelPath = path.join(tempRoot, 'sentinel.txt');
      const sentinelToken =
        'ZYRQUEN_SENTINEL_' + Date.now() + '_' + Math.random().toString(36).slice(2);
      await writeFile(sentinelPath, sentinelToken);

      const profileFor = (executable: string, args: string[]) =>
        buildBubblewrapArgs({
          workspaceRoot: workspace,
          cwd: workspace,
          env: {},
          executable,
          args,
        });

      const [uid, uidMap, status, sentinel, write, netDev, pidNs] = await Promise.all([
        runFixed(bubblewrap, profileFor(id, ['-u']), env),
        runFixed(bubblewrap, profileFor(cat, ['/proc/self/uid_map']), env),
        runFixed(bubblewrap, profileFor(cat, ['/proc/self/status']), env),
        runFixed(bubblewrap, profileFor(cat, [sentinelPath]), env),
        runFixed(
          bubblewrap,
          profileFor(touch, [SANDBOX_WORKSPACE + '/probe-write']),
          env,
        ),
        runFixed(bubblewrap, profileFor(cat, ['/proc/net/dev']), env),
        runFixed(bubblewrap, profileFor(readlinkTool, ['/proc/self/ns/pid']), env),
      ]);

      const mappedToHostUser = uidMap.stdout
        .split('\n')
        .map((line) => line.trim().split(/\s+/))
        .some(
          (parts) =>
            parts[0] === '0' && parts[1] === String(hostUid) && parts[2] === '1',
        );
      const capEffLine = status.stdout
        .split('\n')
        .find((line) => line.startsWith('CapEff:'));
      const noCapabilities = capEffLine
        ? /^0+$/.test(capEffLine.split(/\s+/)[1] ?? '')
        : false;
      namespaces.user =
        uid.ok && uid.stdout.trim() === '0' && mappedToHostUser && noCapabilities;

      const hostPidNamespace = await readlink('/proc/self/ns/pid').catch(
        () => null,
      );
      namespaces.pid =
        pidNs.ok && isPidNamespaceProven(hostPidNamespace, pidNs.stdout);

      const interfaces = netDev.stdout
        .split('\n')
        .slice(2)
        .map((line) => line.split(':')[0].trim())
        .filter(Boolean);
      namespaces.network =
        netDev.ok && interfaces.length > 0 && interfaces.every((name) => name === 'lo');

      const wroteWorkspace = await stat(path.join(workspace, 'probe-write'))
        .then(() => true)
        .catch(() => false);
      filesystemIsolation =
        !sentinel.ok &&
        !sentinel.stdout.includes(sentinelToken) &&
        write.ok &&
        wroteWorkspace;
      namespaces.mount = filesystemIsolation;
    } catch {
      namespaces.user = false;
      namespaces.network = false;
      namespaces.pid = false;
      namespaces.mount = false;
      filesystemIsolation = false;
    } finally {
      if (tempRoot) {
        await rm(tempRoot, { recursive: true, force: true }).catch(() => undefined);
      }
    }
    }
  }

  const backend: IsolationBackend =
    bubblewrap && filesystemIsolation ? 'bubblewrap' : 'none';

  const facts: IsolationFacts = {
    backend,
    filesystemIsolation,
    namespaces,
  };
  const evaluation = evaluateIsolation(facts);

  return {
    ...facts,
    platform: process.platform,
    arch: process.arch,
    executables: { bubblewrap, unshare, proot },
    isolationReady: evaluation.ready,
    blockers: evaluation.blockers,
  };
}
