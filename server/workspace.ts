import express, { type Request, type Response } from 'express';
import pg from 'pg';
import { requireAuth } from './auth.ts';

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
          max: 5,
          connectionTimeoutMillis: 15000,
          idleTimeoutMillis: 30000,
        })
      : new Pool({
          connectionString: process.env.DATABASE_URL,
          max: 5,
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

async function initializeWorkspaceSchema() {
  if (!schemaReady) {
    schemaReady = (async () => {
      if (process.env['SQL_HOST']?.trim() && process.env['SQL_USER']?.trim() && process.env['SQL_DB_NAME']?.trim()) {
        await database().query('SELECT 1 FROM workspace_projects LIMIT 0');
        return;
      }
      await database().query(`
        CREATE TABLE IF NOT EXISTS workspace_projects (
          id TEXT NOT NULL,
          owner_subject TEXT NOT NULL,
          data JSONB NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          PRIMARY KEY (owner_subject, id)
        );
        CREATE INDEX IF NOT EXISTS workspace_projects_owner_updated
          ON workspace_projects(owner_subject, updated_at DESC);
        CREATE TABLE IF NOT EXISTS workspace_files (
          id TEXT NOT NULL,
          owner_subject TEXT NOT NULL,
          project_id TEXT NOT NULL,
          data JSONB NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          PRIMARY KEY (owner_subject, id),
          FOREIGN KEY (owner_subject, project_id)
            REFERENCES workspace_projects(owner_subject, id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS workspace_files_owner_project
          ON workspace_files(owner_subject, project_id, updated_at DESC);
        CREATE TABLE IF NOT EXISTS workspace_activities (
          id TEXT NOT NULL,
          owner_subject TEXT NOT NULL,
          project_id TEXT,
          data JSONB NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          PRIMARY KEY (owner_subject, id)
        );
        CREATE INDEX IF NOT EXISTS workspace_activities_owner_created
          ON workspace_activities(owner_subject, created_at DESC);
        CREATE TABLE IF NOT EXISTS workspace_resources (
          id TEXT NOT NULL,
          owner_subject TEXT NOT NULL,
          data JSONB NOT NULL,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          PRIMARY KEY (owner_subject, id)
        );
        CREATE INDEX IF NOT EXISTS workspace_resources_owner_updated
          ON workspace_resources(owner_subject, updated_at DESC);
        CREATE TABLE IF NOT EXISTS workspace_preferences (
          owner_subject TEXT PRIMARY KEY,
          data JSONB NOT NULL,
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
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
function blocked(res: Response, code: string, message: string, status = 503) {
  return res.status(status).json({ ok: false, state: 'BLOCKED', code, message, approved: false, executionAllowed: false });
}

router.use(requireAuth());
router.use(async (_req, res, next) => {
  try { await initializeWorkspaceSchema(); next(); }
  catch { blocked(res, 'PERSISTENCE_UNAVAILABLE', 'ฐานข้อมูล Workspace ยังไม่พร้อมใช้งาน'); }
});

router.get('/snapshot', async (req, res) => {
  try {
    const subject = owner(req);
    const [projects, files, activities, resources, preferences] = await Promise.all([
      database().query('SELECT data FROM workspace_projects WHERE owner_subject=$1 ORDER BY updated_at DESC', [subject]),
      database().query('SELECT data FROM workspace_files WHERE owner_subject=$1 ORDER BY updated_at DESC', [subject]),
      database().query('SELECT data FROM workspace_activities WHERE owner_subject=$1 ORDER BY created_at DESC LIMIT 200', [subject]),
      database().query('SELECT data FROM workspace_resources WHERE owner_subject=$1 ORDER BY updated_at DESC', [subject]),
      database().query('SELECT data FROM workspace_preferences WHERE owner_subject=$1', [subject]),
    ]);
    return res.json({
      ok: true,
      source: 'postgresql',
      projects: projects.rows.map((row) => row.data),
      files: files.rows.map((row) => row.data),
      activities: activities.rows.map((row) => row.data),
      resources: resources.rows.map((row) => row.data),
      preferences: preferences.rows[0]?.data ?? null,
      approved: false,
      executionAllowed: false,
    });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'อ่านข้อมูล Workspace ไม่สำเร็จ'); }
});

router.post('/projects', async (req, res) => {
  const subject = owner(req);
  const project = req.body?.project;
  const starterFile = req.body?.starterFile;
  const activity = req.body?.activity;
  if (!validObject(project) || !validId(project.id) || typeof project.name !== 'string' ||
      !project.name.trim() || project.name.length > 160 ||
      !['draft', 'active', 'paused', 'completed'].includes(String(project.status))) {
    return blocked(res, 'INVALID_REQUEST', 'ข้อมูลโปรเจกต์ไม่ถูกต้อง', 400);
  }
  if (starterFile !== undefined && (!validObject(starterFile) || !validId(starterFile.id) || starterFile.projectId !== project.id)) {
    return blocked(res, 'INVALID_REQUEST', 'ไฟล์เริ่มต้นไม่ถูกต้อง', 400);
  }
  const client = await database().connect();
  try {
    await client.query('BEGIN');
    await client.query('INSERT INTO workspace_projects(id,owner_subject,data) VALUES($1,$2,$3) RETURNING id', [project.id, subject, project]);
    if (starterFile) await client.query('INSERT INTO workspace_files(id,owner_subject,project_id,data) VALUES($1,$2,$3,$4)', [starterFile.id, subject, project.id, starterFile]);
    if (validObject(activity) && validId(activity.id)) await client.query('INSERT INTO workspace_activities(id,owner_subject,project_id,data) VALUES($1,$2,$3,$4)', [activity.id, subject, project.id, activity]);
    await client.query('COMMIT');
    return res.status(201).json({ ok: true, project, starterFile: starterFile ?? null, source: 'postgresql', approved: false, executionAllowed: false });
  } catch (error) {
    await client.query('ROLLBACK');
    if ((error as { code?: string }).code === '23505') return blocked(res, 'PROJECT_ALREADY_EXISTS', 'รหัสโปรเจกต์นี้มีอยู่แล้ว', 409);
    return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึกโปรเจกต์ไม่สำเร็จ');
  } finally { client.release(); }
});

router.patch('/projects/:projectId', async (req, res) => {
  const subject = owner(req), id = req.params.projectId, project = req.body?.project;
  if (!validId(id) || !validObject(project) || project.id !== id ||
      typeof project.name !== 'string' || !project.name.trim() || project.name.length > 160 ||
      !['draft', 'active', 'paused', 'completed'].includes(String(project.status))) {
    return blocked(res, 'INVALID_REQUEST', 'ข้อมูลโปรเจกต์ไม่ถูกต้อง', 400);
  }
  try {
    const result = await database().query(
      'UPDATE workspace_projects SET data=$3,updated_at=now() WHERE owner_subject=$1 AND id=$2 RETURNING data',
      [subject, id, project],
    );
    if (!result.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 'ไม่พบโปรเจกต์นี้', 404);
    return res.json({ ok: true, project: result.rows[0].data, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'แก้ไขโปรเจกต์ไม่สำเร็จ'); }
});

router.delete('/projects/:projectId', async (req, res) => {
  const subject = owner(req), id = req.params.projectId;
  if (!validId(id)) return blocked(res, 'INVALID_REQUEST', 'รหัสโปรเจกต์ไม่ถูกต้อง', 400);
  try {
    const result = await database().query('DELETE FROM workspace_projects WHERE owner_subject=$1 AND id=$2 RETURNING id', [subject, id]);
    if (!result.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 'ไม่พบโปรเจกต์นี้', 404);
    return res.json({ ok: true, deleted: true, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'ลบโปรเจกต์ไม่สำเร็จ'); }
});

router.put('/files/:fileId', async (req, res) => {
  const subject = owner(req), id = req.params.fileId, file = req.body?.file;
  if (!validId(id) || !validObject(file) || file.id !== id || !validId(file.projectId) ||
      typeof file.name !== 'string' || !file.name.trim() || file.name.length > 255 ||
      typeof file.content !== 'string' || file.content.length > 2_000_000) {
    return blocked(res, 'INVALID_REQUEST', 'ข้อมูลไฟล์ไม่ถูกต้องหรือมีขนาดเกินกำหนด', 400);
  }
  try {
    const result = await database().query(
      `INSERT INTO workspace_files(id,owner_subject,project_id,data)
       SELECT $1,$2,p.id,$4 FROM workspace_projects p WHERE p.owner_subject=$2 AND p.id=$3
       ON CONFLICT(owner_subject,id) DO UPDATE SET project_id=EXCLUDED.project_id,data=EXCLUDED.data,updated_at=now()
       RETURNING data`,
      [id, subject, file.projectId, file],
    );
    if (!result.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 'ไม่พบโปรเจกต์ปลายทาง', 404);
    return res.json({ ok: true, file: result.rows[0].data, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึกไฟล์ Workspace ไม่สำเร็จ'); }
});

router.delete('/files/:fileId', async (req, res) => {
  const subject = owner(req), id = req.params.fileId;
  if (!validId(id)) return blocked(res, 'INVALID_REQUEST', 'รหัสไฟล์ไม่ถูกต้อง', 400);
  try {
    const result = await database().query('DELETE FROM workspace_files WHERE owner_subject=$1 AND id=$2 RETURNING id', [subject, id]);
    if (!result.rowCount) return blocked(res, 'FILE_NOT_FOUND', 'ไม่พบไฟล์นี้', 404);
    return res.json({ ok: true, deleted: true, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'ลบไฟล์ไม่สำเร็จ'); }
});

router.put('/resources/:resourceId', async (req, res) => {
  const subject = owner(req), id = req.params.resourceId, resource = req.body?.resource;
  if (!validId(id) || !validObject(resource) || resource.id !== id ||
      typeof resource.name !== 'string' || !resource.name.trim() || resource.name.length > 255 ||
      typeof resource.description !== 'string' || resource.description.length > 2000 ||
      typeof resource.contentPreview !== 'string' || resource.contentPreview.length > 200_000 ||
      (resource.projectId !== null && resource.projectId !== undefined && !validId(resource.projectId))) {
    return blocked(res, 'INVALID_REQUEST', 'ข้อมูลทรัพยากรไม่ถูกต้อง', 400);
  }
  try {
    if (validId(resource.projectId)) {
      const project = await database().query('SELECT 1 FROM workspace_projects WHERE owner_subject=$1 AND id=$2', [subject, resource.projectId]);
      if (!project.rowCount) return blocked(res, 'PROJECT_NOT_FOUND', 'ไม่พบโปรเจกต์ที่ผูกกับทรัพยากรนี้', 404);
    }
    const result = await database().query(
      'INSERT INTO workspace_resources(id,owner_subject,data) VALUES($1,$2,$3) ON CONFLICT(owner_subject,id) DO UPDATE SET data=EXCLUDED.data,updated_at=now() RETURNING data',
      [id, subject, resource],
    );
    return res.json({ ok: true, resource: result.rows[0].data, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึกทรัพยากรไม่สำเร็จ'); }
});

router.delete('/resources/:resourceId', async (req, res) => {
  const subject = owner(req), id = req.params.resourceId;
  if (!validId(id)) return blocked(res, 'INVALID_REQUEST', 'รหัสทรัพยากรไม่ถูกต้อง', 400);
  try {
    const result = await database().query('DELETE FROM workspace_resources WHERE owner_subject=$1 AND id=$2 RETURNING id', [subject, id]);
    if (!result.rowCount) return blocked(res, 'RESOURCE_NOT_FOUND', 'ไม่พบทรัพยากรนี้', 404);
    return res.json({ ok: true, deleted: true, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'ลบทรัพยากรไม่สำเร็จ'); }
});

router.put('/preferences', async (req, res) => {
  const subject = owner(req), preferences = req.body?.preferences;
  if (!validObject(preferences) || typeof preferences.displayName !== 'string' ||
      preferences.displayName.length > 100 || typeof preferences.roleLabel !== 'string' ||
      preferences.roleLabel.length > 100 || typeof preferences.defaultRoute !== 'string') {
    return blocked(res, 'INVALID_REQUEST', 'การตั้งค่าพื้นที่ทำงานไม่ถูกต้อง', 400);
  }
  try {
    const result = await database().query(
      'INSERT INTO workspace_preferences(owner_subject,data) VALUES($1,$2) ON CONFLICT(owner_subject) DO UPDATE SET data=EXCLUDED.data,updated_at=now() RETURNING data',
      [subject, preferences],
    );
    return res.json({ ok: true, preferences: result.rows[0].data, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึกการตั้งค่าไม่สำเร็จ'); }
});

router.post('/activities', async (req, res) => {
  const subject = owner(req), activity = req.body?.activity;
  if (!validObject(activity) || !validId(activity.id) || typeof activity.title !== 'string' ||
      activity.title.length > 240 || typeof activity.detail !== 'string' || activity.detail.length > 2000) {
    return blocked(res, 'INVALID_REQUEST', 'ข้อมูลกิจกรรมไม่ถูกต้อง', 400);
  }
  try {
    await database().query(
      'INSERT INTO workspace_activities(id,owner_subject,project_id,data) VALUES($1,$2,$3,$4) ON CONFLICT(owner_subject,id) DO NOTHING',
      [activity.id, subject, validId(activity.projectId) ? activity.projectId : null, activity],
    );
    return res.status(201).json({ ok: true, activity, source: 'postgresql', approved: false, executionAllowed: false });
  } catch { return blocked(res, 'PERSISTENCE_UNAVAILABLE', 'บันทึกกิจกรรมไม่สำเร็จ'); }
});

export default router;
