import { execFile } from 'node:child_process';
import { constants } from 'node:fs';
import { access, stat } from 'node:fs/promises';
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

  if (facts.backend === 'none' || facts.backend === 'proot') {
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

export async function probeIsolation(
  env: NodeJS.ProcessEnv = process.env,
): Promise<IsolationReport> {
  const pathValue = env.PATH ?? '';
  const [bubblewrap, unshare, proot] = await Promise.all([
    findExecutable('bwrap', pathValue),
    findExecutable('unshare', pathValue),
    findExecutable('proot', pathValue),
  ]);

  const namespaces: IsolationNamespaces = {
    user: false,
    network: false,
    pid: false,
    mount: false,
  };
  let filesystemIsolation = false;

  if (bubblewrap) {
    const result = await runFixed(
      bubblewrap,
      [
        '--unshare-user',
        '--uid',
        '0',
        '--gid',
        '0',
        '--ro-bind',
        '/',
        '/',
        '--dev',
        '/dev',
        '--proc',
        '/proc',
        '--unshare-net',
        '--unshare-pid',
        '--die-with-parent',
        'true',
      ],
      env,
    );
    if (result.ok) {
      filesystemIsolation = true;
      namespaces.user = true;
      namespaces.network = true;
      namespaces.pid = true;
      namespaces.mount = true;
    }
  }

  if (unshare) {
    const combined = await runFixed(
      unshare,
      ['--user', '--map-root-user', '--mount', '--net', '--pid', '--fork', 'true'],
      env,
    );
    if (combined.ok) {
      namespaces.user = true;
      namespaces.mount = true;
      namespaces.network = true;
      namespaces.pid = true;
    } else {
      const [user, network, pid, mount] = await Promise.all([
        runFixed(unshare, ['--user', '--map-root-user', 'true'], env),
        runFixed(unshare, ['--user', '--map-root-user', '--net', 'true'], env),
        runFixed(
          unshare,
          ['--user', '--map-root-user', '--pid', '--fork', 'true'],
          env,
        ),
        runFixed(unshare, ['--user', '--map-root-user', '--mount', 'true'], env),
      ]);
      namespaces.user = namespaces.user || user.ok;
      namespaces.network = namespaces.network || network.ok;
      namespaces.pid = namespaces.pid || pid.ok;
      namespaces.mount = namespaces.mount || mount.ok;
    }
  }

  const unshareProven =
    namespaces.user || namespaces.network || namespaces.pid || namespaces.mount;
  const backend: IsolationBackend =
    bubblewrap && filesystemIsolation
      ? 'bubblewrap'
      : unshare && unshareProven
        ? 'unshare'
        : proot
          ? 'proot'
          : 'none';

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
