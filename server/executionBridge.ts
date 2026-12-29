import { createHash, randomUUID } from 'node:crypto';
import { StringDecoder } from 'node:string_decoder';
import { ownerNamespaceSegment, redactCommandSecrets } from './terminalEvidence.ts';
import { executionRequestSha256 } from './terminalSecurity.ts';
import { validateWorkerJob, type NormalizedWorkerJob } from './workerPolicy.ts';
import { runWorkerJob, type WorkerRunResult } from './workerRunner.ts';

export type ExecutionCommandClass = 'read_only' | 'workspace_write' | 'build_test' | 'blocked';

export interface ExecutionGateSnapshot {
  authConfigured: boolean;
  persistenceConnected: boolean;
  workspaceRootConfigured: boolean;
  isolationReady: boolean;
  resourceLimitsReady: boolean;
  approvalVerified: boolean;
}

export interface ExecutionPlanRequest {
  sessionId: string;
  executionId?: string;
  ownerSubject: string;
  workspaceProjectId: string;
  command: string;
  cwd: string;
  workspaceRoot: string;
  timeoutMs?: number;
  maxOutputBytes?: number;
}

export interface ExecutionPlan {
  ok: true;
  executionId: string;
  sessionId: string;
  ownerHash: string;
  workspaceProjectId: string;
  commandClass: ExecutionCommandClass;
  sanitizedCommand: string;
  wasRedacted: boolean;
  commandSha256: string;
  normalizedJob: NormalizedWorkerJob;
  approvalRequired: true;
  approved: false;
  executionAllowed: false;
  createdAt: string;
}

export interface ExecutionPlanError {
  ok: false;
  code: 'INVALID_REQUEST' | 'WORKER_POLICY_REJECTED' | 'AUTH_IDENTITY_MISSING';
  message: string;
  approved: false;
  executionAllowed: false;
}

export type ExecutionDispatchResult =
  | {
      ok: false;
      state: 'BLOCKED';
      code: 'EXECUTION_GATE_BLOCKED';
      blockers: string[];
      commandSha256: string;
      ownerHash: string;
      executionAllowed: false;
      approved: false;
    }
  | {
      ok: true;
      state: WorkerRunResult['status'];
      code: 'EXECUTED';
      commandSha256: string;
      ownerHash: string;
      evidenceSha256: string;
      utf8IntegrityOk: boolean;
      result: WorkerRunResult;
      executionAllowed: true;
      approved: true;
    };

export function classifyExecutionCommand(command: string): ExecutionCommandClass {
  const trimmed = command.trim();
  if (!trimmed) return 'blocked';
  if (/^(ls|cat|pwd|head|tail|wc|find|grep|git\s+(status|diff|log|rev-parse))\b/i.test(trimmed)) {
    return 'read_only';
  }
  if (/^(npm\s+(test|run\s+(build|lint|test|check:env))|npx\s+tsc\b|node\s+--test\b)/i.test(trimmed)) {
    return 'build_test';
  }
  if (/^(node|npm|npx|git|python3|touch|mkdir|cp|mv|echo)\b/i.test(trimmed)) {
    return 'workspace_write';
  }
  return 'blocked';
}

export function evaluateExecutionGates(gates: ExecutionGateSnapshot): string[] {
  const blockers: string[] = [];
  if (!gates.authConfigured) blockers.push('AUTH_NOT_CONFIGURED');
  if (!gates.persistenceConnected) blockers.push('PERSISTENCE_NOT_CONNECTED');
  if (!gates.workspaceRootConfigured) blockers.push('WORKSPACE_ROOT_NOT_CONFIGURED');
  if (!gates.isolationReady) blockers.push('WORKER_ISOLATION_NOT_READY');
  if (!gates.resourceLimitsReady) blockers.push('RESOURCE_LIMITS_NOT_READY');
  if (!gates.approvalVerified) blockers.push('APPROVAL_NOT_VERIFIED');
  return blockers;
}

