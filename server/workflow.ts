import express, { type Request, type Response } from 'express';
import pg from 'pg';
import { createHash, randomUUID } from 'node:crypto';
import { requireAdmin, requireAuth } from './auth.ts';
import { TOOL_REGISTRY, deriveRunState, planWorkflow, readyStepKeys, evaluateCondition, routeGoal, planAgentGoal, extractAgentInput, parseAgentSegments, validateAgentInputShape, validateAgentStepShape, getToolContract, hasApprovedApprovalDependency, validatePlannedApprovalCoverage, withToolTimeout, workflowRunLockKeys, projectWriteLockKeys } from './workflowEngine.ts';
import { routeParam } from './routeParams.ts';

const { Pool } = pg;
const router = express.Router();
let pool: pg.Pool | null = null;
let schemaReady: Promise<void> | null = null;
type IdentityRequest = Request & { authIdentity?: { subject: string } };

function database(): pg.Pool {
  const hasCloudSql = Boolean(
    process.env['SQL_HOST']?.trim() &&
      process.env['SQL_USER']?.trim() &&
      process.env['SQL_DB_NAME']?.trim(),
  );
  if (!hasCloudSql && !process.env.DATABASE_URL?.trim()) throw new Error('DATABASE_NOT_CONFIGURED');
  if (!pool) {
    pool = hasCloudSql
      ? new Pool({
          host: process.env['SQL_HOST'],
          user: process.env['SQL_USER'],
          password: process.env['SQL_PASSWORD'],
          database: process.env['SQL_DB_NAME'],
          max: 10,
          connectionTimeoutMillis: 15000,
          idleTimeoutMillis: 30000,
        })
      : new Pool({
          connectionString: process.env.DATABASE_URL,
          max: 10,
          connectionTimeoutMillis: 5000,
          idleTimeoutMillis: 30000,
          ...(process.env.DATABASE_SSL?.trim().toLowerCase() === 'true' ||
          process.env.DATABASE_SSL?.trim().toLowerCase() === 'require'
            ? { ssl: { rejectUnauthorized: true } }
            : {}),
        });
  }
  return pool;
}

async function initializeSchema() {
  if (!schemaReady) {
    schemaReady = (async () => {
      if (process.env['SQL_HOST']?.trim() && process.env['SQL_USER']?.trim() && process.env['SQL_DB_NAME']?.trim()) {
        await database().query('SELECT 1 FROM workflow_runs LIMIT 0');
        return;
      }
      await database().query(`
        CREATE TABLE IF NOT EXISTS workflow_runs (
          id UUID PRIMARY KEY,
          owner_subject TEXT NOT NULL,
          project_id TEXT NOT NULL,
          goal TEXT NOT NULL,
          template TEXT NOT NULL,
          state TEXT NOT NULL,
          result JSONB,
          error TEXT,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS workflow_runs_owner_created
          ON workflow_runs(owner_subject, created_at DESC);
        CREATE TABLE IF NOT EXISTS workflow_steps (
          id UUID PRIMARY KEY,
          run_id UUID NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
          owner_subject TEXT NOT NULL,
          step_key TEXT NOT NULL,
          title TEXT NOT NULL,
          kind TEXT NOT NULL,
          tool_name TEXT,
          input JSONB NOT NULL DEFAULT '{}'::jsonb,
          depends_on JSONB NOT NULL DEFAULT '[]'::jsonb,
          state TEXT NOT NULL DEFAULT 'pending',
          attempts INT NOT NULL DEFAULT 0,
          output JSONB,
          error TEXT,
          approved_by TEXT,
          decided_at TIMESTAMPTZ,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          UNIQUE(run_id, step_key)
        );
        CREATE INDEX IF NOT EXISTS workflow_steps_run ON workflow_steps(run_id, created_at);
        ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS step_order INT NOT NULL DEFAULT 0;
        CREATE TABLE IF NOT EXISTS workflow_events (
          id UUID PRIMARY KEY,
          run_id UUID NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
          owner_subject TEXT NOT NULL,
          event_type TEXT NOT NULL,
          step_key TEXT,
          actor_subject TEXT,
          detail JSONB NOT NULL DEFAULT '{}'::jsonb,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS workflow_events_run_created
          ON workflow_events(run_id, created_at);
        ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
        CREATE UNIQUE INDEX IF NOT EXISTS workflow_runs_owner_idempotency
          ON workflow_runs(owner_subject, idempotency_key)
          WHERE idempotency_key IS NOT NULL;
        ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS lease_owner TEXT;
        ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ;
        ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
        CREATE UNIQUE INDEX IF NOT EXISTS workflow_steps_run_idempotency
          ON workflow_steps(run_id, idempotency_key)
          WHERE idempotency_key IS NOT NULL;
        CREATE TABLE IF NOT EXISTS workspace_file_versions (
          id UUID PRIMARY KEY,
          owner_subject TEXT NOT NULL,
          project_id TEXT NOT NULL,
          file_id TEXT NOT NULL,
          data JSONB NOT NULL,
          content_sha256 TEXT NOT NULL,
          source_tool TEXT NOT NULL,
          run_id UUID,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS workspace_file_versions_file_created
          ON workspace_file_versions(owner_subject, file_id, created_at DESC);
      `);
    })().catch((error) => { schemaReady = null; throw error; });
  }
  await schemaReady;
}

function owner(req: Request): string {
  const subject = (req as IdentityRequest).authIdentity?.subject;
  if (!subject) throw new Error('AUTH_IDENTITY_MISSING');
  return subject;
}
function validId(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Za-z0-9._:-]{1,128}$/.test(value);
}
function validObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}
function blocked(res: Response, code: string, status = 503) {
  return res.status(status).json({ ok: false, state: 'BLOCKED', code, approved: false, executionAllowed: false });
}
const sha256 = (text: string) => createHash('sha256').update(text).digest('hex');

async function recordEvent(
  subject: string, runId: string, eventType: string,
  stepKey: string | null, actor: string | null, detail: Record<string, unknown> = {},
) {
  await database().query(
    'INSERT INTO workflow_events(id,run_id,owner_subject,event_type,step_key,actor_subject,detail) ' +
    'VALUES($1,$2,$3,$4,$5,$6,$7)',
    [randomUUID(), runId, subject, eventType, stepKey, actor, detail]);
}

async function captureFileVersion(
  subject: string, projectId: string, before: Record<string, unknown>,
  sourceTool: string, runId: string,
) {
  const content = typeof before.content === 'string' ? before.content : '';
  await database().query(
    'INSERT INTO workspace_file_versions' +
    '(id,owner_subject,project_id,file_id,data,content_sha256,source_tool,run_id) ' +
    'VALUES($1,$2,$3,$4,$5,$6,$7,$8)',
    [randomUUID(), subject, projectId, before.id, before, sha256(content), sourceTool, runId]);
}

async function loadRun(subject: string, runId: string) {
  const run = await database().query(
    'SELECT * FROM workflow_runs WHERE owner_subject=$1 AND id=$2', [subject, runId]);
  if (!run.rowCount) return null;
  const steps = await database().query(
    'SELECT * FROM workflow_steps WHERE run_id=$1 ORDER BY step_order, created_at, step_key', [runId]);
  const r = run.rows[0];
  return {
    id: r.id, projectId: r.project_id, goal: r.goal, template: r.template,
    state: r.state, result: r.result, error: r.error,
    cancelRequested: r.cancel_requested === true,
    createdAt: r.created_at, updatedAt: r.updated_at,
    steps: steps.rows.map((s) => ({
      key: s.step_key, title: s.title, kind: s.kind, toolName: s.tool_name,
      input: s.input, dependsOn: s.depends_on, state: s.state, attempts: s.attempts,
      output: s.output, error: s.error, approvedBy: s.approved_by, decidedAt: s.decided_at,
      condition: s.condition ?? null,
    })),
  };
}

async function syncRunState(subject: string, runId: string) {
  const loaded = await loadRun(subject, runId);
  if (!loaded) return null;
  const state = loaded.cancelRequested || loaded.state === 'cancelled'
    ? 'cancelled' : deriveRunState(loaded.steps);
  const failed = loaded.steps.find((s) => s.state === 'failed');
  const result = state === 'succeeded'
    ? Object.fromEntries(loaded.steps.map((s) => [s.key, s.output])) : loaded.result;
  await database().query(
    'UPDATE workflow_runs SET state=$3, result=$4, error=$5, updated_at=now() WHERE owner_subject=$1 AND id=$2',
    [subject, runId, state, result, failed?.error ?? null]);
  return loadRun(subject, runId);
}

