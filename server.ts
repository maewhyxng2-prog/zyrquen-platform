import 'dotenv/config';
import express, { type NextFunction, type Request, type Response } from 'express';
import { createServer as createViteServer } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { authConfigurationStatus, requireAdmin, requireAuth, readPublicAuthConfig, type AuthenticatedIdentity } from './server/auth.ts';
import { claimApproval, createSession, decideApproval, databaseConfigured, finishExecutionControl, isExecutionCancellationRequested, listSessionApprovals, persistenceHealth, registerExecutionControl, requestExecutionCancellation, verifyAuditChain, verifyApproval } from './server/persistence.ts';
import { executionRequestSha256, terminalStatus, validatePreflightInput } from './server/terminalSecurity.ts';
import { validateWorkerJob } from './server/workerPolicy.ts';
import { probeIsolation } from './server/workerIsolation.ts';
import { probeResourceLimits } from './server/resourceLimits.ts';
import { runWorkerJob } from './server/workerRunner.ts';
import { signalLocalProcess } from './server/processRegistry.ts';
import workspaceRouter from './server/workspace.ts';
import workflowRouter from './server/workflow.ts';

const here = path.dirname(fileURLToPath(import.meta.url));
const app = express();
const isProduction = process.env.NODE_ENV === 'production';
const port = Number(process.env.PORT || 3000);

app.disable('x-powered-by');
app.disable('etag');
app.use((_req: Request, res: Response, next: NextFunction) => {
  res.setHeader('X-Content-Type-Options', 'nosniff');
  res.setHeader('X-Frame-Options', 'DENY');
  res.setHeader('Referrer-Policy', 'no-referrer');
  res.setHeader('Permissions-Policy', 'camera=(), microphone=(), geolocation=()');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
  res.setHeader('X-Request-Id', randomUUID());
  next();
});
app.use(express.json({ limit: '3mb', strict: true, type: 'application/json' }));

type ApiErrorCode = 'AUTH_NOT_CONFIGURED' | 'WORKER_NOT_CONFIGURED' | 'EXECUTION_DISABLED' | 'INVALID_REQUEST' | 'RATE_LIMITED' | 'PERSISTENCE_UNAVAILABLE' | 'SESSION_NOT_FOUND_OR_INACTIVE' | 'EXECUTION_ID_ALREADY_DECIDED' | 'WORKSPACE_SCOPE_MISMATCH' | 'WORKER_POLICY_REJECTED' | 'APPROVAL_NOT_GRANTED' | 'EXECUTION_NOT_CANCELLABLE' | 'WORKER_EXECUTION_FAILED';
function sendBlocked(res: Response, code: ApiErrorCode, message: string, status = 503) {
  return res.status(status).json({ ok: false, state: 'BLOCKED', code, message, executionAllowed: false, approved: false });
}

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
async function getIsolationStatus() {
  const now = Date.now();
  if (isolationCache && isolationCache.expiresAt > now) return isolationCache.value;
  const value = await probeIsolation();
  isolationCache = { value, expiresAt: now + 30_000 };
  return value;
}

let resourceLimitsCache: { expiresAt: number; value: Awaited<ReturnType<typeof probeResourceLimits>> } | null = null;
async function getResourceLimitsStatus() {
  const now = Date.now();
  if (resourceLimitsCache && resourceLimitsCache.expiresAt > now) return resourceLimitsCache.value;
  const value = await probeResourceLimits();
  resourceLimitsCache = { value, expiresAt: now + 30_000 };
  return value;
}