export function buildExecutionPlan(req: ExecutionPlanRequest): ExecutionPlan | ExecutionPlanError {
  const ownerSubject = typeof req.ownerSubject === 'string' ? req.ownerSubject.trim() : '';
  if (!ownerSubject) {
    return {
      ok: false,
      code: 'AUTH_IDENTITY_MISSING',
      message: 'ต้องระบุตัวตนผู้ใช้ที่ผ่านการยืนยันตัวตนแล้ว',
      approved: false,
      executionAllowed: false,
    };
  }
  const sessionId = typeof req.sessionId === 'string' ? req.sessionId.trim() : '';
  const executionId = (req.executionId?.trim() || randomUUID());
  const projectId = typeof req.workspaceProjectId === 'string' ? req.workspaceProjectId.trim() : '';
  if (!sessionId || !projectId || !/^[A-Za-z0-9._:-]{1,128}$/.test(projectId)) {
    return {
      ok: false,
      code: 'INVALID_REQUEST',
      message: 'sessionId หรือ workspaceProjectId ไม่ถูกต้อง',
      approved: false,
      executionAllowed: false,
    };
  }

  const policy = validateWorkerJob({
    command: req.command,
    cwd: req.cwd,
    workspaceRoot: req.workspaceRoot,
    timeoutMs: req.timeoutMs,
    maxOutputBytes: req.maxOutputBytes,
  });
  if (!policy.valid) {
    return {
      ok: false,
      code: 'WORKER_POLICY_REJECTED',
      message: policy.reason,
      approved: false,
      executionAllowed: false,
    };
  }

  const commandClass = classifyExecutionCommand(policy.value.command);
  const redacted = redactCommandSecrets(policy.value.command);
  const commandSha256 = executionRequestSha256({
    sessionId,
    executionId,
    workspaceProjectId: projectId,
    command: policy.value.command,
    cwd: req.cwd,
  });

  return {
    ok: true,
    executionId,
    sessionId,
    ownerHash: ownerNamespaceSegment(ownerSubject),
    workspaceProjectId: projectId,
    commandClass,
    sanitizedCommand: redacted.sanitized,
    wasRedacted: redacted.redacted,
    commandSha256,
    normalizedJob: policy.value,
    approvalRequired: true,
    approved: false,
    executionAllowed: false,
    createdAt: new Date().toISOString(),
  };
}

/**
 * Verifies that multi-byte UTF-8 text (e.g. Thai characters) round-trips cleanly
 * across arbitrary chunk boundaries using StringDecoder.
 */
export function verifyUtf8ChunkIntegrity(sampleText: string, chunkByteSize = 5): boolean {
  const raw = Buffer.from(sampleText, 'utf8');
  const decoder = new StringDecoder('utf8');
  let out = '';
  for (let offset = 0; offset < raw.length; offset += Math.max(1, chunkByteSize)) {
    out += decoder.write(raw.subarray(offset, offset + Math.max(1, chunkByteSize)));
  }
  out += decoder.end();
  return out === sampleText && !out.includes('\uFFFD');
}

export async function dispatchExecutionPlan(
  plan: ExecutionPlan,
  ownerSubject: string,
  gates: ExecutionGateSnapshot,
  hooks?: {
    onStart?: (info: { executionId: string; startedAt: string }) => void;
    onChunk?: (chunk: { stream: 'stdout' | 'stderr'; text: string; bytes: number; timestamp: string }) => void;
  },
): Promise<ExecutionDispatchResult> {
  const blockers = evaluateExecutionGates(gates);
  if (blockers.length > 0) {
    return {
      ok: false,
      state: 'BLOCKED',
      code: 'EXECUTION_GATE_BLOCKED',
      blockers,
      commandSha256: plan.commandSha256,
      ownerHash: plan.ownerHash,
      executionAllowed: false,
      approved: false,
    };
  }

  // Reuses existing Worker runner directly — no duplicate execution engine.
  const result = await runWorkerJob(plan.normalizedJob, {
    executionId: plan.executionId,
    ownerSubject,
    sessionId: plan.sessionId,
    workspaceProjectId: plan.workspaceProjectId,
    onStart: hooks?.onStart,
    onChunk: hooks?.onChunk,
  });

  const evidencePayload = JSON.stringify({
    executionId: plan.executionId,
    ownerHash: plan.ownerHash,
    workspaceProjectId: plan.workspaceProjectId,
    commandSha256: plan.commandSha256,
    status: result.status,
    exitCode: result.exitCode,
    outputBytes: result.outputBytes,
    durationMs: result.durationMs,
    stdoutSha256: createHash('sha256').update(result.stdout, 'utf8').digest('hex'),
    stderrSha256: createHash('sha256').update(result.stderr, 'utf8').digest('hex'),
  });
  const evidenceSha256 = createHash('sha256').update(evidencePayload, 'utf8').digest('hex');
  const utf8IntegrityOk = !result.stdout.includes('\uFFFD') && !result.stderr.includes('\uFFFD');

  return {
    ok: true,
    state: result.status,
    code: 'EXECUTED',
    commandSha256: plan.commandSha256,
    ownerHash: plan.ownerHash,
    evidenceSha256,
    utf8IntegrityOk,
    result,
    executionAllowed: true,
    approved: true,
  };
}
