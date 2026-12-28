import 'dotenv/config';
import express, { type NextFunction, type Request, type Response } from 'express';
import { createServer as createViteServer } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHmac, randomUUID } from 'node:crypto';
import { authConfigurationStatus, readAuthConfig, requireAdmin, requireAuth } from './server/auth.ts';
import { consumeApprovedIntent, createExecutionIntent, createSession, decideApproval, listPendingExecutionIntents, listSessionApprovals, listSessionIntents, persistenceHealth, recordExecutionResult, verifyAuditChain } from './server/persistence.ts';
import { executionIntentHashes, resolveExecutionProfile, terminalStatus, validatePreflightInput } from './server/terminalSecurity.ts';
import { dispatchWorkerExecution, trustedWorkspaceSnapshot, workerHealth } from './server/workerClient.ts';
import openAIWebhookRouter from './server/openaiWebhook.ts';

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
// Preserve the exact signed bytes: this route must run before express.json().
app.use('/api/integrations/openai/webhooks', openAIWebhookRouter);
app.use(express.json({ limit: '32kb', strict: true, type: 'application/json' }));

type ApiErrorCode = 'AUTH_NOT_CONFIGURED' | 'WORKER_NOT_CONFIGURED' | 'EXECUTION_DISABLED' | 'INVALID_REQUEST' | 'RATE_LIMITED' | 'PERSISTENCE_UNAVAILABLE' | 'SESSION_NOT_FOUND_OR_INACTIVE' | 'EXECUTION_ID_ALREADY_DECIDED' | 'WORKSPACE_SCOPE_MISMATCH' | 'SESSION_FORBIDDEN' | 'EXECUTION_INTENT_NOT_FOUND' | 'EXECUTION_INTENT_MISMATCH' | 'EXECUTION_ID_ALREADY_DECIDED' | 'WORKSPACE_SNAPSHOT_CHANGED' | 'ADMIN_APPROVAL_REQUIRED' | 'EXECUTION_PROFILE_NOT_ALLOWED' | 'WORKER_DISPATCH_FAILED';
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