const terminal = express.Router();
terminal.use(rateLimit);
terminal.get('/status', async (_req: Request, res: Response) => { const [persistence, isolation, resourceLimits] = await Promise.all([persistenceHealth(), getIsolationStatus(), getResourceLimitsStatus()]); return res.json({ ...terminalStatus(authConfigurationStatus().configured, persistence, isolation, resourceLimits, Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim())), persistence, isolation, resourceLimits }); });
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
  const adminRole=process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim()||'admin';
  if(!/^[0-9a-f-]{36}$/i.test(req.params.sessionId)) return sendBlocked(res,'INVALID_REQUEST','Session ID ไม่ถูกต้อง',400);
  try { const approvals=await listSessionApprovals(req.params.sessionId,identity.subject,identity.roles.includes(adminRole)); return res.json({ok:true,approvals,approved:false,executionAllowed:false}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','อ่าน Approval Store ไม่ได้',503); }
});
terminal.post('/executions', requireAuth(), async (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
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
      return res.status(409).json({
        ok: false, state: 'BLOCKED', code: 'APPROVAL_NOT_GRANTED',
        message: 'ไม่มี Approval ที่ใช้ได้สำหรับคำสั่งนี้ จึงไม่ Execute',
        approved: false, executionAllowed: false, approvalVerified: false,
        commandSha256, blockers: [claim.error], isolation, resourceLimits, persistence,
      });
    }
    try {
      await registerExecutionControl(validation.value.executionId, identity.subject);
      const execution = await runWorkerJob(workerPolicy.value, {
        executionId: validation.value.executionId,
        ownerSubject: identity.subject,
        isCancellationRequested: () => isExecutionCancellationRequested(validation.value.executionId),
        onFinished: (status) => finishExecutionControl(
          validation.value.executionId,
          status === 'CANCELLED' ? 'CANCELLED' : status === 'COMPLETED' ? 'COMPLETED' : 'FAILED',
        ),
      });
      return res.status(200).json({
        ok: true, state: execution.status, code: 'EXECUTED',
        message: 'Execute ผ่าน Isolated Worker แล้ว',
        approved: true, executionAllowed: true, approvalVerified: true,
        commandSha256, blockers: [], execution, isolation, resourceLimits, persistence,
      });
    } catch {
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
terminal.post('/executions/:executionId/stop', requireAuth(), async (req: Request, res: Response) => {
  if (!/^[0-9a-f-]{36}$/i.test(req.params.executionId)) {
    return sendBlocked(res, 'INVALID_REQUEST', 'Execution ID ไม่ถูกต้อง', 400);
  }
  const identity = (req as Request & { authIdentity?: AuthenticatedIdentity }).authIdentity!;
  const adminRole = process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || 'admin';
  const result = await requestExecutionCancellation(
    req.params.executionId,
    identity.subject,
    identity.roles.includes(adminRole),
  );
  if (result === 'NOT_FOUND') {
    return sendBlocked(res, 'EXECUTION_NOT_CANCELLABLE', 'ไม่พบ Execution ที่กำลังทำงานอยู่', 404);
  }
  if (result === 'FORBIDDEN') {
    return sendBlocked(res, 'EXECUTION_NOT_CANCELLABLE', 'ไม่มีสิทธิ์ยกเลิก Execution นี้', 403);
  }
  if (result === 'ALREADY_STOPPING') {
    signalLocalProcess(req.params.executionId);
    return res.status(202).json({
      ok: true,
      state: 'CANCELLING',
      code: 'EXECUTION_CANCELLATION_IN_PROGRESS',
      executionId: req.params.executionId,
      approved: false,
      executionAllowed: false,
    });
  }
  if (result === 'COMPLETED') {
    return sendBlocked(res, 'EXECUTION_NOT_CANCELLABLE', 'Execution จบไปแล้วและยกเลิกไม่ได้', 409);
  }
  signalLocalProcess(req.params.executionId);
  return res.status(202).json({
    ok: true,
    state: 'CANCELLING',
    code: 'EXECUTION_CANCELLATION_REQUESTED',
    executionId: req.params.executionId,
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
    dataSource: 'postgresql',
    approved: false,
    executionAllowed: false,
  });
});
app.use('/api/workspace', workspaceRouter);
app.use('/api/workflow', workflowRouter);

const auth = express.Router();
auth.get('/status', (_req: Request, res: Response) => res.json({ ok: true, ...authConfigurationStatus() }));
auth.get('/config', (_req: Request, res: Response) => res.json({ ok: true, ...readPublicAuthConfig() }));
auth.get('/me', requireAuth(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity;
  const adminConfig = process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || 'admin';
  res.json({ ok: true, subject: identity?.subject, isAdmin: Boolean(identity?.roles.includes(adminConfig)) });
});
auth.get('/admin-check', requireAdmin(), (_req: Request, res: Response) => res.json({ ok: true, adminVerified: true }));
app.use('/api/auth', auth);
app.get('/api/health', async (_req: Request, res: Response) => { const [persistence, isolation, resourceLimits] = await Promise.all([persistenceHealth(), getIsolationStatus(), getResourceLimitsStatus()]); const status = terminalStatus(authConfigurationStatus().configured, persistence, isolation, resourceLimits, Boolean(process.env.ZYRQUEN_WORKSPACE_ROOT?.trim())); res.json({ok:true,service:'zyrquen-control-plane',terminal:status.execution,persistence,executionAllowed:status.executionAllowed,approved:false}); });

if (isProduction) {
  const dist = path.resolve(here, 'dist');
  app.use(express.static(dist, { index: false, fallthrough: true }));
  app.get('*', (_req: Request, res: Response) => res.sendFile(path.join(dist, 'index.html')));
} else {
  const vite = await createViteServer({
    configFile: path.resolve(here, 'vite.config.ts'),
    server: { middlewareMode: true },
    appType: 'spa',
  });
  app.use(vite.middlewares);
}

const server = app.listen(port, '0.0.0.0', () => {
  process.stdout.write(`ZYRQUEN server listening on 0.0.0.0:${port}; terminal execution is fail-closed.\\n`);
});
function shutdown(signal: string) {
  process.stdout.write(`Received ${signal}; shutting down.\\n`);
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10_000).unref();
}
process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
