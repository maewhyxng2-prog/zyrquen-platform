import pg from 'pg';
import { createHash, randomUUID } from 'node:crypto';
const { Pool } = pg;
let pool: pg.Pool | null = null;
let schemaReady: Promise<void> | null = null;
export function cloudSqlConfigured(env: NodeJS.ProcessEnv = process.env) {
 return Boolean(env['SQL_HOST']?.trim() && env['SQL_USER']?.trim() && env['SQL_DB_NAME']?.trim());
}
export function databaseConfigured(env: NodeJS.ProcessEnv = process.env) {
 return cloudSqlConfigured(env) || Boolean(env.DATABASE_URL?.trim());
}
function sslConfig(env: NodeJS.ProcessEnv = process.env) {
 const mode = env.DATABASE_SSL?.trim().toLowerCase();
 return mode === 'true' || mode === 'require' ? { ssl: { rejectUnauthorized: true } } : {};
}
function classifyPersistenceError(err: unknown): string {
 const code = typeof (err as { code?: unknown })?.code === 'string' ? (err as { code: string }).code : '';
 const message = typeof (err as { message?: unknown })?.message === 'string' ? (err as { message: string }).message : '';
 if (code === 'ECONNREFUSED') return 'CONNECTION_REFUSED';
 if (code === 'ETIMEDOUT' || /timeout/i.test(message)) return 'CONNECTION_TIMEOUT';
 if (code === 'ENETUNREACH' || code === 'EHOSTUNREACH' || code === 'ENOTFOUND' || code === 'EAI_AGAIN') return 'NETWORK_UNREACHABLE';
 if (code === '28P01' || code === '28000') return 'AUTH_FAILED';
 if (code === '3D000') return 'DATABASE_NOT_FOUND';
 if (code === '42501') return 'PERMISSION_DENIED';
 if (/SSL|TLS|certificate|CERT|UNABLE_TO_VERIFY|SELF_SIGNED/i.test(`${code} ${message}`)) return 'TLS_ERROR';
 if (err instanceof TypeError || /Invalid URL/i.test(message)) return 'INVALID_DATABASE_URL';
 return 'CONNECTION_FAILED';
}
function db(): pg.Pool {
 if (!databaseConfigured()) throw new Error('DATABASE_NOT_CONFIGURED');
 if (!pool) {
  pool = cloudSqlConfigured()
   ? new Pool({
      host: process.env['SQL_HOST'],
      user: process.env['SQL_USER'],
      password: process.env['SQL_PASSWORD'],
      database: process.env['SQL_DB_NAME'],
      max: 5,
      connectionTimeoutMillis: 15000,
      idleTimeoutMillis: 30000,
     })
   : new Pool({
      connectionString: process.env.DATABASE_URL,
      max: 5,
      connectionTimeoutMillis: 5000,
      idleTimeoutMillis: 30000,
      ...sslConfig(),
     });
  pool.on('error', (err) => { console.error('[persistence] idle pool error:', classifyPersistenceError(err)); });
 }
 return pool;
}
export async function initializePersistence() {
 if (!databaseConfigured()) return false;
 if (!schemaReady) schemaReady = (async () => {
  if (cloudSqlConfigured()) {
   await db().query('SELECT 1 FROM terminal_sessions LIMIT 0');
   return;
  }
  await db().query("CREATE TABLE IF NOT EXISTS terminal_sessions (id UUID PRIMARY KEY, owner_subject TEXT NOT NULL, workspace_project_id TEXT, state TEXT NOT NULL CHECK(state IN ('ACTIVE','CLOSED')), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), closed_at TIMESTAMPTZ); CREATE INDEX IF NOT EXISTS terminal_sessions_owner_created ON terminal_sessions(owner_subject,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_approvals (id UUID PRIMARY KEY, session_id UUID NOT NULL REFERENCES terminal_sessions(id), execution_id UUID NOT NULL UNIQUE, workspace_project_id TEXT NOT NULL, command_sha256 CHAR(64) NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('APPROVED','REJECTED')), decided_by TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_approvals ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ; ALTER TABLE terminal_approvals ADD COLUMN IF NOT EXISTS consumed_at TIMESTAMPTZ; CREATE INDEX IF NOT EXISTS terminal_approvals_session ON terminal_approvals(session_id,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_audit (id BIGSERIAL PRIMARY KEY, event_id UUID NOT NULL UNIQUE, actor_subject TEXT NOT NULL, event_type TEXT NOT NULL, target_id TEXT NOT NULL, details JSONB NOT NULL DEFAULT '{}'::jsonb, previous_hash CHAR(64) NOT NULL, event_hash CHAR(64) NOT NULL UNIQUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_audit ADD COLUMN IF NOT EXISTS hash_payload TEXT; CREATE TABLE IF NOT EXISTS terminal_audit_head (singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK(singleton), last_hash CHAR(64) NOT NULL); INSERT INTO terminal_audit_head(singleton,last_hash) VALUES(TRUE,repeat('0',64)) ON CONFLICT(singleton) DO NOTHING;");
 })().catch(error => { schemaReady = null; throw error; });
 await schemaReady; return true;
}
async function appendAudit(client: pg.PoolClient, actor: string, type: string, target: string, details: Record<string,unknown>) {
 const head=await client.query('SELECT last_hash FROM terminal_audit_head WHERE singleton=TRUE FOR UPDATE');
 const previous=String(head.rows[0].last_hash), eventId=randomUUID(), createdAt=new Date().toISOString();
 const payload=JSON.stringify({eventId,actor,type,target,details,previous,createdAt});
 const hash=createHash('sha256').update(payload).digest('hex');
 await client.query('INSERT INTO terminal_audit(event_id,actor_subject,event_type,target_id,details,previous_hash,event_hash,created_at,hash_payload) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)',[eventId,actor,type,target,details,previous,hash,createdAt,payload]);
 await client.query('UPDATE terminal_audit_head SET last_hash=$1 WHERE singleton=TRUE',[hash]);
}
export async function createSession(owner:string,project:string|null) {
 await initializePersistence(); const client=await db().connect(), id=randomUUID();
 try { await client.query('BEGIN'); await client.query("INSERT INTO terminal_sessions(id,owner_subject,workspace_project_id,state) VALUES($1,$2,$3,'ACTIVE')",[id,owner,project]); await appendAudit(client,owner,'SESSION_CREATED',id,{workspaceProjectId:project}); await client.query('COMMIT'); return {id,state:'ACTIVE' as const}; }
 catch(error) { await client.query('ROLLBACK'); throw error; } finally { client.release(); }
}
export async function decideApproval(input:{sessionId:string;executionId:string;workspaceProjectId:string;commandSha256:string;decision:'APPROVED'|'REJECTED';reason:string;adminSubject:string}) {
 await initializePersistence(); const client=await db().connect(), id=randomUUID();
 try { await client.query('BEGIN'); const session=await client.query("SELECT id,state,workspace_project_id FROM terminal_sessions WHERE id=$1 FOR UPDATE",[input.sessionId]);
 if (!session.rowCount || session.rows[0].state!=='ACTIVE') { await client.query('ROLLBACK'); return {error:'SESSION_NOT_FOUND_OR_INACTIVE' as const}; }
 if (session.rows[0].workspace_project_id !== input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SCOPE_MISMATCH' as const}; }
 const exists=await client.query('SELECT id FROM terminal_approvals WHERE execution_id=$1',[input.executionId]); if(exists.rowCount){await client.query('ROLLBACK');return {error:'EXECUTION_ID_ALREADY_DECIDED' as const};}
 await client.query('INSERT INTO terminal_approvals(id,session_id,execution_id,workspace_project_id,command_sha256,decision,decided_by,reason,expires_at) VALUES($1,$2,$3,$4,$5,$6,$7,$8,CASE WHEN $6 = \'APPROVED\' THEN now() + interval \'5 minutes\' ELSE now() END)',[id,input.sessionId,input.executionId,input.workspaceProjectId,input.commandSha256,input.decision,input.adminSubject,input.reason]);
 await appendAudit(client,input.adminSubject,'APPROVAL_'+input.decision,id,{sessionId:input.sessionId,executionId:input.executionId,workspaceProjectId:input.workspaceProjectId,commandSha256:input.commandSha256,reason:input.reason}); await client.query('COMMIT'); return {id,decision:input.decision,approved:false as const,executionAllowed:false as const};
 } catch(error){await client.query('ROLLBACK');throw error;} finally{client.release();}
}
export async function listSessionApprovals(sessionId:string,requester:string,isAdmin:boolean){
 await initializePersistence(); const result=await db().query('SELECT a.id,a.execution_id,a.workspace_project_id,a.command_sha256,a.decision,a.decided_by,a.reason,a.created_at,a.expires_at,a.consumed_at FROM terminal_approvals a JOIN terminal_sessions s ON s.id=a.session_id WHERE a.session_id=$1 AND ($2::boolean OR s.owner_subject=$3) ORDER BY a.created_at DESC LIMIT 100',[sessionId,isAdmin,requester]); return result.rows;
}
export async function persistenceHealth(){
 if(!databaseConfigured()) return {configured:false,connected:false};
 try{await initializePersistence();await db().query('SELECT 1');return {configured:true,connected:true};}
 catch(err){
  const reason=classifyPersistenceError(err);
  console.error('[persistence] health check failed:', reason);
  return {configured:true,connected:false,reason};
 }
}

export async function verifyAuditChain() {
 await initializePersistence();
 const [events, head] = await Promise.all([
  db().query('SELECT previous_hash,event_hash,hash_payload FROM terminal_audit ORDER BY id ASC'),
  db().query('SELECT last_hash FROM terminal_audit_head WHERE singleton=TRUE'),
 ]);
 let expectedPrevious='0'.repeat(64), checkedPayloads=0, legacyUnverified=0;
 for (const event of events.rows) {
  if (String(event.previous_hash).trim() !== expectedPrevious) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_LINK_MISMATCH' as const };
  if (typeof event.hash_payload === 'string') {
   const calculated=createHash('sha256').update(event.hash_payload).digest('hex');
   if (calculated !== String(event.event_hash).trim()) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_PAYLOAD_HASH_MISMATCH' as const };
   checkedPayloads += 1;
  } else legacyUnverified += 1;
  expectedPrevious=String(event.event_hash).trim();
 }
 const storedHead=String(head.rows[0]?.last_hash ?? '0'.repeat(64)).trim();
 if (storedHead !== expectedPrevious) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_HEAD_MISMATCH' as const };
 return { valid:true, state:legacyUnverified ? 'PARTIAL' as const : 'VERIFIED' as const, events:events.rowCount, checkedPayloads, legacyUnverified, head:storedHead };
}


export interface ApprovalGateInput {
  sessionId: string;
  executionId: string;
  workspaceProjectId: string;
  commandSha256: string;
  requesterSubject: string;
}

export async function verifyApproval(input: ApprovalGateInput) {
  await initializePersistence();
  const result = await db().query('SELECT a.id,a.decision,a.expires_at,a.consumed_at,s.state AS session_state FROM terminal_approvals a JOIN terminal_sessions s ON s.id=a.session_id WHERE a.session_id=$1 AND a.execution_id=$2 AND a.workspace_project_id=$3 AND a.command_sha256=$4 AND s.owner_subject=$5', [input.sessionId, input.executionId, input.workspaceProjectId, input.commandSha256, input.requesterSubject]);
  if (!result.rowCount) return { ok: false as const, error: 'APPROVAL_NOT_FOUND' as const };
  const row = result.rows[0];
  if (row.session_state !== 'ACTIVE') return { ok: false as const, error: 'SESSION_NOT_ACTIVE' as const };
  if (row.decision !== 'APPROVED') return { ok: false as const, error: 'APPROVAL_REJECTED' as const };
  if (row.consumed_at) return { ok: false as const, error: 'APPROVAL_ALREADY_CONSUMED' as const };
  if (!row.expires_at || new Date(row.expires_at).getTime() <= Date.now()) return { ok: false as const, error: 'APPROVAL_EXPIRED' as const };
  return { ok: true as const, approval: { id: row.id, expiresAt: row.expires_at } };
}

export async function claimApproval(input: ApprovalGateInput) {
  await initializePersistence();
  const result = await db().query('UPDATE terminal_approvals a SET consumed_at=now() FROM terminal_sessions s WHERE s.id=a.session_id AND a.session_id=$1 AND a.execution_id=$2 AND a.workspace_project_id=$3 AND a.command_sha256=$4 AND s.owner_subject=$5 AND s.state=\'ACTIVE\' AND a.decision=\'APPROVED\' AND a.consumed_at IS NULL AND a.expires_at>now() RETURNING a.id,a.expires_at,a.consumed_at', [input.sessionId, input.executionId, input.workspaceProjectId, input.commandSha256, input.requesterSubject]);
  if (result.rowCount) {
    const row = result.rows[0];
    return { ok: true as const, approval: { id: row.id, expiresAt: row.expires_at, consumedAt: row.consumed_at } };
  }
  return verifyApproval(input);
}

export async function recordExecutionAudit(input: {
  actorSubject: string;
  eventType:
    | 'EXECUTION_STARTED'
    | 'EXECUTION_COMPLETED'
    | 'EXECUTION_FAILED'
    | 'EXECUTION_STOPPED'
    | 'EXECUTION_BLOCKED';
  executionId: string;
  details: Record<string, unknown>;
}) {
  await initializePersistence();
  const client = await db().connect();
  try {
    await client.query('BEGIN');
    await appendAudit(client, input.actorSubject, input.eventType, input.executionId, input.details);
    await client.query('COMMIT');
  } catch (error) {
    await client.query('ROLLBACK');
    throw error;
  } finally {
    client.release();
  }
}

export async function listTerminalHistory(
  requesterSubject: string,
  isAdmin: boolean,
  options: { workspaceProjectId?: string; sessionId?: string; limit?: number } = {},
) {
  await initializePersistence();
  const limit = Math.min(200, Math.max(1, Math.trunc(options.limit ?? 50)));
  const conditions: string[] = [
    "event_type IN ('EXECUTION_STARTED','EXECUTION_COMPLETED','EXECUTION_FAILED','EXECUTION_STOPPED','EXECUTION_BLOCKED','APPROVAL_APPROVED','APPROVAL_REJECTED')",
    '($1::boolean OR actor_subject = $2 OR details->>\'requesterSubject\' = $2)',
  ];
  const params: unknown[] = [isAdmin, requesterSubject];
  if (options.workspaceProjectId) {
    params.push(options.workspaceProjectId);
    conditions.push(`details->>'workspaceProjectId' = $${params.length}`);
  }
  if (options.sessionId) {
    params.push(options.sessionId);
    conditions.push(`details->>'sessionId' = $${params.length}`);
  }
  params.push(limit);
  const result = await db().query(
    `SELECT event_id, actor_subject, event_type, target_id, details, event_hash, created_at
     FROM terminal_audit
     WHERE ${conditions.join(' AND ')}
     ORDER BY id DESC
     LIMIT $${params.length}`,
    params,
  );
  return result.rows.map((row) => ({
    eventId: String(row.event_id),
    actorSubject: String(row.actor_subject),
    eventType: String(row.event_type),
    targetId: String(row.target_id),
    details: row.details && typeof row.details === 'object' ? row.details : {},
    eventHash: String(row.event_hash),
    createdAt: new Date(row.created_at).toISOString(),
  }));
}
