import 'dotenv/config';
import express, { type NextFunction, type Request, type Response } from 'express';
import { createServer as createViteServer } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash, randomUUID } from 'node:crypto';
import { DEFAULT_AUTH_ENV, authConfigurationStatus, requireAdmin, requireAuth, readPublicAuthConfig, verifyOptionalBearerIdentity } from './server/auth.ts';
import {
  closeLiveTerminalSession,
  createLiveTerminalSession,
  executeInLiveTerminal,
  getLiveTerminalSession,
  probeLiveTerminalCapabilities,
  redactSecretsForAudit,
  resizeLiveTerminalSession,
  type TerminalSignalName,
} from './server/liveTerminal.ts';
import { claimApproval, cloudSqlConfigured, createSession, decideApproval, databaseConfigured, listSessionApprovals, listTerminalHistory, persistenceHealth, recordExecutionAudit, verifyAuditChain, verifyApproval } from './server/persistence.ts';
import { requireFirebaseAuth, type FirebaseAuthRequest } from './src/middleware/auth.ts';
import { createWorkspaceNoteForUid, deleteWorkspaceNoteForUid, getOrCreateUser, listWorkspaceNotesForUid } from './src/db/users.ts';
import { executionRequestSha256, terminalStatus, validatePreflightInput } from './server/terminalSecurity.ts';
import { validateWorkerJob } from './server/workerPolicy.ts';
import { probeIsolation } from './server/workerIsolation.ts';
import { probeResourceLimits } from './server/resourceLimits.ts';
import { getExecutionSnapshot, getWorkerRuntimeMetrics, runWorkerJob, stopWorkerExecution } from './server/workerRunner.ts';
import { buildOwnerEvidenceRelativeCwd, inspectWorkspaceEvidence, redactCommandSecrets } from './server/terminalEvidence.ts';
import workspaceRouter from './server/workspace.ts';
import workflowRouter from './server/workflow.ts';
import datasetRouter from './server/datasets.ts';
import {
  ALLOWED_WEB_DEPENDENCIES,
  applyApprovedPlan,
  createWorkspaceFileWithSnapshot,
  deleteWorkspaceFileWithSnapshot,
  getSnapshotDiff,
  listSnapshots,
  listWorkspaceFiles,
  listWorkspaces,
  planAppFromPrompt,
  probeAndroidToolchain,
  probeSandboxStorage,
  readWorkspaceFile,
  resolveWorkspaceDir,
  rollbackSnapshot,
  runWithWorkspaceOwner,
  searchWorkspaceFiles,
  writeWorkspaceFileWithSnapshot,
} from './server/appBuilder.ts';
import { buildSandboxPreviewHtml, diagnoseAndProposeRepairs } from './server/appPreview.ts';
import { verifyWorkspaceCode } from './server/appVerify.ts';
import { exportWorkspaceZip } from './server/workspaceExport.ts';
import { routeParam } from './server/routeParams.ts';
import { rateLimit as expressRateLimit } from 'express-rate-limit';

function readCliFlag(name: string): string | undefined {
  const args = process.argv.slice(2);
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (arg === `--${name}` && args[i + 1]) return args[i + 1];
    if (arg.startsWith(`--${name}=`)) return arg.slice(name.length + 3);
  }
  return undefined;
}

const here = path.dirname(fileURLToPath(import.meta.url));
const app = express();
const isProduction = process.env.NODE_ENV === 'production';
const cliPort = Number(readCliFlag('port'));
const envPort = Number(process.env.PORT);
// In dev, nginx occupies 8080 inside the container, so prefer --port or 3000.
const port = Number.isFinite(cliPort) && cliPort > 0
  ? cliPort
  : isProduction && Number.isFinite(envPort) && envPort > 0
    ? envPort
    : 3000;
const host = readCliFlag('host') || '0.0.0.0';

app.disable('x-powered-by');
app.disable('etag');
app.use((_req: Request, res: Response, next: NextFunction) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  if (isProduction) {
    res.setHeader('X-Frame-Options', 'DENY');
    res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  }
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('X-Request-Id', randomUUID());
  next();
});
app.use(express.json({ limit: '3mb', strict: true, type: 'application/json' }));

type ApiErrorCode = 'AUTH_NOT_CONFIGURED' | 'WORKER_NOT_CONFIGURED' | 'EXECUTION_DISABLED' | 'INVALID_REQUEST' | 'RATE_LIMITED' | 'PERSISTENCE_UNAVAILABLE' | 'SESSION_NOT_FOUND_OR_INACTIVE' | 'EXECUTION_ID_ALREADY_DECIDED' | 'WORKSPACE_SCOPE_MISMATCH' | 'WORKER_POLICY_REJECTED' | 'APPROVAL_NOT_GRANTED' | 'EXECUTION_NOT_CANCELLABLE' | 'EXECUTION_NOT_FOUND' | 'FORBIDDEN' | 'WORKER_EXECUTION_FAILED' | 'WORKSPACE_ROOT_NOT_CONFIGURED' | 'CWD_OUTSIDE_WORKSPACE' | 'WORKSPACE_CWD_UNAVAILABLE';
function sendBlocked(res: Response, code: ApiErrorCode, message: string, status = 503) {
  return res.status(status).json({ ok: false, state: 'BLOCKED', code, message, executionAllowed: false, approved: false });
}

function isAdminIdentity(identity?: { subject: string; roles?: string[] }): boolean {
  const adminRole = process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || DEFAULT_AUTH_ENV.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE;
  return Boolean(identity?.roles?.includes(adminRole));
}

async function safeRecordExecutionAudit(
  actorSubject: string,
  eventType: 'EXECUTION_STARTED' | 'EXECUTION_COMPLETED' | 'EXECUTION_FAILED' | 'EXECUTION_STOPPED' | 'EXECUTION_BLOCKED',
  executionId: string,
  details: Record<string, unknown>,
): Promise<boolean> {
  try {
    await recordExecutionAudit({ actorSubject, eventType, executionId, details });
    return true;
  } catch {
    return false;
  }
}

const flaggedRouteRateLimiter = expressRateLimit({
  windowMs: 60_000,
  limit: 60,
  validate: false,
  handler: (_req, res) => {
    sendBlocked(res, 'RATE_LIMITED', 'ส่งคำขอมากเกินไป กรุณารอสักครู่', 429);
  },
});

const rateBuckets = new Map<string, { count: number; resetAt: number }>();
function rateLimit(req: Request, res: Response, next: NextFunction) {
  const now = Date.now();
  const key = req.ip || 'unknown';
  const current = rateBuckets.get(key);
  if (!current || current.resetAt <= now) {
    rateBuckets.set(key, { count: 1, resetAt: now + 60_000 });
    if (rateBuckets.size > 5000) {
      for (const [bucketKey, bucket] of rateBuckets) if (bucket.resetAt <= now) rateBuckets.delete(bucketKey);
    }
    return next();
  }
  current.count += 1;
  if (current.count > 60) {
    res.setHeader('Retry-After', '60');
    return sendBlocked(res, 'RATE_LIMITED', 'ส่งคำขอมากเกินไป กรุณารอสักครู่', 429);
  }
  return next();
}

let isolationCache: { expiresAt: number; value: Awaited<ReturnType<typeof probeIsolation>> } | null = null;
let isolationInFlight: Promise<Awaited<ReturnType<typeof probeIsolation>>> | null = null;
async function getIsolationStatus() {
  const now = Date.now();
  if (isolationCache && isolationCache.expiresAt > now) return isolationCache.value;
  if (isolationInFlight) return isolationInFlight;
  isolationInFlight = probeIsolation()
    .then((value) => {
      isolationCache = { value, expiresAt: Date.now() + 30_000 };
      return value;
    })
    .finally(() => {
      isolationInFlight = null;
    });
  return isolationInFlight;
}

