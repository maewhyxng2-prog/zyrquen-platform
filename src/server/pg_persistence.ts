// PostgreSQL persistence for the Node runtime store (used when the Python core is unavailable).
//
// Guarantees:
//  - Each collection is one JSONB row in `zyrquen_store`; every flush writes all changed collections
//    inside ONE transaction (all-or-nothing).
//  - Single writer: a session-level pg advisory lock is held on a dedicated connection. A second
//    instance waits for it (rolling deploys) and, if it never gets it, runs WITHOUT persistence and says so
//    in /api/health instead of silently overwriting the other writer's data.
//  - Hash bookkeeping is only advanced after COMMIT, so failed writes are retried.
//  - Secrets (session key) live in `zyrquen_secrets`, created atomically (INSERT .. ON CONFLICT DO NOTHING).
import crypto from 'crypto';
import pg from 'pg';

export interface PersistableStore {
  snapshot(): Record<string, unknown>;
  hydrate(data: Record<string, unknown>): void;
}

const LOCK_KEY_A = 0x5a59; // 'ZY'
const LOCK_KEY_B = 0x5251; // 'RQ'

let pool: pg.Pool | null = null;
let lockClient: pg.Client | null = null;
let writable = false;
let target: PersistableStore | null = null;
const lastHash = new Map<string, string>();
let timer: NodeJS.Timeout | null = null;
let retryTimer: NodeJS.Timeout | null = null;
let inflight: Promise<void> = Promise.resolve();
let lastError: string | null = null;
let lastWriteAt: string | null = null;
let lockState: 'NOT_CONFIGURED' | 'HELD' | 'NOT_ACQUIRED' | 'LOST' = 'NOT_CONFIGURED';

export function isPgEnabled(): boolean {
  return pool !== null && writable;
}

export function pgStatus() {
  return {
    enabled: isPgEnabled(),
    writer_lock: lockState,
    last_write_at: lastWriteAt,
    last_error: lastError,
    collections: lastHash.size,
  };
}

function sslOption(url: string) {
  return /sslmode=require/.test(url) || process.env.PGSSLMODE === 'require' ? { rejectUnauthorized: false } : undefined;
}

async function acquireWriterLock(url: string, waitMs: number): Promise<boolean> {
  const deadline = Date.now() + waitMs;
  for (;;) {
    const client = new pg.Client({ connectionString: url, ssl: sslOption(url), connectionTimeoutMillis: 8000 });
    client.on('error', (e) => {
      lastError = e.message;
    });
    await client.connect();
    const r = await client.query('SELECT pg_try_advisory_lock($1, $2) AS ok', [LOCK_KEY_A, LOCK_KEY_B]);
    if (r.rows[0].ok) {
      lockClient = client;
      client.on('end', () => {
        if (lockClient === client) {
          writable = false;
          lockState = 'LOST';
          lastError = 'writer lock connection closed';
          console.error('[ZYRQUEN] PostgreSQL writer lock lost; persistence suspended.');
        }
      });
      return true;
    }
    await client.end().catch(() => undefined);
    if (Date.now() >= deadline) return false;
    await new Promise((res) => setTimeout(res, 1000));
  }
}

