import { createHash, randomUUID } from 'node:crypto';
import {
  resolveWorkspaceDir,
  runWithWorkspaceOwner,
} from './appBuilder.ts';
import { diagnoseAndProposeRepairs, type RepairProposal } from './appPreview.ts';
import { verifyWorkspaceCode, type WorkspaceVerifyReport } from './appVerify.ts';
import {
  buildExecutionPlan,
  evaluateExecutionGates,
  type ExecutionGateSnapshot,
  type ExecutionPlan,
} from './executionBridge.ts';
import { ownerNamespaceSegment } from './terminalEvidence.ts';
import { exportWorkspaceZip } from './workspaceExport.ts';

export interface ArtifactManifest {
  artifactId: string;
  kind: 'web_source_zip' | 'web_dist_bundle' | 'android_apk';
  workspaceId: string;
  ownerHash: string;
  filename: string;
  bytes: number;
  sha256: string;
  isWorkerBuild: boolean;
  verified: boolean;
  skippedFiles: Array<{ path: string; reason: string }>;
  createdAt: string;
}

export interface WebBuildPipelinePlan {
  workspaceId: string;
  ownerHash: string;
  verifyReport: WorkspaceVerifyReport;
  repairProposals: RepairProposal[];
  workerSteps: ExecutionPlan[];
  rejectedSteps: Array<{ command: string; reason: string }>;
  createdAt: string;
}

export interface WebBuildPipelineResult {
  ok: boolean;
  workspaceId: string;
  ownerHash: string;
  buildStatus: 'BUILD_BLOCKED' | 'READY_FOR_WORKER_BUILD' | 'VERIFY_FAILED';
  isWorkerBuild: false;
  executionAllowed: false;
  approved: false;
  blockers: string[];
  verifyReport: WorkspaceVerifyReport;
  repairProposals: RepairProposal[];
  exportManifest: ArtifactManifest | null;
  plannedStepCount: number;
  generatedAt: string;
}

export function buildArtifactManifest(input: {
  kind: ArtifactManifest['kind'];
  workspaceId: string;
  ownerSubject: string;
  filename: string;
  buffer: Buffer;
  isWorkerBuild: boolean;
  verified: boolean;
  skippedFiles?: Array<{ path: string; reason: string }>;
}): ArtifactManifest {
  return {
    artifactId: `art_${randomUUID()}`,
    kind: input.kind,
    workspaceId: input.workspaceId,
    ownerHash: ownerNamespaceSegment(input.ownerSubject),
    filename: input.filename,
    bytes: input.buffer.byteLength,
    sha256: createHash('sha256').update(input.buffer).digest('hex'),
    isWorkerBuild: input.isWorkerBuild,
    verified: input.verified,
    skippedFiles: input.skippedFiles ?? [],
    createdAt: new Date().toISOString(),
  };
}

export async function createWebBuildPlan(
  workspaceId: string,
  ownerSubject: string,
  workspaceRoot: string,
  sessionId: string,
): Promise<WebBuildPipelinePlan> {
  return runWithWorkspaceOwner(ownerSubject, async () => {
    const wsReal = await resolveWorkspaceDir(workspaceId, false);
    const [verifyReport, diagnosis] = await Promise.all([
      verifyWorkspaceCode(workspaceId),
      diagnoseAndProposeRepairs(workspaceId),
    ]);

    const commands = ['npm run lint', 'npm run build', 'npm test'];
    const workerSteps: ExecutionPlan[] = [];
    const rejectedSteps: Array<{ command: string; reason: string }> = [];
    for (const command of commands) {
      const plan = buildExecutionPlan({
        sessionId,
        ownerSubject,
        workspaceProjectId: workspaceId,
        command,
        cwd: wsReal,
        workspaceRoot,
      });
      if (plan.ok) {
        workerSteps.push(plan);
      } else {
        rejectedSteps.push({ command, reason: plan.message });
      }
    }

    return {
      workspaceId,
      ownerHash: ownerNamespaceSegment(ownerSubject),
      verifyReport,
      repairProposals: diagnosis.repairProposals,
      workerSteps,
      rejectedSteps,
      createdAt: new Date().toISOString(),
    };
  });
}

/**
 * Runs all safe local verification, repair diagnostics, and source ZIP manifest steps
 * WITHOUT ever faking a Worker Web Build when security gates are blocked.
 */
export async function prepareWebBuildPipeline(
  workspaceId: string,
  ownerSubject: string,
  workspaceRoot: string,
  sessionId: string,
  gates: ExecutionGateSnapshot,
): Promise<WebBuildPipelineResult> {
  const plan = await createWebBuildPlan(workspaceId, ownerSubject, workspaceRoot, sessionId);
  const gateBlockers = evaluateExecutionGates(gates);

  const exportManifest = await runWithWorkspaceOwner(ownerSubject, async () => {
    const exported = await exportWorkspaceZip(workspaceId);
    return buildArtifactManifest({
      kind: 'web_source_zip',
      workspaceId,
      ownerSubject,
      filename: exported.filename,
      buffer: exported.buffer,
      isWorkerBuild: false,
      verified: plan.verifyReport.ok,
      skippedFiles: exported.skippedFiles,
    });
  });

  const blockers = [...new Set([
    ...gateBlockers,
    ...(!plan.verifyReport.ok ? ['STATIC_VERIFY_FAILED'] : []),
    ...plan.rejectedSteps.map((s) => `STEP_REJECTED:${s.reason}`),
  ])];

  // Never report BUILD_SUCCESS without a real isolated Worker build execution.
  const buildStatus: WebBuildPipelineResult['buildStatus'] = !plan.verifyReport.ok
    ? 'VERIFY_FAILED'
    : gateBlockers.length > 0
      ? 'BUILD_BLOCKED'
      : 'READY_FOR_WORKER_BUILD';

  return {
    ok: plan.verifyReport.ok && gateBlockers.length === 0,
    workspaceId,
    ownerHash: plan.ownerHash,
    buildStatus,
    isWorkerBuild: false,
    executionAllowed: false,
    approved: false,
    blockers,
    verifyReport: plan.verifyReport,
    repairProposals: plan.repairProposals,
    exportManifest,
    plannedStepCount: plan.workerSteps.length,
    generatedAt: new Date().toISOString(),
  };
}