let resourceLimitsCache: { expiresAt: number; value: Awaited<ReturnType<typeof probeResourceLimits>> } | null = null;
let resourceLimitsInFlight: Promise<Awaited<ReturnType<typeof probeResourceLimits>>> | null = null;
async function getResourceLimitsStatus() {
  const now = Date.now();
  if (resourceLimitsCache && resourceLimitsCache.expiresAt > now) return resourceLimitsCache.value;
  if (resourceLimitsInFlight) return resourceLimitsInFlight;
  resourceLimitsInFlight = probeResourceLimits()
    .then((value) => {
      resourceLimitsCache = { value, expiresAt: Date.now() + 30_000 };
      return value;
    })
    .finally(() => {
      resourceLimitsInFlight = null;
    });
  return resourceLimitsInFlight;
}

const terminal = express.Router();
terminal.use(rateLimit);
terminal.get('/status', async (_req: Request, res: Response) => { const [persistence, isolation, resourceLimits] = await Promise.all([persistenceHealth(), getIsolationStatus(), getResourceLimitsStatus()]); return res.json({ ...terminalStatus(authConfigurationStatus().configured, persistence, isolation, resourceLimits, Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim())), persistence, isolation, resourceLimits, metrics: getWorkerRuntimeMetrics() }); });
terminal.post('/sessions', requireAuth(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
  const project = typeof req.body?.workspaceProjectId === 'string' ? req.body.workspaceProjectId.trim() : null;
  if (project && (project.length > 128 || !/^[A-Za-z0-9._:-]+$/.test(project))) return sendBlocked(res,'INVALID_REQUEST','workspaceProjectId ไม่ถูกต้อง',400);
  try { const session = await createSession(identity.subject,project); return res.status(201).json({ok:true,...session,approved:false,executionAllowed:false}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','ยังบันทึก Session ลง PostgreSQL ไม่ได้',503); }
});
terminal.post('/preflight', async (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
    const workspaceRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim() || '';
    const workerPolicy = workspaceRoot
      ? validateWorkerJob({
          command: validation.value.command,
          cwd: validation.value.cwd,
          workspaceRoot,
        })
      : null;
    if (workerPolicy && !workerPolicy.valid) {
      return sendBlocked(res, 'WORKER_POLICY_REJECTED', workerPolicy.reason, 400);
    }
  const persistence = await persistenceHealth();
    const [isolation, resourceLimits] = await Promise.all([getIsolationStatus(), getResourceLimitsStatus()]);
    const blockers = [
      ...(authConfigurationStatus().configured ? [] : ['AUTH_NOT_CONFIGURED']),
      ...(!persistence.configured
        ? ['PERSISTENCE_NOT_CONFIGURED']
        : !persistence.connected
          ? ['PERSISTENCE_NOT_CONNECTED']
          : []),
      ...(workspaceRoot ? [] : ['WORKSPACE_ROOT_NOT_CONFIGURED']),
      ...isolation.blockers,
      ...resourceLimits.blockers,
    ];
    const executionAllowed = blockers.length === 0;
    return res.status(200).json({
    ok: true, state: executionAllowed ? 'READY' : 'BLOCKED', preflight: 'VALIDATED_SHAPE_ONLY',
    approved: false, executionAllowed,
    workerPolicy: workerPolicy?.valid
      ? {
          validated: true,
          timeoutMs: workerPolicy.value.timeoutMs,
          maxOutputBytes: workerPolicy.value.maxOutputBytes,
          network: workerPolicy.value.network,
          shell: workerPolicy.value.shell,
        }
      : { validated: false, reason: 'WORKSPACE_ROOT_NOT_CONFIGURED' },
    blockers,
    isolation,
    resourceLimits,
      commandSha256: executionRequestSha256(validation.value),
    message: executionAllowed ? 'ตรวจรูปแบบคำขอแล้ว ระบบพร้อมรับ Execution ที่มี Approval รายคำสั่ง' : 'ตรวจรูปแบบคำขอแล้ว แต่ยังไม่อนุญาต Execute จนกว่า gate ทุกตัวจะผ่านจริง',
  });
});
terminal.post('/approvals', requireAdmin(), async (req: Request, res: Response) => {
  const b=req.body||{}, identity=(req as Request & {authIdentity?:{subject:string}}).authIdentity!;
  const reason=typeof b.reason==='string'?b.reason.trim():'';
  if (![b.sessionId,b.executionId].every((v:any)=>typeof v==='string'&&/^[0-9a-f-]{36}$/i.test(v)) ||
      typeof b.workspaceProjectId!=='string'||!/^[A-Za-z0-9._:-]{1,128}$/.test(b.workspaceProjectId) ||
      typeof b.commandSha256!=='string'||!/^[a-f0-9]{64}$/i.test(b.commandSha256) ||
      !['APPROVED','REJECTED'].includes(b.decision)||reason.length>1000)
    return sendBlocked(res,'INVALID_REQUEST','ข้อมูล Approval ไม่ถูกต้อง',400);
  try {
    const result=await decideApproval({sessionId:b.sessionId,executionId:b.executionId,workspaceProjectId:b.workspaceProjectId,commandSha256:b.commandSha256,decision:b.decision,reason,adminSubject:identity.subject});
    if ('error' in result) return sendBlocked(res,result.error ?? 'PERSISTENCE_UNAVAILABLE','Session ไม่พร้อมหรือ Execution ID นี้เคยถูกตัดสินแล้ว',409);
    return res.status(201).json({ok:true,...result,message:'บันทึกคำตัดสิน Admin แล้ว แต่ยังไม่อนุญาต Execute'});
  } catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','บันทึก Approval/Audit ไม่สำเร็จ',503); }
});
terminal.get('/audit/verify', requireAdmin(), async (_req: Request, res: Response) => { try { const audit = await verifyAuditChain(); return res.status(audit.valid ? 200 : 503).json({ ok:audit.valid, audit, approved:false, executionAllowed:false }); } catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','ตรวจสอบ Audit Store ไม่สำเร็จ',503); } });
terminal.get('/sessions/:sessionId/approvals', requireAuth(), async (req: Request, res: Response) => {
  const identity=(req as Request & {authIdentity?:{subject:string;roles:string[]}}).authIdentity!;
  if(!/^[0-9a-f-]{36}$/i.test(routeParam(req.params.sessionId))) return sendBlocked(res,'INVALID_REQUEST','Session ID ไม่ถูกต้อง',400);
  try { const approvals=await listSessionApprovals(routeParam(req.params.sessionId),identity.subject,isAdminIdentity(identity)); return res.json({ok:true,approvals,approved:false,executionAllowed:false}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','อ่าน Approval Store ไม่ได้',503); }
});
terminal.get('/history', requireAuth(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity!;
  const projectId = typeof req.query.projectId === 'string' && req.query.projectId.trim() ? req.query.projectId.trim() : undefined;
  const sessionId = typeof req.query.sessionId === 'string' && req.query.sessionId.trim() ? req.query.sessionId.trim() : undefined;
  const limitRaw = typeof req.query.limit === 'string' ? Number(req.query.limit) : 50;
  if (projectId && !/^[A-Za-z0-9._:-]{1,128}$/.test(projectId)) return sendBlocked(res, 'INVALID_REQUEST', 'projectId ไม่ถูกต้อง', 400);
  if (sessionId && !/^[0-9a-f-]{36}$/i.test(sessionId)) return sendBlocked(res, 'INVALID_REQUEST', 'sessionId ไม่ถูกต้อง', 400);
  try {
    const items = await listTerminalHistory(identity.subject, isAdminIdentity(identity), {
      workspaceProjectId: projectId,
      sessionId,
      limit: Number.isFinite(limitRaw) ? limitRaw : 50,
    });
    return res.json({ ok: true, items, approved: false, executionAllowed: false });
  } catch {
    return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'อ่านประวัติคำสั่งจาก Audit Store ไม่ได้', 503);
  }
});
terminal.get('/evidence', requireAuth(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
  const projectId = typeof req.query.projectId === 'string' ? req.query.projectId.trim() : '';
  const folder = typeof req.query.folder === 'string' && req.query.folder.trim() ? req.query.folder.trim() : '';
  if (!projectId || !/^[A-Za-z0-9._:-]{1,128}$/.test(projectId) || projectId === '.' || projectId === '..') {
    return sendBlocked(res, 'INVALID_REQUEST', 'projectId ไม่ถูกต้อง', 400);
  }
  if (folder && !/^[a-z][a-z-]*$/.test(folder)) {
    return sendBlocked(res, 'INVALID_REQUEST', 'folder ไม่ถูกต้อง', 400);
  }
  const relativeCwd = buildOwnerEvidenceRelativeCwd(identity.subject, projectId, folder);
  const workspaceRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim() || '';
  const result = await inspectWorkspaceEvidence(workspaceRoot, projectId, relativeCwd);
  if (!result.ok) {
    return sendBlocked(res, result.code, result.message, result.code === 'CWD_OUTSIDE_WORKSPACE' ? 403 : 503);
  }
  return res.json({ ...result, ownerScoped: true, approved: false, executionAllowed: false });
});
terminal.post('/executions', requireAuth(), async (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
  const redactedCmd = redactCommandSecrets(validation.value.command);
  const workspaceRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim() || '';
  const workerPolicy = workspaceRoot
    ? validateWorkerJob({ command: validation.value.command, cwd: validation.value.cwd, workspaceRoot })
    : null;
  if (workerPolicy && !workerPolicy.valid) {
    return sendBlocked(res, 'WORKER_POLICY_REJECTED', workerPolicy.reason, 400);
  }
  const [persistence, isolation, resourceLimits] = await Promise.all([persistenceHealth(), getIsolationStatus(), getResourceLimitsStatus()]);
  const commandSha256 = executionRequestSha256(validation.value);
  const blockers: string[] = [
    ...(!persistence.configured ? ['PERSISTENCE_NOT_CONFIGURED'] : !persistence.connected ? ['PERSISTENCE_NOT_CONNECTED'] : []),
    ...(workspaceRoot ? [] : ['WORKSPACE_ROOT_NOT_CONFIGURED']),
    ...isolation.blockers,
    ...resourceLimits.blockers,
  ];
  if (blockers.length === 0 && workerPolicy && workerPolicy.valid) {
    let claim: Awaited<ReturnType<typeof claimApproval>>;
    try {
      claim = await claimApproval({
        sessionId: validation.value.sessionId,
        executionId: validation.value.executionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        commandSha256,
        requesterSubject: identity.subject,
      });
    } catch {
      return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'Claim Approval ไม่สำเร็จ จึงไม่ Execute', 503);
    }
    if (!claim.ok) {
      const auditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_BLOCKED', validation.value.executionId, {
        sessionId: validation.value.sessionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        command: redactedCmd.sanitized,
        wasRedacted: redactedCmd.redacted,
        cwd: validation.value.cwd,
        commandSha256,
        reason: claim.error,
      });
      if (!auditRecorded) {
        return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึก Audit ไม่สำเร็จ จึงหยุดคำขอ', 503);
      }
      return res.status(409).json({
        ok: false, state: 'BLOCKED', code: 'APPROVAL_NOT_GRANTED',
        message: 'ไม่มี Approval ที่ใช้ได้สำหรับคำสั่งนี้ จึงไม่ Execute',
        approved: false, executionAllowed: false, approvalVerified: false,
        commandSha256, blockers: [claim.error], isolation, resourceLimits, persistence,
      });
    }
    try {
      const startAuditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_STARTED', validation.value.executionId, {
        sessionId: validation.value.sessionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        command: redactedCmd.sanitized,
        wasRedacted: redactedCmd.redacted,
        cwd: validation.value.cwd,
        commandSha256,
      });
      if (!startAuditRecorded) {
        return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึก Audit ก่อนเริ่ม Execution ไม่สำเร็จ จึงไม่ Execute', 503);
      }
      const execution = await runWorkerJob(workerPolicy.value, {
        executionId: validation.value.executionId,
        ownerSubject: identity.subject,
        sessionId: validation.value.sessionId,
        workspaceProjectId: validation.value.workspaceProjectId,
      });
      const eventType = execution.status === 'COMPLETED'
        ? 'EXECUTION_COMPLETED'
        : execution.status === 'STOPPED' || execution.status === 'CANCELLED'
          ? 'EXECUTION_STOPPED'
          : 'EXECUTION_FAILED';
      const completionAuditRecorded = await safeRecordExecutionAudit(identity.subject, eventType, validation.value.executionId, {
        sessionId: validation.value.sessionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        command: redactedCmd.sanitized,
        wasRedacted: redactedCmd.redacted,
        cwd: validation.value.cwd,
        commandSha256,
        status: execution.status,
        exitCode: execution.exitCode,
        durationMs: execution.durationMs,
        outputBytes: execution.outputBytes,
      });
      if (!completionAuditRecorded) {
        return res.status(503).json({
          ok: false,
          state: 'BLOCKED',
          code: 'AUDIT_UNAVAILABLE',
          message: 'Worker ทำงานแล้ว แต่บันทึกผล Audit ไม่สำเร็จ จึงไม่รายงาน Execution ว่าสำเร็จ',
          approved: true,
          executionAllowed: false,
          approvalVerified: true,
          executionMayHaveCompleted: execution.status === 'COMPLETED',
          executionStatus: execution.status,
          commandSha256,
        });
      }
      return res.status(200).json({
        ok: true, state: execution.status, code: 'EXECUTED',
        message: 'Execute ผ่าน Isolated Worker แล้ว',
        approved: true, executionAllowed: true, approvalVerified: true,
        commandSha256, blockers: [], execution, isolation, resourceLimits, persistence,
      });
    } catch {
      const failureAuditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_FAILED', validation.value.executionId, {
        sessionId: validation.value.sessionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        command: redactedCmd.sanitized,
        wasRedacted: redactedCmd.redacted,
        cwd: validation.value.cwd,
        commandSha256,
        reason: 'WORKER_EXECUTION_FAILED',
      });
      if (!failureAuditRecorded) {
        return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'Execution ล้มเหลวและบันทึก Audit ไม่สำเร็จ ต้องตรวจสอบสถานะก่อนลองใหม่', 503);
      }
      return res.status(500).json({
        ok: false, state: 'FAILED', code: 'WORKER_EXECUTION_FAILED',
        message: 'Approval ถูกใช้ไปแล้ว แต่ Worker ทำงานไม่สำเร็จ ต้องขอ Approval ใหม่หากจะลองอีกครั้ง',
        approved: true, executionAllowed: true, approvalVerified: true,
        commandSha256, blockers: [], isolation, resourceLimits, persistence,
      });
    }
  }
  let approvalVerified = false;
  let approvalError: string | null = null;
  if (persistence.connected) {
    try {
      const approval = await verifyApproval({
        sessionId: validation.value.sessionId,
        executionId: validation.value.executionId,
        workspaceProjectId: validation.value.workspaceProjectId,
        commandSha256,
        requesterSubject: identity.subject,
      });
      approvalVerified = approval.ok;
      if (!approval.ok) approvalError = approval.error;
    } catch {
      approvalError = 'PERSISTENCE_UNAVAILABLE';
    }
  } else {
    approvalError = persistence.configured ? 'PERSISTENCE_NOT_CONNECTED' : 'PERSISTENCE_NOT_CONFIGURED';
  }
  if (!approvalVerified && approvalError && !blockers.includes(approvalError)) blockers.push(approvalError);
  return res.status(409).json({
    ok: false,
    state: 'BLOCKED',
    code: 'EXECUTION_DISABLED',
    message: 'Gate ยังไม่ครบ จึงไม่ Execute',
    approved: false,
    executionAllowed: false,
    approvalVerified,
    commandSha256,
    blockers,
    isolation,
    resourceLimits,
    persistence,
  });
});
terminal.post('/executions/stream', requireAuth(), async (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
  const redactedCmd = redactCommandSecrets(validation.value.command);
  const workspaceRoot = process.env.ZYRQUEN_WORKSPACE_ROOT?.trim() || '';
  const workerPolicy = workspaceRoot
    ? validateWorkerJob({ command: validation.value.command, cwd: validation.value.cwd, workspaceRoot })
    : null;
  if (workerPolicy && !workerPolicy.valid) {
    return sendBlocked(res, 'WORKER_POLICY_REJECTED', workerPolicy.reason, 400);
  }
  const [persistence, isolation, resourceLimits] = await Promise.all([persistenceHealth(), getIsolationStatus(), getResourceLimitsStatus()]);
  const commandSha256 = executionRequestSha256(validation.value);
  const blockers: string[] = [
    ...(!persistence.configured ? ['PERSISTENCE_NOT_CONFIGURED'] : !persistence.connected ? ['PERSISTENCE_NOT_CONNECTED'] : []),
    ...(workspaceRoot ? [] : ['WORKSPACE_ROOT_NOT_CONFIGURED']),
    ...isolation.blockers,
    ...resourceLimits.blockers,
  ];
  if (blockers.length > 0 || !workerPolicy || !workerPolicy.valid) {
    return res.status(409).json({
      ok: false, state: 'BLOCKED', code: 'EXECUTION_DISABLED',
      message: 'Gate ยังไม่ครบ จึงไม่ Execute',
      approved: false, executionAllowed: false, commandSha256, blockers, isolation, resourceLimits, persistence,
    });
  }
  let claim: Awaited<ReturnType<typeof claimApproval>>;
  try {
    claim = await claimApproval({
      sessionId: validation.value.sessionId,
      executionId: validation.value.executionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      commandSha256,
      requesterSubject: identity.subject,
    });
  } catch {
    return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'Claim Approval ไม่สำเร็จ จึงไม่ Execute', 503);
  }
  if (!claim.ok) {
    const auditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_BLOCKED', validation.value.executionId, {
      sessionId: validation.value.sessionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      command: redactedCmd.sanitized,
      wasRedacted: redactedCmd.redacted,
      cwd: validation.value.cwd,
      commandSha256,
      reason: claim.error,
    });
    if (!auditRecorded) {
      return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึก Audit ไม่สำเร็จ จึงหยุดคำขอ', 503);
    }
    return res.status(409).json({
      ok: false, state: 'BLOCKED', code: 'APPROVAL_NOT_GRANTED',
      message: 'ไม่มี Approval ที่ใช้ได้สำหรับคำสั่งนี้ จึงไม่ Execute',
      approved: false, executionAllowed: false, commandSha256, blockers: [claim.error], isolation, resourceLimits, persistence,
    });
  }

  res.status(200);
  res.setHeader('Content-Type', 'application/x-ndjson; charset=utf-8');
  res.setHeader('X-Accel-Buffering', 'no');
  res.setHeader('Cache-Control', 'no-store');
  res.flushHeaders?.();

  let streamClosed = false;
  let executionFinished = false;
  const writeEvent = (payload: Record<string, unknown>) => {
    if (streamClosed || res.writableEnded) return;
    try {
      res.write(`${JSON.stringify(payload)}\n`);
    } catch {
      streamClosed = true;
    }
  };
  res.on('close', () => {
    if (!res.writableEnded) {
      streamClosed = true;
      if (!executionFinished) {
        void stopWorkerExecution(validation.value.executionId, identity.subject, true, 500);
      }
    }
  });

  writeEvent({
    type: 'queued',
    executionId: validation.value.executionId,
    sessionId: validation.value.sessionId,
    commandSha256,
    timestamp: new Date().toISOString(),
  });

  try {
    const startAuditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_STARTED', validation.value.executionId, {
      sessionId: validation.value.sessionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      command: redactedCmd.sanitized,
      wasRedacted: redactedCmd.redacted,
      cwd: validation.value.cwd,
      commandSha256,
    });
    if (!startAuditRecorded) {
      executionFinished = true;
      writeEvent({ type: 'error', ok: false, state: 'BLOCKED', code: 'AUDIT_UNAVAILABLE',
        message: 'บันทึก Audit ก่อนเริ่ม Execution ไม่สำเร็จ จึงไม่ Execute',
        approved: false, executionAllowed: false });
      return;
    }
    const execution = await runWorkerJob(workerPolicy.value, {
      executionId: validation.value.executionId,
      ownerSubject: identity.subject,
      sessionId: validation.value.sessionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      onStart: (info) => {
        writeEvent({ type: 'started', executionId: info.executionId, startedAt: info.startedAt });
      },
      onChunk: (chunk) => {
        writeEvent({ type: 'chunk', stream: chunk.stream, text: chunk.text, bytes: chunk.bytes, timestamp: chunk.timestamp });
      },
    });
    executionFinished = true;
    const eventType = execution.status === 'COMPLETED'
      ? 'EXECUTION_COMPLETED'
      : execution.status === 'STOPPED' || execution.status === 'CANCELLED'
        ? 'EXECUTION_STOPPED'
        : 'EXECUTION_FAILED';
    const completionAuditRecorded = await safeRecordExecutionAudit(identity.subject, eventType, validation.value.executionId, {
      sessionId: validation.value.sessionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      command: redactedCmd.sanitized,
      wasRedacted: redactedCmd.redacted,
      cwd: validation.value.cwd,
      commandSha256,
      status: execution.status,
      exitCode: execution.exitCode,
      durationMs: execution.durationMs,
      outputBytes: execution.outputBytes,
    });
    if (!completionAuditRecorded) {
      writeEvent({ type: 'error', ok: false, state: 'BLOCKED', code: 'AUDIT_UNAVAILABLE',
        message: 'Worker ทำงานแล้ว แต่บันทึกผล Audit ไม่สำเร็จ จึงไม่รายงาน Execution ว่าสำเร็จ',
        approved: true, executionAllowed: false,
        executionMayHaveCompleted: execution.status === 'COMPLETED',
        executionStatus: execution.status, commandSha256 });
      return;
    }
    writeEvent({
      type: 'result',
      ok: true,
      state: execution.status,
      approved: true,
      executionAllowed: true,
      approvalVerified: true,
      commandSha256,
      execution,
    });
  } catch {
    executionFinished = true;
    const failureAuditRecorded = await safeRecordExecutionAudit(identity.subject, 'EXECUTION_FAILED', validation.value.executionId, {
      sessionId: validation.value.sessionId,
      workspaceProjectId: validation.value.workspaceProjectId,
      command: redactedCmd.sanitized,
      wasRedacted: redactedCmd.redacted,
      cwd: validation.value.cwd,
      commandSha256,
      reason: 'WORKER_EXECUTION_FAILED',
    });
    if (!failureAuditRecorded) {
      writeEvent({ type: 'error', ok: false, state: 'BLOCKED', code: 'AUDIT_UNAVAILABLE',
        message: 'Execution ล้มเหลวและบันทึก Audit ไม่สำเร็จ ต้องตรวจสอบสถานะก่อนลองใหม่',
        approved: true, executionAllowed: false, commandSha256 });
      return;
    }
    writeEvent({
      type: 'error',
      ok: false,
      state: 'FAILED',
      code: 'WORKER_EXECUTION_FAILED',
      message: 'Approval ถูกใช้ไปแล้ว แต่ Worker ทำงานไม่สำเร็จ',
    });
  } finally {
    if (!res.writableEnded) res.end();
  }
});
terminal.get('/executions/:executionId', requireAuth(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity!;
  if (!/^[0-9a-f-]{36}$/i.test(routeParam(req.params.executionId))) {
    return sendBlocked(res, 'INVALID_REQUEST', 'executionId ไม่ถูกต้อง', 400);
  }
  const snapshot = getExecutionSnapshot(routeParam(req.params.executionId), identity.subject, isAdminIdentity(identity));
  if (!snapshot.ok) {
    return sendBlocked(
      res,
      snapshot.code === 'FORBIDDEN' ? 'FORBIDDEN' : 'EXECUTION_NOT_FOUND',
      snapshot.code === 'FORBIDDEN' ? 'ไม่มีสิทธิ์ตรวจสอบ Execution นี้' : 'ไม่พบ Execution ที่กำลังทำงานหรือเพิ่งสิ้นสุด',
      snapshot.code === 'FORBIDDEN' ? 403 : 404,
    );
  }
  return res.json({ ok: true, execution: snapshot.execution, approved: false, executionAllowed: false });
});
terminal.post('/executions/:executionId/stop', requireAuth(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity!;
  if (!/^[0-9a-f-]{36}$/i.test(routeParam(req.params.executionId))) {
    return sendBlocked(res, 'INVALID_REQUEST', 'executionId ไม่ถูกต้อง', 400);
  }
  const result = await stopWorkerExecution(routeParam(req.params.executionId), identity.subject, isAdminIdentity(identity), 2_000);
  if (!result.ok) {
    return sendBlocked(
      res,
      result.code === 'FORBIDDEN' ? 'FORBIDDEN' : 'EXECUTION_NOT_FOUND',
      result.code === 'FORBIDDEN' ? 'ไม่มีสิทธิ์หยุด Execution นี้' : 'ไม่พบ Process ที่กำลังทำงานสำหรับ Execution ID นี้',
      result.code === 'FORBIDDEN' ? 403 : 404,
    );
  }
  return res.status(result.confirmed ? 200 : 202).json({
    ok: true,
    confirmed: result.confirmed,
    state: result.confirmed ? result.execution.state : 'STOPPING',
    execution: result.execution,
    message: result.confirmed
      ? 'ยืนยันว่า Process สิ้นสุดแล้ว'
      : 'ส่งสัญญาณหยุดแล้ว แต่ยังรอ Process ปิดตัวจริง',
    approved: false,
    executionAllowed: false,
  });
});