async function executeTool(
  subject: string, projectId: string, toolName: string,
  input: Record<string, unknown>, runId: string,
): Promise<Record<string, unknown>> {
  if (!getToolContract(toolName)) throw new Error('TOOL_NOT_REGISTERED');
  const fileIdTools = new Set([
    'workspace.read_file', 'workspace.patch_file',
    'workspace.rollback_file', 'workspace.copy_file',
    'workspace.move_file', 'workspace.rename_file',
    'workspace.delete_file', 'workspace.restore_file',
    'workspace.append_file', 'workspace.prepend_file',
    'workspace.duplicate_file', 'workspace.delete_lines',
    'workspace.insert_lines', 'workspace.replace_lines',
    'workspace.preview_append_file', 'workspace.preview_prepend_file',
    'workspace.preview_duplicate_file', 'workspace.preview_delete_lines',
    'workspace.preview_insert_lines', 'workspace.preview_replace_lines',
  ]);
  if (fileIdTools.has(toolName) && !validId(input.fileId) &&
      typeof input.sourceName === 'string' && input.sourceName) {
    const { rows } = await database().query(
      `SELECT id FROM workspace_files
       WHERE owner_subject=$1 AND project_id=$2 AND data->>'name'=$3
       ORDER BY id LIMIT 5`, [subject, projectId, input.sourceName]);
    if (rows.length > 1) throw new Error('FILE_NAME_AMBIGUOUS');
    if (rows.length === 1) {
      input = { ...input, fileId: rows[0].id,
        resolvedSourceName: input.sourceName };
    }
  }
  if (toolName === 'workspace.list_files' || toolName === 'workspace.analyze_files') {
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY updated_at DESC LIMIT 500',
      [subject, projectId]);
    const files = rows.map((row) => row.data);
    if (toolName === 'workspace.list_files') {
      return { fileCount: files.length, files: files.map((f) => ({
        id: f.id, name: f.name, contentLength: typeof f.content === 'string' ? f.content.length : 0 })) };
    }
    const extensions: Record<string, number> = {};
    let totalChars = 0, todoCount = 0, emptyFiles = 0;
    for (const f of files) {
      const name = typeof f.name === 'string' ? f.name : '';
      const ext = name.includes('.') ? name.split('.').pop()!.toLowerCase() : '(none)';
      extensions[ext] = (extensions[ext] ?? 0) + 1;
      const content = typeof f.content === 'string' ? f.content : '';
      totalChars += content.length;
      if (!content.trim()) emptyFiles++;
      todoCount += (content.match(/\b(TODO|FIXME)\b/g) ?? []).length;
    }
    return { fileCount: files.length, totalChars, extensions, todoCount, emptyFiles };
  }
  if (toolName === 'workspace.read_file') {
    if (!validId(input.fileId)) throw new Error('INVALID_READ_FILE_INPUT');
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const file = rows[0]?.data;
    if (!file) throw new Error('FILE_NOT_FOUND');
    if (file.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const content = typeof file.content === 'string' ? file.content : '';
    return { fileId: file.id, name: file.name, content, sha256: sha256(content) };
  }
  if (toolName === 'workspace.search_files') {
    const query = input.query;
    if (typeof query !== 'string' || !query || query.length > 200) {
      throw new Error('INVALID_SEARCH_INPUT');
    }
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY updated_at DESC LIMIT 500',
      [subject, projectId]);
    let totalMatches = 0;
    const matches = [];
    for (const row of rows) {
      const file = row.data;
      const content = typeof file.content === 'string' ? file.content : '';
      const lines: number[] = [];
      content.split('\n').forEach((line: string, index: number) => {
        if (line.includes(query) && lines.length < 20) lines.push(index + 1);
      });
      const count = content.split(query).length - 1;
      if (count > 0) {
        totalMatches += count;
        matches.push({ fileId: file.id, name: file.name, count, lines });
      }
    }
    return { query, totalMatches, matches };
  }
  if (toolName === 'workspace.write_file') {
    const name = input.name, content = input.content;
    const fileId = validId(input.fileId) ? input.fileId
      : Array.isArray(input.agentTemplates) &&
          input.agentTemplates.includes('create_workspace_file')
        ? `agent-${projectId}-${String(runId).slice(0, 8)}-${sha256(typeof name === 'string' ? name : 'file').slice(0, 8)}`
            .replace(/[^A-Za-z0-9._-]/g, '-').slice(0, 80)
        : input.fileId;
    if (!validId(fileId) || typeof name !== 'string' || !name.trim() || name.length > 255 ||
        typeof content !== 'string' || content.length > 200_000) {
      throw new Error('INVALID_WRITE_FILE_INPUT');
    }
    const folder = ['documents', 'datasets', 'templates', 'notes'].includes(String(input.folder))
      ? String(input.folder) : 'documents';
    const ext = name.split('.').pop()?.toLowerCase();
    const format = ext === 'md' ? 'markdown' : ext === 'json' ? 'json' : ext === 'csv' ? 'csv' : 'text';
    const existing = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, fileId]);
    const before = existing.rows[0]?.data;
    if (before && before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    if (before) await captureFileVersion(subject, projectId, before, toolName, runId);
    const now = new Date().toISOString();
    const file = {
      id: fileId, projectId, name, folder, format,
      sizeBytes: Buffer.byteLength(content), content,
      createdAt: before?.createdAt ?? now, updatedAt: now, isDemoData: false,
    };
    const result = await database().query(
      `INSERT INTO workspace_files(id,owner_subject,project_id,data)
       SELECT $1,$2,p.id,$4 FROM workspace_projects p WHERE p.owner_subject=$2 AND p.id=$3
       ON CONFLICT(owner_subject,id) DO UPDATE SET project_id=EXCLUDED.project_id,
         data=EXCLUDED.data, updated_at=now() RETURNING id`,
      [fileId, subject, projectId, file]);
    if (!result.rowCount) throw new Error('PROJECT_NOT_FOUND');
    return {
      fileId, name, created: !before,
      beforeSha256: before && typeof before.content === 'string' ? sha256(before.content) : null,
      afterSha256: sha256(content), sizeBytes: file.sizeBytes,
    };
  }
  if (toolName === 'workspace.patch_file') {
    const fileId = input.fileId, find = input.find, replace = input.replace;
    if (!validId(fileId) || typeof find !== 'string' || !find || find.length > 50_000 ||
        typeof replace !== 'string' || replace.length > 50_000) {
      throw new Error('INVALID_PATCH_INPUT');
    }
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, fileId]);
    const before = rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const content = typeof before.content === 'string' ? before.content : '';
    const matchCount = content.split(find).length - 1;
    if (matchCount !== 1) throw new Error('PATCH_MATCH_COUNT_' + matchCount);
    const nextContent = content.replace(find, replace);
    if (nextContent.length > 200_000) throw new Error('PATCH_RESULT_TOO_LARGE');
    await captureFileVersion(subject, projectId, before, toolName, runId);
    const next = { ...before, content: nextContent,
      sizeBytes: Buffer.byteLength(nextContent), updatedAt: new Date().toISOString() };
    await database().query(
      'UPDATE workspace_files SET data=$3, updated_at=now() WHERE owner_subject=$1 AND id=$2',
      [subject, fileId, next]);
    return { fileId, name: before.name, matchCount,
      beforeSha256: sha256(content), afterSha256: sha256(nextContent),
      removedChars: find.length, addedChars: replace.length };
  }
  if (toolName === 'workspace.repair_files') {
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY updated_at ASC LIMIT 500',
      [subject, projectId]);
    const seenNames = new Set();
    const repairs = [];
    const unrepaired = [];
    for (const row of rows) {
      const before = row.data;
      const name = typeof before.name === 'string' ? before.name : '';
      const content = typeof before.content === 'string' ? before.content : '';
      let nextName = name;
      let nextContent = content;
      const codes = [];
      const dot = nextName.lastIndexOf('.');
      const base = dot > 0 ? nextName.slice(0, dot) : nextName;
      const ext = dot > 0 ? nextName.slice(dot) : '';
      if (seenNames.has(nextName)) {
        let i = 2;
        while (seenNames.has(base + ' (' + i + ')' + ext)) i++;
        nextName = base + ' (' + i + ')' + ext;
        codes.push('DUPLICATE_NAME');
      }
      seenNames.add(nextName);
      if (!nextContent.trim()) {
        nextContent = ext.toLowerCase() === '.json' ? '{}\n'
          : ext.toLowerCase() === '.md' ? '# ' + base + '\n'
          : ['.js', '.ts', '.mjs'].includes(ext.toLowerCase())
            ? '// ' + nextName + '\n'
            : nextName + '\n';
        codes.push('EMPTY_FILE');
      } else if (before.format === 'json' || ext.toLowerCase() === '.json') {
        try { JSON.parse(nextContent); } catch {
          let candidate = nextContent;
          for (const bad of [',}', ', }', ',]', ', ]']) {
            candidate = candidate.split(bad).join(bad.slice(1));
          }
          try {
            const parsed = JSON.parse(candidate);
            nextContent = JSON.stringify(parsed, null, 2) + '\n';
            codes.push('INVALID_JSON');
          } catch {
            unrepaired.push({ fileId: before.id, name,
              code: 'INVALID_JSON_UNREPAIRABLE' });
          }
        }
      }
      if (codes.length > 0) {
        await captureFileVersion(subject, projectId, before, toolName, runId);
        const now = new Date().toISOString();
        const file = {
          ...before, name: nextName, content: nextContent,
          sizeBytes: Buffer.byteLength(nextContent), updatedAt: now,
        };
        await database().query(
          'UPDATE workspace_files SET data=$1, updated_at=now() ' +
          'WHERE owner_subject=$2 AND id=$3',
          [file, subject, before.id]);
        repairs.push({
          fileId: before.id, beforeName: name, afterName: nextName, codes,
          beforeSha256: sha256(content), afterSha256: sha256(nextContent),
        });
      }
    }
    return {
      fileCount: rows.length, repairCount: repairs.length,
      unrepairedCount: unrepaired.length, repairs, unrepaired,
    };
  }
  if (toolName === 'workspace.validate_files') {
    const { rows } = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY updated_at DESC LIMIT 500',
      [subject, projectId]);
    const issues = [];
    const nameCounts = new Map();
    for (const row of rows) {
      const name = typeof row.data.name === 'string' ? row.data.name : '';
      nameCounts.set(name, (nameCounts.get(name) ?? 0) + 1);
    }
    for (const row of rows) {
      const file = row.data;
      const content = typeof file.content === 'string' ? file.content : '';
      if (!content.trim()) issues.push({ fileId: file.id, name: file.name, code: 'EMPTY_FILE' });
      if ((file.format === 'json' || String(file.name).toLowerCase().endsWith('.json')) && content.trim()) {
        try { JSON.parse(content); }
        catch { issues.push({ fileId: file.id, name: file.name, code: 'INVALID_JSON' }); }
      }
      if ((nameCounts.get(file.name) ?? 0) > 1) {
        issues.push({ fileId: file.id, name: file.name, code: 'DUPLICATE_NAME' });
      }
    }
    return { fileCount: rows.length, issueCount: issues.length, valid: issues.length === 0, issues };
  }
  if (toolName === 'workspace.write_files') {
    const files = input.files;
    if (!Array.isArray(files) || files.length < 1 || files.length > 20) {
      throw new Error('INVALID_WRITE_FILES_INPUT');
    }
    const seenIds = new Set(), seenNames = new Set(), prepared = [];
    for (const item of files) {
      if (!validObject(item) || !validId(item.fileId) ||
          typeof item.name !== 'string' || !item.name.trim() || item.name.length > 255 ||
          typeof item.content !== 'string' || item.content.length > 200_000) {
        throw new Error('INVALID_WRITE_FILES_INPUT');
      }
      if (seenIds.has(item.fileId) || seenNames.has(item.name)) {
        throw new Error('DUPLICATE_SCAFFOLD_FILE');
      }
      seenIds.add(item.fileId); seenNames.add(item.name);
      const existing = await database().query(
        'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, item.fileId]);
      const before = existing.rows[0]?.data;
      if (before && before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
      const ext = item.name.split('.').pop()?.toLowerCase();
      const now = new Date().toISOString();
      prepared.push({ before, file: {
        id: item.fileId, projectId, name: item.name,
        folder: ['documents', 'datasets', 'templates', 'notes'].includes(String(item.folder))
          ? String(item.folder) : 'documents',
        format: ext === 'md' ? 'markdown' : ext === 'json' ? 'json' : ext === 'csv' ? 'csv' : 'text',
        sizeBytes: Buffer.byteLength(item.content), content: item.content,
        createdAt: before?.createdAt ?? now, updatedAt: now, isDemoData: false,
      } });
    }
    const client = await database().connect();
    try {
      await client.query('BEGIN');
      for (const { before, file } of prepared) {
        if (before) {
          const beforeContent = typeof before.content === 'string' ? before.content : '';
          await client.query(
            'INSERT INTO workspace_file_versions' +
            '(id,owner_subject,project_id,file_id,data,content_sha256,source_tool,run_id) ' +
            'VALUES($1,$2,$3,$4,$5,$6,$7,$8)',
            [randomUUID(), subject, projectId, before.id, before,
             sha256(beforeContent), toolName, runId]);
        }
        const result = await client.query(
          'INSERT INTO workspace_files(id,owner_subject,project_id,data) ' +
          'SELECT $1,$2,p.id,$4 FROM workspace_projects p WHERE p.owner_subject=$2 AND p.id=$3 ' +
          'ON CONFLICT(owner_subject,id) DO UPDATE SET project_id=EXCLUDED.project_id, ' +
          'data=EXCLUDED.data, updated_at=now() RETURNING id',
          [file.id, subject, projectId, file]);
        if (!result.rowCount) throw new Error('PROJECT_NOT_FOUND');
      }
      await client.query('COMMIT');
    } catch (error) {
      await client.query('ROLLBACK');
      throw error;
    } finally { client.release(); }
    return { fileCount: prepared.length, files: prepared.map(({ before, file }) => ({
      fileId: file.id, name: file.name, created: !before,
      beforeSha256: before && typeof before.content === 'string' ? sha256(before.content) : null,
      afterSha256: sha256(file.content), sizeBytes: file.sizeBytes,
    })) };
  }
  if (toolName === 'workspace.rollback_file') {
    if (!validId(input.fileId)) throw new Error('INVALID_ROLLBACK_INPUT');
    if (input.versionId !== undefined && !validId(input.versionId)) {
      throw new Error('INVALID_ROLLBACK_INPUT');
    }
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const before = current.rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const version = input.versionId
      ? await database().query(
          'SELECT * FROM workspace_file_versions WHERE owner_subject=$1 AND file_id=$2 AND id=$3',
          [subject, input.fileId, input.versionId])
      : await database().query(
          'SELECT * FROM workspace_file_versions WHERE owner_subject=$1 AND file_id=$2 ' +
          'ORDER BY created_at DESC LIMIT 1',
          [subject, input.fileId]);
    const target = version.rows[0];
    if (!target) throw new Error('NO_FILE_VERSION');
    await captureFileVersion(subject, projectId, before, toolName, runId);
    const restored = { ...target.data, projectId,
      updatedAt: new Date().toISOString(), isDemoData: false };
    await database().query(
      'UPDATE workspace_files SET data=$3, updated_at=now() WHERE owner_subject=$1 AND id=$2',
      [subject, input.fileId, restored]);
    const beforeContent = typeof before.content === 'string' ? before.content : '';
    const restoredContent = typeof restored.content === 'string' ? restored.content : '';
    return { fileId: input.fileId, restoredVersionId: target.id,
      beforeSha256: sha256(beforeContent), afterSha256: sha256(restoredContent) };
  }
  if (toolName === 'workspace.delete_file') {
    if (!validId(input.fileId)) throw new Error('INVALID_DELETE_INPUT');
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const before = current.rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    await captureFileVersion(subject, projectId, before, toolName, runId);
    await database().query(
      'DELETE FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const beforeContent = typeof before.content === 'string' ? before.content : '';
    return { fileId: input.fileId, deleted: true, beforeSha256: sha256(beforeContent) };
  }
  if (toolName === 'workspace.restore_file') {
    if (!validId(input.fileId)) throw new Error('INVALID_RESTORE_INPUT');
    if (input.versionId !== undefined && !validId(input.versionId)) {
      throw new Error('INVALID_RESTORE_INPUT');
    }
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    if (current.rowCount) throw new Error('FILE_ALREADY_EXISTS');
    const version = input.versionId
      ? await database().query(
          'SELECT * FROM workspace_file_versions WHERE owner_subject=$1 AND file_id=$2 AND id=$3',
          [subject, input.fileId, input.versionId])
      : await database().query(
          'SELECT * FROM workspace_file_versions WHERE owner_subject=$1 AND file_id=$2 ' +
          'ORDER BY created_at DESC LIMIT 1',
          [subject, input.fileId]);
    const target = version.rows[0];
    if (!target) throw new Error('NO_FILE_VERSION');
    if (target.project_id !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const restored = { ...target.data, id: input.fileId, projectId,
      updatedAt: new Date().toISOString(), isDemoData: false };
    await database().query(
      'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) VALUES($1,$2,$3,$4,now())',
      [input.fileId, subject, projectId, restored]);
    const restoredContent = typeof restored.content === 'string' ? restored.content : '';
    return { fileId: input.fileId, restored: true, restoredVersionId: target.id,
      afterSha256: sha256(restoredContent) };
  }
  if (toolName === 'workspace.rename_file') {
    const newName = typeof input.newName === 'string' ? input.newName.trim() : '';
    if (!validId(input.fileId) || !newName || newName.length > 255 || newName.includes('\0')) {
      throw new Error('INVALID_RENAME_INPUT');
    }
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const before = current.rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const duplicate = await database().query(
      "SELECT id FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 " +
      "AND data->>'name'=$3 AND id<>$4 LIMIT 1",
      [subject, projectId, newName, input.fileId]);
    if (duplicate.rowCount) throw new Error('FILE_NAME_EXISTS');
    await captureFileVersion(subject, projectId, before, toolName, runId);
    const next = { ...before, name: newName, updatedAt: new Date().toISOString() };
    await database().query(
      'UPDATE workspace_files SET data=$3, updated_at=now() WHERE owner_subject=$1 AND id=$2',
      [subject, input.fileId, next]);
    return { fileId: input.fileId, beforeName: before.name ?? null, afterName: newName };
  }
  if (toolName === 'workspace.preview_replace' || toolName === 'workspace.replace_in_project') {
    const find = typeof input.find === 'string' ? input.find : '';
    const replacement = typeof input.replace === 'string' ? input.replace : null;
    const maxFiles: unknown = input.maxFiles === undefined ? 50 : input.maxFiles;
    const maxMatches: unknown = input.maxMatches === undefined ? 500 : input.maxMatches;
    const fileIds = input.fileIds === undefined ? null : input.fileIds;
    if (!find || find.length > 500 || replacement === null || replacement.length > 5000 ||
        typeof maxFiles !== 'number' || !Number.isInteger(maxFiles) || maxFiles < 1 || maxFiles > 200 ||
        typeof maxMatches !== 'number' || !Number.isInteger(maxMatches) || maxMatches < 1 || maxMatches > 5000 ||
        (fileIds !== null && (!Array.isArray(fileIds) || fileIds.length === 0 ||
          fileIds.length > 200 || fileIds.some((id: unknown) => !validId(id))))) {
      throw new Error('INVALID_REPLACE_INPUT');
    }
    const selected = fileIds === null ? null : new Set(fileIds);
    const result = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    const count = (text: string) => text.split(find).length - 1;
    const planned: Array<{ data: any; matches: number; nextContent: string }> = [];
    let totalMatches = 0;
    for (const row of result.rows) {
      const data = row.data;
      if (!data || typeof data.content !== 'string') continue;
      if (selected && !selected.has(data.id)) continue;
      if (data.content.length > 1000000) throw new Error('REPLACE_FILE_TOO_LARGE');
      const matches = count(data.content);
      if (matches === 0) continue;
      totalMatches += matches;
      planned.push({ data, matches, nextContent: data.content.split(find).join(replacement) });
    }
    const summary = planned.map((item) => ({
      fileId: item.data.id,
      name: item.data.name ?? null,
      matches: item.matches,
      beforeSha256: sha256(item.data.content),
      afterSha256: sha256(item.nextContent),
    }));
    if (toolName === 'workspace.preview_replace') {
      return { find, replace: replacement, totalMatches, totalFiles: planned.length,
        maxFiles, maxMatches,
        exceedsLimit: planned.length > maxFiles || totalMatches > maxMatches,
        files: summary };
    }
    if (totalMatches === 0) throw new Error('REPLACE_NO_MATCHES');
    if (planned.length > maxFiles || totalMatches > maxMatches) {
      throw new Error('REPLACE_LIMIT_EXCEEDED');
    }
    const expectedTotalMatches: unknown = input.expectedTotalMatches;
    if (expectedTotalMatches !== undefined &&
        (typeof expectedTotalMatches !== 'number' ||
         !Number.isInteger(expectedTotalMatches) || expectedTotalMatches < 0 ||
         expectedTotalMatches !== totalMatches)) {
      throw new Error('REPLACE_PREVIEW_STALE');
    }
    for (const item of planned) {
      await captureFileVersion(subject, projectId, item.data, toolName, runId);
      const next = { ...item.data, content: item.nextContent,
        updatedAt: new Date().toISOString() };
      await database().query(
        'UPDATE workspace_files SET data=$3, updated_at=now() WHERE owner_subject=$1 AND id=$2',
        [subject, item.data.id, next]);
    }
    return { find, replace: replacement, totalMatches, totalFiles: planned.length,
      files: summary };
  }
  if (toolName === 'workspace.copy_file') {
    const targetProjectId = typeof input.targetProjectId === 'string'
      ? input.targetProjectId : projectId;
    if (!validId(input.fileId) || !validId(input.newFileId) || !validId(targetProjectId) ||
        (input.targetProjectId !== undefined && typeof input.targetProjectId !== 'string') ||
        (input.newName !== undefined && typeof input.newName !== 'string')) {
      throw new Error('INVALID_COPY_INPUT');
    }
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const before = current.rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const newName = typeof input.newName === 'string' ? input.newName.trim()
      : (typeof before.name === 'string' ? before.name : '');
    if (!newName || newName.length > 255 || newName.includes('\0')) {
      throw new Error('INVALID_COPY_INPUT');
    }
    const targetProject = await database().query(
      'SELECT id FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, targetProjectId]);
    if (!targetProject.rowCount) throw new Error('TARGET_PROJECT_NOT_FOUND');
    const duplicateId = await database().query(
      'SELECT id FROM workspace_files WHERE owner_subject=$1 AND id=$2',
      [subject, input.newFileId]);
    if (duplicateId.rowCount) throw new Error('FILE_ID_EXISTS');
    const duplicateName = await database().query(
      "SELECT id FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 " +
      "AND data->>'name'=$3 LIMIT 1",
      [subject, targetProjectId, newName]);
    if (duplicateName.rowCount) throw new Error('FILE_NAME_EXISTS');
    const now = new Date().toISOString();
    const copied = { ...before, id: input.newFileId, projectId: targetProjectId,
      name: newName, createdAt: now, updatedAt: now, isDemoData: false };
    await database().query(
      'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) VALUES($1,$2,$3,$4,now())',
      [input.newFileId, subject, targetProjectId, copied]);
    const content = typeof before.content === 'string' ? before.content : '';
    return { fileId: input.fileId, newFileId: input.newFileId,
      sourceProjectId: projectId, targetProjectId, name: newName,
      sha256: sha256(content) };
  }
  if (toolName === 'workspace.move_file') {
    const targetProjectId = typeof input.targetProjectId === 'string'
      ? input.targetProjectId : '';
    if (!validId(input.fileId) || !validId(targetProjectId) ||
        (input.newName !== undefined && typeof input.newName !== 'string')) {
      throw new Error('INVALID_MOVE_INPUT');
    }
    if (targetProjectId === projectId) throw new Error('MOVE_SAME_PROJECT');
    const current = await database().query(
      'SELECT data FROM workspace_files WHERE owner_subject=$1 AND id=$2', [subject, input.fileId]);
    const before = current.rows[0]?.data;
    if (!before) throw new Error('FILE_NOT_FOUND');
    if (before.projectId !== projectId) throw new Error('FILE_PROJECT_MISMATCH');
    const newName = typeof input.newName === 'string' ? input.newName.trim()
      : (typeof before.name === 'string' ? before.name : '');
    if (!newName || newName.length > 255 || newName.includes('\0')) {
      throw new Error('INVALID_MOVE_INPUT');
    }
    const targetProject = await database().query(
      'SELECT id FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, targetProjectId]);
    if (!targetProject.rowCount) throw new Error('TARGET_PROJECT_NOT_FOUND');
    const duplicateName = await database().query(
      "SELECT id FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 " +
      "AND data->>'name'=$3 AND id<>$4 LIMIT 1",
      [subject, targetProjectId, newName, input.fileId]);
    if (duplicateName.rowCount) throw new Error('FILE_NAME_EXISTS');
    await captureFileVersion(subject, projectId, before, toolName, runId);
    const moved = { ...before, projectId: targetProjectId, name: newName,
      updatedAt: new Date().toISOString(), isDemoData: false };
    await database().query(
      'UPDATE workspace_files SET project_id=$3, data=$4, updated_at=now() ' +
      'WHERE owner_subject=$1 AND id=$2',
      [subject, input.fileId, targetProjectId, moved]);
    const content = typeof before.content === 'string' ? before.content : '';
    return { fileId: input.fileId, sourceProjectId: projectId, targetProjectId,
      name: newName, sha256: sha256(content) };
  }
  if (toolName === 'workspace.preview_create_batch' ||
      toolName === 'workspace.create_files_batch') {
    const filesRaw: unknown = input.files;
    if (!Array.isArray(filesRaw) || filesRaw.length === 0 || filesRaw.length > 50) {
      throw new Error('INVALID_BATCH_CREATE_INPUT');
    }
    const planned: Array<{ fileId: string; name: string; content: string }> = [];
    let totalBytes = 0;
    for (const raw of filesRaw) {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_BATCH_CREATE_INPUT');
      }
      const item = raw as Record<string, unknown>;
      const name = typeof item.name === 'string' ? item.name.trim() : '';
      const content = typeof item.content === 'string' ? item.content : null;
      if (!validId(item.fileId) || !name || name.length > 255 || name.includes('\0') ||
          content === null || content.length > 1000000) {
        throw new Error('INVALID_BATCH_CREATE_INPUT');
      }
      totalBytes += content.length;
      planned.push({ fileId: item.fileId as string, name, content });
    }
    if (totalBytes > 2000000) throw new Error('BATCH_CREATE_TOO_LARGE');
    const conflicts: string[] = [];
    const seenIds = new Set<string>();
    const seenNames = new Set<string>();
    for (const item of planned) {
      if (seenIds.has(item.fileId)) conflicts.push('duplicate_id_in_batch:' + item.fileId);
      if (seenNames.has(item.name)) conflicts.push('duplicate_name_in_batch:' + item.name);
      seenIds.add(item.fileId);
      seenNames.add(item.name);
    }
    const existing = await database().query(
      'SELECT id, project_id, data FROM workspace_files ' +
      'WHERE owner_subject=$1 AND (project_id=$2 OR id = ANY($3))',
      [subject, projectId, planned.map((item) => item.fileId)]);
    for (const row of existing.rows) {
      if (seenIds.has(row.id)) conflicts.push('file_id_exists:' + row.id);
      const existingName = row.data && typeof row.data.name === 'string' ? row.data.name : null;
      if (row.project_id === projectId && existingName && seenNames.has(existingName)) {
        conflicts.push('file_name_exists:' + existingName);
      }
    }
    const summary = planned.map((item) => ({ fileId: item.fileId, name: item.name,
      bytes: item.content.length, sha256: sha256(item.content) }));
    if (toolName === 'workspace.preview_create_batch') {
      return { totalFiles: planned.length, totalBytes, conflicts, files: summary };
    }
    if (conflicts.length > 0) throw new Error('BATCH_CREATE_CONFLICT');
    const now = new Date().toISOString();
    for (const item of planned) {
      const data = { id: item.fileId, projectId, name: item.name, content: item.content,
        createdAt: now, updatedAt: now, isDemoData: false };
      await database().query(
        'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
        'VALUES($1,$2,$3,$4,now())',
        [item.fileId, subject, projectId, data]);
    }
    return { totalFiles: planned.length, totalBytes, files: summary };
  }
  if (toolName === 'workspace.preview_delete_batch' ||
      toolName === 'workspace.delete_files_batch') {
    const fileIdsRaw: unknown = input.fileIds;
    if (!Array.isArray(fileIdsRaw) || fileIdsRaw.length === 0 || fileIdsRaw.length > 50 ||
        fileIdsRaw.some((id: unknown) => !validId(id))) {
      throw new Error('INVALID_BATCH_DELETE_INPUT');
    }
    const fileIds = fileIdsRaw as string[];
    const conflicts: string[] = [];
    const seen = new Set<string>();
    for (const id of fileIds) {
      if (seen.has(id)) conflicts.push('duplicate_id_in_batch:' + id);
      seen.add(id);
    }
    const result = await database().query(
      'SELECT id, project_id, data FROM workspace_files WHERE owner_subject=$1 AND id = ANY($2)',
      [subject, [...seen]]);
    const byId = new Map<string, any>();
    for (const row of result.rows) byId.set(row.id, row);
    const planned: Array<{ fileId: string; data: any }> = [];
    for (const id of seen) {
      const row = byId.get(id);
      if (!row) {
        conflicts.push('file_not_found:' + id);
        continue;
      }
      if (row.project_id !== projectId || row.data?.projectId !== projectId) {
        conflicts.push('file_project_mismatch:' + id);
        continue;
      }
      planned.push({ fileId: id, data: row.data });
    }
    const summary = planned.map((item) => {
      const content = typeof item.data.content === 'string' ? item.data.content : '';
      return { fileId: item.fileId, name: item.data.name ?? null,
        bytes: content.length, sha256: sha256(content) };
    });
    if (toolName === 'workspace.preview_delete_batch') {
      return { totalFiles: planned.length, conflicts, files: summary };
    }
    if (conflicts.length > 0) throw new Error('BATCH_DELETE_CONFLICT');
    for (const item of planned) {
      await captureFileVersion(subject, projectId, item.data, toolName, runId);
    }
    await database().query(
      'DELETE FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 AND id = ANY($3)',
      [subject, projectId, planned.map((item) => item.fileId)]);
    return { totalFiles: planned.length, deleted: true, files: summary };
  }
  if (toolName === 'workspace.snapshot_project' ||
      toolName === 'workspace.verify_snapshot') {
    const result = await database().query(
      'SELECT id, data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    const manifest = result.rows.map((row: any) => {
      const content = row.data && typeof row.data.content === 'string' ? row.data.content : null;
      if (content === null) throw new Error('SNAPSHOT_NON_TEXT_FILE');
      return { fileId: row.id,
        name: row.data && typeof row.data.name === 'string' ? row.data.name : '',
        bytes: content.length, sha256: sha256(content) };
    });
    const snapshotSha256 = sha256(JSON.stringify(manifest));
    if (toolName === 'workspace.snapshot_project') {
      return { projectId, totalFiles: manifest.length,
        totalBytes: manifest.reduce((sum: number, item: any) => sum + item.bytes, 0),
        snapshotSha256, manifest };
    }
    const manifestRaw: unknown = input.manifest;
    if (!Array.isArray(manifestRaw) || manifestRaw.length > 500 ||
        (input.requireMatch !== undefined && typeof input.requireMatch !== 'boolean')) {
      throw new Error('INVALID_SNAPSHOT_INPUT');
    }
    const expected: Array<{ fileId: string; name: string; bytes: number; sha256: string }> = [];
    const expectedIds = new Set<string>();
    for (const raw of manifestRaw) {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_SNAPSHOT_INPUT');
      }
      const item = raw as Record<string, unknown>;
      if (!validId(item.fileId) || typeof item.name !== 'string' ||
          typeof item.bytes !== 'number' || !Number.isInteger(item.bytes) || item.bytes < 0 ||
          typeof item.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(item.sha256) ||
          expectedIds.has(item.fileId as string)) {
        throw new Error('INVALID_SNAPSHOT_INPUT');
      }
      expectedIds.add(item.fileId as string);
      expected.push({ fileId: item.fileId as string, name: item.name,
        bytes: item.bytes, sha256: item.sha256 });
    }
    expected.sort((a, b) => a.fileId.localeCompare(b.fileId));
    const currentById = new Map(manifest.map((item: any) => [item.fileId, item]));
    const expectedById = new Map(expected.map((item) => [item.fileId, item]));
    const added = manifest.filter((item: any) => !expectedById.has(item.fileId))
      .map((item: any) => item.fileId);
    const removed = expected.filter((item) => !currentById.has(item.fileId))
      .map((item) => item.fileId);
    const changed: string[] = [];
    let unchanged = 0;
    for (const item of expected) {
      const current = currentById.get(item.fileId);
      if (!current) continue;
      if (current.name !== item.name || current.bytes !== item.bytes ||
          current.sha256 !== item.sha256) {
        changed.push(item.fileId);
      } else {
        unchanged += 1;
      }
    }
    const matches = added.length === 0 && removed.length === 0 && changed.length === 0;
    if (input.requireMatch === true && !matches) throw new Error('SNAPSHOT_MISMATCH');
    return { projectId, matches, snapshotSha256,
      expectedSnapshotSha256: sha256(JSON.stringify(expected)),
      added, removed, changed, unchanged, manifest };
  }
  if (toolName === 'workspace.preview_clone_project' ||
      toolName === 'workspace.clone_project') {
    const targetProjectId = typeof input.targetProjectId === 'string'
      ? input.targetProjectId : '';
    const fileIdPrefix = input.fileIdPrefix === undefined
      ? targetProjectId + '-'
      : (typeof input.fileIdPrefix === 'string' ? input.fileIdPrefix : '');
    if (!validId(targetProjectId) || targetProjectId === projectId ||
        !/^[A-Za-z0-9_-]{1,60}$/.test(fileIdPrefix) ||
        (input.targetName !== undefined &&
          (typeof input.targetName !== 'string' || !input.targetName.trim() ||
           input.targetName.trim().length > 120))) {
      throw new Error('INVALID_CLONE_INPUT');
    }
    const sourceProject = await database().query(
      'SELECT data FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, projectId]);
    const sourceData = sourceProject.rows[0]?.data;
    if (!sourceData) throw new Error('PROJECT_NOT_FOUND');
    const targetName = typeof input.targetName === 'string' ? input.targetName.trim()
      : ((typeof sourceData.name === 'string' && sourceData.name
          ? sourceData.name : projectId) + ' copy');
    const filesResult = await database().query(
      'SELECT id, data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    if (filesResult.rows.length > 500) throw new Error('CLONE_TOO_MANY_FILES');
    const planned: Array<{ sourceFileId: string; newFileId: string; data: any }> = [];
    const conflicts: string[] = [];
    let totalBytes = 0;
    for (const row of filesResult.rows) {
      const content = row.data && typeof row.data.content === 'string' ? row.data.content : null;
      if (content === null) throw new Error('CLONE_NON_TEXT_FILE');
      totalBytes += content.length;
      const newFileId = fileIdPrefix + row.id;
      if (!validId(newFileId)) conflicts.push('invalid_generated_id:' + newFileId);
      planned.push({ sourceFileId: row.id, newFileId, data: row.data });
    }
    if (totalBytes > 5000000) throw new Error('CLONE_TOO_LARGE');
    const targetProject = await database().query(
      'SELECT id FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, targetProjectId]);
    if (targetProject.rowCount) conflicts.push('target_project_exists:' + targetProjectId);
    if (planned.length > 0) {
      const existingIds = await database().query(
        'SELECT id FROM workspace_files WHERE owner_subject=$1 AND id = ANY($2)',
        [subject, planned.map((item) => item.newFileId)]);
      for (const row of existingIds.rows) conflicts.push('generated_id_exists:' + row.id);
    }
    const summary = planned.map((item) => {
      const content = typeof item.data.content === 'string' ? item.data.content : '';
      return { sourceFileId: item.sourceFileId, newFileId: item.newFileId,
        name: item.data.name ?? null, bytes: content.length, sha256: sha256(content) };
    });
    if (toolName === 'workspace.preview_clone_project') {
      return { sourceProjectId: projectId, targetProjectId, targetName,
        totalFiles: planned.length, totalBytes, conflicts, files: summary };
    }
    if (conflicts.length > 0) throw new Error('CLONE_CONFLICT');
    const now = new Date().toISOString();
    const targetData = { ...sourceData, id: targetProjectId, name: targetName,
      owner: subject, createdAt: now, updatedAt: now, isDemoData: false };
    await database().query(
      'INSERT INTO workspace_projects(id,owner_subject,data) VALUES($1,$2,$3)',
      [targetProjectId, subject, targetData]);
    for (const item of planned) {
      const data = { ...item.data, id: item.newFileId, projectId: targetProjectId,
        createdAt: now, updatedAt: now, isDemoData: false };
      await database().query(
        'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
        'VALUES($1,$2,$3,$4,now())',
        [item.newFileId, subject, targetProjectId, data]);
    }
    return { sourceProjectId: projectId, targetProjectId, targetName,
      totalFiles: planned.length, totalBytes, files: summary };
  }
  if (toolName === 'workspace.preview_patch_batch' ||
      toolName === 'workspace.patch_files_batch') {
    const patchesRaw: unknown = input.patches;
    if (!Array.isArray(patchesRaw) || patchesRaw.length === 0 || patchesRaw.length > 50) {
      throw new Error('INVALID_BATCH_PATCH_INPUT');
    }
    const requested: Array<{ fileId: string; find: string; replace: string;
      expectedMatches: number | null }> = [];
    for (const raw of patchesRaw) {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_BATCH_PATCH_INPUT');
      }
      const item = raw as Record<string, unknown>;
      const find = typeof item.find === 'string' ? item.find : '';
      const replacement = typeof item.replace === 'string' ? item.replace : null;
      const expectedMatches: unknown = item.expectedMatches;
      if (!validId(item.fileId) || !find || find.length > 500 ||
          replacement === null || replacement.length > 5000 ||
          (expectedMatches !== undefined &&
            (typeof expectedMatches !== 'number' || !Number.isInteger(expectedMatches) ||
             expectedMatches < 1 || expectedMatches > 5000))) {
        throw new Error('INVALID_BATCH_PATCH_INPUT');
      }
      requested.push({ fileId: item.fileId as string, find, replace: replacement,
        expectedMatches: typeof expectedMatches === 'number' ? expectedMatches : null });
    }
    const conflicts: string[] = [];
    const seen = new Set<string>();
    for (const item of requested) {
      if (seen.has(item.fileId)) conflicts.push('duplicate_id_in_batch:' + item.fileId);
      seen.add(item.fileId);
    }
    const result = await database().query(
      'SELECT id, project_id, data FROM workspace_files WHERE owner_subject=$1 AND id = ANY($2)',
      [subject, [...seen]]);
    const byId = new Map<string, any>();
    for (const row of result.rows) byId.set(row.id, row);
    const planned: Array<{ fileId: string; data: any; matches: number;
      nextContent: string }> = [];
    let totalMatches = 0;
    for (const item of requested) {
      if (planned.some((plannedItem) => plannedItem.fileId === item.fileId)) continue;
      const row = byId.get(item.fileId);
      if (!row) {
        conflicts.push('file_not_found:' + item.fileId);
        continue;
      }
      if (row.project_id !== projectId || row.data?.projectId !== projectId) {
        conflicts.push('file_project_mismatch:' + item.fileId);
        continue;
      }
      const content = typeof row.data.content === 'string' ? row.data.content : null;
      if (content === null || content.length > 1000000) {
        conflicts.push('file_too_large_or_non_text:' + item.fileId);
        continue;
      }
      const matches = content.split(item.find).length - 1;
      if (matches === 0) conflicts.push('find_not_found:' + item.fileId);
      if (item.expectedMatches !== null && item.expectedMatches !== matches) {
        conflicts.push('expected_matches_mismatch:' + item.fileId);
      }
      totalMatches += matches;
      planned.push({ fileId: item.fileId, data: row.data, matches,
        nextContent: content.split(item.find).join(item.replace) });
    }
    if (totalMatches > 5000) conflicts.push('too_many_matches:' + totalMatches);
    const summary = planned.map((item) => {
      const before = typeof item.data.content === 'string' ? item.data.content : '';
      return { fileId: item.fileId, name: item.data.name ?? null, matches: item.matches,
        beforeSha256: sha256(before), afterSha256: sha256(item.nextContent) };
    });
    if (toolName === 'workspace.preview_patch_batch') {
      return { totalFiles: planned.length, totalMatches, conflicts, files: summary };
    }
    if (conflicts.length > 0) throw new Error('BATCH_PATCH_CONFLICT');
    for (const item of planned) {
      await captureFileVersion(subject, projectId, item.data, toolName, runId);
    }
    for (const item of planned) {
      const next = { ...item.data, content: item.nextContent,
        updatedAt: new Date().toISOString() };
      await database().query(
        'UPDATE workspace_files SET data=$3, updated_at=now() WHERE owner_subject=$1 AND id=$2',
        [subject, item.fileId, next]);
    }
    return { totalFiles: planned.length, totalMatches, files: summary };
  }
  if (toolName === 'workspace.export_bundle') {
    const result = await database().query(
      'SELECT id, data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    if (result.rows.length > 500) throw new Error('EXPORT_TOO_MANY_FILES');
    let totalBytes = 0;
    const files = result.rows.map((row: any) => {
      const content = row.data && typeof row.data.content === 'string' ? row.data.content : null;
      if (content === null) throw new Error('EXPORT_NON_TEXT_FILE');
      totalBytes += content.length;
      return { fileId: row.id,
        name: row.data && typeof row.data.name === 'string' ? row.data.name : '',
        content, bytes: content.length, sha256: sha256(content) };
    });
    if (totalBytes > 5000000) throw new Error('EXPORT_TOO_LARGE');
    const manifest = files.map((file: any) => ({ fileId: file.fileId, name: file.name,
      bytes: file.bytes, sha256: file.sha256 }));
    return { bundle: { version: 1, sourceProjectId: projectId,
      exportedAt: new Date().toISOString(), totalFiles: files.length, totalBytes,
      snapshotSha256: sha256(JSON.stringify(manifest)), files } };
  }
  if (toolName === 'workspace.preview_import_bundle' ||
      toolName === 'workspace.import_bundle') {
    const bundleRaw: unknown = input.bundle;
    const fileIdPrefix = input.fileIdPrefix === undefined ? ''
      : (typeof input.fileIdPrefix === 'string' ? input.fileIdPrefix : null);
    if (!bundleRaw || typeof bundleRaw !== 'object' || Array.isArray(bundleRaw) ||
        fileIdPrefix === null ||
        (fileIdPrefix !== '' && !/^[A-Za-z0-9_-]{1,60}$/.test(fileIdPrefix))) {
      throw new Error('INVALID_IMPORT_BUNDLE_INPUT');
    }
    const bundle = bundleRaw as Record<string, unknown>;
    const filesRaw: unknown = bundle.files;
    if (bundle.version !== 1 || !Array.isArray(filesRaw) ||
        filesRaw.length === 0 || filesRaw.length > 500) {
      throw new Error('INVALID_IMPORT_BUNDLE_INPUT');
    }
    const planned: Array<{ sourceFileId: string; newFileId: string; name: string;
      content: string; sha256: string }> = [];
    const conflicts: string[] = [];
    let totalBytes = 0;
    for (const raw of filesRaw) {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_IMPORT_BUNDLE_INPUT');
      }
      const item = raw as Record<string, unknown>;
      const name = typeof item.name === 'string' ? item.name.trim() : '';
      const content = typeof item.content === 'string' ? item.content : null;
      if (!validId(item.fileId) || !name || name.length > 255 || name.includes('\0') ||
          content === null || content.length > 1000000 ||
          typeof item.bytes !== 'number' || item.bytes !== content.length ||
          typeof item.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(item.sha256)) {
        throw new Error('INVALID_IMPORT_BUNDLE_INPUT');
      }
      const actualSha256 = sha256(content);
      if (actualSha256 !== item.sha256) conflicts.push('hash_mismatch:' + item.fileId);
      const newFileId = fileIdPrefix + (item.fileId as string);
      if (!validId(newFileId)) conflicts.push('invalid_generated_id:' + newFileId);
      totalBytes += content.length;
      planned.push({ sourceFileId: item.fileId as string, newFileId, name, content,
        sha256: actualSha256 });
    }
    if (totalBytes > 5000000) throw new Error('IMPORT_BUNDLE_TOO_LARGE');
    const seenIds = new Set<string>();
    const seenNames = new Set<string>();
    for (const item of planned) {
      if (seenIds.has(item.newFileId)) conflicts.push('duplicate_id_in_bundle:' + item.newFileId);
      if (seenNames.has(item.name)) conflicts.push('duplicate_name_in_bundle:' + item.name);
      seenIds.add(item.newFileId);
      seenNames.add(item.name);
    }
    const existing = await database().query(
      'SELECT id, project_id, data FROM workspace_files ' +
      'WHERE owner_subject=$1 AND (project_id=$2 OR id = ANY($3))',
      [subject, projectId, planned.map((item) => item.newFileId)]);
    for (const row of existing.rows) {
      if (seenIds.has(row.id)) conflicts.push('file_id_exists:' + row.id);
      const existingName = row.data && typeof row.data.name === 'string' ? row.data.name : null;
      if (row.project_id === projectId && existingName && seenNames.has(existingName)) {
        conflicts.push('file_name_exists:' + existingName);
      }
    }
    const summary = planned.map((item) => ({ sourceFileId: item.sourceFileId,
      newFileId: item.newFileId, name: item.name, bytes: item.content.length,
      sha256: item.sha256 }));
    if (toolName === 'workspace.preview_import_bundle') {
      return { totalFiles: planned.length, totalBytes, conflicts, files: summary };
    }
    if (conflicts.length > 0) throw new Error('IMPORT_BUNDLE_CONFLICT');
    const now = new Date().toISOString();
    for (const item of planned) {
      const data = { id: item.newFileId, projectId, name: item.name, content: item.content,
        createdAt: now, updatedAt: now, isDemoData: false };
      await database().query(
        'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
        'VALUES($1,$2,$3,$4,now())',
        [item.newFileId, subject, projectId, data]);
    }
    return { totalFiles: planned.length, totalBytes, files: summary };
  }
  if ([
    'workspace.preview_project_status', 'workspace.set_project_status',
    'workspace.preview_update_project_metadata', 'workspace.update_project_metadata',
    'workspace.project_analytics', 'workspace.verify_project_integrity',
    'workspace.diff_project_bundle', 'workspace.preview_restore_bundle',
    'workspace.restore_bundle',
  ].includes(toolName)) {
    const projectResult = await database().query(
      'SELECT id, data FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, projectId]);
    const projectRow = projectResult.rows[0];
    if (!projectRow) throw new Error('PROJECT_NOT_FOUND');
    const projectData = projectRow.data && typeof projectRow.data === 'object'
      ? projectRow.data : {};
    const projectStatus = typeof projectData.status === 'string' && projectData.status
      ? projectData.status : 'active';
    const loadFiles = async (): Promise<any[]> => {
      const result = await database().query(
        'SELECT id, project_id, data FROM workspace_files ' +
        'WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
        [subject, projectId]);
      return result.rows;
    };
    const textOf = (row: any): string | null =>
      row.data && typeof row.data.content === 'string' ? row.data.content : null;
    const nameOf = (row: any): string =>
      row.data && typeof row.data.name === 'string' ? row.data.name : '';
    const snapshotOfRows = (rows: any[]): string => {
      const manifest = [...rows]
        .sort((a: any, b: any) => String(a.id).localeCompare(String(b.id)))
        .map((row: any) => {
          const content = textOf(row) ?? '';
          return { fileId: row.id, name: nameOf(row), bytes: content.length,
            sha256: sha256(content) };
        });
      return sha256(JSON.stringify(manifest));
    };

    if (toolName === 'workspace.preview_project_status' ||
        toolName === 'workspace.set_project_status') {
      const targetStatus = input.targetStatus;
      if (targetStatus !== 'archived' && targetStatus !== 'active') {
        throw new Error('INVALID_PROJECT_STATUS_INPUT');
      }
      const conflicts: string[] = [];
      if (projectStatus === targetStatus) {
        conflicts.push('already_' + targetStatus);
      } else if (!((targetStatus === 'archived' && projectStatus === 'active') ||
                   (targetStatus === 'active' && projectStatus === 'archived'))) {
        conflicts.push('invalid_status_transition:' + projectStatus + '->' + targetStatus);
      }
      if (toolName === 'workspace.preview_project_status') {
        return { projectId, from: projectStatus, to: targetStatus, conflicts };
      }
      if (conflicts.length > 0) throw new Error('PROJECT_STATUS_CONFLICT');
      const next = { ...projectData, id: projectId, status: targetStatus,
        updatedAt: new Date().toISOString() };
      await database().query(
        'UPDATE workspace_projects SET data=$3 WHERE owner_subject=$1 AND id=$2',
        [subject, projectId, next]);
      return { projectId, from: projectStatus, to: targetStatus };
    }

    if (toolName === 'workspace.preview_update_project_metadata' ||
        toolName === 'workspace.update_project_metadata') {
      const hasName = input.name !== undefined;
      const hasDescription = input.description !== undefined;
      const hasCategory = input.category !== undefined;
      if (!hasName && !hasDescription && !hasCategory) {
        throw new Error('INVALID_PROJECT_METADATA_INPUT');
      }
      if ((hasName && (typeof input.name !== 'string' || !input.name.trim() ||
            input.name.trim().length > 120 || input.name.includes('\0'))) ||
          (hasDescription && (typeof input.description !== 'string' ||
            input.description.length > 1000)) ||
          (hasCategory && (typeof input.category !== 'string' ||
            input.category.trim().length > 60))) {
        throw new Error('INVALID_PROJECT_METADATA_INPUT');
      }
      const before = {
        name: typeof projectData.name === 'string' ? projectData.name : '',
        description: typeof projectData.description === 'string' ? projectData.description : '',
        category: typeof projectData.category === 'string' ? projectData.category : '',
      };
      const after = {
        name: hasName ? (input.name as string).trim() : before.name,
        description: hasDescription ? (input.description as string) : before.description,
        category: hasCategory ? (input.category as string).trim() : before.category,
      };
      const conflicts: string[] = [];
      if (projectStatus === 'archived') conflicts.push('project_archived');
      if (after.name === before.name && after.description === before.description &&
          after.category === before.category) {
        conflicts.push('no_metadata_change');
      }
      if (toolName === 'workspace.preview_update_project_metadata') {
        return { projectId, status: projectStatus, before, after, conflicts };
      }
      if (conflicts.length > 0) throw new Error('PROJECT_METADATA_CONFLICT');
      const next = { ...projectData, id: projectId, ...after,
        updatedAt: new Date().toISOString() };
      await database().query(
        'UPDATE workspace_projects SET data=$3 WHERE owner_subject=$1 AND id=$2',
        [subject, projectId, next]);
      return { projectId, ...after };
    }

    if (toolName === 'workspace.project_analytics') {
      const rows = await loadFiles();
      const byExtension: Record<string, { files: number; bytes: number }> = {};
      const nameCounts = new Map<string, number>();
      const nonTextFiles: string[] = [];
      const sized: Array<{ fileId: string; name: string; bytes: number }> = [];
      let totalBytes = 0;
      let emptyFiles = 0;
      for (const row of rows) {
        const name = nameOf(row);
        const content = textOf(row);
        const bytes = content === null ? 0 : content.length;
        if (content === null) nonTextFiles.push(row.id);
        if (content === '') emptyFiles += 1;
        totalBytes += bytes;
        const dot = name.lastIndexOf('.');
        const extension = dot > 0 && name.slice(dot + 1)
          ? name.slice(dot + 1).toLowerCase() : '(none)';
        if (!byExtension[extension]) byExtension[extension] = { files: 0, bytes: 0 };
        byExtension[extension].files += 1;
        byExtension[extension].bytes += bytes;
        if (name) nameCounts.set(name, (nameCounts.get(name) ?? 0) + 1);
        sized.push({ fileId: row.id, name, bytes });
      }
      const duplicateNames: Array<{ name: string; count: number }> = [];
      nameCounts.forEach((count, name) => {
        if (count > 1) duplicateNames.push({ name, count });
      });
      sized.sort((a, b) => b.bytes - a.bytes || a.fileId.localeCompare(b.fileId));
      return { projectId, status: projectStatus, totalFiles: rows.length, totalBytes,
        emptyFiles, nonTextFiles, duplicateNames, byExtension,
        largestFiles: sized.slice(0, 10), snapshotSha256: snapshotOfRows(rows) };
    }

    if (toolName === 'workspace.verify_project_integrity') {
      const rows = await loadFiles();
      const issues: any[] = [];
      if (projectData.id !== projectId) {
        issues.push({ type: 'project_id_mismatch', expected: projectId,
          actual: projectData.id ?? null });
      }
      const nameToIds = new Map<string, string[]>();
      for (const row of rows) {
        const data = row.data && typeof row.data === 'object' ? row.data : {};
        if (data.id !== row.id) {
          issues.push({ type: 'file_id_mismatch', fileId: row.id, actual: data.id ?? null });
        }
        if (data.projectId !== projectId) {
          issues.push({ type: 'file_project_mismatch', fileId: row.id,
            actual: data.projectId ?? null });
        }
        const name = nameOf(row);
        if (!name.trim()) issues.push({ type: 'missing_file_name', fileId: row.id });
        if (textOf(row) === null) issues.push({ type: 'non_text_content', fileId: row.id });
        if (name) {
          const ids = nameToIds.get(name) ?? [];
          ids.push(row.id);
          nameToIds.set(name, ids);
        }
      }
      nameToIds.forEach((ids, name) => {
        if (ids.length > 1) issues.push({ type: 'duplicate_name', name, fileIds: ids });
      });
      return { projectId, status: projectStatus, ok: issues.length === 0,
        totalFiles: rows.length, issues, snapshotSha256: snapshotOfRows(rows) };
    }

    const bundleRaw: unknown = input.bundle;
    const expectedSnapshot: unknown = input.expectedCurrentSnapshotSha256;
    if (!bundleRaw || typeof bundleRaw !== 'object' || Array.isArray(bundleRaw) ||
        (expectedSnapshot !== undefined &&
          (typeof expectedSnapshot !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSnapshot)))) {
      throw new Error('INVALID_BUNDLE_INPUT');
    }
    const bundle = bundleRaw as Record<string, unknown>;
    const filesRaw: unknown = bundle.files;
    if (bundle.version !== 1 || !Array.isArray(filesRaw) ||
        filesRaw.length === 0 || filesRaw.length > 500) {
      throw new Error('INVALID_BUNDLE_INPUT');
    }
    const planned: Array<{ fileId: string; name: string; content: string;
      sha256: string }> = [];
    const conflicts: string[] = [];
    let totalBytes = 0;
    for (const raw of filesRaw) {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_BUNDLE_INPUT');
      }
      const item = raw as Record<string, unknown>;
      const name = typeof item.name === 'string' ? item.name.trim() : '';
      const content = typeof item.content === 'string' ? item.content : null;
      if (!validId(item.fileId) || !name || name.length > 255 || name.includes('\0') ||
          content === null || content.length > 1000000 ||
          typeof item.bytes !== 'number' || item.bytes !== content.length ||
          typeof item.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(item.sha256)) {
        throw new Error('INVALID_BUNDLE_INPUT');
      }
      const actualSha256 = sha256(content);
      if (actualSha256 !== item.sha256) conflicts.push('hash_mismatch:' + item.fileId);
      totalBytes += content.length;
      planned.push({ fileId: item.fileId as string, name, content, sha256: actualSha256 });
    }
    if (totalBytes > 5000000) throw new Error('BUNDLE_TOO_LARGE');
    const seenIds = new Set<string>();
    const seenNames = new Set<string>();
    for (const item of planned) {
      if (seenIds.has(item.fileId)) conflicts.push('duplicate_id_in_bundle:' + item.fileId);
      if (seenNames.has(item.name)) conflicts.push('duplicate_name_in_bundle:' + item.name);
      seenIds.add(item.fileId);
      seenNames.add(item.name);
    }
    const rows = await loadFiles();
    const currentById = new Map<string, any>();
    for (const row of rows) currentById.set(row.id, row);
    const createList: Array<{ fileId: string; name: string }> = [];
    const updateList: Array<{ fileId: string; name: string }> = [];
    const deleteList: Array<{ fileId: string; name: string }> = [];
    const unchangedList: Array<{ fileId: string; name: string }> = [];
    for (const item of planned) {
      const current = currentById.get(item.fileId);
      if (!current) {
        createList.push({ fileId: item.fileId, name: item.name });
      } else if (textOf(current) === null) {
        conflicts.push('current_non_text_file:' + item.fileId);
        updateList.push({ fileId: item.fileId, name: item.name });
      } else if (textOf(current) !== item.content || nameOf(current) !== item.name) {
        updateList.push({ fileId: item.fileId, name: item.name });
      } else {
        unchangedList.push({ fileId: item.fileId, name: item.name });
      }
    }
    for (const row of rows) {
      if (!seenIds.has(row.id)) {
        if (textOf(row) === null) conflicts.push('current_non_text_file:' + row.id);
        deleteList.push({ fileId: row.id, name: nameOf(row) });
      }
    }
    const currentSnapshotSha256 = snapshotOfRows(rows);
    const bundleManifest = [...planned]
      .sort((a, b) => a.fileId.localeCompare(b.fileId))
      .map((item) => ({ fileId: item.fileId, name: item.name,
        bytes: item.content.length, sha256: item.sha256 }));
    const bundleSnapshotSha256 = sha256(JSON.stringify(bundleManifest));
    const counts = { create: createList.length, update: updateList.length,
      delete: deleteList.length, unchanged: unchangedList.length };
    if (toolName === 'workspace.diff_project_bundle' ||
        toolName === 'workspace.preview_restore_bundle') {
      if (toolName === 'workspace.preview_restore_bundle') {
        if (projectStatus === 'archived') conflicts.push('project_archived');
        if (typeof expectedSnapshot === 'string' &&
            expectedSnapshot !== currentSnapshotSha256) {
          conflicts.push('snapshot_mismatch');
        }
      }
      return { projectId, status: projectStatus,
        mode: toolName === 'workspace.diff_project_bundle' ? 'diff' : 'restore_preview',
        currentSnapshotSha256, bundleSnapshotSha256, totalBytes, counts,
        create: createList, update: updateList, delete: deleteList,
        unchanged: unchangedList, conflicts };
    }
    if (projectStatus === 'archived') conflicts.push('project_archived');
    if (typeof expectedSnapshot === 'string' &&
        expectedSnapshot !== currentSnapshotSha256) {
      conflicts.push('snapshot_mismatch');
    }
    if (conflicts.length > 0) throw new Error('RESTORE_BUNDLE_CONFLICT');
    const captureIds = new Set([...updateList, ...deleteList].map((item) => item.fileId));
    for (const row of rows) {
      if (captureIds.has(row.id)) {
        await captureFileVersion(subject, projectId, row.data, toolName, runId);
      }
    }
    if (deleteList.length > 0) {
      await database().query(
        'DELETE FROM workspace_files WHERE owner_subject=$1 AND id = ANY($2)',
        [subject, deleteList.map((item) => item.fileId)]);
    }
    const now = new Date().toISOString();
    for (const item of planned) {
      const current = currentById.get(item.fileId);
      if (current) {
        const data = { ...current.data, id: item.fileId, projectId, name: item.name,
          content: item.content, updatedAt: now };
        await database().query(
          'UPDATE workspace_files SET data=$3, updated_at=now() ' +
          'WHERE owner_subject=$1 AND id=$2',
          [subject, item.fileId, data]);
      } else {
        const data = { id: item.fileId, projectId, name: item.name, content: item.content,
          createdAt: now, updatedAt: now, isDemoData: false };
        await database().query(
          'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
          'VALUES($1,$2,$3,$4,now())',
          [item.fileId, subject, projectId, data]);
      }
    }
    return { projectId, previousSnapshotSha256: currentSnapshotSha256,
      snapshotSha256: bundleSnapshotSha256, totalBytes, counts,
      create: createList, update: updateList, delete: deleteList, unchanged: unchangedList };
  }
  if ([
    'workspace.preview_append_file', 'workspace.append_file',
    'workspace.preview_prepend_file', 'workspace.prepend_file',
    'workspace.preview_insert_lines', 'workspace.insert_lines',
    'workspace.preview_replace_lines', 'workspace.replace_lines',
    'workspace.preview_delete_lines', 'workspace.delete_lines',
    'workspace.preview_duplicate_file', 'workspace.duplicate_file',
  ].includes(toolName)) {
    const isPreview = toolName.startsWith('workspace.preview_');
    const operation = toolName.replace('workspace.preview_', '').replace('workspace.', '');
    if (!validId(input.fileId)) throw new Error('INVALID_FILE_EDIT_INPUT');
    const fileId = input.fileId as string;
    const expectedSha: unknown = input.expectedSha256;
    if (expectedSha !== undefined &&
        (typeof expectedSha !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSha))) {
      throw new Error('INVALID_FILE_EDIT_INPUT');
    }
    const sourceResult = await database().query(
      'SELECT id, project_id, data FROM workspace_files WHERE owner_subject=$1 AND id=$2',
      [subject, fileId]);
    const source = sourceResult.rows[0];
    const conflicts: string[] = [];
    if (!source) conflicts.push('file_not_found:' + fileId);
    else if (source.project_id !== projectId || source.data?.projectId !== projectId) {
      conflicts.push('file_project_mismatch:' + fileId);
    }
    const content = source && typeof source.data?.content === 'string'
      ? source.data.content as string : null;
    if (source && content === null) conflicts.push('file_non_text:' + fileId);
    if (content !== null && typeof expectedSha === 'string' &&
        expectedSha !== sha256(content)) {
      conflicts.push('hash_mismatch:' + fileId);
    }
    if (!source || content === null || conflicts.includes('file_project_mismatch:' + fileId)) {
      if (isPreview) return { operation, fileId, conflicts };
      throw new Error('FILE_EDIT_CONFLICT');
    }
    const sourceName = typeof source.data.name === 'string' ? source.data.name : '';

    if (operation === 'duplicate_file') {
      const newName = typeof input.newName === 'string' ? input.newName.trim() : '';
      if (!validId(input.newFileId) || !newName || newName.length > 255 ||
          newName.includes('\0')) {
        throw new Error('INVALID_FILE_EDIT_INPUT');
      }
      const newFileId = input.newFileId as string;
      const existing = await database().query(
        'SELECT id, project_id, data FROM workspace_files ' +
        'WHERE owner_subject=$1 AND (project_id=$2 OR id=$3)',
        [subject, projectId, newFileId]);
      for (const row of existing.rows) {
        if (row.id === newFileId) conflicts.push('target_id_exists:' + newFileId);
        const existingName = row.data && typeof row.data.name === 'string'
          ? row.data.name : null;
        if (row.project_id === projectId && existingName === newName) {
          conflicts.push('target_name_exists:' + newName);
        }
      }
      const summary = { operation, sourceFileId: fileId, sourceName,
        targetFileId: newFileId, targetName: newName, bytes: content.length,
        sha256: sha256(content), conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('FILE_EDIT_CONFLICT');
      const now = new Date().toISOString();
      const data = { ...source.data, id: newFileId, projectId, name: newName,
        content, createdAt: now, updatedAt: now, isDemoData: false };
      await database().query(
        'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
        'VALUES($1,$2,$3,$4,now())',
        [newFileId, subject, projectId, data]);
      return summary;
    }

    const needsContent = operation !== 'delete_lines';
    const editContentRaw: unknown = input.content;
    if (needsContent && (typeof editContentRaw !== 'string' ||
        editContentRaw.length > 10000 ||
        (operation !== 'replace_lines' && editContentRaw.length === 0))) {
      throw new Error('INVALID_FILE_EDIT_INPUT');
    }
    const editContent = typeof editContentRaw === 'string' ? editContentRaw : '';
    const splitLines = (text: string): { lines: string[]; trailing: boolean } => {
      if (text === '') return { lines: [], trailing: false };
      const trailing = text.endsWith('\n');
      const body = trailing ? text.slice(0, -1) : text;
      return { lines: body === '' ? [''] : body.split('\n'), trailing };
    };
    const joinLines = (lines: string[], trailing: boolean): string =>
      lines.length === 0 ? '' : lines.join('\n') + (trailing ? '\n' : '');
    const current = splitLines(content);
    let nextContent = content;
    if (operation === 'append_file') {
      nextContent = content + editContent;
    } else if (operation === 'prepend_file') {
      nextContent = editContent + content;
    } else if (operation === 'insert_lines') {
      const atLine: unknown = input.atLine;
      if (typeof atLine !== 'number' || !Number.isInteger(atLine) || atLine < 1) {
        throw new Error('INVALID_FILE_EDIT_INPUT');
      }
      if (atLine > current.lines.length + 1) {
        conflicts.push('line_out_of_range:' + atLine);
      } else {
        const lines = [...current.lines];
        lines.splice(atLine - 1, 0, ...splitLines(editContent).lines);
        nextContent = joinLines(lines, current.trailing || content === '');
      }
    } else if (operation === 'replace_lines' || operation === 'delete_lines') {
      const startLine: unknown = input.startLine;
      const endLine: unknown = input.endLine;
      if (typeof startLine !== 'number' || !Number.isInteger(startLine) || startLine < 1 ||
          typeof endLine !== 'number' || !Number.isInteger(endLine) || endLine < startLine) {
        throw new Error('INVALID_FILE_EDIT_INPUT');
      }
      if (endLine > current.lines.length) {
        conflicts.push('line_out_of_range:' + startLine + '-' + endLine);
      } else {
        const lines = [...current.lines];
        const replacement = operation === 'delete_lines' || editContent === ''
          ? [] : splitLines(editContent).lines;
        lines.splice(startLine - 1, endLine - startLine + 1, ...replacement);
        nextContent = joinLines(lines, current.trailing);
      }
    } else {
        throw new Error('TOOL_NOT_IMPLEMENTED');
    }
    if (nextContent.length > 1000000) conflicts.push('result_too_large:' + fileId);
    if (nextContent === content && conflicts.length === 0) {
      conflicts.push('no_content_change:' + fileId);
    }
    const summary = { operation, fileId, name: sourceName,
      beforeSha256: sha256(content), afterSha256: sha256(nextContent),
      beforeBytes: content.length, afterBytes: nextContent.length,
      beforeLines: current.lines.length, afterLines: splitLines(nextContent).lines.length,
      conflicts };
    if (isPreview) return summary;
    if (conflicts.length > 0) throw new Error('FILE_EDIT_CONFLICT');
    await captureFileVersion(subject, projectId, source.data, toolName, runId);
    const next = { ...source.data, content: nextContent,
      updatedAt: new Date().toISOString() };
    await database().query(
      'UPDATE workspace_files SET data=$3, updated_at=now() ' +
      'WHERE owner_subject=$1 AND id=$2',
      [subject, fileId, next]);
    return summary;
  }
  if ([
    'workspace.preview_update_files_batch', 'workspace.update_files_batch',
    'workspace.preview_rename_files_batch', 'workspace.rename_files_batch',
  ].includes(toolName)) {
    const isPreview = toolName.startsWith('workspace.preview_');
    const operation = toolName.replace('workspace.preview_', '').replace('workspace.', '');
    const expectedSnapshot: unknown = input.expectedSnapshotSha256;
    if (expectedSnapshot !== undefined &&
        (typeof expectedSnapshot !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSnapshot))) {
      throw new Error('INVALID_PROJECT_BATCH_INPUT');
    }
    const rowsResult = await database().query(
      'SELECT id, project_id, data FROM workspace_files ' +
      'WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    const rows: any[] = rowsResult.rows;
    const byId = new Map<string, any>();
    for (const row of rows) byId.set(row.id, row);
    const textOf = (row: any): string | null =>
      row.data && typeof row.data.content === 'string' ? row.data.content as string : null;
    const nameOf = (row: any): string =>
      row.data && typeof row.data.name === 'string' ? row.data.name as string : '';
    const manifest = [...rows]
      .sort((a: any, b: any) => String(a.id).localeCompare(String(b.id)))
      .map((row: any) => {
        const content = textOf(row) ?? '';
        return { fileId: row.id, name: nameOf(row), bytes: content.length,
          sha256: sha256(content) };
      });
    const currentSnapshotSha256 = sha256(JSON.stringify(manifest));
    const conflicts: string[] = [];
    if (typeof expectedSnapshot === 'string' &&
        expectedSnapshot !== currentSnapshotSha256) {
      conflicts.push('snapshot_mismatch');
    }

    if (operation === 'update_files_batch') {
      const filesRaw: unknown = input.files;
      if (!Array.isArray(filesRaw) || filesRaw.length === 0 || filesRaw.length > 50) {
        throw new Error('INVALID_PROJECT_BATCH_INPUT');
      }
      const planned: Array<{ row: any; fileId: string; name: string;
        nextContent: string }> = [];
      const seen = new Set<string>();
      let totalBytes = 0;
      for (const raw of filesRaw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
          throw new Error('INVALID_PROJECT_BATCH_INPUT');
        }
        const item = raw as Record<string, unknown>;
        const contentRaw: unknown = item.content;
        const expectedSha: unknown = item.expectedSha256;
        if (!validId(item.fileId) || typeof contentRaw !== 'string' ||
            contentRaw.length > 1000000 ||
            (expectedSha !== undefined &&
              (typeof expectedSha !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSha)))) {
          throw new Error('INVALID_PROJECT_BATCH_INPUT');
        }
        const fileId = item.fileId as string;
        const nextContent = contentRaw as string;
        if (seen.has(fileId)) {
          conflicts.push('duplicate_id_in_batch:' + fileId);
          continue;
        }
        seen.add(fileId);
        totalBytes += nextContent.length;
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const content = textOf(row);
        if (content === null) {
          conflicts.push('non_text_file:' + fileId);
          continue;
        }
        if (typeof expectedSha === 'string' && expectedSha !== sha256(content)) {
          conflicts.push('hash_mismatch:' + fileId);
        }
        if (nextContent === content) conflicts.push('no_content_change:' + fileId);
        planned.push({ row, fileId, name: nameOf(row), nextContent });
      }
      if (totalBytes > 5000000) conflicts.push('batch_too_large');
      const summary = { operation, currentSnapshotSha256, totalFiles: planned.length,
        totalBytes,
        files: planned.map((item) => ({ fileId: item.fileId, name: item.name,
          beforeSha256: sha256(textOf(item.row) ?? ''),
          afterSha256: sha256(item.nextContent) })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('PROJECT_BATCH_CONFLICT');
      for (const item of planned) {
        await captureFileVersion(subject, projectId, item.row.data, toolName, runId);
      }
      const now = new Date().toISOString();
      for (const item of planned) {
        const next = { ...item.row.data, content: item.nextContent, updatedAt: now };
        await database().query(
          'UPDATE workspace_files SET data=$3, updated_at=now() ' +
          'WHERE owner_subject=$1 AND id=$2',
          [subject, item.fileId, next]);
      }
      return summary;
    }

    if (operation === 'rename_files_batch') {
      const renamesRaw: unknown = input.renames;
      if (!Array.isArray(renamesRaw) || renamesRaw.length === 0 || renamesRaw.length > 50) {
        throw new Error('INVALID_PROJECT_BATCH_INPUT');
      }
      const planned: Array<{ row: any; fileId: string; oldName: string;
        newName: string }> = [];
      const seen = new Set<string>();
      for (const raw of renamesRaw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
          throw new Error('INVALID_PROJECT_BATCH_INPUT');
        }
        const item = raw as Record<string, unknown>;
        const newName = typeof item.newName === 'string' ? item.newName.trim() : '';
        if (!validId(item.fileId) || !newName || newName.length > 255 ||
            newName.includes('\0')) {
          throw new Error('INVALID_PROJECT_BATCH_INPUT');
        }
        const fileId = item.fileId as string;
        if (seen.has(fileId)) {
          conflicts.push('duplicate_id_in_batch:' + fileId);
          continue;
        }
        seen.add(fileId);
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const oldName = nameOf(row);
        if (newName === oldName) conflicts.push('no_name_change:' + fileId);
        planned.push({ row, fileId, oldName, newName });
      }
      const finalNames = new Map<string, number>();
      const renameById = new Map<string, string>();
      for (const item of planned) renameById.set(item.fileId, item.newName);
      for (const row of rows) {
        const finalName = renameById.get(row.id) ?? nameOf(row);
        if (finalName) finalNames.set(finalName, (finalNames.get(finalName) ?? 0) + 1);
      }
      finalNames.forEach((count, name) => {
        if (count > 1) conflicts.push('duplicate_final_name:' + name);
      });
      const summary = { operation, currentSnapshotSha256, totalFiles: planned.length,
        files: planned.map((item) => ({ fileId: item.fileId, oldName: item.oldName,
          newName: item.newName })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('PROJECT_BATCH_CONFLICT');
      for (const item of planned) {
        await captureFileVersion(subject, projectId, item.row.data, toolName, runId);
      }
      const now = new Date().toISOString();
      for (const item of planned) {
        const next = { ...item.row.data, name: item.newName, updatedAt: now };
        await database().query(
          'UPDATE workspace_files SET data=$3, updated_at=now() ' +
          'WHERE owner_subject=$1 AND id=$2',
          [subject, item.fileId, next]);
      }
      return summary;
    }
    throw new Error('TOOL_NOT_IMPLEMENTED');
  }
  if ([
    'workspace.preview_copy_files_batch', 'workspace.copy_files_batch',
    'workspace.preview_append_files_batch', 'workspace.append_files_batch',
    'workspace.preview_prepend_files_batch', 'workspace.prepend_files_batch',
  ].includes(toolName)) {
    const isPreview = toolName.startsWith('workspace.preview_');
    const operation = toolName.replace('workspace.preview_', '').replace('workspace.', '');
    const expectedSnapshot: unknown = input.expectedSnapshotSha256;
    if (expectedSnapshot !== undefined &&
        (typeof expectedSnapshot !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSnapshot))) {
      throw new Error('INVALID_FILE_BATCH_INPUT');
    }
    const rowsResult = await database().query(
      'SELECT id, project_id, data FROM workspace_files ' +
      'WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    const rows: any[] = rowsResult.rows;
    const byId = new Map<string, any>();
    for (const row of rows) byId.set(row.id, row);
    const textOf = (row: any): string | null =>
      row.data && typeof row.data.content === 'string' ? row.data.content as string : null;
    const nameOf = (row: any): string =>
      row.data && typeof row.data.name === 'string' ? row.data.name as string : '';
    const manifest = [...rows]
      .sort((a: any, b: any) => String(a.id).localeCompare(String(b.id)))
      .map((row: any) => {
        const content = textOf(row) ?? '';
        return { fileId: row.id, name: nameOf(row), bytes: content.length,
          sha256: sha256(content) };
      });
    const currentSnapshotSha256 = sha256(JSON.stringify(manifest));
    const conflicts: string[] = [];
    if (typeof expectedSnapshot === 'string' &&
        expectedSnapshot !== currentSnapshotSha256) {
      conflicts.push('snapshot_mismatch');
    }

    if (operation === 'copy_files_batch') {
      const copiesRaw: unknown = input.copies;
      if (!Array.isArray(copiesRaw) || copiesRaw.length === 0 || copiesRaw.length > 50) {
        throw new Error('INVALID_FILE_BATCH_INPUT');
      }
      const planned: Array<{ row: any; fileId: string; newFileId: string;
        newName: string; content: string }> = [];
      const seenTargets = new Set<string>();
      const seenNames = new Set<string>();
      for (const raw of copiesRaw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const item = raw as Record<string, unknown>;
        const newName = typeof item.newName === 'string' ? item.newName.trim() : '';
        if (!validId(item.fileId) || !validId(item.newFileId) || !newName ||
            newName.length > 255 || newName.includes('\0')) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const fileId = item.fileId as string;
        const newFileId = item.newFileId as string;
        if (seenTargets.has(newFileId)) conflicts.push('duplicate_target_id:' + newFileId);
        if (seenNames.has(newName)) conflicts.push('duplicate_target_name:' + newName);
        seenTargets.add(newFileId);
        seenNames.add(newName);
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const content = textOf(row);
        if (content === null) {
          conflicts.push('non_text_file:' + fileId);
          continue;
        }
        planned.push({ row, fileId, newFileId, newName, content });
      }
      const targetIds = planned.map((item) => item.newFileId);
      if (targetIds.length > 0) {
        const existing = await database().query(
          'SELECT id, project_id, data FROM workspace_files ' +
          'WHERE owner_subject=$1 AND (project_id=$2 OR id = ANY($3))',
          [subject, projectId, targetIds]);
        for (const row of existing.rows) {
          if (seenTargets.has(row.id)) conflicts.push('target_id_exists:' + row.id);
          const existingName = nameOf(row);
          if (row.project_id === projectId && seenNames.has(existingName)) {
            conflicts.push('target_name_exists:' + existingName);
          }
        }
      }
      const summary = { operation, currentSnapshotSha256, totalFiles: planned.length,
        files: planned.map((item) => ({ sourceFileId: item.fileId,
          targetFileId: item.newFileId, targetName: item.newName,
          bytes: item.content.length, sha256: sha256(item.content) })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('FILE_BATCH_CONFLICT');
      const now = new Date().toISOString();
      for (const item of planned) {
        const data = { ...item.row.data, id: item.newFileId, projectId,
          name: item.newName, content: item.content, createdAt: now, updatedAt: now,
          isDemoData: false };
        await database().query(
          'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
          'VALUES($1,$2,$3,$4,now())',
          [item.newFileId, subject, projectId, data]);
      }
      return summary;
    }

    if (operation === 'append_files_batch' || operation === 'prepend_files_batch') {
      const fileIdsRaw: unknown = input.fileIds;
      const deferredRaw: unknown = input.deferredSourceNames;
      const filesRaw: unknown = input.files;
      const deferredNames: string[] = [];
      if (Array.isArray(deferredRaw)) {
        for (const name of deferredRaw) {
          if (typeof name === 'string' && name) deferredNames.push(name);
        }
      }
      if (deferredNames.length === 0 && Array.isArray(filesRaw)) {
        for (const raw of filesRaw) {
          if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
            const item = raw as Record<string, unknown>;
            if (typeof item.fileId !== 'string' &&
                typeof item.sourceName === 'string' && item.sourceName) {
              deferredNames.push(item.sourceName);
            }
          }
        }
      }
      const contentRaw: unknown = input.content;
      const fileIdCount = Array.isArray(fileIdsRaw) ? fileIdsRaw.length : 0;
      if ((fileIdsRaw !== undefined && !Array.isArray(fileIdsRaw)) ||
          fileIdCount + deferredNames.length === 0 ||
          fileIdCount + deferredNames.length > 50 ||
          typeof contentRaw !== 'string' ||
          !contentRaw || contentRaw.length > 10000) {
        throw new Error('INVALID_FILE_BATCH_INPUT');
      }
      const effectiveFileIds: string[] = Array.isArray(fileIdsRaw)
        ? [...fileIdsRaw as string[]] : [];
      for (const name of deferredNames) {
        const matches = rows.filter((row: any) => nameOf(row) === name);
        if (matches.length !== 1) {
          conflicts.push((matches.length > 1
            ? 'ambiguous_file_name:' : 'file_name_not_found:') + name);
          continue;
        }
        effectiveFileIds.push(matches[0].id);
      }
      const editContent = contentRaw as string;
      const planned: Array<{ row: any; fileId: string; name: string;
        nextContent: string }> = [];
      const seen = new Set<string>();
      for (const rawId of effectiveFileIds) {
        if (!validId(rawId)) throw new Error('INVALID_FILE_BATCH_INPUT');
        const fileId = rawId as string;
        if (seen.has(fileId)) {
          conflicts.push('duplicate_id_in_batch:' + fileId);
          continue;
        }
        seen.add(fileId);
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const content = textOf(row);
        if (content === null) {
          conflicts.push('non_text_file:' + fileId);
          continue;
        }
        const nextContent = operation === 'append_files_batch'
          ? content + editContent : editContent + content;
        if (nextContent.length > 1000000) conflicts.push('result_too_large:' + fileId);
        planned.push({ row, fileId, name: nameOf(row), nextContent });
      }
      const summary = { operation, currentSnapshotSha256, totalFiles: planned.length,
        files: planned.map((item) => ({ fileId: item.fileId, name: item.name,
          beforeSha256: sha256(textOf(item.row) ?? ''),
          afterSha256: sha256(item.nextContent) })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('FILE_BATCH_CONFLICT');
      for (const item of planned) {
        await captureFileVersion(subject, projectId, item.row.data, toolName, runId);
      }
      const now = new Date().toISOString();
      for (const item of planned) {
        const next = { ...item.row.data, content: item.nextContent, updatedAt: now };
        await database().query(
          'UPDATE workspace_files SET data=$3, updated_at=now() ' +
          'WHERE owner_subject=$1 AND id=$2',
          [subject, item.fileId, next]);
      }
      return summary;
    }
    throw new Error('TOOL_NOT_IMPLEMENTED');
  }
  if ([
    'workspace.preview_move_files_batch', 'workspace.move_files_batch',
    'workspace.preview_copy_files_to_project', 'workspace.copy_files_to_project',
    'workspace.preview_replace_text_batch', 'workspace.replace_text_batch',
  ].includes(toolName)) {
    const isPreview = toolName.startsWith('workspace.preview_');
    const operation = toolName.replace('workspace.preview_', '').replace('workspace.', '');
    const expectedSnapshot: unknown = input.expectedSnapshotSha256;
    if (expectedSnapshot !== undefined &&
        (typeof expectedSnapshot !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSnapshot))) {
      throw new Error('INVALID_FILE_BATCH_INPUT');
    }
    const rowsResult = await database().query(
      'SELECT id, project_id, data FROM workspace_files ' +
      'WHERE owner_subject=$1 AND project_id=$2 ORDER BY id',
      [subject, projectId]);
    const rows: any[] = rowsResult.rows;
    const byId = new Map<string, any>();
    for (const row of rows) byId.set(row.id, row);
    const textOf = (row: any): string | null =>
      row.data && typeof row.data.content === 'string' ? row.data.content as string : null;
    const nameOf = (row: any): string =>
      row.data && typeof row.data.name === 'string' ? row.data.name as string : '';
    const manifest = [...rows]
      .sort((a: any, b: any) => String(a.id).localeCompare(String(b.id)))
      .map((row: any) => {
        const content = textOf(row) ?? '';
        return { fileId: row.id, name: nameOf(row), bytes: content.length,
          sha256: sha256(content) };
      });
    const currentSnapshotSha256 = sha256(JSON.stringify(manifest));
    const conflicts: string[] = [];
    if (typeof expectedSnapshot === 'string' &&
        expectedSnapshot !== currentSnapshotSha256) {
      conflicts.push('snapshot_mismatch');
    }

    if (operation === 'move_files_batch' || operation === 'copy_files_to_project') {
      const targetRaw: unknown = input.targetProjectId;
      if (!validId(targetRaw)) throw new Error('INVALID_FILE_BATCH_INPUT');
      const targetProjectId = targetRaw as string;
      if (targetProjectId === projectId) conflicts.push('target_is_source_project');
      const targetProject = await database().query(
        'SELECT id FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
        [subject, targetProjectId]);
      const targetExists = targetProject.rows.length > 0;
      if (!targetExists) conflicts.push('target_project_not_found:' + targetProjectId);
      const targetNames = new Set<string>();
      if (targetExists) {
        const targetRows = await database().query(
          'SELECT data FROM workspace_files WHERE owner_subject=$1 AND project_id=$2',
          [subject, targetProjectId]);
        for (const row of targetRows.rows) targetNames.add(nameOf(row));
      }

      if (operation === 'move_files_batch') {
        const movesRaw: unknown = input.moves;
        if (!Array.isArray(movesRaw) || movesRaw.length === 0 || movesRaw.length > 50) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const planned: Array<{ row: any; fileId: string; fromName: string;
          toName: string }> = [];
        const seenFiles = new Set<string>();
        const seenNames = new Set<string>();
        for (const raw of movesRaw) {
          if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
            throw new Error('INVALID_FILE_BATCH_INPUT');
          }
          const item = raw as Record<string, unknown>;
          if (!validId(item.fileId)) throw new Error('INVALID_FILE_BATCH_INPUT');
          const fileId = item.fileId as string;
          if (seenFiles.has(fileId)) {
            conflicts.push('duplicate_id_in_batch:' + fileId);
            continue;
          }
          seenFiles.add(fileId);
          const row = byId.get(fileId);
          if (!row) {
            conflicts.push('file_not_in_project:' + fileId);
            continue;
          }
          const fromName = nameOf(row);
          const toName = item.newName === undefined ? fromName
            : typeof item.newName === 'string' ? item.newName.trim() : '';
          if (!toName || toName.length > 255 || toName.includes('\0')) {
            throw new Error('INVALID_FILE_BATCH_INPUT');
          }
          if (seenNames.has(toName)) conflicts.push('duplicate_target_name:' + toName);
          if (targetNames.has(toName)) conflicts.push('target_name_exists:' + toName);
          seenNames.add(toName);
          planned.push({ row, fileId, fromName, toName });
        }
        const summary = { operation, targetProjectId, currentSnapshotSha256,
          totalFiles: planned.length,
          files: planned.map((item) => ({ fileId: item.fileId,
            fromName: item.fromName, toName: item.toName })),
          conflicts };
        if (isPreview) return summary;
        if (conflicts.length > 0) throw new Error('FILE_BATCH_CONFLICT');
        for (const item of planned) {
          await captureFileVersion(subject, projectId, item.row.data, toolName, runId);
        }
        const now = new Date().toISOString();
        for (const item of planned) {
          const data = { ...item.row.data, projectId: targetProjectId,
            name: item.toName, updatedAt: now };
          await database().query(
            'UPDATE workspace_files SET project_id=$3, data=$4, updated_at=now() ' +
            'WHERE owner_subject=$1 AND id=$2',
            [subject, item.fileId, targetProjectId, data]);
        }
        return summary;
      }

      const copiesRaw: unknown = input.copies;
      if (!Array.isArray(copiesRaw) || copiesRaw.length === 0 || copiesRaw.length > 50) {
        throw new Error('INVALID_FILE_BATCH_INPUT');
      }
      const planned: Array<{ row: any; fileId: string; newFileId: string;
        newName: string; content: string }> = [];
      const seenTargets = new Set<string>();
      const seenNames = new Set<string>();
      for (const raw of copiesRaw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const item = raw as Record<string, unknown>;
        if (!validId(item.fileId) || !validId(item.newFileId)) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const fileId = item.fileId as string;
        const newFileId = item.newFileId as string;
        if (seenTargets.has(newFileId)) conflicts.push('duplicate_target_id:' + newFileId);
        seenTargets.add(newFileId);
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const content = textOf(row);
        if (content === null) {
          conflicts.push('non_text_file:' + fileId);
          continue;
        }
        const newName = item.newName === undefined ? nameOf(row)
          : typeof item.newName === 'string' ? item.newName.trim() : '';
        if (!newName || newName.length > 255 || newName.includes('\0')) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        if (seenNames.has(newName)) conflicts.push('duplicate_target_name:' + newName);
        if (targetNames.has(newName)) conflicts.push('target_name_exists:' + newName);
        seenNames.add(newName);
        planned.push({ row, fileId, newFileId, newName, content });
      }
      const targetIds = planned.map((item) => item.newFileId);
      if (targetIds.length > 0) {
        const existing = await database().query(
          'SELECT id FROM workspace_files WHERE owner_subject=$1 AND id = ANY($2)',
          [subject, targetIds]);
        for (const row of existing.rows) {
          conflicts.push('target_id_exists:' + row.id);
        }
      }
      const summary = { operation, targetProjectId, currentSnapshotSha256,
        totalFiles: planned.length,
        files: planned.map((item) => ({ sourceFileId: item.fileId,
          targetFileId: item.newFileId, targetName: item.newName,
          bytes: item.content.length, sha256: sha256(item.content) })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('FILE_BATCH_CONFLICT');
      const now = new Date().toISOString();
      for (const item of planned) {
        const data = { ...item.row.data, id: item.newFileId,
          projectId: targetProjectId, name: item.newName, content: item.content,
          createdAt: now, updatedAt: now, isDemoData: false };
        await database().query(
          'INSERT INTO workspace_files(id,owner_subject,project_id,data,updated_at) ' +
          'VALUES($1,$2,$3,$4,now())',
          [item.newFileId, subject, targetProjectId, data]);
      }
      return summary;
    }

    if (operation === 'replace_text_batch') {
      const replacementsRaw: unknown = input.replacements;
      if (!Array.isArray(replacementsRaw) || replacementsRaw.length === 0 ||
          replacementsRaw.length > 100) {
        throw new Error('INVALID_FILE_BATCH_INPUT');
      }
      const planned = new Map<string, { row: any; fileId: string; name: string;
        nextContent: string }>();
      const details: Array<{ fileId: string; count: number }> = [];
      for (const raw of replacementsRaw) {
        if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const item = raw as Record<string, unknown>;
        if (!validId(item.fileId) || typeof item.find !== 'string' || !item.find ||
            item.find.length > 1000 || typeof item.replace !== 'string' ||
            item.replace.length > 10000 ||
            (item.expectedCount !== undefined &&
              (!Number.isInteger(item.expectedCount) ||
                (item.expectedCount as number) < 1 ||
                (item.expectedCount as number) > 100000))) {
          throw new Error('INVALID_FILE_BATCH_INPUT');
        }
        const fileId = item.fileId as string;
        const find = item.find as string;
        const replace = item.replace as string;
        const row = byId.get(fileId);
        if (!row) {
          conflicts.push('file_not_in_project:' + fileId);
          continue;
        }
        const content = textOf(row);
        if (content === null) {
          conflicts.push('non_text_file:' + fileId);
          continue;
        }
        const current = planned.get(fileId)?.nextContent ?? content;
        const count = current.split(find).length - 1;
        if (count === 0) conflicts.push('find_not_found:' + fileId);
        if (item.expectedCount !== undefined && item.expectedCount !== count) {
          conflicts.push('count_mismatch:' + fileId);
        }
        if (find === replace) conflicts.push('no_change:' + fileId);
        const nextContent = count === 0 ? current : current.split(find).join(replace);
        if (nextContent.length > 1000000) conflicts.push('result_too_large:' + fileId);
        planned.set(fileId, { row, fileId, name: nameOf(row), nextContent });
        details.push({ fileId, count });
      }
      const files = [...planned.values()];
      const summary = { operation, currentSnapshotSha256,
        totalFiles: files.length, replacements: details,
        files: files.map((item) => ({ fileId: item.fileId, name: item.name,
          beforeSha256: sha256(textOf(item.row) ?? ''),
          afterSha256: sha256(item.nextContent) })),
        conflicts };
      if (isPreview) return summary;
      if (conflicts.length > 0) throw new Error('FILE_BATCH_CONFLICT');
      for (const item of files) {
        await captureFileVersion(subject, projectId, item.row.data, toolName, runId);
      }
      const now = new Date().toISOString();
      for (const item of files) {
        const next = { ...item.row.data, content: item.nextContent, updatedAt: now };
        await database().query(
          'UPDATE workspace_files SET data=$3, updated_at=now() ' +
          'WHERE owner_subject=$1 AND id=$2',
          [subject, item.fileId, next]);
      }
      return summary;
    }
    throw new Error('TOOL_NOT_IMPLEMENTED');
  }
  throw new Error('TOOL_NOT_IMPLEMENTED');
}

async function recoverExpiredSteps(subject: string, runId: string) {
  const stale = await database().query(
    "SELECT step_key, tool_name FROM workflow_steps WHERE run_id=$1 AND state='running' " +
    "AND (lease_expires_at IS NULL OR lease_expires_at < now())",
    [runId]);
  let reset = 0;
  let unknown = 0;
  for (const row of stale.rows) {
    const toolName = typeof row.tool_name === 'string' ? row.tool_name : '';
    const readOnly = getToolContract(toolName)
      ?.readOnly === true;
    if (readOnly) {
      const recoveredRead = await database().query(
        "UPDATE workflow_steps SET state='pending', lease_owner=NULL, " +
        "lease_expires_at=NULL, updated_at=now() " +
        "WHERE run_id=$1 AND step_key=$2 AND state='running' " +
        "AND (lease_expires_at IS NULL OR lease_expires_at < now()) RETURNING id",
        [runId, row.step_key]);
      if (recoveredRead.rowCount) reset++;
    } else {
      const recoveredWrite = await database().query(
        "UPDATE workflow_steps SET state='failed', " +
        "error='STEP_OUTCOME_UNKNOWN_AFTER_CRASH', lease_owner=NULL, " +
        "lease_expires_at=NULL, updated_at=now() " +
        "WHERE run_id=$1 AND step_key=$2 AND state='running' " +
        "AND (lease_expires_at IS NULL OR lease_expires_at < now()) RETURNING id",
        [runId, row.step_key]);
      if (recoveredWrite.rowCount) {
        await recordEvent(subject, runId, 'step_outcome_unknown', row.step_key, null,
          { toolName });
        unknown++;
      }
    }
  }
  return { reset, unknown };
}

async function recoverStaleRuns() {
  if (!process.env.DATABASE_URL?.trim()) return;
  await initializeSchema();
  await ensureWorkflowRetrySchema();
  const stale = await database().query(
    "SELECT DISTINCT r.id, r.owner_subject FROM workflow_runs r " +
    "WHERE (r.state='queued' AND r.updated_at < now() - interval '2 minutes') " +
    "OR EXISTS (SELECT 1 FROM workflow_steps s WHERE s.run_id=r.id " +
    "AND s.state='running' " +
    "AND (s.lease_expires_at IS NULL OR s.lease_expires_at < now())) " +
    "OR EXISTS (SELECT 1 FROM workflow_steps s WHERE s.run_id=r.id " +
    "AND s.state='pending' AND s.next_retry_at IS NOT NULL " +
    "AND s.next_retry_at <= now()) " +
    "LIMIT 5");
  for (const row of stale.rows) {
    await recoverExpiredSteps(row.owner_subject, row.id);
    await executeRun(row.owner_subject, row.id);
  }
}
const workflowWorkerTimer = setInterval(() => {
  void recoverStaleRuns().catch(() => {});
}, 15000) as unknown as { unref?: () => void };
workflowWorkerTimer.unref?.();

let workflowRetrySchemaReady = false;
async function ensureWorkflowRetrySchema() {
  if (workflowRetrySchemaReady) return;
  await database().query(
    'ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ');
  await database().query(
    'ALTER TABLE workflow_steps ADD COLUMN IF NOT EXISTS condition JSONB');
  await database().query(
    'ALTER TABLE workflow_runs ADD COLUMN IF NOT EXISTS ' +
    'cancel_requested BOOLEAN NOT NULL DEFAULT false');
  await database().query(
    'CREATE TABLE IF NOT EXISTS workflow_tool_executions (' +
    'idempotency_key TEXT PRIMARY KEY, owner_subject TEXT NOT NULL, ' +
    'run_id TEXT NOT NULL, step_key TEXT NOT NULL, tool_name TEXT NOT NULL, ' +
    'state TEXT NOT NULL, output JSONB, error TEXT, ' +
    'created_at TIMESTAMPTZ NOT NULL DEFAULT now(), ' +
    'updated_at TIMESTAMPTZ NOT NULL DEFAULT now())');
  await database().query(
    'CREATE INDEX IF NOT EXISTS workflow_tool_executions_run ' +
    'ON workflow_tool_executions(run_id, step_key)');
  workflowRetrySchemaReady = true;
}

const projectWriteQueues = new Map<string, Promise<void>>();
async function acquireProjectWriteMutex(key: string): Promise<() => void> {
  const previous = projectWriteQueues.get(key) ?? Promise.resolve();
  let release: () => void = () => {};
  const current = new Promise<void>((resolve) => { release = resolve; });
  const queued = previous.then(() => current);
  projectWriteQueues.set(key, queued);
  await previous;
  return () => {
    release();
    if (projectWriteQueues.get(key) === queued) projectWriteQueues.delete(key);
  };
}

async function executeStep(subject: string, projectId: string, runId: string,
  step: any, attemptsBefore: number, runSteps: any[] = []): Promise<string> {
  const leaseToken = randomUUID();
  const claimed = await database().query(
    "UPDATE workflow_steps SET state='running', attempts=attempts+1, error=NULL, " +
    "lease_owner=$3, lease_expires_at=now() + interval '30 seconds', " +
    "next_retry_at=NULL, " +
    "idempotency_key=COALESCE(idempotency_key, $4), updated_at=now() " +
    "WHERE run_id=$1 AND step_key=$2 AND state='pending' RETURNING id",
    [runId, step.key, leaseToken, runId + ':' + step.key]);
  if (!claimed.rowCount) return 'claimed_elsewhere';
  const cancelCheck = await database().query(
    'SELECT cancel_requested FROM workflow_runs WHERE id=$1', [runId]);
  if (cancelCheck.rows[0]?.cancel_requested === true) {
    await database().query(
      "UPDATE workflow_steps SET state='skipped', error='RUN_CANCELLED', " +
      "lease_owner=NULL, lease_expires_at=NULL, next_retry_at=NULL, updated_at=now() " +
      "WHERE run_id=$1 AND step_key=$2 AND lease_owner=$3",
      [runId, step.key, leaseToken]);
    await recordEvent(subject, runId, 'step_cancelled', step.key, null,
      { toolName: step.toolName });
    return 'cancelled';
  }
  const toolName = String(step.toolName);
  const ledgerKey = runId + ':' + step.key;
  let ledgerClaimed = false;
  let writeLockClient: any = null;
  let writeLockKeysHeld: [string, string] | null = null;
  let releaseWriteMutex: (() => void) | null = null;
  try {
    const contract = getToolContract(toolName);
    if (!contract) throw new Error('TOOL_NOT_REGISTERED');
    if (contract.approvalRequired &&
        !hasApprovedApprovalDependency(runSteps, step.key)) {
      throw new Error('APPROVAL_REQUIRED');
    }
    if (!contract.readOnly) {
      const writeLockKeys = projectWriteLockKeys(subject, projectId);
      releaseWriteMutex = await acquireProjectWriteMutex(writeLockKeys[1]);
      const lockClient = await database().connect();
      try {
        await lockClient.query("SELECT set_config('lock_timeout', $1, false)",
          [String(contract.timeoutMs) + 'ms']);
        await lockClient.query(
          'SELECT pg_advisory_lock(hashtext($1), hashtext($2))', writeLockKeys);
      } catch {
        await lockClient.query("SELECT set_config('lock_timeout', '0', false)")
          .catch(() => {});
        lockClient.release();
        throw new Error('WRITE_LOCK_TIMEOUT');
      }
      writeLockClient = lockClient;
      writeLockKeysHeld = writeLockKeys;
    }
    let cachedOutput: any = null;
    if (contract.idempotencyClass === 'ledger_required') {
      await ensureWorkflowRetrySchema();
      const inserted = await database().query(
        "INSERT INTO workflow_tool_executions(idempotency_key,owner_subject,run_id,step_key,tool_name,state) " +
        "VALUES($1,$2,$3,$4,$5,'started') ON CONFLICT (idempotency_key) DO NOTHING RETURNING idempotency_key",
        [ledgerKey, subject, runId, step.key, toolName]);
      if (inserted.rowCount) {
        ledgerClaimed = true;
      } else {
        const existing = await database().query(
          'SELECT state, output FROM workflow_tool_executions WHERE idempotency_key=$1',
          [ledgerKey]);
        const row = existing.rows[0];
        if (row?.state === 'succeeded') cachedOutput = row.output ?? {};
        else throw new Error('STEP_OUTCOME_UNKNOWN_AFTER_CRASH');
      }
    }
    const output = cachedOutput !== null ? cachedOutput : await (async () => {
      const heartbeat: ReturnType<typeof setInterval> = setInterval(() => {
        void database().query(
          "UPDATE workflow_steps SET lease_expires_at=now() + interval '30 seconds' " +
          "WHERE run_id=$1 AND step_key=$2 AND lease_owner=$3",
          [runId, step.key, leaseToken]).catch(() => {});
      }, 10000);
      (heartbeat as unknown as { unref?: () => void }).unref?.();
      try {
        return await withToolTimeout(
          executeTool(subject, projectId, toolName, step.input ?? {}, runId),
          contract.timeoutMs, toolName);
      } finally {
        clearInterval(heartbeat);
      }
    })();
    if (ledgerClaimed) {
      const ledgerDone = await database().query(
        "UPDATE workflow_tool_executions SET state='succeeded', output=$2, error=NULL, updated_at=now() " +
        "WHERE idempotency_key=$1 AND state='started'",
        [ledgerKey, output]);
      if (!ledgerDone.rowCount) throw new Error('STEP_OUTCOME_UNKNOWN_AFTER_CRASH');
    }
    const completed = await database().query(
      "UPDATE workflow_steps SET state='succeeded', output=$3, lease_owner=NULL, " +
      "lease_expires_at=NULL, next_retry_at=NULL, updated_at=now() " +
      "WHERE run_id=$1 AND step_key=$2 AND lease_owner=$4",
      [runId, step.key, output, leaseToken]);
    if (!completed.rowCount) return 'lease_lost';
    await recordEvent(subject, runId, 'step_succeeded', step.key, null, {
      toolName: step.toolName,
      afterSha256: typeof output.afterSha256 === 'string' ? output.afterSha256 : null,
    });
    return 'succeeded';
  } catch (error) {
    const codeRaw = error instanceof Error ? error.message.slice(0, 200) : 'TOOL_EXECUTION_FAILED';
    const readOnly = getToolContract(toolName)?.readOnly === true;
    const safePreWrite = /^(INVALID_|UNSUPPORTED_|APPROVAL_|TOOL_NOT_|WORKSPACE_ACCESS_DENIED|.*_NOT_FOUND$|.*_MISSING$|.*ALREADY_EXISTS$|.*DUPLICATE.*$)/.test(codeRaw) ||
      codeRaw.includes('CONFLICT') || codeRaw.includes('REJECTED');
    if (!readOnly && ledgerClaimed && safePreWrite) {
      await database().query(
        "DELETE FROM workflow_tool_executions WHERE idempotency_key=$1 AND state='started'",
        [ledgerKey]).catch(() => {});
    }
    const code = !readOnly && ledgerClaimed && !safePreWrite
      ? 'STEP_OUTCOME_UNKNOWN_AFTER_CRASH' : codeRaw;
    const retryable = readOnly && attemptsBefore + 1 < 3 &&
      !/^(INVALID_|UNSUPPORTED_|APPROVAL_)/.test(code) &&
      !code.includes('CONFLICT') && !code.includes('REJECTED');
    if (retryable) {
      const delaySeconds = attemptsBefore === 0 ? 3 : 6;
      await database().query(
        "UPDATE workflow_steps SET state='pending', error=$3, lease_owner=NULL, " +
        "lease_expires_at=NULL, " +
        "next_retry_at=now() + ($5 * interval '1 second'), updated_at=now() " +
        "WHERE run_id=$1 AND step_key=$2 AND lease_owner=$4",
        [runId, step.key, code, leaseToken, delaySeconds]);
      await recordEvent(subject, runId, 'step_retry_scheduled', step.key, null,
        { toolName: step.toolName, error: code, delaySeconds });
      return 'retry_scheduled';
    }
    await database().query(
      "UPDATE workflow_steps SET state='failed', error=$3, lease_owner=NULL, " +
      "lease_expires_at=NULL, next_retry_at=NULL, updated_at=now() " +
      "WHERE run_id=$1 AND step_key=$2 AND lease_owner=$4",
      [runId, step.key, code, leaseToken]);
    await recordEvent(subject, runId, 'step_failed', step.key, null,
      { toolName: step.toolName, error: code });
    return 'failed';
  } finally {
    if (writeLockClient && writeLockKeysHeld) {
      await writeLockClient.query(
        'SELECT pg_advisory_unlock(hashtext($1), hashtext($2))', writeLockKeysHeld)
        .catch(() => {});
      await writeLockClient.query("SELECT set_config('lock_timeout', '0', false)")
        .catch(() => {});
      writeLockClient.release();
    }
    releaseWriteMutex?.();
  }
}

async function executeRunLocked(subject: string, runId: string) {
  await ensureWorkflowRetrySchema();
  for (let guard = 0; guard < 100; guard++) {
    const loaded = await loadRun(subject, runId);
    if (!loaded) return null;
    if (loaded.cancelRequested) {
      await database().query(
        "UPDATE workflow_steps SET state='skipped', error='RUN_CANCELLED', " +
        "lease_owner=NULL, lease_expires_at=NULL, next_retry_at=NULL, updated_at=now() " +
        "WHERE run_id=$1 AND state IN ('pending','waiting_approval')",
        [runId]);
      return syncRunState(subject, runId);
    }
    const retryRows = await database().query(
      "SELECT step_key, attempts, next_retry_at FROM workflow_steps WHERE run_id=$1",
      [runId]);
    const retryInfo = new Map<string, any>();
    for (const row of retryRows.rows) retryInfo.set(row.step_key, row);
    let skippedByCondition = false;
    for (const step of loaded.steps) {
      if (step.state !== 'pending' || !step.condition) continue;
      const depsDone = step.dependsOn.every((dep: string) => {
        const depState = loaded.steps.find((x: any) => x.key === dep)?.state;
        return depState === 'succeeded' || depState === 'skipped';
      });
      if (!depsDone) continue;
      if (evaluateCondition(step.condition, loaded.steps)) continue;
      const skipped = await database().query(
        "UPDATE workflow_steps SET state='skipped', error='CONDITION_NOT_MET', " +
        "updated_at=now() WHERE run_id=$1 AND step_key=$2 AND state='pending' " +
        "RETURNING id",
        [runId, step.key]);
      if (skipped.rowCount) {
        await recordEvent(subject, runId, 'step_skipped_condition', step.key, null,
          { condition: step.condition });
        skippedByCondition = true;
      }
    }
    if (skippedByCondition) continue;
    const nowMs = Date.now();
    const ready = readyStepKeys(loaded.steps).filter((key) => {
      const info = retryInfo.get(key);
      return !info?.next_retry_at ||
        new Date(info.next_retry_at).getTime() <= nowMs;
    });
    if (ready.length === 0) return syncRunState(subject, runId);
    const readySteps = ready
      .map((key) => loaded.steps.find((step: any) => step.key === key))
      .filter(Boolean);
    const toolSteps = readySteps.filter((step: any) => step.kind !== 'approval');
    if (toolSteps.length === 0) {
      for (const step of readySteps) {
        if (!step) continue;
        await database().query(
          "UPDATE workflow_steps SET state='waiting_approval', updated_at=now() WHERE run_id=$1 AND step_key=$2 AND state='pending'",
          [runId, step.key]);
        await recordEvent(subject, runId, 'approval_waiting', step.key, null,
          { title: step.title });
      }
      return syncRunState(subject, runId);
    }
    const results: string[] = [];
    for (let i = 0; i < toolSteps.length; i += 4) {
      const chunk = toolSteps.slice(i, i + 4);
      results.push(...await Promise.all(chunk.map((step: any) =>
        executeStep(subject, loaded.projectId, runId, step,
          retryInfo.get(step.key)?.attempts ?? 0, loaded.steps))));
    }
    if (results.includes('failed') || results.includes('lease_lost')) {
      return syncRunState(subject, runId);
    }
    if (results.every((result) => result === 'claimed_elsewhere')) {
      return syncRunState(subject, runId);
    }
  }
  return syncRunState(subject, runId);
}
async function executeRun(subject: string, runId: string) {
  const client = await database().connect();
  let locked = false;
  try {
    const lock = await client.query(
      'SELECT pg_try_advisory_lock(hashtext($1), hashtext($2)) AS locked',
      workflowRunLockKeys(runId));
    locked = lock.rows[0]?.locked === true;
    if (!locked) return loadRun(subject, runId);
    return await executeRunLocked(subject, runId);
  } finally {
    if (locked) {
      await client.query('SELECT pg_advisory_unlock(hashtext($1), hashtext($2))',
        workflowRunLockKeys(runId))
        .catch(() => {});
    }
    client.release();
  }
}
async function createWorkflowRun(
  subject: string, projectId: string, goal: string, template: string,
  input: Record<string, unknown>, autoRun: boolean, idempotencyKey: string | null = null,
) {
  if (idempotencyKey) {
    const existing = await database().query(
      'SELECT id, project_id, goal, template FROM workflow_runs WHERE owner_subject=$1 AND idempotency_key=$2',
      [subject, idempotencyKey]);
    if (existing.rowCount) {
      const row = existing.rows[0];
      if (row.project_id !== projectId || row.goal !== goal.trim() ||
          row.template !== template) {
        throw new Error('IDEMPOTENCY_KEY_REUSED');
      }
      return loadRun(subject, row.id);
    }
  }
  await ensureWorkflowRetrySchema();
  const steps = planWorkflow(template, input);
  const approvalCoverageErrors = validatePlannedApprovalCoverage(steps);
  if (approvalCoverageErrors.length > 0) {
    throw new Error('APPROVAL_COVERAGE_MISSING:' +
      approvalCoverageErrors.join(','));
  }
  const runId = randomUUID();
  const client = await database().connect();
  try {
    await client.query('BEGIN');
    await client.query(
      'INSERT INTO workflow_runs(id,owner_subject,project_id,goal,template,state,idempotency_key) ' +
      'VALUES($1,$2,$3,$4,$5,$6,$7)',
      [runId, subject, projectId, goal.trim(), template, 'queued', idempotencyKey]);
    for (const [stepOrder, step] of steps.entries()) {
      await client.query(
        'INSERT INTO workflow_steps(id,run_id,owner_subject,step_key,title,kind,tool_name,input,depends_on,step_order,condition) ' +
        'VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)',
        [randomUUID(), runId, subject, step.key, step.title, step.kind,
         step.toolName, step.input, JSON.stringify(step.dependsOn), stepOrder,
         step.condition ?? null]);
    }
    await client.query('COMMIT');
  } catch (error) {
    await client.query('ROLLBACK');
    if ((error as { code?: string }).code === '23505' && idempotencyKey) {
      const existing = await database().query(
        'SELECT id, project_id, goal, template FROM workflow_runs WHERE owner_subject=$1 AND idempotency_key=$2',
        [subject, idempotencyKey]);
      if (existing.rowCount) {
        const row = existing.rows[0];
        if (row.project_id !== projectId || row.goal !== goal.trim() ||
            row.template !== template) {
          throw new Error('IDEMPOTENCY_KEY_REUSED');
        }
        return loadRun(subject, row.id);
      }
    }
    throw error;
  } finally { client.release(); }
  await recordEvent(subject, runId, 'run_created', null, subject, { template, projectId });
  return autoRun ? executeRun(subject, runId) : loadRun(subject, runId);
}

router.use(requireAuth());
router.get('/tools', (_req, res) => {
  const tools = Object.entries(TOOL_REGISTRY)
    .map(([name, contract]) => ({
      name,
      readOnly: contract.readOnly,
      permission: contract.permission,
      timeoutMs: contract.timeoutMs,
      idempotencyClass: contract.idempotencyClass,
      approvalRequired: contract.approvalRequired,
    }))
    .sort((a, b) => a.name.localeCompare(b.name));
  const readOnly = tools.filter((tool) => tool.readOnly).length;
  return res.json({
    ok: true,
    source: 'registry',
    summary: {
      total: tools.length,
      readOnly,
      writeApprovalRequired: tools.length - readOnly,
    },
    tools,
    approved: false,
    executionAllowed: false,
  });
});
router.use(async (_req, res, next) => {
  try { await initializeSchema(); await ensureWorkflowRetrySchema(); next(); }
  catch { blocked(res, 'PERSISTENCE_UNAVAILABLE'); }
});

router.post('/runs', async (req, res) => {
  try {
    const subject = owner(req);
    const { projectId, goal, template } = req.body ?? {};
    const input = validObject(req.body?.input) ? req.body.input : {};
    if (!validId(projectId) || typeof goal !== 'string' || !goal.trim() || goal.length > 500 ||
        typeof template !== 'string') {
      return blocked(res, 'INVALID_REQUEST', 400);
    }
    let steps;
    try { steps = planWorkflow(template, input); }
    catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'UNSUPPORTED_WORKFLOW_TEMPLATE', 400); }
    const project = await database().query(
      'SELECT 1 FROM workspace_projects WHERE owner_subject=$1 AND id=$2', [subject, projectId]);
    if (!project.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 404);
    void steps;
    const idempotencyKey = req.body?.idempotencyKey ?? null;
    if (idempotencyKey !== null && !validId(idempotencyKey)) {
      return blocked(res, 'INVALID_IDEMPOTENCY_KEY', 400);
    }
    if (idempotencyKey) {
      const existingKey = await database().query(
        'SELECT project_id, goal, template FROM workflow_runs WHERE owner_subject=$1 AND idempotency_key=$2',
        [subject, idempotencyKey]);
      if (existingKey.rowCount) {
        const row = existingKey.rows[0];
        if (row.project_id !== projectId ||
            row.goal !== String(goal).trim() || row.template !== template) {
          return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409);
        }
      }
    }
    const run = await createWorkflowRun(
      subject, projectId, goal, template, input, req.body?.autoRun !== false, idempotencyKey);
    return res.status(201).json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_CREATE_FAILED'); }
});

async function resolveAgentGoalInput(
  subject: string, projectId: string, goal: string,
  input: Record<string, unknown>,
): Promise<{ input: Record<string, unknown>;
  ambiguous?: { id: string; name: string }[] ; missingNames?: string[];
  invalidCode?: string; invalidNames?: string[]}> {
  const extracted = extractAgentInput(goal, input);
  let resolved = { ...input };
  const segments = parseAgentSegments(goal);
  const createdNames = new Set<string>();
  const usedNewFileIds = new Set<string>();
  const stepInputs: Record<string, unknown>[] = [];
  const invalid = (invalidCode: string, invalidNames: string[] = []) =>
    ({ input: resolved, missingNames: [] as string[], invalidCode, invalidNames });
  const inputShapeError = validateAgentInputShape(input);
  if (inputShapeError) {
    return invalid(inputShapeError.invalidCode, inputShapeError.invalidNames);
  }
  const providedStepInputs = Array.isArray(input.agentStepInputs)
    ? input.agentStepInputs : [];
  for (const [segmentIndex, segment] of segments.entries()) {
    const rawProvided = providedStepInputs[segmentIndex];
    const provided = rawProvided && typeof rawProvided === 'object' &&
      !Array.isArray(rawProvided)
      ? rawProvided as Record<string, unknown> : {};
    const step: Record<string, unknown> = { ...segment.input, ...provided };
    const stepShapeError = validateAgentStepShape(step, segment.template);
    if (stepShapeError) {
      return invalid(stepShapeError.invalidCode, stepShapeError.invalidNames);
    }
    if (Array.isArray(step.sourceNames) &&
        !Array.isArray(step.files) && !Array.isArray(step.fileIds)) {
      const resolvedFiles: { fileId?: string; sourceName?: string }[] = [];
      const deferredSourceNames: string[] = [];
      for (const name of step.sourceNames as unknown[]) {
        if (typeof name !== 'string') continue;
        if (createdNames.has(name)) {
          deferredSourceNames.push(name);
          resolvedFiles.push({ sourceName: name });
          continue;
        }
        const { rows } = await database().query(
          'SELECT id FROM workspace_files ' +
          'WHERE owner_subject=$1 AND project_id=$2 AND data->>\'name\'=$3 ' +
          'ORDER BY id LIMIT 5', [subject, projectId, name]);
        if (rows.length > 1) {
          return { input: resolved, missingNames: [],
            ambiguous: rows.map((row: any) => ({ id: row.id, name })) };
        }
        if (rows.length === 0) {
          return { input: resolved, missingNames: [name] };
        }
        if (rows.length === 1) resolvedFiles.push({ fileId: rows[0].id });
      }
      if (resolvedFiles.length > 0) {
        step.files = resolvedFiles;
        step.fileIds = resolvedFiles
          .map((f) => f.fileId)
          .filter((id): id is string => typeof id === 'string');
        if (deferredSourceNames.length > 0) {
          step.deferredSourceNames = deferredSourceNames;
        }
      }
    }
    const sourceName = typeof step.sourceName === 'string'
      ? step.sourceName : '';
    if (sourceName && !createdNames.has(sourceName) && !step.fileId) {
      if (input.fileId && extracted.sourceName === sourceName) {
        step.fileId = input.fileId;
      } else {
        const { rows } = await database().query(
          'SELECT id, data->>\'name\' AS name FROM workspace_files ' +
          'WHERE owner_subject=$1 AND project_id=$2 AND data->>\'name\'=$3 ' +
          'ORDER BY id LIMIT 5', [subject, projectId, sourceName]);
        if (rows.length > 1) return { input: resolved, missingNames: [], ambiguous: rows };
        if (rows.length === 0) {
          return { input: resolved, missingNames: [sourceName] };
        }
        if (rows.length === 1) {
          step.fileId = rows[0].id;
          step.resolvedSourceName = sourceName;
        }
      }
    }
    const newName = typeof step.newName === 'string' ? step.newName : '';
    if (newName && !step.newFileId &&
        (segment.template === 'copy_workspace_file' ||
         segment.template === 'duplicate_file')) {
      if (input.newFileId && extracted.newName === newName) {
        step.newFileId = input.newFileId;
      } else {
        const slug = newName.toLowerCase().replace(/[^a-z0-9]+/g, '-')
          .replace(/^-+|-+$/g, '') || 'copy';
        let candidate = (projectId + '-' + slug).slice(0, 80);
        let suffix = 2;
        while (usedNewFileIds.has(candidate)) {
          candidate = (projectId + '-' + slug + '-' + suffix).slice(0, 80);
          suffix += 1;
        }
        step.newFileId = candidate;
      }
      if (typeof step.newFileId === 'string') {
        usedNewFileIds.add(step.newFileId);
      }
    }
    stepInputs.push(step);
    const name = typeof step.name === 'string' ? step.name : '';
    if (segment.template === 'create_workspace_file' && name) {
      createdNames.add(name);
    }
    if ((segment.template === 'scaffold_workspace_files' ||
         segment.template === 'create_files_batch') &&
        Array.isArray(input.files)) {
      for (const file of input.files as unknown[]) {
        if (file && typeof file === 'object' &&
            typeof (file as Record<string, unknown>).name === 'string') {
          createdNames.add((file as Record<string, unknown>).name as string);
        }
      }
    }
    if ((segment.template === 'copy_workspace_file' ||
         segment.template === 'duplicate_file') && newName) {
      createdNames.add(newName);
    }
    if (segment.template === 'rename_workspace_file' && newName) {
      if (sourceName) createdNames.delete(sourceName);
      createdNames.add(newName);
    }
    if ((segment.template === 'delete_workspace_file' ||
         segment.template === 'move_workspace_file') && sourceName) {
      createdNames.delete(sourceName);
    }
    if (segment.template === 'restore_workspace_file' && sourceName) {
      createdNames.add(sourceName);
    }
  }
  if (stepInputs.length > 0) {
    resolved = { ...resolved, agentStepInputs: stepInputs };
  }
  if (stepInputs.length === 1) {
    for (const field of ['fileId', 'content', 'sourceName', 'name',
      'newName', 'newFileId']) {
      if (resolved[field] === undefined && stepInputs[0][field] !== undefined) {
        resolved = { ...resolved, [field]: stepInputs[0][field] };
      }
    }
  }
  const globalSourceName = typeof extracted.sourceName === 'string'
    ? extracted.sourceName : '';
  if (!resolved.fileId && globalSourceName) {
    const match = stepInputs.find((s) =>
      s.sourceName === globalSourceName && typeof s.fileId === 'string');
    if (match) {
      resolved = { ...resolved, fileId: match.fileId,
        resolvedSourceName: globalSourceName };
    } else if (stepInputs.length === 0) {
      const { rows } = await database().query(
        'SELECT id, data->>\'name\' AS name FROM workspace_files ' +
        'WHERE owner_subject=$1 AND project_id=$2 AND data->>\'name\'=$3 ' +
        'ORDER BY id LIMIT 5', [subject, projectId, globalSourceName]);
      if (rows.length > 1) return { input: resolved, missingNames: [], ambiguous: rows };
      if (rows.length === 0) {
        return { input: resolved, missingNames: [globalSourceName] };
      }
      if (rows.length === 1) {
        resolved = { ...resolved, fileId: rows[0].id,
          resolvedSourceName: globalSourceName };
      }
    }
  }
  const globalNewName = typeof extracted.newName === 'string'
    ? extracted.newName : '';
  if (!resolved.newFileId && globalNewName) {
    const match = stepInputs.find((s) =>
      s.newName === globalNewName && typeof s.newFileId === 'string');
    if (match) {
      resolved = { ...resolved, newFileId: match.newFileId };
    } else if (stepInputs.length === 0 &&
        /คัดลอกไฟล์|copy file/i.test(goal)) {
      const slug = globalNewName.toLowerCase().replace(/[^a-z0-9]+/g, '-')
        .replace(/^-+|-+$/g, '') || 'copy';
      resolved = { ...resolved,
        newFileId: (projectId + '-' + slug).slice(0, 80) };
    }
  }
  return { input: resolved, missingNames: [] };
}
router.post('/goal', async (req, res) => {
  try {
    const subject = owner(req);
    const { projectId, goal } = req.body ?? {};
    const input = validObject(req.body?.input) ? req.body.input : {};
    if (!validId(projectId) || typeof goal !== 'string' || !goal.trim() || goal.length > 500) {
      return blocked(res, 'INVALID_REQUEST', 400);
    }
    const resolvedGoal = await resolveAgentGoalInput(
      subject, projectId, goal, input);
    if (resolvedGoal.invalidCode) {
      return res.status(422).json({
        ok: false, source: 'postgresql',
        error: resolvedGoal.invalidCode, needsInput: true,
        missing: [{ template: 'agent', fields: ['sourceNames'] }],
        invalidNames: resolvedGoal.invalidNames ?? [],
        approved: false, executionAllowed: false,
      });
    }
    if (resolvedGoal.missingNames?.length) {
      return res.status(422).json({
        ok: false, source: 'postgresql',
        error: 'AGENT_FILE_NAME_NOT_FOUND', needsInput: true,
        missing: [{ template: 'agent', fields: ['fileName'] }],
        missingNames: resolvedGoal.missingNames,
        candidates: resolvedGoal.missingNames.map((name: string) => ({ id: '', name })),
        approved: false, executionAllowed: false,
      });
    }
    if (resolvedGoal.ambiguous?.length) {
      return res.status(422).json({
        ok: false, source: 'postgresql',
        error: 'AGENT_FILE_NAME_AMBIGUOUS', needsInput: true,
        missing: [{ template: 'agent', fields: ['fileId'] }],
        candidates: resolvedGoal.ambiguous,
        approved: false, executionAllowed: false,
      });
    }
    const agentRoute = planAgentGoal(goal, resolvedGoal.input);
    const route = agentRoute ?? routeGoal(goal, resolvedGoal.input);
    if (!route.template) {
      const missing = Array.isArray(route.input?.agentMissing)
        ? route.input.agentMissing : [];
      if (missing.length) {
        return res.status(422).json({
          ok: false, source: 'postgresql', error: route?.reason ?? 'AGENT_GOAL_UNSUPPORTED',
          needsInput: true, missing,
          extracted: route?.input.agentExtracted ?? [],
          templates: route?.input.agentTemplates ?? [],
          approved: false, executionAllowed: false,
        });
      }
      return blocked(res, route.reason, 400);
    }
    const project = await database().query(
      'SELECT 1 FROM workspace_projects WHERE owner_subject=$1 AND id=$2', [subject, projectId]);
    if (!project.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 404);
    const idempotencyKey = req.body?.idempotencyKey ?? null;
    if (idempotencyKey !== null && !validId(idempotencyKey)) {
      return blocked(res, 'INVALID_IDEMPOTENCY_KEY', 400);
    }
    if (idempotencyKey) {
      const existingKey = await database().query(
        'SELECT project_id, goal, template FROM workflow_runs WHERE owner_subject=$1 AND idempotency_key=$2',
        [subject, idempotencyKey]);
      if (existingKey.rowCount) {
        const row = existingKey.rows[0];
        if (row.project_id !== projectId ||
            row.goal !== String(goal).trim() ||
            row.template !== route.template) {
          return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409);
        }
      }
    }
    const run = await createWorkflowRun(
      subject, projectId, goal, route.template, route.input,
      req.body?.autoRun !== false, idempotencyKey);
    return res.status(201).json({
      ok: true, source: 'postgresql', routedTemplate: route.template,
      routeReason: route.reason, agentPlan: route.input.agentPlan ?? null, run, approved: false, executionAllowed: false,
    });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_GOAL_FAILED'); }
});

router.post('/agent/plan', async (req, res) => {
  try {
    const { goal, projectId } = req.body ?? {};
    const input = validObject(req.body?.input) ? req.body.input : {};
    if (typeof goal !== 'string' || !goal.trim() || goal.length > 500) {
      return blocked(res, 'INVALID_REQUEST', 400);
    }
    let planInput = input;
    if (typeof projectId === 'string' && validId(projectId)) {
      const resolvedPlan = await resolveAgentGoalInput(
        owner(req), projectId, goal, input);
      if (resolvedPlan.invalidCode) {
        return res.status(422).json({
          ok: false, source: 'postgresql',
          error: resolvedPlan.invalidCode, needsInput: true,
          missing: [{ template: 'agent', fields: ['sourceNames'] }],
          invalidNames: resolvedPlan.invalidNames ?? [],
          approved: false, executionAllowed: false,
        });
      }
      if (resolvedPlan.missingNames?.length) {
        return res.status(422).json({
          ok: false, source: 'postgresql',
          error: 'AGENT_FILE_NAME_NOT_FOUND', needsInput: true,
          missing: [{ template: 'agent', fields: ['fileName'] }],
          missingNames: resolvedPlan.missingNames,
          candidates: resolvedPlan.missingNames.map((name: string) => ({ id: '', name })),
          approved: false, executionAllowed: false,
        });
      }
      if (resolvedPlan.ambiguous?.length) {
        return res.status(422).json({
          ok: false, source: 'postgresql',
          error: 'AGENT_FILE_NAME_AMBIGUOUS', needsInput: true,
          missing: [{ template: 'agent', fields: ['fileId'] }],
          candidates: resolvedPlan.ambiguous,
          approved: false, executionAllowed: false,
        });
      }
      planInput = resolvedPlan.input;
    }
    const route = planAgentGoal(goal, { ...planInput, mode: 'agent' });
    if (!route?.template) {
      const missing = Array.isArray(route?.input?.agentMissing)
        ? route.input.agentMissing : [];
      if (missing.length) {
        return res.status(422).json({
          ok: false, source: 'postgresql', error: route?.reason ?? 'AGENT_GOAL_UNSUPPORTED',
          needsInput: true, missing,
          extracted: route?.input.agentExtracted ?? [],
          templates: route?.input.agentTemplates ?? [],
          approved: false, executionAllowed: false,
        });
      }
      return blocked(res, route?.reason ?? 'AGENT_GOAL_UNSUPPORTED', 400);
    }
    return res.json({
      ok: true, source: 'postgresql', routedTemplate: route.template,
      routeReason: route.reason, agentPlan: route.input.agentPlan ?? null,
      approved: false, executionAllowed: false,
    });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'AGENT_PLAN_FAILED'); }
});

router.get('/runs', async (req, res) => {
  try {
    const subject = owner(req);
    const projectId = typeof req.query.projectId === 'string' ? req.query.projectId : null;
    const state = typeof req.query.state === 'string' ? req.query.state : null;
    const allowedStates = ['queued', 'running', 'waiting_approval', 'succeeded', 'failed', 'cancelled'];
    if (req.query.projectId !== undefined && (!projectId || !validId(projectId))) {
      return blocked(res, 'INVALID_PROJECT_ID', 400);
    }
    if (req.query.state !== undefined && (!state || !allowedStates.includes(state))) {
      return blocked(res, 'INVALID_RUN_STATE', 400);
    }
    const limitRaw = Number(req.query.limit ?? 20);
    const limit = Number.isFinite(limitRaw) ? Math.min(50, Math.max(1, Math.floor(limitRaw))) : 20;
    const conditions = ['r.owner_subject=$1'];
    const params: unknown[] = [subject];
    if (projectId) {
      params.push(projectId);
      conditions.push('r.project_id=$' + params.length);
    }
    if (state) {
      params.push(state);
      conditions.push('r.state=$' + params.length);
    }
    params.push(limit);
    const { rows } = await database().query(
      'SELECT r.id, r.project_id, r.goal, r.template, r.state, r.error, r.created_at, r.updated_at, ' +
      'count(s.id)::int AS step_count, ' +
      "count(s.id) FILTER (WHERE s.state='succeeded')::int AS succeeded_count, " +
      "count(s.id) FILTER (WHERE s.state='failed')::int AS failed_count, " +
      "count(s.id) FILTER (WHERE s.state='waiting_approval')::int AS waiting_count " +
      'FROM workflow_runs r LEFT JOIN workflow_steps s ON s.run_id=r.id ' +
      'WHERE ' + conditions.join(' AND ') + ' GROUP BY r.id ' +
      'ORDER BY r.created_at DESC LIMIT $' + params.length,
      params);
    return res.json({ ok: true, source: 'postgresql', runs: rows.map((row) => ({
      id: row.id, projectId: row.project_id, project_id: row.project_id, goal: row.goal, template: row.template,
      state: row.state, error: row.error, createdAt: row.created_at, created_at: row.created_at, updatedAt: row.updated_at, updated_at: row.updated_at,
      steps: { total: row.step_count, succeeded: row.succeeded_count,
        failed: row.failed_count, waitingApproval: row.waiting_count },
    })), approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_RUNS_FAILED'); }
});

router.get('/runs/:runId', async (req, res) => {
  try {
    const run = await loadRun(owner(req), req.params.runId);
    if (!run) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    return res.json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_LOAD_FAILED'); }
});

router.get('/file-versions/:fileId', async (req, res) => {
  try {
    const subject = owner(req);
    const { rows } = await database().query(
      'SELECT id, project_id, file_id, content_sha256, source_tool, run_id, created_at ' +
      'FROM workspace_file_versions WHERE owner_subject=$1 AND file_id=$2 ' +
      'ORDER BY created_at DESC LIMIT 50',
      [subject, req.params.fileId]);
    return res.json({ ok: true, source: 'postgresql', versions: rows.map((row) => ({
      id: row.id, projectId: row.project_id, fileId: row.file_id,
      contentSha256: row.content_sha256, sourceTool: row.source_tool,
      runId: row.run_id, createdAt: row.created_at,
    })), approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'FILE_VERSIONS_FAILED'); }
});

router.get('/projects/:projectId/status', async (req, res) => {
  try {
    const subject = owner(req);
    const projectId = req.params.projectId;
    if (!validId(projectId)) return blocked(res, 'INVALID_PROJECT_ID', 400);
    const project = await database().query(
      'SELECT data FROM workspace_projects WHERE owner_subject=$1 AND id=$2',
      [subject, projectId]);
    if (!project.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 404);
    const files = await database().query(
      'SELECT count(*)::int AS n FROM workspace_files WHERE owner_subject=$1 AND project_id=$2',
      [subject, projectId]);
    const pending = await database().query(
      'SELECT count(*)::int AS n FROM workflow_steps s ' +
      'JOIN workflow_runs r ON r.id=s.run_id ' +
      "WHERE s.owner_subject=$1 AND r.project_id=$2 AND s.state='waiting_approval'",
      [subject, projectId]);
    const active = await database().query(
      'SELECT count(*)::int AS n FROM workflow_runs ' +
      "WHERE owner_subject=$1 AND project_id=$2 AND state IN ('queued','running','waiting_approval')",
      [subject, projectId]);
    const latest = await database().query(
      'SELECT id, goal, template, state, created_at, updated_at FROM workflow_runs ' +
      'WHERE owner_subject=$1 AND project_id=$2 ORDER BY created_at DESC LIMIT 1',
      [subject, projectId]);
    const latestRun = latest.rowCount ? {
      id: latest.rows[0].id, goal: latest.rows[0].goal, template: latest.rows[0].template,
      state: latest.rows[0].state, createdAt: latest.rows[0].created_at,
      updatedAt: latest.rows[0].updated_at,
    } : null;
    const blockers: Array<Record<string, unknown>> = [];
    if (pending.rows[0].n > 0) {
      blockers.push({ type: 'approval_required', count: pending.rows[0].n });
    }
    if (latestRun && latestRun.state === 'failed') {
      blockers.push({ type: 'latest_run_failed', runId: latestRun.id });
    }
    return res.json({ ok: true, source: 'postgresql',
      project: { id: projectId, name: project.rows[0].data.name ?? null },
      fileCount: files.rows[0].n,
      pendingApprovals: pending.rows[0].n,
      activeRuns: active.rows[0].n,
      latestRun, blockers,
      approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'PROJECT_STATUS_FAILED'); }
});

router.get('/approvals', async (req, res) => {
  try {
    const subject = owner(req);
    const { rows } = await database().query(
      'SELECT r.id AS run_id, r.project_id, r.goal, r.template, ' +
      's.step_key, s.title, s.input, s.created_at ' +
      'FROM workflow_steps s JOIN workflow_runs r ON r.id = s.run_id ' +
      "WHERE s.owner_subject=$1 AND s.state='waiting_approval' " +
      'ORDER BY s.created_at ASC LIMIT 50',
      [subject]);
    return res.json({ ok: true, source: 'postgresql', approvals: rows.map((row) => ({
      runId: row.run_id, projectId: row.project_id, goal: row.goal, template: row.template,
      stepKey: row.step_key, title: row.title, input: row.input, createdAt: row.created_at,
    })), approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_APPROVALS_FAILED'); }
});

router.get('/runs/:runId/events', async (req, res) => {
  try {
    const subject = owner(req);
    const run = await loadRun(subject, req.params.runId);
    if (!run) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    const { rows } = await database().query(
      'SELECT event_type, step_key, actor_subject, detail, created_at ' +
      'FROM workflow_events WHERE owner_subject=$1 AND run_id=$2 ORDER BY created_at ASC LIMIT 200',
      [subject, req.params.runId]);
    return res.json({ ok: true, source: 'postgresql', events: rows.map((row) => ({
      type: row.event_type, stepKey: row.step_key, actor: row.actor_subject,
      detail: row.detail, createdAt: row.created_at,
    })), approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_EVENTS_FAILED'); }
});

router.post('/runs/:runId/cancel', async (req, res) => {
  try {
    const subject = owner(req);
    const existing = await loadRun(subject, req.params.runId);
    if (!existing) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    if (['succeeded', 'failed', 'cancelled'].includes(existing.state)) {
      return blocked(res, 'WORKFLOW_RUN_NOT_CANCELLABLE', 409);
    }
    await database().query(
      'UPDATE workflow_runs SET cancel_requested=true, updated_at=now() WHERE id=$1',
      [req.params.runId]);
    await database().query(
      "UPDATE workflow_steps SET state='skipped', error='RUN_CANCELLED', updated_at=now() " +
      "WHERE run_id=$1 AND state IN ('pending','waiting_approval')",
      [req.params.runId]);
    await recordEvent(subject, req.params.runId, 'run_cancelled', null, subject);
    const run = await syncRunState(subject, req.params.runId);
    return res.json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_CANCEL_FAILED'); }
});

router.post('/runs/:runId/resume', async (req, res) => {
  try {
    const subject = owner(req);
    const existing = await loadRun(subject, req.params.runId);
    if (!existing) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    if (existing.cancelRequested || existing.state === 'cancelled') {
      return blocked(res, 'WORKFLOW_RUN_CANCELLED', 409);
    }
    // Lease-aware recovery: unexpired leases are left alone, expired
    // read-only steps reset, expired write steps fail as outcome unknown.
    await recoverExpiredSteps(subject, req.params.runId);
    await recordEvent(subject, req.params.runId, 'run_resume_requested', null, subject);
    const run = await executeRun(subject, req.params.runId);
    return res.json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_RESUME_FAILED'); }
});

router.post('/runs/:runId/steps/:stepKey/retry', async (req, res) => {
  try {
    const subject = owner(req);
    const existingRun = await loadRun(subject, req.params.runId);
    if (!existingRun) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    if (existingRun.state === 'cancelled') return blocked(res, 'WORKFLOW_RUN_CANCELLED', 409);
    const reset = await database().query(
      "UPDATE workflow_steps SET state='pending', error=NULL, lease_owner=NULL, lease_expires_at=NULL, next_retry_at=NULL, updated_at=now() WHERE run_id=$1 AND step_key=$2 AND owner_subject=$3 AND state='failed' AND (error IS NULL OR error <> 'STEP_OUTCOME_UNKNOWN_AFTER_CRASH') RETURNING id",
      [req.params.runId, req.params.stepKey, subject]);
    if (!reset.rowCount) return blocked(res, 'WORKFLOW_STEP_NOT_RETRYABLE', 409);
    await recordEvent(subject, req.params.runId, 'step_retry_requested', req.params.stepKey, subject);
    const run = await executeRun(subject, req.params.runId);
    return res.json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_RETRY_FAILED'); }
});

router.post('/runs/:runId/steps/:stepKey/decision', requireAdmin(), async (req, res) => {
  try {
    const subject = owner(req);
    const decision = req.body?.decision;
    if (decision !== 'approved' && decision !== 'rejected') {
      return blocked(res, 'INVALID_REQUEST', 400);
    }
    const runRow = await database().query(
      'SELECT owner_subject, cancel_requested, state FROM workflow_runs WHERE id=$1 AND owner_subject=$2',
      [req.params.runId, subject]);
    if (!runRow.rowCount) return blocked(res, 'WORKFLOW_RUN_NOT_FOUND', 404);
    if (runRow.rows[0].cancel_requested === true ||
        runRow.rows[0].state === 'cancelled') {
      return blocked(res, 'WORKFLOW_RUN_CANCELLED', 409);
    }
    const updated = await database().query(
      `UPDATE workflow_steps SET state=$4, approved_by=$5, decided_at=now(),
         output=$6, error=$7, updated_at=now()
       WHERE run_id=$1 AND step_key=$2 AND owner_subject=$3 AND state='waiting_approval'
       RETURNING id`,
      [req.params.runId, req.params.stepKey, subject,
       decision === 'approved' ? 'succeeded' : 'failed', subject,
       { decision, by: subject }, decision === 'approved' ? null : 'APPROVAL_REJECTED']);
    if (!updated.rowCount) return blocked(res, 'WORKFLOW_STEP_NOT_WAITING_APPROVAL', 409);
    await recordEvent(subject, routeParam(req.params.runId), 'approval_decided', routeParam(req.params.stepKey), subject,
      { decision });
    const run = decision === 'approved'
      ? await executeRun(subject, routeParam(req.params.runId))
      : await syncRunState(subject, routeParam(req.params.runId));
    return res.json({ ok: true, source: 'postgresql', run, approved: false, executionAllowed: false });
  } catch (error) { if (error instanceof Error && error.message === 'IDEMPOTENCY_KEY_REUSED') return blocked(res, 'IDEMPOTENCY_KEY_REUSED', 409); return blocked(res, 'WORKFLOW_DECISION_FAILED'); }
});

export default router;
