import pg from 'pg';
import { createHash, randomUUID } from 'node:crypto';
const { Pool } = pg;
let pool: pg.Pool | null = null;
let schemaReady: Promise<void> | null = null;
export function databaseConfigured(env: NodeJS.ProcessEnv = process.env) { return Boolean(env.DATABASE_URL?.trim()); }
function db(): pg.Pool {
 if (!databaseConfigured()) throw new Error('DATABASE_NOT_CONFIGURED');
 if (!pool) pool = new Pool({ connectionString: process.env.DATABASE_URL, max: 5, connectionTimeoutMillis: 5000, idleTimeoutMillis: 30000, ...(process.env.DATABASE_SSL === 'require' ? { ssl: { rejectUnauthorized: true } } : {}) });
 return pool;
}
export async function initializePersistence() {
 if (!databaseConfigured()) return false;
 if (!schemaReady) schemaReady = (async () => {
 await db().query("CREATE TABLE IF NOT EXISTS terminal_sessions (id UUID PRIMARY KEY, owner_subject TEXT NOT NULL, workspace_project_id TEXT, state TEXT NOT NULL CHECK(state IN ('ACTIVE','CLOSED')), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), closed_at TIMESTAMPTZ); CREATE INDEX IF NOT EXISTS terminal_sessions_owner_created ON terminal_sessions(owner_subject,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_approvals (id UUID PRIMARY KEY, session_id UUID NOT NULL REFERENCES terminal_sessions(id), execution_id UUID NOT NULL UNIQUE, workspace_project_id TEXT NOT NULL, command_sha256 CHAR(64) NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('APPROVED','REJECTED')), decided_by TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_approvals ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ; ALTER TABLE terminal_approvals ADD COLUMN IF NOT EXISTS consumed_at TIMESTAMPTZ; CREATE INDEX IF NOT EXISTS terminal_approvals_session ON terminal_approvals(session_id,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_audit (id BIGSERIAL PRIMARY KEY, event_id UUID NOT NULL UNIQUE, actor_subject TEXT NOT NULL, event_type TEXT NOT NULL, target_id TEXT NOT NULL, details JSONB NOT NULL DEFAULT '{}'::jsonb, previous_hash CHAR(64) NOT NULL, event_hash CHAR(64) NOT NULL UNIQUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_audit ADD COLUMN IF NOT EXISTS hash_payload TEXT; CREATE TABLE IF NOT EXISTS terminal_audit_head (singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK(singleton), last_hash CHAR(64) NOT NULL); INSERT INTO terminal_audit_head(singleton,last_hash) VALUES(TRUE,repeat('0',64)) ON CONFLICT(singleton) DO NOTHING;");
 await db().query("CREATE TABLE IF NOT EXISTS terminal_execution_control (execution_id UUID PRIMARY KEY, owner_subject TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('RUNNING','CANCEL_REQUESTED','COMPLETED','CANCELLED','FAILED')), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), cancel_requested_at TIMESTAMPTZ, finished_at TIMESTAMPTZ); CREATE INDEX IF NOT EXISTS terminal_execution_control_owner_state ON terminal_execution_control(owner_subject,state);");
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
export async function persistenceHealth(){if(!databaseConfigured())return{configured:false,connected:false};try{await initializePersistence();await db().query('SELECT 1');return{configured:true,connected:true};}catch{return{configured:true,connected:false};}}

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


export type ExecutionControlState = 'RUNNING' | 'CANCEL_REQUESTED' | 'COMPLETED' | 'CANCELLED' | 'FAILED';

export async function registerExecutionControl(executionId: string, ownerSubject: string) {
  await initializePersistence();
  await db().query(
    "INSERT INTO terminal_execution_control(execution_id,owner_subject,state) VALUES($1,$2,'RUNNING') ON CONFLICT(execution_id) DO UPDATE SET owner_subject=EXCLUDED.owner_subject,state='RUNNING',cancel_requested_at=NULL,finished_at=NULL",
    [executionId, ownerSubject],
  );
}

export async function requestExecutionCancellation(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
): Promise<'CANCELLATION_REQUESTED' | 'ALREADY_STOPPING' | 'NOT_FOUND' | 'FORBIDDEN' | 'COMPLETED'> {
  await initializePersistence();
  const result = await db().query(
    "SELECT owner_subject,state FROM terminal_execution_control WHERE execution_id=$1",
    [executionId],
  );
  if (!result.rowCount) return 'NOT_FOUND';
  const row = result.rows[0] as { owner_subject: string; state: ExecutionControlState };
  if (!isAdmin && row.owner_subject !== requesterSubject) return 'FORBIDDEN';
  if (row.state === 'CANCEL_REQUESTED') return 'ALREADY_STOPPING';
  if (row.state !== 'RUNNING') return 'COMPLETED';
  await db().query(
    "UPDATE terminal_execution_control SET state='CANCEL_REQUESTED',cancel_requested_at=now() WHERE execution_id=$1 AND state='RUNNING'",
    [executionId],
  );
  return 'CANCELLATION_REQUESTED';
}

export async function isExecutionCancellationRequested(executionId: string): Promise<boolean> {
  await initializePersistence();
  const result = await db().query(
    "SELECT state FROM terminal_execution_control WHERE execution_id=$1",
    [executionId],
  );
  return (result.rowCount ?? 0) > 0 && result.rows[0].state === 'CANCEL_REQUESTED';
}

export async function finishExecutionControl(executionId: string, state: Extract<ExecutionControlState, 'COMPLETED' | 'CANCELLED' | 'FAILED'>) {
  await initializePersistence();
  await db().query(
    "UPDATE terminal_execution_control SET state=$2,finished_at=now() WHERE execution_id=$1",
    [executionId, state],
  );
}