app.use('/api/terminal', terminal);

app.get('/api/workspace/status', async (_req: Request, res: Response) => {
  const authentication = authConfigurationStatus();
  const persistence = await persistenceHealth();
  const blockers = [
    ...(!authentication.configured ? ['AUTH_NOT_CONFIGURED'] : []),
    ...(!persistence.configured ? ['PERSISTENCE_NOT_CONFIGURED'] : []),
    ...(persistence.configured && !persistence.connected ? ['PERSISTENCE_NOT_CONNECTED'] : []),
  ];
  return res.json({
    ok: true,
    state: blockers.length === 0 ? 'READY' : 'BLOCKED',
    authentication,
    persistence,
    blockers,
    dataSource: cloudSqlConfigured() ? 'cloudsql-postgresql' : 'postgresql',
    approved: false,
    executionAllowed: false,
  });
});
app.use('/api/workspace', workspaceRouter);
app.use('/api/workflow', workflowRouter);
app.use('/api/datasets', rateLimit, datasetRouter);

const cloudRouter = express.Router();
cloudRouter.use(rateLimit);
cloudRouter.use(requireFirebaseAuth);
cloudRouter.get('/me', async (req: FirebaseAuthRequest, res: Response) => {
  try {
    const uid = req.user!.uid;
    const email = req.user!.email ?? '';
    const user = await getOrCreateUser(uid, email);
    return res.json({ ok: true, user: { id: user.id, uid: user.uid, email: user.email } });
  } catch (error) {
    console.error('Failed to sync Firebase user:', error);
    return res.status(500).json({ ok: false, error: 'Database query failed. Please try again later.' });
  }
});
cloudRouter.get('/notes', async (req: FirebaseAuthRequest, res: Response) => {
  try {
    const uid = req.user!.uid;
    const email = req.user!.email ?? '';
    await getOrCreateUser(uid, email);
    const notes = await listWorkspaceNotesForUid(uid);
    return res.json({ ok: true, notes });
  } catch (error) {
    console.error('Failed to fetch cloud notes:', error);
    return res.status(500).json({ ok: false, error: 'Database query failed. Please try again later.' });
  }
});
cloudRouter.post('/notes', async (req: FirebaseAuthRequest, res: Response) => {
  const title = typeof req.body?.title === 'string' ? req.body.title.trim() : '';
  const content = typeof req.body?.content === 'string' ? req.body.content.trim() : '';
  if (!title || title.length > 200 || content.length > 10000) {
    return res.status(400).json({ ok: false, error: 'Invalid note title or content.' });
  }
  try {
    const uid = req.user!.uid;
    const email = req.user!.email ?? '';
    const note = await createWorkspaceNoteForUid(uid, email, title, content);
    return res.status(201).json({ ok: true, note });
  } catch (error) {
    console.error('Failed to create cloud note:', error);
    return res.status(500).json({ ok: false, error: 'Database query failed. Please try again later.' });
  }
});
cloudRouter.delete('/notes/:noteId', async (req: FirebaseAuthRequest, res: Response) => {
  const noteId = Number(routeParam(req.params.noteId));
  if (!Number.isInteger(noteId) || noteId <= 0) {
    return res.status(400).json({ ok: false, error: 'Invalid note ID.' });
  }
  try {
    const deleted = await deleteWorkspaceNoteForUid(req.user!.uid, noteId);
    if (!deleted) return res.status(404).json({ ok: false, error: 'Note not found.' });
    return res.json({ ok: true, deleted: true });
  } catch (error) {
    console.error('Failed to delete cloud note:', error);
    return res.status(500).json({ ok: false, error: 'Database query failed. Please try again later.' });
  }
});
app.use('/api/cloud', cloudRouter);

