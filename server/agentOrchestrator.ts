import { createHash } from 'node:crypto';
import { ownerNamespaceSegment } from './terminalEvidence.ts';
import {
  getToolContract,
  hasApprovedApprovalDependency,
  planWorkflow,
  validatePlannedApprovalCoverage,
  type ApprovalGateStep,
  type PlannedStep,
  type WorkflowTemplate,
} from './workflowEngine.ts';

export type FailureClass =
  | 'TRANSIENT_READ'
  | 'APPROVAL_REQUIRED'
  | 'POLICY_REJECTED'
  | 'WRITE_CONFLICT'
  | 'BLOCKED_INFRA'
  | 'UNKNOWN';

export interface OrchestrationPlan {
  ok: true;
  template: WorkflowTemplate;
  ownerHash: string;
  projectId: string;
  steps: PlannedStep[];
  executionWaves: string[][];
  approvalCoverageErrors: string[];
  hasCycle: boolean;
  planSha256: string;
  approved: false;
  executionAllowed: false;
  createdAt: string;
}

export interface RecoveryRecommendation {
  failedStepKey: string;
  failureClass: FailureClass;
  retryAllowed: boolean;
  requiresNewApproval: boolean;
  recommendedAction: 'RETRY_READ_STEP' | 'REQUEST_APPROVAL' | 'ABORT_AND_REVIEW' | 'ROLLBACK_TO_CHECKPOINT' | 'WAIT_FOR_INFRA';
  reason: string;
}

export interface StepDispatchGateResult {
  allowed: boolean;
  code: 'READY' | 'APPROVAL_NOT_GRANTED' | 'STEP_NOT_FOUND' | 'UNKNOWN_TOOL';
  readOnly: boolean;
}

/**
 * Computes deterministic topological execution waves (steps within the same wave have
 * satisfied dependencies and can execute concurrently if permitted by policy).
 */
export function computeExecutionWaves(steps: PlannedStep[]): { waves: string[][]; hasCycle: boolean } {
  const byKey = new Map(steps.map((s) => [s.key, s]));
  const remaining = new Set(steps.map((s) => s.key));
  const completed = new Set<string>();
  const waves: string[][] = [];

  while (remaining.size > 0) {
    const wave: string[] = [];
    for (const key of remaining) {
      const step = byKey.get(key)!;
      const depsReady = step.dependsOn.every((dep) => completed.has(dep) || !byKey.has(dep));
      if (depsReady) wave.push(key);
    }
    if (wave.length === 0) {
      return { waves, hasCycle: true };
    }
    wave.sort();
    waves.push(wave);
    for (const key of wave) {
      remaining.delete(key);
      completed.add(key);
    }
  }
  return { waves, hasCycle: false };
}

export function createOrchestrationPlan(
  template: WorkflowTemplate,
  input: Record<string, unknown>,
  ownerSubject: string,
  projectId: string,
): OrchestrationPlan {
  const steps = planWorkflow(template, input);
  const approvalCoverageErrors = validatePlannedApprovalCoverage(steps);
  const { waves, hasCycle } = computeExecutionWaves(steps);
  const ownerHash = ownerNamespaceSegment(ownerSubject);

  const planSha256 = createHash('sha256')
    .update(JSON.stringify({ template, ownerHash, projectId, steps }), 'utf8')
    .digest('hex');

  return {
    ok: true,
    template,
    ownerHash,
    projectId,
    steps,
    executionWaves: waves,
    approvalCoverageErrors,
    hasCycle,
    planSha256,
    approved: false,
    executionAllowed: false,
    createdAt: new Date().toISOString(),
  };
}

