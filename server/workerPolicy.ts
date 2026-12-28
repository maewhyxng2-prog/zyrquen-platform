import path from 'node:path';
import { parseCommand } from './commandPolicy.ts';

export const WORKER_LIMITS = {
  defaultTimeoutMs: 30_000,
  maxTimeoutMs: 120_000,
  minTimeoutMs: 1_000,
  defaultMaxOutputBytes: 262_144,
  maxOutputBytes: 1_048_576,
  minOutputBytes: 1_024,
  maxCommandLength: 4_096,
  maxCwdLength: 1_024,
  maxEnvVars: 32,
  maxEnvValueLength: 1_024,
} as const;

const ALLOWED_ENV_KEYS = new Set([
  'PATH',
  'LANG',
  'LC_ALL',
  'TERM',
  'TZ',
  'NODE_ENV',
]);

export interface WorkerJobInput {
  command: string;
  cwd: string;
  workspaceRoot: string;
  timeoutMs?: number;
  maxOutputBytes?: number;
  env?: Record<string, string>;
}

export interface NormalizedWorkerJob {
  command: string;
  cwd: string;
  workspaceRoot: string;
  timeoutMs: number;
  maxOutputBytes: number;
  env: Record<string, string>;
  shell: false;
  network: 'disabled';
}

export type WorkerPolicyValidation =
  | { valid: true; value: NormalizedWorkerJob }
  | { valid: false; reason: string };

function reject(reason: string): WorkerPolicyValidation {
  return { valid: false, reason };
}

export function validateWorkerJob(input: WorkerJobInput): WorkerPolicyValidation {
  const command = typeof input.command === 'string' ? input.command.trim() : '';
  if (!command) return reject('COMMAND_REQUIRED');
  if (command.length > WORKER_LIMITS.maxCommandLength) return reject('COMMAND_TOO_LONG');
  if (command.includes('\0')) return reject('COMMAND_INVALID');
  const parsedCommand = parseCommand(command);
  if (!parsedCommand.valid) return reject(parsedCommand.reason);

  const workspaceRootRaw =
    typeof input.workspaceRoot === 'string' ? input.workspaceRoot.trim() : '';
  if (!workspaceRootRaw || !path.isAbsolute(workspaceRootRaw)) {
    return reject('WORKSPACE_ROOT_INVALID');
  }
  const workspaceRoot = path.resolve(workspaceRootRaw);

  const cwdRaw = typeof input.cwd === 'string' ? input.cwd.trim() : '';
  if (!cwdRaw) return reject('CWD_REQUIRED');
  if (cwdRaw.length > WORKER_LIMITS.maxCwdLength) return reject('CWD_TOO_LONG');
  if (cwdRaw.includes('\0')) return reject('CWD_INVALID');
  const cwd = path.resolve(workspaceRoot, cwdRaw);
  const relative = path.relative(workspaceRoot, cwd);
  if (relative.startsWith('..' + path.sep) || relative === '..' || path.isAbsolute(relative)) {
    return reject('CWD_OUTSIDE_WORKSPACE');
  }

  const timeoutMs = input.timeoutMs ?? WORKER_LIMITS.defaultTimeoutMs;
  if (
    !Number.isInteger(timeoutMs) ||
    timeoutMs < WORKER_LIMITS.minTimeoutMs ||
    timeoutMs > WORKER_LIMITS.maxTimeoutMs
  ) {
    return reject('TIMEOUT_OUT_OF_RANGE');
  }

  const maxOutputBytes = input.maxOutputBytes ?? WORKER_LIMITS.defaultMaxOutputBytes;
  if (
    !Number.isInteger(maxOutputBytes) ||
    maxOutputBytes < WORKER_LIMITS.minOutputBytes ||
    maxOutputBytes > WORKER_LIMITS.maxOutputBytes
  ) {
    return reject('OUTPUT_LIMIT_OUT_OF_RANGE');
  }

  const envInput = input.env ?? {};
  const envEntries = Object.entries(envInput);
  if (envEntries.length > WORKER_LIMITS.maxEnvVars) return reject('ENV_TOO_MANY_VARS');
  const env: Record<string, string> = {};
  for (const [key, value] of envEntries) {
    if (!ALLOWED_ENV_KEYS.has(key)) return reject('ENV_KEY_NOT_ALLOWED:' + key);
    if (typeof value !== 'string' || value.length > WORKER_LIMITS.maxEnvValueLength) {
      return reject('ENV_VALUE_INVALID:' + key);
    }
    if (value.includes('\0')) return reject('ENV_VALUE_INVALID:' + key);
    env[key] = value;
  }

  return {
    valid: true,
    value: {
      command,
      cwd,
      workspaceRoot,
      timeoutMs,
      maxOutputBytes,
      env,
      shell: false,
      network: 'disabled',
    },
  };
}