const appBuilderRouter = express.Router();

appBuilderRouter.get('/status', async (_req: Request, res: Response) => {
  const storage = probeSandboxStorage();
  const android = probeAndroidToolchain();
  const [persistence, isolation, resourceLimits] = await Promise.all([
    persistenceHealth(),
    getIsolationStatus(),
    getResourceLimitsStatus(),
  ]);
  const worker = terminalStatus(
    authConfigurationStatus().configured,
    persistence,
    isolation,
    resourceLimits,
    Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim()),
  );
  res.json({
    ok: true,
    storage,
    android,
    worker: {
      controlPlane: worker.controlPlane,
      execution: worker.execution,
      executionAllowed: worker.executionAllowed,
      blockers: worker.blockers,
    },
    allowedWebDependencies: [...ALLOWED_WEB_DEPENDENCIES],
    approved: false,
    executionAllowed: false,
  });
});

appBuilderRouter.use(rateLimit);
appBuilderRouter.use(requireAuth());
appBuilderRouter.use((req: Request, res: Response, next: NextFunction) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  if (!identity?.subject) {
    return sendBlocked(res, 'FORBIDDEN', 'ไม่พบตัวตนผู้ใช้ที่ยืนยันแล้ว', 403);
  }
  return runWithWorkspaceOwner(identity.subject, () => next());
});