const terminal = express.Router();
terminal.use(rateLimit);
terminal.get('/status', async (_req: Request, res: Response) => { const [persistence,worker] = await Promise.all([persistenceHealth(),workerHealth()]); return res.json({ ...terminalStatus(authConfigurationStatus().configured, persistence.connected, worker), persistence, workerHealth:worker }); });
terminal.post('/sessions', requireAuth(), async (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string } }).authIdentity!;
  const project = typeof req.body?.workspaceProjectId === 'string' ? req.body.workspaceProjectId.trim() : null;
  if (project && (project.length > 80 || !/^[A-Za-z0-9._:-]+$/.test(project))) return sendBlocked(res,'INVALID_REQUEST','workspaceProjectId ไม่ถูกต้อง',400);
  try { const session = await createSession(identity.subject,project); return res.status(201).json({ok:true,...session,approved:false,executionAllowed:false}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','ยังบันทึก Session ลง PostgreSQL ไม่ได้',503); }
});
terminal.post('/preflight', async (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
  const [persistence,worker]=await Promise.all([persistenceHealth(),workerHealth()]);
  const status=terminalStatus(authConfigurationStatus().configured,persistence.connected,worker);
  return res.status(200).json({
    ok: true, state: 'BLOCKED', preflight: 'VALIDATED_SHAPE_ONLY',
    approved: false, executionAllowed: false,
    blockers: status.blockers,
    message: 'ตรวจรูปแบบคำขอแล้ว แต่ยังต้องมี Admin Approval และ Worker ที่ผ่านการยืนยันก่อน Execute',
  });
});
terminal.post('/intents', requireAuth(), async (req: Request, res: Response) => {
  const validation=validatePreflightInput(req.body);
  if(!validation.valid) return sendBlocked(res,'INVALID_REQUEST',validation.reason,400);
  const input=validation.value, identity=(req as Request & {authIdentity?:{subject:string}}).authIdentity!;
  if(!/^[0-9a-f-]{36}$/i.test(input.sessionId)||!/^[0-9a-f-]{36}$/i.test(input.executionId)||!/^[A-Za-z0-9._-]{1,80}$/.test(input.workspaceProjectId))
    return sendBlocked(res,'INVALID_REQUEST','Session, Execution หรือ Workspace ID ไม่ถูกต้อง',400);
  const profile=resolveExecutionProfile(input.command);
  if(!profile) return sendBlocked(res,'INVALID_REQUEST','อนุญาตเฉพาะงานที่ลงทะเบียนไว้เท่านั้น',400);
  if(input.cwd!=='/workspace') return sendBlocked(res,'INVALID_REQUEST','Working Directory ต้องเป็น /workspace',400);
  const snapshot=await trustedWorkspaceSnapshot(input.workspaceProjectId);
  if(!snapshot) return sendBlocked(res,'WORKER_NOT_CONFIGURED','ยังยืนยัน Workspace Snapshot จาก Worker ที่เชื่อถือไม่ได้',503);
  const hashes=executionIntentHashes(input.command,input.cwd,input.workspaceProjectId);
  try {
    const result=await createExecutionIntent({sessionId:input.sessionId,executionId:input.executionId,workspaceProjectId:input.workspaceProjectId,...hashes,workspaceSnapshotSha256:snapshot.snapshotSha256,profile,ownerSubject:identity.subject});
    if('error' in result) return sendBlocked(res,result.error ?? 'PERSISTENCE_UNAVAILABLE','ไม่สามารถสร้าง Execution Intent ได้',result.error==='SESSION_FORBIDDEN'?403:409);
    return res.status(201).json({ok:true,...result,...hashes,workspaceSnapshotSha256:snapshot.snapshotSha256,profile,message:'บันทึกคำขอและ Workspace Snapshot แล้ว รอ Admin ตัดสินใจ; ยังไม่อนุญาต Execute'});
  } catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','บันทึก Execution Intent/Audit ไม่สำเร็จ',503); }
});
terminal.post('/approvals', requireAdmin(), async (req: Request, res: Response) => {
  const b=req.body||{}, identity=(req as Request & {authIdentity?:{subject:string}}).authIdentity!;
  const reason=typeof b.reason==='string'?b.reason.trim():'';
  if (![b.sessionId,b.executionId].every((v:any)=>typeof v==='string'&&/^[0-9a-f-]{36}$/i.test(v)) ||
      typeof b.workspaceProjectId!=='string'||!/^[A-Za-z0-9._-]{1,80}$/.test(b.workspaceProjectId) ||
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
terminal.get('/intents/pending', requireAdmin(), async (_req: Request, res: Response) => {
  try { const intents=await listPendingExecutionIntents(); return res.json({ok:true,intents:intents.map(intent=>({...intent,approved:false,executionAllowed:false}))}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','อ่านคิว Execution Intent ไม่สำเร็จ',503); }
});
terminal.get('/sessions/:sessionId/intents', requireAuth(), async (req: Request, res: Response) => {
  const identity=(req as Request & {authIdentity?:{subject:string;roles:string[]}}).authIdentity!;
  try { const intents=await listSessionIntents(req.params.sessionId,identity.subject,identity.roles.includes(readAuthConfig()?.adminRoleValue ?? 'admin')); return res.json({ok:true,intents:intents.map(intent=>({...intent,approved:intent.admin_decision==='APPROVED',executionAllowed:false}))}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','อ่าน Execution Intent ไม่สำเร็จ',503); }
});
terminal.get('/sessions/:sessionId/approvals', requireAuth(), async (req: Request, res: Response) => {
  const identity=(req as Request & {authIdentity?:{subject:string;roles:string[]}}).authIdentity!;
  const adminRole=process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim()||'admin';
  if(!/^[0-9a-f-]{36}$/i.test(req.params.sessionId)) return sendBlocked(res,'INVALID_REQUEST','Session ID ไม่ถูกต้อง',400);
  try { const rows=await listSessionApprovals(req.params.sessionId,identity.subject,identity.roles.includes(adminRole)); const approvals=rows.map(row=>({...row,approved:row.decision==='APPROVED',executionAllowed:false})); return res.json({ok:true,approvals}); }
  catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','อ่าน Approval Store ไม่ได้',503); }
});
terminal.post('/executions', requireAuth(), async (req: Request, res: Response) => {
  const b=req.body||{}, identity=(req as Request & {authIdentity?:{subject:string}}).authIdentity!;
  if(![b.sessionId,b.executionId].every((v:any)=>typeof v==='string'&&/^[0-9a-f-]{36}$/i.test(v))||typeof b.workspaceProjectId!=='string'||!/^[A-Za-z0-9._-]{1,80}$/.test(b.workspaceProjectId))
    return sendBlocked(res,'INVALID_REQUEST','ข้อมูล Execution ไม่ถูกต้อง',400);
  const grantSecret=process.env.ZYRQUEN_WORKER_GRANT_SECRET?.trim();
  if(!grantSecret||grantSecret.length<32) return sendBlocked(res,'WORKER_NOT_CONFIGURED','ยังไม่ได้ตั้งค่า Worker Grant Secret',503);
  const [worker,snapshot]=await Promise.all([workerHealth(),trustedWorkspaceSnapshot(b.workspaceProjectId)]);
  if(!worker.isolationVerified) return sendBlocked(res,'WORKER_NOT_CONFIGURED','Worker หรือข้อจำกัดทรัพยากรยังไม่ผ่านการยืนยัน',503);
  if(!snapshot) return sendBlocked(res,'WORKER_NOT_CONFIGURED','ไม่สามารถยืนยัน Workspace Snapshot ปัจจุบันได้',503);
  let consumed;
  try {
    consumed=await consumeApprovedIntent({sessionId:b.sessionId,executionId:b.executionId,workspaceProjectId:b.workspaceProjectId,ownerSubject:identity.subject,workspaceSnapshotSha256:snapshot.snapshotSha256});
    if('error' in consumed) return sendBlocked(res,consumed.error ?? 'PERSISTENCE_UNAVAILABLE','ยังไม่มี Admin Approval ที่ตรงกับ Workspace Snapshot นี้ หรือคำขอถูกใช้ไปแล้ว',consumed.error==='SESSION_FORBIDDEN'?403:409);
  } catch { return sendBlocked(res,'PERSISTENCE_UNAVAILABLE','ตรวจสอบและใช้ Approval แบบครั้งเดียวไม่สำเร็จ',503); }
  const profile=consumed.profile as 'node-test'|'node-build'|'python-test';
  const grantPayload={issuer:'zyrquen-control-plane',audience:'zyrquen-isolated-worker',decision:'APPROVED',approvalId:consumed.approvalId,approvedBy:consumed.approvedBy,executionId:consumed.executionId,workspaceProjectId:b.workspaceProjectId,profile,workspaceSnapshotSha256:consumed.workspaceSnapshotSha256,jti:consumed.jti,issuedAt:consumed.issuedAt,expiresAt:consumed.expiresAt};
  const encoded=Buffer.from(JSON.stringify(grantPayload)).toString('base64url');
  const signature=createHmac('sha256',grantSecret).update(encoded).digest('base64url');
  const grant=`${encoded}.${signature}`;
  try {
    const result=await dispatchWorkerExecution({executionId:consumed.executionId,workspaceProjectId:b.workspaceProjectId,profile,grant});
    const auditStored=await recordExecutionResult({jti:consumed.jti,actorSubject:identity.subject,state:result.state,result:{state:result.state,exitCode:result.exitCode,outputBytes:result.outputBytes,outputSha256:result.outputSha256}});
    if(!auditStored) return res.status(503).json({ok:false,state:'RESULT_AUDIT_UNAVAILABLE',approved:true,executionAllowed:true,executionId:consumed.executionId});
    return res.status(result.state==='COMPLETED'?200:502).json({ok:result.state==='COMPLETED',approved:true,executionAllowed:true,...result});
  } catch {
    try { await recordExecutionResult({jti:consumed.jti,actorSubject:identity.subject,state:'UNCERTAIN',result:{state:'DISPATCH_UNCERTAIN',reason:'WORKER_RESPONSE_UNAVAILABLE'}}); } catch { /* execution may have started; never reissue this grant */ }
    return res.status(503).json({ok:false,state:'DISPATCH_UNCERTAIN',code:'WORKER_DISPATCH_FAILED',approved:true,executionAllowed:true,message:'Admin อนุมัติแล้วและใช้สิทธิ์ครั้งเดียวแล้ว แต่ยังยืนยันผลจาก Worker ไม่ได้ ห้ามส่งคำขอซ้ำ'});
  }
});
terminal.post('/executions/:executionId/stop', (_req: Request, res: Response) =>
  sendBlocked(res, 'WORKER_NOT_CONFIGURED', 'ไม่มี Worker ที่เชื่อมต่ออยู่ จึงไม่มี process ให้หยุด'));

app.use('/api/terminal', terminal);

const auth = express.Router();
auth.get('/status', (_req: Request, res: Response) => res.json({ ok: true, ...authConfigurationStatus() }));
auth.get('/me', requireAuth(), (req: Request, res: Response) => {
  const identity = (req as Request & { authIdentity?: { subject: string; roles: string[] } }).authIdentity;
  const adminConfig = process.env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || 'admin';
  res.json({ ok: true, subject: identity?.subject, isAdmin: Boolean(identity?.roles.includes(adminConfig)) });
});
auth.get('/admin-check', requireAdmin(), (_req: Request, res: Response) => res.json({ ok: true, adminVerified: true }));
app.use('/api/auth', auth);
app.get('/api/health', async (_req: Request, res: Response) => { const [persistence,worker]=await Promise.all([persistenceHealth(),workerHealth()]); const status=terminalStatus(authConfigurationStatus().configured,persistence.connected,worker); res.json({...status,service:'zyrquen-control-plane',persistence,worker,executionAllowed:false,approved:false}); });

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
  process.stdout.write(`ZYRQUEN server listening on 0.0.0.0:${port}; terminal execution requires verified Worker health and Admin approval.\\n`);
});
function shutdown(signal: string) {
  process.stdout.write(`Received ${signal}; shutting down.\\n`);
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10_000).unref();
}
process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT', () => shutdown('SIGINT'));
