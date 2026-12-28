import pg from 'pg';
import { createHash, randomUUID } from 'node:crypto';
const { Pool } = pg;
let pool: pg.Pool | null = null;
let migrationPool: pg.Pool | null = null;
let schemaReady: Promise<void> | null = null;
export function databaseConfigured(env: NodeJS.ProcessEnv = process.env) { return Boolean(env.DATABASE_URL?.trim()); }
function db(): pg.Pool {
 if (!databaseConfigured()) throw new Error('DATABASE_NOT_CONFIGURED');
 if (!pool) pool = new Pool({ connectionString: process.env.DATABASE_URL, max: 5, connectionTimeoutMillis: 5000, idleTimeoutMillis: 30000, allowExitOnIdle: true, ...(process.env.DATABASE_SSL === 'require' ? { ssl: { rejectUnauthorized: true } } : {}) });
 return pool;
}
function migrationDb(): pg.Pool {
 if (!databaseConfigured()) throw new Error('DATABASE_NOT_CONFIGURED');
 const connectionString=process.env.DATABASE_MIGRATION_URL?.trim() || process.env.DATABASE_URL;
 if (!migrationPool) migrationPool = new Pool({ connectionString, max: 2, connectionTimeoutMillis: 5000, idleTimeoutMillis: 30000, allowExitOnIdle: true, ...(process.env.DATABASE_SSL === 'require' ? { ssl: { rejectUnauthorized: true } } : {}) });
 return migrationPool;
}
export async function initializePersistence() {
 if (!databaseConfigured()) return false;
 if (!schemaReady) schemaReady = (async () => {
 await migrationDb().query("CREATE TABLE IF NOT EXISTS terminal_sessions (id UUID PRIMARY KEY, owner_subject TEXT NOT NULL, workspace_project_id TEXT, state TEXT NOT NULL CHECK(state IN ('ACTIVE','CLOSED')), created_at TIMESTAMPTZ NOT NULL DEFAULT now(), closed_at TIMESTAMPTZ); CREATE INDEX IF NOT EXISTS terminal_sessions_owner_created ON terminal_sessions(owner_subject,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_execution_intents (id UUID PRIMARY KEY, session_id UUID NOT NULL REFERENCES terminal_sessions(id), owner_subject TEXT NOT NULL, execution_id UUID NOT NULL UNIQUE, workspace_project_id TEXT NOT NULL, command_sha256 CHAR(64) NOT NULL, cwd_sha256 CHAR(64) NOT NULL, workspace_snapshot_sha256 CHAR(64), profile TEXT, state TEXT NOT NULL CHECK(state IN ('PENDING','DECIDED')), created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_execution_intents ADD COLUMN IF NOT EXISTS workspace_snapshot_sha256 CHAR(64); ALTER TABLE terminal_execution_intents ADD COLUMN IF NOT EXISTS profile TEXT; CREATE INDEX IF NOT EXISTS terminal_intents_session ON terminal_execution_intents(session_id,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_approvals (id UUID PRIMARY KEY, session_id UUID NOT NULL REFERENCES terminal_sessions(id), execution_id UUID NOT NULL UNIQUE, workspace_project_id TEXT NOT NULL, command_sha256 CHAR(64) NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('APPROVED','REJECTED')), workspace_snapshot_sha256 CHAR(64), decided_by TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_approvals ADD COLUMN IF NOT EXISTS workspace_snapshot_sha256 CHAR(64); ALTER TABLE terminal_execution_intents DROP CONSTRAINT IF EXISTS terminal_execution_intents_state_check; ALTER TABLE terminal_execution_intents ADD CONSTRAINT terminal_execution_intents_state_check CHECK(state IN ('PENDING','DECIDED','CONSUMED')); CREATE TABLE IF NOT EXISTS terminal_execution_grants (id UUID PRIMARY KEY, jti UUID NOT NULL UNIQUE, execution_id UUID NOT NULL UNIQUE, approval_id UUID NOT NULL REFERENCES terminal_approvals(id), owner_subject TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('ISSUED','COMPLETED','FAILED','UNCERTAIN')), issued_at TIMESTAMPTZ NOT NULL, expires_at TIMESTAMPTZ NOT NULL, result JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT now()); CREATE INDEX IF NOT EXISTS terminal_grants_owner_created ON terminal_execution_grants(owner_subject,created_at DESC); CREATE OR REPLACE FUNCTION terminal_guard_intent_mutation() RETURNS trigger LANGUAGE plpgsql AS $func$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION 'EXECUTION_INTENT_IMMUTABLE'; END IF; IF NOT ((OLD.state='PENDING' AND NEW.state='DECIDED') OR (OLD.state='DECIDED' AND NEW.state='CONSUMED')) THEN RAISE EXCEPTION 'INVALID_EXECUTION_INTENT_TRANSITION'; END IF; IF OLD.state='PENDING' AND NEW.state='DECIDED' AND NOT EXISTS(SELECT 1 FROM terminal_approvals a WHERE a.execution_id=OLD.execution_id AND a.session_id=OLD.session_id AND a.workspace_project_id=OLD.workspace_project_id AND a.command_sha256=OLD.command_sha256 AND a.workspace_snapshot_sha256=OLD.workspace_snapshot_sha256) THEN RAISE EXCEPTION 'ADMIN_DECISION_REQUIRED_FOR_INTENT_TRANSITION'; END IF; IF OLD.state='DECIDED' AND NEW.state='CONSUMED' AND NOT EXISTS(SELECT 1 FROM terminal_execution_grants g WHERE g.execution_id=OLD.execution_id AND g.owner_subject=OLD.owner_subject) THEN RAISE EXCEPTION 'EXECUTION_GRANT_REQUIRED_FOR_INTENT_CONSUMPTION'; END IF; IF (NEW.id,NEW.session_id,NEW.owner_subject,NEW.execution_id,NEW.workspace_project_id,NEW.command_sha256,NEW.cwd_sha256,NEW.workspace_snapshot_sha256,NEW.profile,NEW.created_at) IS DISTINCT FROM (OLD.id,OLD.session_id,OLD.owner_subject,OLD.execution_id,OLD.workspace_project_id,OLD.command_sha256,OLD.cwd_sha256,OLD.workspace_snapshot_sha256,OLD.profile,OLD.created_at) THEN RAISE EXCEPTION 'EXECUTION_INTENT_FIELDS_IMMUTABLE'; END IF; RETURN NEW; END; $func$; DROP TRIGGER IF EXISTS terminal_intent_guard ON terminal_execution_intents; CREATE TRIGGER terminal_intent_guard BEFORE UPDATE OR DELETE ON terminal_execution_intents FOR EACH ROW EXECUTE FUNCTION terminal_guard_intent_mutation(); CREATE OR REPLACE FUNCTION terminal_guard_grant_mutation() RETURNS trigger LANGUAGE plpgsql AS $func$ BEGIN IF TG_OP='DELETE' THEN RAISE EXCEPTION 'EXECUTION_GRANT_IMMUTABLE'; END IF; IF OLD.state<>'ISSUED' OR NEW.state NOT IN ('COMPLETED','FAILED','UNCERTAIN') OR OLD.result IS NOT NULL THEN RAISE EXCEPTION 'INVALID_EXECUTION_GRANT_TRANSITION'; END IF; IF (NEW.id,NEW.jti,NEW.execution_id,NEW.approval_id,NEW.owner_subject,NEW.issued_at,NEW.expires_at,NEW.created_at) IS DISTINCT FROM (OLD.id,OLD.jti,OLD.execution_id,OLD.approval_id,OLD.owner_subject,OLD.issued_at,OLD.expires_at,OLD.created_at) THEN RAISE EXCEPTION 'EXECUTION_GRANT_FIELDS_IMMUTABLE'; END IF; RETURN NEW; END; $func$; DROP TRIGGER IF EXISTS terminal_grant_guard ON terminal_execution_grants; CREATE TRIGGER terminal_grant_guard BEFORE UPDATE OR DELETE ON terminal_execution_grants FOR EACH ROW EXECUTE FUNCTION terminal_guard_grant_mutation(); CREATE INDEX IF NOT EXISTS terminal_approvals_session ON terminal_approvals(session_id,created_at DESC); CREATE TABLE IF NOT EXISTS terminal_audit (id BIGSERIAL PRIMARY KEY, event_id UUID NOT NULL UNIQUE, actor_subject TEXT NOT NULL, event_type TEXT NOT NULL, target_id TEXT NOT NULL, details JSONB NOT NULL DEFAULT '{}'::jsonb, previous_hash CHAR(64) NOT NULL, event_hash CHAR(64) NOT NULL UNIQUE, created_at TIMESTAMPTZ NOT NULL DEFAULT now()); ALTER TABLE terminal_audit ADD COLUMN IF NOT EXISTS hash_payload TEXT; CREATE TABLE IF NOT EXISTS terminal_audit_head (singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK(singleton), last_hash CHAR(64) NOT NULL); INSERT INTO terminal_audit_head(singleton,last_hash) VALUES(TRUE,repeat('0',64)) ON CONFLICT(singleton) DO NOTHING; CREATE OR REPLACE FUNCTION terminal_reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $func$ BEGIN RAISE EXCEPTION 'APPEND_ONLY_RECORD'; END; $func$; DROP TRIGGER IF EXISTS terminal_audit_append_only ON terminal_audit; CREATE TRIGGER terminal_audit_append_only BEFORE UPDATE OR DELETE ON terminal_audit FOR EACH ROW EXECUTE FUNCTION terminal_reject_mutation(); DROP TRIGGER IF EXISTS terminal_approvals_append_only ON terminal_approvals; CREATE TRIGGER terminal_approvals_append_only BEFORE UPDATE OR DELETE ON terminal_approvals FOR EACH ROW EXECUTE FUNCTION terminal_reject_mutation();");
 })().catch(error => { schemaReady = null; throw error; });
 await schemaReady; await db().query('SELECT 1'); return true;
}