export function evaluateStepDispatchGate(
  steps: Array<ApprovalGateStep & { toolName?: string | null }>,
  stepKey: string,
): StepDispatchGateResult {
  const step = steps.find((s) => s.key === stepKey);
  if (!step) return { allowed: false, code: 'STEP_NOT_FOUND', readOnly: false };
  if (step.kind === 'approval') {
    return { allowed: false, code: 'APPROVAL_NOT_GRANTED', readOnly: true };
  }
  if (!step.toolName) return { allowed: false, code: 'UNKNOWN_TOOL', readOnly: false };
  const contract = getToolContract(step.toolName);
  if (!contract) return { allowed: false, code: 'UNKNOWN_TOOL', readOnly: false };
  if (!contract.approvalRequired) {
    return { allowed: true, code: 'READY', readOnly: true };
  }
  return hasApprovedApprovalDependency(steps, stepKey)
    ? { allowed: true, code: 'READY', readOnly: false }
    : { allowed: false, code: 'APPROVAL_NOT_GRANTED', readOnly: false };
}

export function classifyStepFailure(errorCode: string, toolName: string | null): FailureClass {
  const code = String(errorCode || '').toUpperCase();
  const contract = toolName ? getToolContract(toolName) : null;

  if (
    code.includes('AUTH_NOT_CONFIGURED') ||
    code.includes('PERSISTENCE_NOT_') ||
    code.includes('WORKER_SECURITY_GATES_NOT_PROVEN') ||
    code.includes('ISOLATION_BACKEND_INSUFFICIENT') ||
    code.includes('BUILD_BLOCKED')
  ) {
    return 'BLOCKED_INFRA';
  }
  if (code.includes('APPROVAL')) return 'APPROVAL_REQUIRED';
  if (code.includes('POLICY') || code.includes('TRAVERSAL') || code.includes('SYMLINK') || code.includes('FORBIDDEN')) {
    return 'POLICY_REJECTED';
  }
  if (contract?.readOnly && (code.includes('TIMEOUT') || code.includes('EAGAIN') || code.includes('TRANSIENT'))) {
    return 'TRANSIENT_READ';
  }
  if (contract && !contract.readOnly) {
    return 'WRITE_CONFLICT';
  }
  return 'UNKNOWN';
}

export function computeOrchestrationRecovery(
  steps: PlannedStep[],
  failedStepKey: string,
  errorCode: string,
): RecoveryRecommendation {
  const step = steps.find((s) => s.key === failedStepKey);
  const failureClass = classifyStepFailure(errorCode, step?.toolName ?? null);

  switch (failureClass) {
    case 'TRANSIENT_READ':
      return {
        failedStepKey,
        failureClass,
        retryAllowed: true,
        requiresNewApproval: false,
        recommendedAction: 'RETRY_READ_STEP',
        reason: 'ขั้นตอน read-only แบบ safe_replay สามารถลองใหม่ได้โดยไม่กระทบข้อมูล',
      };
    case 'APPROVAL_REQUIRED':
      return {
        failedStepKey,
        failureClass,
        retryAllowed: false,
        requiresNewApproval: true,
        recommendedAction: 'REQUEST_APPROVAL',
        reason: 'ต้องได้รับ Admin/User Approval ที่ตรวจสอบได้ก่อนดำเนินการเขียนข้อมูล',
      };
    case 'BLOCKED_INFRA':
      return {
        failedStepKey,
        failureClass,
        retryAllowed: false,
        requiresNewApproval: false,
        recommendedAction: 'WAIT_FOR_INFRA',
        reason: 'โครงสร้างพื้นฐานยังไม่ผ่าน gate — ห้ามข้ามความปลอดภัยเพื่อบังคับทำงานต่อ',
      };
    case 'WRITE_CONFLICT':
      return {
        failedStepKey,
        failureClass,
        retryAllowed: false,
        requiresNewApproval: true,
        recommendedAction: 'ROLLBACK_TO_CHECKPOINT',
        reason: 'ขั้นตอนเขียนข้อมูลล้มเหลว ห้าม retry อัตโนมัติ ให้ย้อนกลับ snapshot และขอ Approval ใหม่',
      };
    case 'POLICY_REJECTED':
    default:
      return {
        failedStepKey,
        failureClass,
        retryAllowed: false,
        requiresNewApproval: false,
        recommendedAction: 'ABORT_AND_REVIEW',
        reason: 'คำขอถูกปฏิเสธตามนโยบายความปลอดภัย ต้องตรวจสอบอินพุตก่อนรันใหม่',
      };
  }
}
