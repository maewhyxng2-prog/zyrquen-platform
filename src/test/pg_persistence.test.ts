// Real-PostgreSQL tests (no mocks). Requires TEST_DATABASE_URL; otherwise the suite is reported as skipped.
import { spawn } from 'child_process';
import path from 'path';
import pg from 'pg';
import { afterAll, beforeEach, describe, expect, it } from 'vitest';
import {
  closePgPersistence,
  flushPgPersistence,
  getOrCreatePersistentSecret,
  initPgPersistence,
  pgStatus,
  schedulePersist,
} from '../server/pg_persistence.ts';

const URL = process.env.TEST_DATABASE_URL;
const d = URL ? describe : describe.skip;

function makeStore(initial: Record<string, unknown> = {}) {
  const data: Record<string, unknown> = { alpha: [], beta: [], ...initial };
  return {
    data,
    snapshot: () => data,
    hydrate: (x: Record<string, unknown>) => Object.assign(data, x),
  };
}

function runHelper(name: string, lockWaitMs: number, holdMs: number): Promise<Record<string, unknown>> {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [path.resolve('src/test/helpers/pg_writer.ts'), name, String(lockWaitMs), String(holdMs)], {
      env: { ...process.env, DATABASE_URL: URL },
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (b) => (out += b));
    child.stderr.on('data', (b) => (err += b));
    child.on('close', (code) => {
      const line = out.trim().split('\n').filter((l) => l.startsWith('{')).pop();
      if (!line) return reject(new Error(`helper ${name} exit ${code}: ${err}`));
      resolve(JSON.parse(line));
    });
  });
}

d('pg_persistence (real PostgreSQL)', () => {
  const admin = new pg.Pool({ connectionString: URL });
  beforeEach(async () => {
    await closePgPersistence();
    await admin.query('DROP TABLE IF EXISTS zyrquen_store');
    await admin.query('DROP TABLE IF EXISTS zyrquen_secrets');
  });
  afterAll(async () => {
    await closePgPersistence();
    await admin.end();
  });

  it('restart recovery: data written by one process lifetime is hydrated by the next', async () => {
    const s1 = makeStore();
    expect(await initPgPersistence(s1, URL)).toBe(true);
    (s1.data.alpha as unknown[]).push({ id: 1, text: 'ภาษาไทย ✓' });
    schedulePersist();
    await closePgPersistence(); // flushes
    const s2 = makeStore();
    expect(await initPgPersistence(s2, URL)).toBe(true);
    expect(s2.data.alpha).toEqual([{ id: 1, text: 'ภาษาไทย ✓' }]);
  });

  it('flush is atomic: a failing collection rolls back every collection in the same flush', async () => {
    const s = makeStore();
    expect(await initPgPersistence(s, URL)).toBe(true);
    (s.data.alpha as unknown[]).push('good');
    // Real DB-side failure on the SECOND collection written: a CHECK constraint rejects it.
    await admin.query("ALTER TABLE zyrquen_store ADD CONSTRAINT no_forbidden CHECK (data::text NOT LIKE '%FORBIDDEN%')");
    s.data.beta = ['FORBIDDEN'];
    await flushPgPersistence();
    expect(pgStatus().last_error).toMatch(/no_forbidden|check constraint/i);
    const rows = await admin.query('SELECT collection FROM zyrquen_store');
    expect(rows.rowCount).toBe(0); // nothing partially committed
    // After the bad value is fixed, the retry persists both together.
    s.data.beta = ['fixed'];
    await flushPgPersistence();
    const after = await admin.query('SELECT collection, data FROM zyrquen_store ORDER BY collection');
    expect(after.rows.map((r) => r.collection)).toEqual(['alpha', 'beta']);
    expect(pgStatus().last_error).toBeNull();
  });

  it('U+0000 in user content does not wedge persistence', async () => {
    const s = makeStore();
    expect(await initPgPersistence(s, URL)).toBe(true);
    s.data.alpha = ['a\u0000b'];
    await flushPgPersistence();
    expect(pgStatus().last_error).toBeNull();
    const r = await admin.query("SELECT data FROM zyrquen_store WHERE collection='alpha'");
    expect(r.rows[0].data).toEqual(['ab']);
  });

  it('many rapid mutations converge to the exact in-memory state', async () => {
    const s = makeStore();
    expect(await initPgPersistence(s, URL)).toBe(true);
    for (let i = 0; i < 200; i++) {
      (s.data.alpha as number[]).push(i);
      schedulePersist();
      if (i % 40 === 0) await new Promise((r) => setTimeout(r, 200));
    }
    await flushPgPersistence();
    const r = await admin.query("SELECT data FROM zyrquen_store WHERE collection='alpha'");
    expect(r.rows[0].data).toEqual(s.data.alpha);
  });

  it('secret creation is atomic under concurrency (single winner, identical value)', async () => {
    const s = makeStore();
    expect(await initPgPersistence(s, URL)).toBe(true);
    const vals = await Promise.all(Array.from({ length: 25 }, () => getOrCreatePersistentSecret('session_secret')));
    expect(new Set(vals).size).toBe(1);
    expect(vals[0]).toMatch(/^[0-9a-f]{64}$/);
    await closePgPersistence();
    const s2 = makeStore();
    await initPgPersistence(s2, URL);
    expect(await getOrCreatePersistentSecret('session_secret')).toBe(vals[0]); // survives restart
  });

  it('single-writer lock: a second live process refuses to write, and takes over after the first exits', async () => {
    // Process A holds the lock for 4s; B waits 800ms only -> must NOT get the lock.
    const a = runHelper('A', 1000, 4000);
    await new Promise((r) => setTimeout(r, 1500));
    const b = await runHelper('B', 800, 0);
    expect((b.status as { writer_lock: string }).writer_lock).toBe('NOT_ACQUIRED');
    expect(b.enabled).toBe(false);
    const ra = await a;
    expect(ra.enabled).toBe(true);
    // Both processes saw the same persisted session secret? B has no write access to secrets, so null.
    expect(b.secret).toBeNull();
    // After A exits, C acquires the lock and sees A's data (no lost update).
    const c = await runHelper('C', 3000, 0);
    expect(c.enabled).toBe(true);
    const r = await admin.query("SELECT data FROM zyrquen_store WHERE collection='items'");
    expect(r.rows[0].data).toEqual(['A', 'C']);
  }, 30000);
});
