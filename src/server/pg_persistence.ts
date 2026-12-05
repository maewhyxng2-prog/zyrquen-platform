// PostgreSQL persistence for the Node runtime store (used when the Python core is unavailable).
// Each store collection is persisted as one JSONB row in `zyrquen_store`; hydrated on boot,
// written through (debounced, only changed collections) after every mutating bridge call.
import crypto from 'crypto';
import pg from 'pg';

export interface PersistableStore {
  snapshot(): Record<string, unknown>;
  hydrate(data: Record<string, unknown>): void;
}

let pool: pg.Pool | null = null;
let target: PersistableStore | null = null;
const lastHash = new Map<string, string>();
let timer: NodeJS.Timeout | null = null;
let inflight: Promise<void> = Promise.resolve();
let lastError: string | null = null;
let lastWriteAt: string | null = null;

export function isPgEnabled(): boolean {
  return pool !== null;
}

export function pgStatus() {
  return { enabled: pool !== null, last_write_at: lastWriteAt, last_error: lastError, collections: lastHash.size };
}

export async function initPgPersistence(store: PersistableStore, databaseUrl = process.env.DATABASE_URL): Promise<boolean> {
  if (!databaseUrl || !/^postgres(ql)?:\/\//.test(databaseUrl)) return false;
  const useSsl = /sslmode=require/.test(databaseUrl) || process.env.PGSSLMODE === 'require';
  pool = new pg.Pool({
    connectionString: databaseUrl,
    max: 4,
    connectionTimeoutMillis: 8000,
    ssl: useSsl ? { rejectUnauthorized: false } : undefined,
  });
  pool.on('error', (e) => {
    lastError = e.message;
  });
  await pool.query(`CREATE TABLE IF NOT EXISTS zyrquen_store (
    collection TEXT PRIMARY KEY,
    data JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
  )`);
  const { rows } = await pool.query('SELECT collection, data FROM zyrquen_store');
  const loaded: Record<string, unknown> = {};
  for (const r of rows) {
    loaded[r.collection] = r.data;
    lastHash.set(r.collection, hashOf(r.data));
  }
  store.hydrate(loaded);
  target = store;
  console.log(`[ZYRQUEN] PostgreSQL persistence enabled; hydrated ${rows.length} collection(s).`);
  return true;
}

function hashOf(v: unknown): string {
  return crypto.createHash('sha256').update(JSON.stringify(v)).digest('hex');
}

export function schedulePersist(): void {
  if (!pool || !target || timer) return;
  timer = setTimeout(() => {
    timer = null;
    inflight = inflight.then(flushNow);
  }, 150);
}

async function flushNow(): Promise<void> {
  if (!pool || !target) return;
  try {
    const snap = target.snapshot();
    for (const [key, value] of Object.entries(snap)) {
      const h = hashOf(value);
      if (lastHash.get(key) === h) continue;
      await pool.query(
        `INSERT INTO zyrquen_store (collection, data, updated_at) VALUES ($1, $2::jsonb, now())
         ON CONFLICT (collection) DO UPDATE SET data = EXCLUDED.data, updated_at = now()`,
        [key, JSON.stringify(value)]
      );
      lastHash.set(key, h);
    }
    lastWriteAt = new Date().toISOString();
    lastError = null;
  } catch (e) {
    lastError = e instanceof Error ? e.message : String(e);
    console.error('[ZYRQUEN] PostgreSQL persist failed:', lastError);
  }
}

export async function flushPgPersistence(): Promise<void> {
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
  inflight = inflight.then(flushNow);
  await inflight;
}
