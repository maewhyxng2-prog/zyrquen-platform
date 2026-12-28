import express, { type Request, type Response } from 'express';
import pg from 'pg';
import { createHmac, timingSafeEqual } from 'node:crypto';

const { Pool } = pg;
const router = express.Router();
const MAX_BODY_BYTES = 1024 * 1024;
const TIMESTAMP_TOLERANCE_SECONDS = 300;
let appPool: pg.Pool | null = null;
let migrationPool: pg.Pool | null = null;

function pools() {
  if (!process.env.DATABASE_URL?.trim()) throw new Error('DATABASE_NOT_CONFIGURED');
  if (!appPool) appPool = new Pool({ connectionString: process.env.DATABASE_URL, max: 3, connectionTimeoutMillis: 5000, ...(process.env.DATABASE_SSL === 'require' ? { ssl: { rejectUnauthorized: true } } : {}) });
  const migrationUrl = process.env.DATABASE_MIGRATION_URL?.trim() || process.env.DATABASE_URL;
  if (!migrationPool) migrationPool = new Pool({ connectionString: migrationUrl, max: 1, connectionTimeoutMillis: 5000, ...(process.env.DATABASE_SSL === 'require' ? { ssl: { rejectUnauthorized: true } } : {}) });
  return { app: appPool, migration: migrationPool };
}

type OpenAIWebhookHeaders = {
  [key: string]: string | string[] | undefined;
  'webhook-id'?: string | string[];
  'webhook-timestamp'?: string | string[];
  'webhook-signature'?: string | string[];
};

export function verifyOpenAIWebhookSignature(rawBody: Buffer, headers: OpenAIWebhookHeaders, secret: string, nowSeconds = Math.floor(Date.now() / 1000)): boolean {
  const id = headers['webhook-id'];
  const timestamp = headers['webhook-timestamp'];
  const signatureHeader = headers['webhook-signature'];
  if (typeof id !== 'string' || !id || typeof timestamp !== 'string' || !/^\\d{1,12}$/.test(timestamp) || typeof signatureHeader !== 'string') return false;
  const ts = Number(timestamp);
  if (!Number.isSafeInteger(ts) || Math.abs(nowSeconds - ts) > TIMESTAMP_TOLERANCE_SECONDS) return false;
  if (!secret.startsWith('whsec_')) return false;
  let key: Buffer;
  try { key = Buffer.from(secret.slice(6), 'base64'); } catch { return false; }
  if (!key.length) return false;
  const signed = Buffer.concat([Buffer.from(id + '.' + timestamp + '.', 'utf8'), rawBody]);
  const expected = createHmac('sha256', key).update(signed).digest();
  for (const part of signatureHeader.split(' ')) {
    if (!part.startsWith('v1,')) continue;
    try {
      const supplied = Buffer.from(part.slice(3), 'base64');
      if (supplied.length === expected.length && timingSafeEqual(supplied, expected)) return true;
    } catch { /* reject malformed signature component */ }
  }
  return false;
}

async function persistEvent(input: { webhookId: string; eventId: string; eventType: string; payload: Record<string, unknown> }) {
  const { app, migration } = pools();
  await migration.query(`CREATE TABLE IF NOT EXISTS openai_webhook_events (
    webhook_id TEXT PRIMARY KEY,
    event_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload JSONB NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
  )`);
  const appRole = process.env.DATABASE_APP_ROLE?.trim();
  if (!appRole || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(appRole)) throw new Error('DATABASE_APP_ROLE_NOT_CONFIGURED');
  await migration.query('GRANT INSERT ON TABLE openai_webhook_events TO ' + '"' + appRole + '"');
  const result = await app.query(
    'INSERT INTO openai_webhook_events(webhook_id,event_id,event_type,payload) VALUES($1,$2,$3,$4) ON CONFLICT(webhook_id) DO NOTHING RETURNING webhook_id',
    [input.webhookId, input.eventId, input.eventType, input.payload],
  );
  return result.rowCount === 1;
}

router.post('/', express.raw({ type: 'application/json', limit: MAX_BODY_BYTES }), async (req: Request, res: Response) => {
  const secret = process.env.OPENAI_WEBHOOK_SECRET?.trim();
  if (!secret) return res.status(503).json({ ok: false, code: 'WEBHOOK_NOT_CONFIGURED' });
  if (!Buffer.isBuffer(req.body)) return res.status(400).json({ ok: false, code: 'INVALID_WEBHOOK_BODY' });
  if (!verifyOpenAIWebhookSignature(req.body, req.headers, secret)) return res.status(400).json({ ok: false, code: 'INVALID_WEBHOOK_SIGNATURE' });
  let event: Record<string, unknown>;
  try {
    const parsed: unknown = JSON.parse(req.body.toString('utf8'));
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) throw new Error('INVALID_EVENT');
    event = parsed as Record<string, unknown>;
  } catch { return res.status(400).json({ ok: false, code: 'INVALID_WEBHOOK_EVENT' }); }
  const webhookId = req.headers['webhook-id'] as string;
  if (typeof event.id !== 'string' || typeof event.type !== 'string' || !event.id || !/^safety\\.[a-z0-9_.-]+$/.test(event.type)) {
    return res.status(400).json({ ok: false, code: 'UNSUPPORTED_WEBHOOK_EVENT' });
  }
  try {
    const inserted = await persistEvent({ webhookId, eventId: event.id, eventType: event.type, payload: event });
    return res.status(200).json({ ok: true, received: true, duplicate: !inserted, processed: false, approved: false, executionAllowed: false });
  } catch {
    return res.status(503).json({ ok: false, code: 'WEBHOOK_PERSISTENCE_UNAVAILABLE', approved: false, executionAllowed: false });
  }
});

export default router;
