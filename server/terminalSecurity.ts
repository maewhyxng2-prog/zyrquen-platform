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

export function terminalStatus(authConfigured = false, persistenceConfigured = false) {
  return {
    ok: true as const,
    controlPlane: 'BLOCKED' as const,
    authentication: authConfigured ? 'CONFIGURED' as const : 'NOT_CONFIGURED' as const,
    worker: 'NOT_CONNECTED' as const,
    execution: 'DISABLED' as const,
    executionAllowed: false as const,
    approved: false as const,
    resourceLimitsEnforced: false as const,
    capabilities: {
      sessions: authConfigured && persistenceConfigured,
      preflight: true,
      approvals: authConfigured && persistenceConfigured,
      execution: false,
      cancellation: false,
      stdoutStreaming: false,
      processIsolation: false,
    },
    blockers: [...(authConfigured ? [] : ['AUTH_NOT_CONFIGURED']), ...(persistenceConfigured ? [] : ['PERSISTENCE_NOT_CONFIGURED']), 'ISOLATED_WORKER_NOT_CONFIGURED', 'RESOURCE_LIMITS_NOT_ENFORCED'],
  };
}

export function executionIntentHashes(command:string,cwd:string,workspaceProjectId:string) {
 const commandSha256=createHash('sha256').update(JSON.stringify({command,cwd,workspaceProjectId})).digest('hex');
 const cwdSha256=createHash('sha256').update(cwd).digest('hex');
 return {commandSha256,cwdSha256};
}
