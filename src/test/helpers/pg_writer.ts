// Helper process for pg_persistence tests: acts as one app instance.
// usage: node pg_writer.ts <name> <lockWaitMs> <holdMs>
import {
  closePgPersistence,
  flushPgPersistence,
  getOrCreatePersistentSecret,
  initPgPersistence,
  pgStatus,
  schedulePersist,
} from '../../server/pg_persistence.ts';

const [name, lockWaitMs, holdMs] = process.argv.slice(2);
const data: Record<string, unknown> = { items: [] };
const store = {
  snapshot: () => data,
  hydrate: (d: Record<string, unknown>) => Object.assign(data, d),
};
const enabled = await initPgPersistence(store, process.env.DATABASE_URL, { lockWaitMs: Number(lockWaitMs) });
const secret = await getOrCreatePersistentSecret('session_secret');
if (enabled) {
  (data.items as string[]).push(name);
  schedulePersist();
  await flushPgPersistence();
}
console.log(JSON.stringify({ name, enabled, status: pgStatus(), secret }));
await new Promise((r) => setTimeout(r, Number(holdMs)));
await closePgPersistence();
process.exit(0);