function stableAuditJson(value:unknown):string {
 if (Array.isArray(value)) return '['+value.map(stableAuditJson).join(',')+']';
 if (value && typeof value==='object') return '{'+Object.keys(value as Record<string,unknown>).sort().map(key=>JSON.stringify(key)+':'+stableAuditJson((value as Record<string,unknown>)[key])).join(',')+'}';
 return JSON.stringify(value);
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

export async function createExecutionIntent(input:{sessionId:string;executionId:string;workspaceProjectId:string;commandSha256:string;cwdSha256:string;workspaceSnapshotSha256:string;profile:'node-test'|'node-build'|'python-test';ownerSubject:string}) {
 await initializePersistence(); const client=await db().connect(), id=randomUUID();
 try {
  await client.query('BEGIN');
  const session=await client.query("SELECT state,owner_subject,workspace_project_id FROM terminal_sessions WHERE id=$1",[input.sessionId]);
  if(!session.rowCount || session.rows[0].state!=='ACTIVE') { await client.query('ROLLBACK'); return {error:'SESSION_NOT_FOUND_OR_INACTIVE' as const}; }
  if(session.rows[0].owner_subject!==input.ownerSubject) { await client.query('ROLLBACK'); return {error:'SESSION_FORBIDDEN' as const}; }
  if(session.rows[0].workspace_project_id!==input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SCOPE_MISMATCH' as const}; }
  await client.query("INSERT INTO terminal_execution_intents(id,session_id,owner_subject,execution_id,workspace_project_id,command_sha256,cwd_sha256,workspace_snapshot_sha256,profile,state) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'PENDING')",[id,input.sessionId,input.ownerSubject,input.executionId,input.workspaceProjectId,input.commandSha256,input.cwdSha256,input.workspaceSnapshotSha256,input.profile]);
  await appendAudit(client,input.ownerSubject,'EXECUTION_INTENT_CREATED',id,{sessionId:input.sessionId,executionId:input.executionId,workspaceProjectId:input.workspaceProjectId,commandSha256:input.commandSha256,cwdSha256:input.cwdSha256,workspaceSnapshotSha256:input.workspaceSnapshotSha256,profile:input.profile});
  await client.query('COMMIT'); return {id,executionId:input.executionId,state:'PENDING' as const,approved:false as const,executionAllowed:false as const};
 } catch(error){await client.query('ROLLBACK'); if(error && typeof error==='object' && 'code' in error && error.code==='23505') return {error:'EXECUTION_ID_ALREADY_DECIDED' as const}; throw error;} finally{client.release();}
}

export async function decideApproval(input:{sessionId:string;executionId:string;workspaceProjectId:string;commandSha256:string;decision:'APPROVED'|'REJECTED';reason:string;adminSubject:string}) {
 await initializePersistence(); const client=await db().connect(), id=randomUUID();
 try { await client.query('BEGIN'); const session=await client.query("SELECT id,state,workspace_project_id FROM terminal_sessions WHERE id=$1",[input.sessionId]);
 if (!session.rowCount || session.rows[0].state!=='ACTIVE') { await client.query('ROLLBACK'); return {error:'SESSION_NOT_FOUND_OR_INACTIVE' as const}; }
 if (session.rows[0].workspace_project_id !== input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SCOPE_MISMATCH' as const}; }
 const intent=await client.query('SELECT id,workspace_project_id,command_sha256,workspace_snapshot_sha256,profile,state FROM terminal_execution_intents WHERE execution_id=$1 AND session_id=$2 FOR UPDATE',[input.executionId,input.sessionId]); if(!intent.rowCount){await client.query('ROLLBACK');return {error:'EXECUTION_INTENT_NOT_FOUND' as const};} if(intent.rows[0].workspace_project_id!==input.workspaceProjectId || String(intent.rows[0].command_sha256).trim()!==input.commandSha256.toLowerCase()){await client.query('ROLLBACK');return {error:'EXECUTION_INTENT_MISMATCH' as const};} if(intent.rows[0].state!=='PENDING'){await client.query('ROLLBACK');return {error:'EXECUTION_ID_ALREADY_DECIDED' as const};}
 await client.query('INSERT INTO terminal_approvals(id,session_id,execution_id,workspace_project_id,command_sha256,decision,workspace_snapshot_sha256,decided_by,reason) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)',[id,input.sessionId,input.executionId,input.workspaceProjectId,input.commandSha256,input.decision,intent.rows[0].workspace_snapshot_sha256,input.adminSubject,input.reason]);
 await client.query("UPDATE terminal_execution_intents SET state='DECIDED' WHERE execution_id=$1",[input.executionId]); await appendAudit(client,input.adminSubject,'APPROVAL_'+input.decision,id,{sessionId:input.sessionId,executionId:input.executionId,workspaceProjectId:input.workspaceProjectId,commandSha256:input.commandSha256,workspaceSnapshotSha256:intent.rows[0].workspace_snapshot_sha256,profile:intent.rows[0].profile,reason:input.reason}); await client.query('COMMIT'); return {id,decision:input.decision,workspaceSnapshotSha256:intent.rows[0].workspace_snapshot_sha256,profile:intent.rows[0].profile,approved:(input.decision==='APPROVED'),executionAllowed:false as const};
 } catch(error){await client.query('ROLLBACK');throw error;} finally{client.release();}
}

export async function listPendingExecutionIntents(limit=100) {
 await initializePersistence();
 const result=await db().query("SELECT i.id,i.session_id,i.execution_id,i.owner_subject,i.workspace_project_id,i.command_sha256,i.cwd_sha256,i.workspace_snapshot_sha256,i.profile,i.state,i.created_at FROM terminal_execution_intents i WHERE i.state='PENDING' ORDER BY i.created_at ASC LIMIT $1",[Math.max(1,Math.min(100,limit))]);
 return result.rows;
}
export async function listSessionIntents(sessionId:string,requester:string,isAdmin:boolean) {
 await initializePersistence();
 const result=await db().query('SELECT i.id,i.session_id,i.execution_id,i.owner_subject,i.workspace_project_id,i.command_sha256,i.cwd_sha256,i.workspace_snapshot_sha256,i.profile,i.state,i.created_at AS intent_created_at,a.decision AS admin_decision,a.decided_by,a.reason,a.created_at AS decision_at FROM terminal_execution_intents i JOIN terminal_sessions s ON s.id=i.session_id LEFT JOIN terminal_approvals a ON a.execution_id=i.execution_id WHERE i.session_id=$1 AND ($2::boolean OR s.owner_subject=$3) ORDER BY i.created_at DESC LIMIT 100',[sessionId,isAdmin,requester]);
 return result.rows;
}

export async function listSessionApprovals(sessionId:string,requester:string,isAdmin:boolean){
 await initializePersistence(); const result=await db().query('SELECT a.id,a.execution_id,a.workspace_project_id,a.command_sha256,a.workspace_snapshot_sha256,a.decision,a.decided_by,a.reason,a.created_at FROM terminal_approvals a JOIN terminal_sessions s ON s.id=a.session_id WHERE a.session_id=$1 AND ($2::boolean OR s.owner_subject=$3) ORDER BY a.created_at DESC LIMIT 100',[sessionId,isAdmin,requester]); return result.rows;
}
export async function persistenceHealth(){if(!databaseConfigured())return{configured:false,connected:false};try{await initializePersistence();await db().query('SELECT id FROM terminal_sessions LIMIT 0');await db().query('SELECT id FROM terminal_execution_intents LIMIT 0');await db().query('SELECT id FROM terminal_approvals LIMIT 0');await db().query('SELECT id FROM terminal_execution_grants LIMIT 0');await db().query('SELECT event_id FROM terminal_audit LIMIT 0');await db().query('SELECT last_hash FROM terminal_audit_head WHERE singleton=TRUE');const privileges=await db().query("SELECT has_table_privilege(current_user,'terminal_sessions','INSERT') AS session_insert,(has_table_privilege(current_user,'terminal_execution_intents','INSERT') AND has_table_privilege(current_user,'terminal_execution_intents','UPDATE')) AS intent_write,has_table_privilege(current_user,'terminal_approvals','INSERT') AS approval_insert,(has_table_privilege(current_user,'terminal_execution_grants','INSERT') AND has_table_privilege(current_user,'terminal_execution_grants','UPDATE')) AS grant_write,has_table_privilege(current_user,'terminal_audit','INSERT') AS audit_insert,has_table_privilege(current_user,'terminal_audit_head','UPDATE') AS audit_head_update,has_sequence_privilege(current_user,'terminal_audit_id_seq','USAGE') AS audit_sequence,has_function_privilege(current_user,'terminal_guard_intent_mutation()','EXECUTE') AS intent_trigger,has_function_privilege(current_user,'terminal_guard_grant_mutation()','EXECUTE') AS grant_trigger,has_function_privilege(current_user,'terminal_reject_mutation()','EXECUTE') AS append_only_trigger");if(Object.values(privileges.rows[0]||{}).some(value=>value!==true))return{configured:true,connected:false,reason:'DATABASE_PRIVILEGES_INCOMPLETE'};return{configured:true,connected:true};}catch{return{configured:true,connected:false};}}


export async function consumeApprovedIntent(input:{sessionId:string;executionId:string;workspaceProjectId:string;ownerSubject:string;workspaceSnapshotSha256:string}) {
 await initializePersistence(); const client=await db().connect(), grantId=randomUUID(), jti=randomUUID();
 const issuedAt=new Date(), expiresAt=new Date(issuedAt.getTime()+120_000);
 try {
  await client.query('BEGIN');
  const session=await client.query("SELECT state,owner_subject,workspace_project_id FROM terminal_sessions WHERE id=$1",[input.sessionId]);
  if(!session.rowCount || session.rows[0].state!=='ACTIVE') { await client.query('ROLLBACK'); return {error:'SESSION_NOT_FOUND_OR_INACTIVE' as const}; }
  if(session.rows[0].owner_subject!==input.ownerSubject) { await client.query('ROLLBACK'); return {error:'SESSION_FORBIDDEN' as const}; }
  if(session.rows[0].workspace_project_id!==input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SCOPE_MISMATCH' as const}; }
  const intent=await client.query("SELECT id,workspace_project_id,command_sha256,workspace_snapshot_sha256,profile,state FROM terminal_execution_intents WHERE execution_id=$1 AND session_id=$2 FOR UPDATE",[input.executionId,input.sessionId]);
  if(!intent.rowCount) { await client.query('ROLLBACK'); return {error:'EXECUTION_INTENT_NOT_FOUND' as const}; }
  if(intent.rows[0].workspace_project_id!==input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SCOPE_MISMATCH' as const}; }
  if(String(intent.rows[0].workspace_snapshot_sha256||'').trim()!==input.workspaceSnapshotSha256) { await client.query('ROLLBACK'); return {error:'WORKSPACE_SNAPSHOT_CHANGED' as const}; }
  if(intent.rows[0].state!=='DECIDED') { await client.query('ROLLBACK'); return {error:'EXECUTION_ID_ALREADY_DECIDED' as const}; }
  if(!['node-test','node-build','python-test'].includes(intent.rows[0].profile)) { await client.query('ROLLBACK'); return {error:'EXECUTION_PROFILE_NOT_ALLOWED' as const}; }
  const approval=await client.query("SELECT id,decision,decided_by,workspace_snapshot_sha256,command_sha256,workspace_project_id FROM terminal_approvals WHERE execution_id=$1 AND session_id=$2",[input.executionId,input.sessionId]);
  if(!approval.rowCount || approval.rows[0].decision!=='APPROVED') { await client.query('ROLLBACK'); return {error:'ADMIN_APPROVAL_REQUIRED' as const}; }
  if(String(approval.rows[0].workspace_snapshot_sha256||'').trim()!==input.workspaceSnapshotSha256 || String(approval.rows[0].command_sha256).trim()!==String(intent.rows[0].command_sha256).trim() || approval.rows[0].workspace_project_id!==input.workspaceProjectId) { await client.query('ROLLBACK'); return {error:'EXECUTION_INTENT_MISMATCH' as const}; }
  await client.query("INSERT INTO terminal_execution_grants(id,jti,execution_id,approval_id,owner_subject,state,issued_at,expires_at) VALUES($1,$2,$3,$4,$5,'ISSUED',$6,$7)",[grantId,jti,input.executionId,approval.rows[0].id,input.ownerSubject,issuedAt,expiresAt]);
  await client.query("UPDATE terminal_execution_intents SET state='CONSUMED' WHERE execution_id=$1",[input.executionId]);
  await appendAudit(client,input.ownerSubject,'EXECUTION_GRANT_ISSUED',grantId,{sessionId:input.sessionId,executionId:input.executionId,approvalId:approval.rows[0].id,approvedBy:approval.rows[0].decided_by,workspaceProjectId:input.workspaceProjectId,workspaceSnapshotSha256:input.workspaceSnapshotSha256,profile:intent.rows[0].profile,jti});
  await client.query('COMMIT');
  return {grantId,jti,executionId:input.executionId,approvalId:approval.rows[0].id,approvedBy:approval.rows[0].decided_by,profile:intent.rows[0].profile,workspaceSnapshotSha256:input.workspaceSnapshotSha256,issuedAt:Math.floor(issuedAt.getTime()/1000),expiresAt:Math.floor(expiresAt.getTime()/1000)};
 } catch(error) { await client.query('ROLLBACK'); throw error; } finally { client.release(); }
}
export async function recordExecutionResult(input:{jti:string;actorSubject:string;state:'COMPLETED'|'FAILED'|'UNCERTAIN';result:Record<string,unknown>}) {
 await initializePersistence(); const client=await db().connect();
 try {
  await client.query('BEGIN');
  const grant=await client.query('SELECT id,execution_id,state FROM terminal_execution_grants WHERE jti=$1 FOR UPDATE',[input.jti]);
  if(!grant.rowCount) { await client.query('ROLLBACK'); return false; }
  if(grant.rows[0].state!=='ISSUED') { await client.query('ROLLBACK'); return false; }
  await client.query('UPDATE terminal_execution_grants SET state=$1,result=$2 WHERE jti=$3',[input.state,input.result,input.jti]);
  await appendAudit(client,input.actorSubject,'EXECUTION_'+input.state,grant.rows[0].id,{executionId:grant.rows[0].execution_id,jti:input.jti,result:input.result});
  await client.query('COMMIT'); return true;
 } catch(error) { await client.query('ROLLBACK'); throw error; } finally { client.release(); }
}

export async function verifyAuditChain() {
 await initializePersistence();
 const [events, head] = await Promise.all([
  db().query('SELECT event_id,actor_subject,event_type,target_id,details,previous_hash,event_hash,created_at,hash_payload FROM terminal_audit ORDER BY id ASC'),
  db().query('SELECT last_hash FROM terminal_audit_head WHERE singleton=TRUE'),
 ]);
 let expectedPrevious='0'.repeat(64), checkedPayloads=0, legacyUnverified=0;
 for (const event of events.rows) {
  if (String(event.previous_hash).trim() !== expectedPrevious) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_LINK_MISMATCH' as const };
  if (typeof event.hash_payload === 'string') {
   let payload: any;
   try { payload=JSON.parse(event.hash_payload); } catch { return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_PAYLOAD_INVALID' as const }; }
   const calculated=createHash('sha256').update(event.hash_payload).digest('hex');
   const payloadTime=typeof payload.createdAt==='string'?new Date(payload.createdAt).getTime():Number.NaN;
   const columnsMatch=payload.eventId===event.event_id && payload.actor===event.actor_subject && payload.type===event.event_type && payload.target===event.target_id && payload.previous===String(event.previous_hash).trim() && Number.isFinite(payloadTime) && payloadTime===new Date(event.created_at).getTime() && stableAuditJson(payload.details)===stableAuditJson(event.details);
   if (calculated !== String(event.event_hash).trim() || !columnsMatch) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_PAYLOAD_HASH_MISMATCH' as const };
   checkedPayloads += 1;
  } else legacyUnverified += 1;
  expectedPrevious=String(event.event_hash).trim();
 }
 const storedHead=String(head.rows[0]?.last_hash ?? '0'.repeat(64)).trim();
 if (storedHead !== expectedPrevious) return { valid:false, state:'BROKEN' as const, events:events.rowCount, checkedPayloads, legacyUnverified, reason:'AUDIT_HEAD_MISMATCH' as const };
 return { valid:true, state:legacyUnverified ? 'PARTIAL' as const : 'VERIFIED' as const, events:events.rowCount, checkedPayloads, legacyUnverified, head:storedHead };
}