export async function initPgPersistence(
  store: PersistableStore,
  databaseUrl = process.env.DATABASE_URL,
  opts: { lockWaitMs?: number } = {}
): Promise<boolean> {
  if (!databaseUrl || !/^postgres(ql)?:\/\//.test(databaseUrl)) return false;
  pool = new pg.Pool({ connectionString: databaseUrl, max: 4, connectionTimeoutMillis: 8000, ssl: sslOption(databaseUrl) });
  pool.on('error', (e) => {
    lastError = e.message;
  });
  await pool.query(`CREATE TABLE IF NOT EXISTS zyrquen_store (
    collection TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
  )`);
  await pool.query(`CREATE TABLE IF NOT EXISTS zyrquen_secrets (
    name TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
  )`);
  const waitMs = opts.lockWaitMs ?? Number(process.env.ZYRQUEN_PG_LOCK_WAIT_MS || 60000);
  const got = await acquireWriterLock(databaseUrl, waitMs);
  if (!got) {
    lockState = 'NOT_ACQUIRED';
    lastError = 'another instance holds the PostgreSQL writer lock';
    console.error('[ZYRQUEN] Could not acquire PostgreSQL writer lock; running WITHOUT persistence.');
    return false;
  }
  lockState = 'HELD';
  const { rows } = await pool.query('SELECT collection, data FROM zyrquen_store');
  const loaded: Record<string, unknown> = {};
  lastHash.clear();
  for (const r of rows) {
    loaded[r.collection] = r.data;
    lastHash.set(r.collection, hashOf(r.data));
  }
  store.hydrate(loaded);
  target = store;
  writable = true;
  console.log(`[ZYRQUEN] PostgreSQL persistence enabled; hydrated ${rows.length} collection(s).`);
  return true;
}

/** Atomically create-or-read a secret; safe under concurrent callers. */
export async function getOrCreatePersistentSecret(name: string): Promise<string | null> {
  if (!pool || !writable) return null;
  const candidate = crypto.randomBytes(32).toString('hex');
  await pool.query('INSERT INTO zyrquen_secrets (name, value) VALUES ($1, $2) ON CONFLICT (name) DO NOTHING', [name, candidate]);
  const r = await pool.query('SELECT value FROM zyrquen_secrets WHERE name = $1', [name]);
  return r.rows[0]?.value ?? null;
}

function hashOf(v: unknown): string {
  return crypto.createHash('sha256').update(JSON.stringify(v)).digest('hex');
}

export function schedulePersist(): void {
  if (!pool || !target || !writable || timer) return;
  timer = setTimeout(() => {
    timer = null;
    inflight = inflight.then(flushNow);
  }, 150);
}

async function flushNow(): Promise<void> {
  if (!pool || !target || !writable) return;
  const client = await pool.connect().catch((e: Error) => {
    lastError = e.message;
    return null;
  });
  if (!client) {
    scheduleRetry();
    return;
  }
  const pending = new Map<string, string>();
  try {
    const snap = target.snapshot();
    const changed: Array<[string, string, string]> = [];
    for (const [key, value] of Object.entries(snap)) {
      // PostgreSQL JSONB cannot store U+0000; strip it so one bad byte can never wedge persistence forever.
      const json = JSON.stringify(value).replace(/(?<!\\)((?:\\\\)*)\\u0000/g, '$1');
      const h = crypto.createHash('sha256').update(json).digest('hex');
      if (lastHash.get(key) !== h) changed.push([key, json, h]);
    }
    if (changed.length === 0) return;
    await client.query('BEGIN');
    for (const [key, json, h] of changed) {
      await client.query(
        `INSERT INTO zyrquen_store (collection, data, updated_at) VALUES ($1, $2::jsonb, now())
         ON CONFLICT (collection) DO UPDATE SET data = EXCLUDED.data, updated_at = now()`,
        [key, json]
      );
      pending.set(key, h);
    }
    await client.query('COMMIT');
    for (const [k, h] of pending) lastHash.set(k, h);
    lastWriteAt = new Date().toISOString();
    lastError = null;
  } catch (e) {
    await client.query('ROLLBACK').catch(() => undefined);
    lastError = e instanceof Error ? e.message : String(e);
    console.error('[ZYRQUEN] PostgreSQL persist failed (rolled back, will retry):', lastError);
    scheduleRetry();
  } finally {
    client.release();
  }
}

function scheduleRetry(): void {
  if (retryTimer) return;
  retryTimer = setTimeout(() => {
    retryTimer = null;
    inflight = inflight.then(flushNow);
  }, 2000);
}

export async function flushPgPersistence(): Promise<void> {
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
  inflight = inflight.then(flushNow);
  await inflight;
}

export async function closePgPersistence(): Promise<void> {
  await flushPgPersistence();
  writable = false;
  if (retryTimer) clearTimeout(retryTimer);
  if (lockClient) {
    const c = lockClient;
    lockClient = null;
    await c.query('SELECT pg_advisory_unlock($1, $2)', [LOCK_KEY_A, LOCK_KEY_B]).catch(() => undefined);
    await c.end().catch(() => undefined);
  }
  if (pool) await pool.end().catch(() => undefined);
  pool = null;
  target = null;
  lastHash.clear();
  lockState = 'NOT_CONFIGURED';
}