appBuilderRouter.get('/workspaces', async (_req: Request, res: Response) => {
  try {
    const workspaces = await listWorkspaces();
    res.json({ ok: true, ownerScoped: true, workspaces, storage: probeSandboxStorage() });
  } catch (err) {
    res.status(400).json({ ok: false, code: err instanceof Error ? err.message : 'WORKSPACE_LIST_FAILED' });
  }
});

appBuilderRouter.post('/workspaces', async (req: Request, res: Response) => {
  try {
    const workspaceId = typeof req.body?.workspaceId === 'string' ? req.body.workspaceId : '';
    const wsPath = await resolveWorkspaceDir(workspaceId, true);
    res.status(201).json({ ok: true, workspaceId: workspaceId.trim(), path: wsPath });
  } catch (err) {
    res.status(400).json({ ok: false, code: err instanceof Error ? err.message : 'WORKSPACE_CREATE_FAILED' });
  }
});

appBuilderRouter.post('/plan', async (req: Request, res: Response) => {
  try {
    const goal = typeof req.body?.goal === 'string' ? req.body.goal : '';
    const workspaceId = typeof req.body?.workspaceId === 'string' ? req.body.workspaceId : undefined;
    const spec = req.body?.spec;
    const result = await planAppFromPrompt(goal, workspaceId, spec);
    if (result.ambiguous) {
      return res.json({
        ok: true,
        status: 'NEEDS_SPEC',
        ambiguous: true,
        clarificationQuestions: result.clarificationQuestions,
        approved: false,
        executionAllowed: false,
        plan: null,
      });
    }
    return res.json({ ok: true, status: 'AWAITING_APPROVAL', ambiguous: false, plan: result.plan });
  } catch (err) {
    return res.status(400).json({ ok: false, code: err instanceof Error ? err.message : 'PLAN_FAILED' });
  }
});

