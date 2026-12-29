import { createHash } from 'node:crypto';

export interface PreflightInput {
  sessionId: string;
  executionId: string;
  workspaceProjectId: string;
  command: string;
  cwd: string;
}

export type PreflightValidation =
  | { valid: true; value: PreflightInput }
  | { valid: false; reason: string };

export function validatePreflightInput(input: unknown): PreflightValidation {
  if (!input || typeof input !== 'object' || Array.isArray(input)) {
    return { valid: false, reason: 'body must be an object' };
  }
  const value = input as Record<string, unknown>;
  const required = ['sessionId', 'executionId', 'workspaceProjectId', 'command', 'cwd'] as const;
  for (const key of required) {
    if (typeof value[key] !== 'string' || !value[key].trim()) {
      return { valid: false, reason: `${key} is required` };
    }
  }
  const normalized = value as unknown as PreflightInput;
  if (normalized.command.length > 4096 || normalized.cwd.length > 1024) {
    return { valid: false, reason: 'command or cwd exceeds the allowed length' };
  }
  return { valid: true, value: normalized };
}

export function executionRequestSha256(input: PreflightInput): string {
  const canonical = JSON.stringify({
    version: 1,
    sessionId: input.sessionId,
    executionId: input.executionId,
    workspaceProjectId: input.workspaceProjectId,
    command: input.command,
    cwd: input.cwd,
  });
  return createHash('sha256').update(canonical, 'utf8').digest('hex');
}

export interface PersistenceStatus {
  configured: boolean;
  connected: boolean;
}

export interface IsolationStatus {
  isolationReady: boolean;
  backend: string;
  blockers: string[];
}

export interface ResourceLimitsStatus {
  resourceLimitsReady: boolean;
  backend: string;
  blockers: string[];
}

export function terminalStatus(
  authConfigured = false,
  persistence: PersistenceStatus = { configured: false, connected: false },
  isolation?: IsolationStatus,
  resourceLimits?: ResourceLimitsStatus,
  workspaceConfigured = false
) {
  const isolationReady = isolation?.isolationReady ?? false;
  const resourceLimitsReady = resourceLimits?.resourceLimitsReady ?? false;
  const workerReady = isolationReady && resourceLimitsReady;
  // executionAllowed means every system gate is ready to accept an execution.
  // Approval is per execution and is claimed in the executions endpoint,
  // so status never pre-grants it: approved stays false here.
  const executionAllowed = authConfigured && persistence.connected && workerReady && workspaceConfigured;
  return {
    ok: true as const,
    controlPlane: executionAllowed ? 'READY' as const : 'BLOCKED' as const,
    authentication: authConfigured ? 'CONFIGURED' as const : 'NOT_CONFIGURED' as const,
    worker: workerReady ? 'READY' as const : 'NOT_READY' as const,
    execution: executionAllowed ? 'ENABLED' as const : 'DISABLED' as const,
    executionAllowed,
    approved: false as const,
    resourceLimitsEnforced: resourceLimitsReady,
    isolation: isolation ?? { isolationReady: false, backend: 'unknown', blockers: ['ISOLATION_NOT_PROVEN'] },
    resourceLimits: resourceLimits ?? { resourceLimitsReady: false, backend: 'unknown', blockers: ['RESOURCE_LIMITS_NOT_PROVEN'] },
    capabilities: {
      sessions: authConfigured && persistence.connected,
      preflight: true,
      approvals: authConfigured && persistence.connected,
      execution: executionAllowed,
      cancellation: false,
      stdoutStreaming: false,
      processIsolation: isolationReady,
      resourceLimits: resourceLimitsReady,
    },
    blockers: [
      ...(authConfigured ? [] : ['AUTH_NOT_CONFIGURED']),
      ...(!persistence.configured
        ? ['PERSISTENCE_NOT_CONFIGURED']
        : !persistence.connected
          ? ['PERSISTENCE_NOT_CONNECTED']
          : []),
      ...(workspaceConfigured ? [] : ['WORKSPACE_ROOT_NOT_CONFIGURED']),
      ...(isolation ? isolation.blockers : ['ISOLATED_WORKER_NOT_CONFIGURED']),
      ...(resourceLimits ? resourceLimits.blockers : ['RESOURCE_LIMITS_NOT_ENFORCED']),
    ],
  };
}
