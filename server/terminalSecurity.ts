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

export function terminalStatus(authConfigured = false, persistenceConnected = false, worker?: {state:'NOT_CONFIGURED'|'NOT_CONNECTED'|'CONNECTED'|'LIMITS_INCOMPLETE';isolationVerified:boolean;blockers:string[]}) {
  const executionReady=authConfigured && persistenceConnected && worker?.isolationVerified===true;
  return {
    ok: true as const,
    controlPlane: executionReady ? 'APPROVAL_GATED' as const : 'BLOCKED' as const,
    authentication: authConfigured ? 'CONFIGURED' as const : 'NOT_CONFIGURED' as const,
    worker: worker?.state ?? 'NOT_CONNECTED',
    execution: executionReady ? 'APPROVAL_GATED' as const : 'DISABLED' as const,
    executionAllowed: false as const,
    approved: false as const,
    resourceLimitsEnforced: worker?.isolationVerified ?? false,
    capabilities: {
      sessions: authConfigured && persistenceConnected,
      preflight: true,
      approvals: authConfigured && persistenceConnected,
      execution: executionReady,
      cancellation: false,
      stdoutStreaming: false,
      processIsolation: worker?.isolationVerified ?? false,
    },
    blockers: [...(authConfigured ? [] : ['AUTH_NOT_CONFIGURED']), ...(persistenceConnected ? [] : ['PERSISTENCE_NOT_CONNECTED']), ...(worker?.blockers ?? ['WORKER_NOT_CONNECTED'])],
  };
}

export function executionIntentHashes(command:string,cwd:string,workspaceProjectId:string) {
 const commandSha256=createHash('sha256').update(JSON.stringify({command,cwd,workspaceProjectId})).digest('hex');
 const cwdSha256=createHash('sha256').update(cwd).digest('hex');
 return {commandSha256,cwdSha256};
}

export type ExecutionProfile = 'node-test' | 'node-build' | 'python-test';
export function resolveExecutionProfile(command:string):ExecutionProfile|null {
 const normalized=command.trim();
 if(normalized==='npm test') return 'node-test';
 if(normalized==='npm run build') return 'node-build';
 if(normalized==='python3 -m pytest -q') return 'python-test';
 return null;
}
