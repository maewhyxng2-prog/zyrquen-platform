import 'dotenv/config';
import express, { type NextFunction, type Request, type Response } from 'express';
import { createServer as createViteServer } from 'vite';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { authConfigurationStatus, requireAdmin, requireAuth } from './server/auth.ts';
import { terminalStatus, validatePreflightInput } from './server/terminalSecurity.ts';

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
app.use(express.json({ limit: '32kb', strict: true, type: 'application/json' }));

type ApiErrorCode = 'AUTH_NOT_CONFIGURED' | 'WORKER_NOT_CONFIGURED' | 'EXECUTION_DISABLED' | 'INVALID_REQUEST' | 'RATE_LIMITED';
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
terminal.get('/status', (_req: Request, res: Response) => res.json(terminalStatus(authConfigurationStatus().configured)));
terminal.post('/sessions', requireAuth(), (_req: Request, res: Response) =>
  sendBlocked(res, 'WORKER_NOT_CONFIGURED', 'ยืนยันตัวตนแล้ว แต่ยังไม่มี Session Store ฝั่ง Backend', 503));
terminal.post('/preflight', (req: Request, res: Response) => {
  const validation = validatePreflightInput(req.body);
  if (!validation.valid) return sendBlocked(res, 'INVALID_REQUEST', validation.reason, 400);
  return res.status(200).json({
    ok: true, state: 'BLOCKED', preflight: 'VALIDATED_SHAPE_ONLY',
    approved: false, executionAllowed: false,
    blockers: ['AUTH_NOT_CONFIGURED', 'ISOLATED_WORKER_NOT_CONFIGURED'],
    message: 'ตรวจรูปแบบคำขอแล้ว แต่ยังไม่อนุญาต Execute จนกว่าจะมี Auth และ Isolated Worker จริง',
  });
});
terminal.post('/approvals', requireAdmin(), (_req: Request, res: Response) =>
  sendBlocked(res, 'WORKER_NOT_CONFIGURED', 'ตรวจสอบ Admin Identity แล้ว แต่ยังไม่มี Approval Store และ Audit Log ถาวร', 503));
terminal.post('/executions', (_req: Request, res: Response) =>
  sendBlocked(res, 'EXECUTION_DISABLED', 'ปิด Execute แบบ fail-closed: ยังไม่มี Auth, Admin Approval Backend และ Isolated Worker'));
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
app.get('/api/health', (_req: Request, res: Response) =>
  res.json({ ok: true, service: 'zyrquen-control-plane', terminal: 'BLOCKED', executionAllowed: false }));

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