appBuilderRouter.post('/apply', async (req: Request, res: Response) => {
  try {
    const workspaceId = typeof req.body?.workspaceId === 'string' ? req.body.workspaceId : '';
    const planId = typeof req.body?.planId === 'string' ? req.body.planId : '';
    const planSha256 = typeof req.body?.planSha256 === 'string' ? req.body.planSha256 : '';
    const confirmedByButton = req.body?.confirmedByButton === true;
    const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
    const result = await applyApprovedPlan({
      workspaceId,
      planId,
      planSha256,
      confirmedByButton,
      actor: identity.subject,
    });
    const [persistence, isolation, resourceLimits] = await Promise.all([
      persistenceHealth(),
      getIsolationStatus(),
      getResourceLimitsStatus(),
    ]);
    const worker = terminalStatus(
      authConfigurationStatus().configured,
      persistence,
      isolation,
      resourceLimits,
      Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim()),
    );
    res.json({
      ok: true,
      ...result,
      buildGate: {
        ready: worker.executionAllowed,
        state: worker.executionAllowed ? 'READY' : 'BLOCKED',
        blockers: worker.blockers,
        android: probeAndroidToolchain(),
      },
    });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'APPLY_FAILED';
    const status = code === 'APPROVAL_REQUIRED' || code === 'PLAN_HASH_MISMATCH' ? 403 : 400;
    res.status(status).json({ ok: false, code, approved: false, executionAllowed: false });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/files', async (req: Request, res: Response) => {
  try {
    const files = await listWorkspaceFiles(routeParam(req.params.workspaceId));
    const snapshots = await listSnapshots(routeParam(req.params.workspaceId));
    res.json({ ok: true, workspaceId: req.params.workspaceId, files, snapshots });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'LIST_FILES_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/snapshots/:snapshotId/diff', async (req: Request, res: Response) => {
  try {
    const result = await getSnapshotDiff(routeParam(req.params.workspaceId), routeParam(req.params.snapshotId));
    res.json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'DIFF_READ_FAILED';
    const status = code === 'WORKSPACE_NOT_FOUND' || code === 'DIFF_NOT_FOUND' ? 404 : 400;
    res.status(status).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/file', async (req: Request, res: Response) => {
  try {
    const relPath = typeof req.query.path === 'string' ? req.query.path : '';
    const file = await readWorkspaceFile(routeParam(req.params.workspaceId), relPath);
    res.json({ ok: true, workspaceId: req.params.workspaceId, file });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'READ_FILE_FAILED';
    res.status(code === 'FILE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.put('/workspaces/:workspaceId/file', async (req: Request, res: Response) => {
  try {
    const relPath = typeof req.body?.path === 'string' ? req.body.path : '';
    const content = typeof req.body?.content === 'string' ? req.body.content : '';
    const reason = typeof req.body?.reason === 'string' ? req.body.reason : 'manual_edit';
    const result = await writeWorkspaceFileWithSnapshot(routeParam(req.params.workspaceId), relPath, content, reason);
    res.json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    res.status(400).json({ ok: false, code: err instanceof Error ? err.message : 'WRITE_FILE_FAILED' });
  }
});

appBuilderRouter.post('/workspaces/:workspaceId/file', async (req: Request, res: Response) => {
  try {
    const relPath = typeof req.body?.path === 'string' ? req.body.path : '';
    const content = typeof req.body?.content === 'string' ? req.body.content : '';
    const reason = typeof req.body?.reason === 'string' ? req.body.reason : 'ui_create';
    const result = await createWorkspaceFileWithSnapshot(routeParam(req.params.workspaceId), relPath, content, reason);
    res.status(201).json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'CREATE_FILE_FAILED';
    res.status(code === 'FILE_ALREADY_EXISTS' ? 409 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.delete('/workspaces/:workspaceId/file', async (req: Request, res: Response) => {
  try {
    const relPath =
      typeof req.query.path === 'string'
        ? req.query.path
        : typeof req.body?.path === 'string'
          ? req.body.path
          : '';
    const reason = typeof req.body?.reason === 'string' ? req.body.reason : 'ui_delete';
    const result = await deleteWorkspaceFileWithSnapshot(routeParam(req.params.workspaceId), relPath, reason);
    res.json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'DELETE_FILE_FAILED';
    res.status(code === 'FILE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/search', async (req: Request, res: Response) => {
  try {
    const q = typeof req.query.q === 'string' ? req.query.q : '';
    const result = await searchWorkspaceFiles(routeParam(req.params.workspaceId), q);
    res.json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    const code = err instanceof Error ? err.message : 'SEARCH_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.post('/workspaces/:workspaceId/diagnose', async (req: Request, res: Response) => {
  try {
    const report = await diagnoseAndProposeRepairs(routeParam(req.params.workspaceId));
    res.json(report);
  } catch (err) {
    const code = err instanceof Error ? err.message : 'DIAGNOSE_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/preview', async (req: Request, res: Response) => {
  try {
    const preview = await buildSandboxPreviewHtml(routeParam(req.params.workspaceId));
    res.json(preview);
  } catch (err) {
    const typed = err as Error & { verifyReport?: unknown; repairProposals?: unknown };
    const code = typed?.message || 'PREVIEW_FAILED';
    const status =
      code === 'WORKSPACE_NOT_FOUND'
        ? 404
        : code === 'PREVIEW_BLOCKED_BY_VERIFY'
          ? 422
          : 400;
    res.status(status).json({
      ok: false,
      code,
      mode: 'client_sandbox_esbuild',
      isWorkerBuild: false,
      verifyReport: typed?.verifyReport ?? null,
      repairProposals: typed?.repairProposals ?? [],
    });
  }
});

appBuilderRouter.post('/workspaces/:workspaceId/rollback', async (req: Request, res: Response) => {
  try {
    const snapshotId = typeof req.body?.snapshotId === 'string' ? req.body.snapshotId : '';
    const result = await rollbackSnapshot(routeParam(req.params.workspaceId), snapshotId);
    res.json({ ok: true, workspaceId: req.params.workspaceId, ...result });
  } catch (err) {
    res.status(400).json({ ok: false, code: err instanceof Error ? err.message : 'ROLLBACK_FAILED' });
  }
});

appBuilderRouter.post('/workspaces/:workspaceId/verify', flaggedRouteRateLimiter, async (req: Request, res: Response) => {
  try {
    const report = await verifyWorkspaceCode(routeParam(req.params.workspaceId));
    res.json(report);
  } catch (err) {
    const code = err instanceof Error ? err.message : 'VERIFY_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/export.zip', flaggedRouteRateLimiter, async (req: Request, res: Response) => {
  try {
    const [exported, verify] = await Promise.all([
      exportWorkspaceZip(routeParam(req.params.workspaceId)),
      verifyWorkspaceCode(routeParam(req.params.workspaceId)).catch(() => null),
    ]);
    const issueCount = verify
      ? verify.syntaxErrors.length +
        verify.dependencyViolations.length +
        verify.secretFindings.length +
        verify.dangerousFindings.length
      : -1;
    res.setHeader('Content-Type', 'application/zip');
    res.setHeader('Content-Disposition', `attachment; filename="${exported.filename}"`);
    res.setHeader('X-Content-SHA256', exported.sha256);
    res.setHeader('X-Export-File-Count', String(exported.fileCount));
    res.setHeader('X-Export-Skipped-Count', String(exported.skippedFiles.length));
    res.setHeader('X-Verify-Ok', verify ? String(verify.ok) : 'unknown');
    res.setHeader('X-Verify-Issues', String(issueCount));
    res.setHeader('Content-Length', String(exported.bytes));
    res.end(exported.buffer);
  } catch (err) {
    const code = err instanceof Error ? err.message : 'EXPORT_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.get('/workspaces/:workspaceId/export.sha256', async (req: Request, res: Response) => {
  try {
    const exported = await exportWorkspaceZip(routeParam(req.params.workspaceId));
    res.setHeader('Content-Type', 'text/plain; charset=utf-8');
    res.setHeader('Content-Disposition', `attachment; filename="${exported.filename}.sha256"`);
    res.setHeader('X-Content-SHA256', exported.sha256);
    res.send(`${exported.sha256}  ${exported.filename}\n`);
  } catch (err) {
    const code = err instanceof Error ? err.message : 'EXPORT_FAILED';
    res.status(code === 'WORKSPACE_NOT_FOUND' ? 404 : 400).json({ ok: false, code });
  }
});

appBuilderRouter.post('/workspaces/:workspaceId/build', async (req: Request, res: Response) => {
  const target = req.body?.target === 'android' ? 'android' : 'web';
  const [persistence, isolation, resourceLimits] = await Promise.all([
    persistenceHealth(),
    getIsolationStatus(),
    getResourceLimitsStatus(),
  ]);
  const worker = terminalStatus(
    authConfigurationStatus().configured,
    persistence,
    isolation,
    resourceLimits,
    Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim()),
  );
  const android = probeAndroidToolchain();
  const blockers = [
    ...worker.blockers,
    ...(target === 'android' ? android.blockers : []),
  ];
  // Never fake a build or preview when Worker security gate or Android toolchain is not ready
  return res.status(409).json({
    ok: false,
    code: target === 'android' ? 'ANDROID_BUILD_BLOCKED' : 'BUILD_BLOCKED',
    target,
    message:
      target === 'android'
        ? 'ไม่สามารถ Build APK ได้: ยังไม่ผ่านประตูความปลอดภัย Worker และ/หรือขาด Android SDK/Gradle'
        : 'ไม่สามารถ Build/Preview Web App ได้: ประตูความปลอดภัย Worker ยัง BLOCKED (Fail-closed)',
    blockers: [...new Set(blockers)],
    android,
    approved: false,
    executionAllowed: false,
  });
});

app.use('/api/app-builder', appBuilderRouter);

const auth = express.Router();
auth.get('/status', (_req: Request, res: Response) => res.json({ ok: true, ...authConfigurationStatus() }));
auth.get('/config', (_req: Request, res: Response) => res.json({ ok: true, ...readPublicAuthConfig() }));
auth.get('/me', requireAuth(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity;
  const adminConfig = process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || DEFAULT_AUTH_ENV.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE;
  res.json({ ok: true, subject: identity?.subject, isAdmin: Boolean(identity?.roles.includes(adminConfig)) });
});
auth.get('/admin-check', requireAdmin(), (_req: Request, res: Response) => res.json({ ok: true, adminVerified: true }));
app.use('/api/auth', auth);

async function computeLiveTerminalStatus(req: Request) {
  const [persistence, authCheck] = await Promise.all([
    persistenceHealth(),
    verifyOptionalBearerIdentity(req),
  ]);
  const caps = probeLiveTerminalCapabilities();
  const authConfigured = authCheck.status !== 'NOT_CONFIGURED';
  const isAdmin = authCheck.status === 'AUTHENTICATED' && authCheck.isAdmin;

  let reason: string | null = null;
  if (!authConfigured) reason = 'AUTH_NOT_CONFIGURED';
  else if (authCheck.status === 'ANONYMOUS') reason = 'ADMIN_AUTH_REQUIRED';
  else if (authCheck.status === 'INVALID') reason = 'INVALID_OR_EXPIRED_TOKEN';
  else if (!isAdmin) reason = 'ADMIN_ROLE_REQUIRED';
  else if (!persistence.connected) reason = 'PERSISTENCE_NOT_CONNECTED';
  else if (!caps.available) reason = caps.reason || 'TERMINAL_UNAVAILABLE';

  const executionAllowed = Boolean(
    authConfigured && isAdmin && persistence.connected && caps.available,
  );

  return {
    persistence,
    caps,
    authConfigured,
    isAdmin,
    executionAllowed,
    reason,
  };
}

const liveTerminal = express.Router();
liveTerminal.use(rateLimit);

liveTerminal.get('/status', async (req: Request, res: Response) => {
  const st = await computeLiveTerminalStatus(req);
  return res.json({
    ok: true,
    available: st.caps.available,
    backend: st.caps.backend,
    ptySupported: st.caps.ptySupported,
    workspaceRoot: st.caps.workspaceRoot,
    workspaceSource: st.caps.workspaceSource,
    authConfigured: st.authConfigured,
    persistenceConnected: st.persistence.connected,
    isAdmin: st.isAdmin,
    executionAllowed: st.executionAllowed,
    reason: st.reason,
  });
});

liveTerminal.post('/sessions', requireAdmin(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  if (!identity?.subject) return sendBlocked(res, 'FORBIDDEN', 'ไม่พบตัวตนผู้ใช้งาน', 403);
  const persistence = await persistenceHealth();
  if (!persistence.connected) {
    return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'ฐานข้อมูล Audit (Cloud SQL) ยังไม่พร้อมใช้งาน', 503);
  }
  try {
    const caps = probeLiveTerminalCapabilities();
    const session = createLiveTerminalSession(identity.subject);
    return res.status(201).json({
      ok: true,
      sessionId: session.id,
      cwd: session.cwd,
      workspaceRoot: session.workspaceRoot,
      workspaceSource: caps.workspaceSource,
      backend: caps.backend,
      ptySupported: caps.ptySupported,
      cols: session.cols,
      rows: session.rows,
      createdAt: session.createdAt,
    });
  } catch (err) {
    const msg = err instanceof Error ? err.message : 'TERMINAL_UNAVAILABLE';
    return res.status(503).json({
      ok: false,
      state: 'BLOCKED',
      code: msg,
      message: `ไม่สามารถเปิด Terminal ได้: ${msg}`,
      executionAllowed: false,
    });
  }
});

liveTerminal.get('/sessions/:sessionId/history', requireAdmin(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  const sessionId = String(req.params.sessionId || '');
  const session = identity ? getLiveTerminalSession(sessionId, identity.subject) : null;
  if (!session) {
    return sendBlocked(res, 'SESSION_NOT_FOUND_OR_INACTIVE', 'ไม่พบ session ของ Terminal หรือหมดอายุแล้ว', 404);
  }
  let auditEntries: Awaited<ReturnType<typeof listTerminalHistory>> = [];
  try {
    const raw = await listTerminalHistory(identity!.subject, true, { sessionId, limit: 50 });
    auditEntries = raw;
  } catch {
    auditEntries = [];
  }
  return res.json({
    ok: true,
    sessionId: session.id,
    cwd: session.cwd,
    history: session.history,
    auditEntries,
  });
});

liveTerminal.post('/sessions/:sessionId/resize', requireAdmin(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  const sessionId = String(req.params.sessionId || '');
  const session = identity ? getLiveTerminalSession(sessionId, identity.subject) : null;
  if (!session) {
    return sendBlocked(res, 'SESSION_NOT_FOUND_OR_INACTIVE', 'ไม่พบ session ของ Terminal หรือหมดอายุแล้ว', 404);
  }
  const result = resizeLiveTerminalSession(session, req.body?.cols, req.body?.rows);
  return res.json({ ok: true, ...result });
});

liveTerminal.post('/sessions/:sessionId/signal', requireAdmin(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  const sessionId = String(req.params.sessionId || '');
  const session = identity ? getLiveTerminalSession(sessionId, identity.subject) : null;
  if (!session) {
    return sendBlocked(res, 'SESSION_NOT_FOUND_OR_INACTIVE', 'ไม่พบ session ของ Terminal หรือหมดอายุแล้ว', 404);
  }
  const sigRaw = String(req.body?.signal || 'SIGINT').toUpperCase();
  const allowed: TerminalSignalName[] = ['SIGINT', 'SIGTERM', 'SIGKILL'];
  if (!allowed.includes(sigRaw as TerminalSignalName)) {
    return sendBlocked(res, 'INVALID_REQUEST', 'signal ไม่ถูกต้อง (รองรับ SIGINT, SIGTERM, SIGKILL)', 400);
  }
  const active = session.activeExecution;
  if (!active) {
    return res.json({ ok: true, delivered: false, reason: 'NO_ACTIVE_EXECUTION' });
  }
  const delivered = active.sendSignal(sigRaw as TerminalSignalName);
  return res.json({ ok: true, delivered, signal: sigRaw, executionId: active.executionId });
});

liveTerminal.post('/sessions/:sessionId/exec', requireAdmin(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  const sessionId = String(req.params.sessionId || '');
  const session = identity ? getLiveTerminalSession(sessionId, identity.subject) : null;
  if (!session) {
    return sendBlocked(res, 'SESSION_NOT_FOUND_OR_INACTIVE', 'ไม่พบ session ของ Terminal หรือหมดอายุแล้ว', 404);
  }
  const command = typeof req.body?.command === 'string' ? req.body.command : '';
  if (!command.trim()) {
    return sendBlocked(res, 'INVALID_REQUEST', 'กรุณากรอกคำสั่งก่อนรัน', 400);
  }
  if (session.activeExecution) {
    return res.status(409).json({
      ok: false,
      state: 'BUSY',
      code: 'EXECUTION_ALREADY_RUNNING',
      message: 'มีคำสั่งกำลังทำงานอยู่ กรุณารอหรือกด Ctrl+C เพื่อหยุดก่อน',
    });
  }

  const persistence = await persistenceHealth();
  if (!persistence.connected) {
    return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'ไม่สามารถบันทึก Audit Log ลง Cloud SQL ได้ จึงระงับการรันคำสั่งแบบ fail-closed', 503);
  }

  const trimmedCmd = command.trim();
  const executionId = randomUUID();
  const redactedCommand = redactSecretsForAudit(trimmedCmd);
  const commandSha256 = createHash('sha256').update(trimmedCmd, 'utf8').digest('hex');

  const auditOk = await safeRecordExecutionAudit(identity!.subject, 'EXECUTION_STARTED', executionId, {
    mode: 'live-terminal',
    sessionId: session.id,
    command: redactedCommand,
    commandSha256,
    cwd: session.cwd,
  });
  if (!auditOk) {
    return sendBlocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึก audit log เริ่มต้นไม่สำเร็จ จึงยกเลิกการรันคำสั่ง', 503);
  }

  res.status(200);
  res.setHeader('Content-Type', 'text/event-stream; charset=utf-8');
  res.setHeader('Cache-Control', 'no-cache, no-transform');
  res.setHeader('Connection', 'keep-alive');
  res.setHeader('X-Accel-Buffering', 'no');
  res.flushHeaders();

  const writeSse = (event: string, payload: Record<string, unknown>) => {
    if (res.writableEnded || res.destroyed) return;
    res.write(`event: ${event}\ndata: ${JSON.stringify(payload)}\n\n`);
  };

  let execHandle: ReturnType<typeof executeInLiveTerminal>;
  try {
    execHandle = executeInLiveTerminal(
      session,
      {
        executionId,
        command: trimmedCmd,
        cols: req.body?.cols,
        rows: req.body?.rows,
        timeoutMs: req.body?.timeoutMs,
      },
      (streamEv) => {
        writeSse(streamEv.type, { data: streamEv.data });
      },
    );
  } catch (err) {
    const code = err instanceof Error ? err.message : 'EXECUTION_FAILED';
    writeSse('exit', {
      executionId,
      exitCode: 1,
      signal: null,
      cancelled: false,
      timedOut: false,
      truncated: false,
      cwd: session.cwd,
      durationMs: 0,
      command: redactedCommand,
      error: code,
      auditSaved: false,
    });
    res.end();
    return;
  }

  const onResponseClose = () => {
    if (!res.writableEnded && session.activeExecution?.executionId === execHandle.executionId) {
      session.activeExecution.sendSignal('SIGTERM');
      const active = session.activeExecution;
      setTimeout(() => {
        if (session.activeExecution?.executionId === execHandle.executionId) {
          active.sendSignal('SIGKILL');
        }
      }, 1500).unref();
    }
  };
  res.on('close', onResponseClose);

  writeSse('start', {
    executionId: execHandle.executionId,
    sessionId: session.id,
    cwd: session.cwd,
    backend: probeLiveTerminalCapabilities().backend,
    startedAt: new Date().toISOString(),
  });

  const result = await execHandle.promise;
  res.off('close', onResponseClose);

  const eventType = result.cancelled
    ? 'EXECUTION_STOPPED'
    : result.exitCode === 0 && !result.timedOut
      ? 'EXECUTION_COMPLETED'
      : 'EXECUTION_FAILED';

  const auditSaved = await safeRecordExecutionAudit(identity!.subject, eventType, result.executionId, {
    mode: 'live-terminal',
    backend: result.backend,
    sessionId: session.id,
    command: result.redactedCommand,
    commandSha256: result.commandSha256,
    cwd: result.previousCwd,
    nextCwd: result.nextCwd,
    exitCode: result.exitCode,
    signal: result.signal,
    cancelled: result.cancelled,
    timedOut: result.timedOut,
    truncated: result.truncated,
    durationMs: result.durationMs,
    startedAt: result.startedAt,
    endedAt: result.endedAt,
    stdoutBytes: result.stdoutBytes,
    stderrBytes: result.stderrBytes,
  });

  writeSse('exit', {
    executionId: result.executionId,
    exitCode: result.exitCode,
    signal: result.signal,
    cancelled: result.cancelled,
    timedOut: result.timedOut,
    truncated: result.truncated,
    cwd: result.nextCwd,
    durationMs: result.durationMs,
    command: result.redactedCommand,
    auditSaved,
  });
  res.end();
});

liveTerminal.delete('/sessions/:sessionId', requireAdmin(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity;
  const sessionId = String(req.params.sessionId || '');
  const closed = identity ? closeLiveTerminalSession(sessionId, identity.subject) : false;
  return res.json({ ok: true, closed });
});

app.use('/api/live-terminal', liveTerminal);

app.get('/api/health', async (req: Request, res: Response) => {
  const st = await computeLiveTerminalStatus(req);
  const terminalState = st.executionAllowed ? 'ENABLED' : 'DISABLED';
  res.json({
    ok: true,
    service: 'zyrquen-control-plane',
    terminal: terminalState,
    terminalBackend: st.caps.backend,
    ptySupported: st.caps.ptySupported,
    workspaceRoot: st.caps.workspaceRoot,
    persistence: st.persistence,
    authentication: { configured: st.authConfigured, isAdmin: st.isAdmin },
    executionAllowed: st.executionAllowed,
    reason: st.reason,
    approved: false,
  });
});

const OIDC_CALLBACK_HTML = `<!doctype html>
<html lang="th">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>กำลังยืนยันตัวตน...</title>
    <style>
      body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #070a14; color: #eef2ff; font-family: system-ui, sans-serif; }
      p { font-size: 14px; color: #a1abc7; }
    </style>
  </head>
  <body>
    <p>กำลังนำคุณกลับไปยัง ZYRQUEN...</p>
    <script>
      (function () {
        if (window.opener && window.opener !== window) {
          try {
            window.opener.postMessage(
              { type: 'ZYRQUEN_OIDC_CALLBACK', callbackUrl: window.location.href },
              window.location.origin
            );
            window.close();
            return;
          } catch (_err) {
            // Fall through to same-window redirect if opener communication fails.
          }
        }
        window.location.replace('/' + window.location.search);
      })();
    </script>
  </body>
</html>`;

app.get(['/auth/callback', '/auth/callback/'], (_req: Request, res: Response) => {
  res.status(200).setHeader('Cache-Control', 'no-store').type('html').send(OIDC_CALLBACK_HTML);
});

if (isProduction) {
  const dist = path.resolve(here, 'dist');
  app.use(express.static(dist, {
    index: false,
    fallthrough: true,
    setHeaders: (res, filePath) => {
      const fileName = path.basename(filePath);
      if (/-[A-Za-z0-9_-]{8,}\.[^./]+$/.test(fileName)) {
        res.setHeader('Cache-Control', 'public, max-age=31536000, immutable');
      }
    },
  }));
  const sendSpaIndex = (_req: Request, res: Response) =>
    res.sendFile(path.join(dist, 'index.html'), {
      headers: { 'Cache-Control': 'no-store' },
    });
  app.get('/', flaggedRouteRateLimiter, sendSpaIndex);
  app.get('/*splat', flaggedRouteRateLimiter, sendSpaIndex);
} else {
  const vite = await createViteServer({
    configFile: path.resolve(here, 'vite.config.ts'),
    server: { middlewareMode: true },
    appType: 'spa',
  });
  app.use(vite.middlewares);
}

const server = app.listen(port, host, () => {
  process.stdout.write(`ZYRQUEN server listening on ${host}:${port}; terminal execution is fail-closed.\n`);
});
server.on('error', (err) => {
  process.stderr.write(`ZYRQUEN server failed to listen on ${host}:${port}: ${err.message}\n`);
  process.exit(1);
});
function shutdown(signal: string) {
  process.stdout.write(`Received ${signal}; shutting down.\\n`);
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10_000).unref();
}
process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
