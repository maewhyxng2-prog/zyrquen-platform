import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import express, { type Request, type Response } from 'express';

const here = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(here, '..');
const TRAINING_ROOT = path.resolve(REPO_ROOT, 'training');
const DATASETS_ROOT = path.resolve(TRAINING_ROOT, 'datasets');
const LATEST_DIR = path.resolve(DATASETS_ROOT, 'm6.8');

export type DatasetBucket = 'verified' | 'failed' | 'unverified' | 'quarantined';

export interface NormalizedDatasetItem {
  task_id: string;
  bucket: DatasetBucket;
  milestone: string;
  origin_type: string;
  difficulty: string;
  kind: string;
  domain: string;
  task_type: string;
  source: string;
  source_id: string;
  prompt: string;
  target: string;
  tags: string[];
  is_replay_candidate: boolean;
  content_sha256: string | null;
  created_at: string | null;
  verification_status: string;
  verification_evidence: unknown;
  reason?: string | null;
}

export interface ManifestAuditResult {
  name: string;
  manifestPath: string;
  status: 'PASS' | 'INCOMPLETE_MISSING_LOGS' | 'FAILED' | 'MISSING_MANIFEST';
  total: number;
  verified: number;
  failed: number;
  missingLogs: string[];
  errors: string[];
}

const MANIFEST_ALLOWLIST: ReadonlyArray<{ name: string; relPath: string }> = [
  { name: 'm6.8', relPath: 'training/datasets/m6.8/SHA256SUMS' },
  { name: 'm6.7', relPath: 'training/datasets/m6.7/SHA256SUMS' },
  { name: 'm6.6', relPath: 'training/datasets/m6.6/SHA256SUMS' },
  { name: 'm6.5', relPath: 'training/datasets/m6.5/SHA256SUMS' },
  { name: 'm6.4', relPath: 'training/datasets/m6.4/SHA256SUMS' },
  { name: 'm6.3', relPath: 'training/datasets/m6.3/SHA256SUMS' },
  { name: 'm6.2', relPath: 'training/datasets/m6.2/SHA256SUMS' },
  { name: 'm6.1', relPath: 'training/datasets/m6.1/SHA256SUMS' },
  { name: 'm6.0', relPath: 'training/datasets/m6.0/SHA256SUMS' },
  { name: 'm5.6', relPath: 'training/datasets/m5.6/outputs/SHA256SUMS.txt' },
  { name: 'm5.5', relPath: 'training/datasets/m5.5/outputs/SHA256SUMS.txt' },
  { name: 'm5.4', relPath: 'training/datasets/m5.4/outputs/SHA256SUMS.txt' },
  { name: 'm5.3.1', relPath: 'training/datasets/m5.3.1/outputs/SHA256SUMS.txt' },
  { name: 'm5.3', relPath: 'training/datasets/m5.3/outputs/SHA256SUMS.txt' },
  { name: 'm5.2', relPath: 'training/evidence/SHA256SUMS.txt' },
];

function isInsideDir(targetPath: string, baseDir: string): boolean {
  const resolved = path.resolve(targetPath);
  const base = path.resolve(baseDir);
  return resolved === base || resolved.startsWith(base + path.sep);
}

function safeReadJson(filePath: string): Record<string, unknown> | null {
  try {
    if (!isInsideDir(filePath, TRAINING_ROOT)) return null;
    if (!fs.existsSync(filePath)) return null;
    const raw = fs.readFileSync(filePath, 'utf8');
    const parsed = JSON.parse(raw) as unknown;
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed)
      ? (parsed as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}

function getTagValue(tags: string[], prefix: string): string | null {
  for (const tag of tags) {
    if (tag.startsWith(prefix)) {
      return tag.slice(prefix.length).trim();
    }
  }
  return null;
}

export function normalizeOriginType(raw: string | null | undefined): string {
  if (!raw) return 'UNCLASSIFIED_LEGACY';
  const upper = raw.trim().toUpperCase();
  if (upper === 'SOURCE_FACT') return 'SOURCE_FACT';
  if (upper === 'DERIVED_EXAMPLE') return 'DERIVED_EXAMPLE';
  if (upper === 'SYNTHETIC_TASK') return 'SYNTHETIC_TASK';
  return upper || 'UNCLASSIFIED_LEGACY';
}

function inferMilestone(taskId: string, tags: string[]): string {
  const fromTag = getTagValue(tags, 'milestone:');
  if (fromTag) return fromTag.toLowerCase();
  const match = taskId.match(/^(m\d)(\d)_/);
  if (match) return `${match[1]}.${match[2]}`;
  if (taskId.startsWith('m5')) return 'm5.x';
  return 'm5.x';
}

function normalizeRow(raw: Record<string, unknown>, bucket: DatasetBucket): NormalizedDatasetItem {
  const tags = Array.isArray(raw.tags)
    ? raw.tags.filter((t): t is string => typeof t === 'string')
    : [];
  const taskId = typeof raw.task_id === 'string' ? raw.task_id : 'unknown';
  const originFromField = typeof raw.origin_type === 'string' ? raw.origin_type : null;
  const originFromTag = getTagValue(tags, 'origin:');
  const diffFromField = typeof raw.difficulty === 'string' ? raw.difficulty : null;
  const kindFromField = typeof raw.kind === 'string' ? raw.kind : null;
  const domainFromField = typeof raw.domain === 'string' ? raw.domain : null;
  const sourceStr =
    typeof raw.source === 'string'
      ? raw.source
      : typeof raw.source_id === 'string'
        ? raw.source_id
        : 'unspecified';
  const sourceId =
    getTagValue(tags, 'src:') ||
    (typeof raw.source_id === 'string' ? raw.source_id : sourceStr.split(' ')[0] || 'unspecified');

  return {
    task_id: taskId,
    bucket,
    milestone: inferMilestone(taskId, tags),
    origin_type: normalizeOriginType(originFromField || originFromTag),
    difficulty: (diffFromField || getTagValue(tags, 'diff:') || 'unspecified').toLowerCase(),
    kind: (kindFromField || getTagValue(tags, 'kind:') || 'unspecified').toLowerCase(),
    domain: domainFromField || getTagValue(tags, 'domain:') || getTagValue(tags, 'cat:') || 'general',
    task_type: typeof raw.task_type === 'string' ? raw.task_type : 'unspecified',
    source: sourceStr,
    source_id: sourceId,
    prompt: typeof raw.prompt === 'string'
      ? raw.prompt
      : typeof raw.problem === 'string'
        ? raw.problem
        : '',
    target: typeof raw.target === 'string' ? raw.target : '',
    tags,
    is_replay_candidate: raw.is_replay_candidate === true,
    content_sha256: typeof raw.content_sha256 === 'string' ? raw.content_sha256 : null,
    created_at: typeof raw.created_at === 'string' ? raw.created_at : null,
    verification_status:
      typeof raw.verification_status === 'string'
        ? raw.verification_status
        : bucket.toUpperCase(),
    verification_evidence: raw.verification_evidence ?? null,
    reason: typeof raw.reason === 'string' ? raw.reason : null,
  };
}

function readJsonlBucket(fileName: string, bucket: DatasetBucket): NormalizedDatasetItem[] {
  const fullPath = path.resolve(LATEST_DIR, fileName);
  if (!isInsideDir(fullPath, LATEST_DIR) || !fs.existsSync(fullPath)) return [];
  const raw = fs.readFileSync(fullPath, 'utf8');
  const items: NormalizedDatasetItem[] = [];
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    try {
      const parsed = JSON.parse(trimmed) as unknown;
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
        items.push(normalizeRow(parsed as Record<string, unknown>, bucket));
      }
    } catch {
      // Skip malformed line safely without failing the whole read-only view.
    }
  }
  return items;
}

function incrementCount(map: Record<string, number>, key: string) {
  map[key] = (map[key] ?? 0) + 1;
}

function sha256File(filePath: string): string {
  const hash = createHash('sha256');
  hash.update(fs.readFileSync(filePath));
  return hash.digest('hex');
}

export function verifyManifestsReadOnly(): ManifestAuditResult[] {
  return MANIFEST_ALLOWLIST.map(({ name, relPath }) => {
    const manifestAbs = path.resolve(REPO_ROOT, relPath);
    if (!isInsideDir(manifestAbs, TRAINING_ROOT) || !fs.existsSync(manifestAbs)) {
      return {
        name,
        manifestPath: relPath,
        status: 'MISSING_MANIFEST',
        total: 0,
        verified: 0,
        failed: 0,
        missingLogs: [],
        errors: [`MANIFEST_NOT_FOUND:${relPath}`],
      };
    }
    const manifestDir = path.dirname(manifestAbs);
    const lines = fs.readFileSync(manifestAbs, 'utf8').split(/\r?\n/);
    let total = 0;
    let verified = 0;
    let failed = 0;
    const missingLogs: string[] = [];
    const errors: string[] = [];

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line || line.startsWith('#')) continue;
      const match = line.match(/^([a-fA-F0-9]{64})\s+\*?(.+)$/);
      if (!match) continue;
      total += 1;
      const expected = match[1].toLowerCase();
      const targetRel = match[2].trim();
      // Check path resolution against both manifestDir and repo root, strictly confined to TRAINING_ROOT.
      const candidateA = path.resolve(manifestDir, targetRel);
      const candidateB = path.resolve(REPO_ROOT, targetRel);
      let resolvedTarget: string | null = null;
      if (isInsideDir(candidateA, TRAINING_ROOT) && fs.existsSync(candidateA)) {
        resolvedTarget = candidateA;
      } else if (isInsideDir(candidateB, TRAINING_ROOT) && fs.existsSync(candidateB)) {
        resolvedTarget = candidateB;
      }

      if (!resolvedTarget) {
        failed += 1;
        if (targetRel.endsWith('.log')) {
          missingLogs.push(targetRel);
        } else {
          errors.push(`MISSING:${targetRel}`);
        }
        continue;
      }
      try {
        const actual = sha256File(resolvedTarget);
        if (actual === expected) {
          verified += 1;
        } else {
          failed += 1;
          errors.push(`MISMATCH:${targetRel}`);
        }
      } catch {
        failed += 1;
        errors.push(`UNREADABLE:${targetRel}`);
      }
    }

    let status: ManifestAuditResult['status'] = 'PASS';
    if (failed > 0) {
      status = errors.length === 0 && missingLogs.length > 0 ? 'INCOMPLETE_MISSING_LOGS' : 'FAILED';
    }
    return { name, manifestPath: relPath, status, total, verified, failed, missingLogs, errors };
  });
}

interface DatasetCache {
  loadedAt: number;
  itemsByBucket: Record<DatasetBucket, NormalizedDatasetItem[]>;
  itemsById: Map<string, NormalizedDatasetItem>;
  latestManifest: Record<string, unknown> | null;
  splitReport: Record<string, unknown> | null;
  readiness: Record<string, unknown> | null;
  dedupReport: Record<string, unknown> | null;
  replayAudit: Record<string, unknown> | null;
  licensingAudit: Record<string, unknown> | null;
  audit: ManifestAuditResult[];
}

let cachedData: DatasetCache | null = null;
const CACHE_TTL_MS = 60_000;

function loadCache(force = false): DatasetCache {
  if (!force && cachedData && Date.now() - cachedData.loadedAt < CACHE_TTL_MS) {
    return cachedData;
  }
  const itemsByBucket: Record<DatasetBucket, NormalizedDatasetItem[]> = {
    verified: readJsonlBucket('cumulative_verified.jsonl', 'verified'),
    failed: readJsonlBucket('cumulative_failed.jsonl', 'failed'),
    unverified: readJsonlBucket('cumulative_unverified.jsonl', 'unverified'),
    quarantined: readJsonlBucket('cumulative_quarantined.jsonl', 'quarantined'),
  };
  const itemsById = new Map<string, NormalizedDatasetItem>();
  for (const bucket of ['verified', 'failed', 'unverified', 'quarantined'] as const) {
    for (const item of itemsByBucket[bucket]) {
      if (!itemsById.has(item.task_id)) {
        itemsById.set(item.task_id, item);
      }
    }
  }
  cachedData = {
    loadedAt: Date.now(),
    itemsByBucket,
    itemsById,
    latestManifest: safeReadJson(path.resolve(LATEST_DIR, 'manifest.json')),
    splitReport: safeReadJson(path.resolve(LATEST_DIR, 'split_integrity_report.json')),
    readiness: safeReadJson(path.resolve(LATEST_DIR, 'TRAINING-READINESS.json')),
    dedupReport: safeReadJson(path.resolve(LATEST_DIR, 'dedup_report.json')),
    replayAudit: safeReadJson(path.resolve(LATEST_DIR, 'replay_audit.json')),
    licensingAudit: safeReadJson(path.resolve(LATEST_DIR, 'licensing_audit.json')),
    audit: verifyManifestsReadOnly(),
  };
  return cachedData;
}

export function buildDatasetSummary(forceAudit = false) {
  const cache = loadCache(forceAudit);
  const verified = cache.itemsByBucket.verified;
  const byMilestone: Record<string, number> = {};
  const byOrigin: Record<string, number> = {};
  const byDifficulty: Record<string, number> = {};
  const byKind: Record<string, number> = {};
  const byTaskType: Record<string, number> = {};
  const byDomain: Record<string, number> = {};
  let promptBytes = 0;
  let targetBytes = 0;
  let replayFlaggedCount = 0;

  for (const item of verified) {
    incrementCount(byMilestone, item.milestone);
    incrementCount(byOrigin, item.origin_type);
    incrementCount(byDifficulty, item.difficulty);
    incrementCount(byKind, item.kind);
    incrementCount(byTaskType, item.task_type);
    incrementCount(byDomain, item.domain);
    promptBytes += Buffer.byteLength(item.prompt, 'utf8');
    targetBytes += Buffer.byteLength(item.target, 'utf8');
    if (item.is_replay_candidate) replayFlaggedCount += 1;
  }

  const auditPassCount = cache.audit.filter((m) => m.status === 'PASS').length;
  const auditMissingLogCount = cache.audit.filter((m) => m.status === 'INCOMPLETE_MISSING_LOGS').length;
  const auditFailCount = cache.audit.filter((m) => m.status === 'FAILED' || m.status === 'MISSING_MANIFEST').length;

  return {
    ok: true,
    readOnly: true,
    milestone: typeof cache.latestManifest?.milestone === 'string' ? cache.latestManifest.milestone : 'M6.8',
    nextMilestone: typeof cache.latestManifest?.next_milestone === 'string' ? cache.latestManifest.next_milestone : 'M6.9',
    manifestId: typeof cache.latestManifest?.manifest_id === 'string' ? cache.latestManifest.manifest_id : null,
    updatedAt: typeof cache.latestManifest?.timestamp === 'string' ? cache.latestManifest.timestamp : null,
    modelTraining: typeof cache.readiness?.model_training === 'string' ? cache.readiness.model_training : 'NOT RUN',
    trainingReadiness: typeof cache.readiness?.training_readiness === 'string' ? cache.readiness.training_readiness : 'BLOCKED',
    overwritesAnyBaseline: cache.latestManifest?.overwrites_any_baseline === true,
    targetCeiling: cache.latestManifest?.target_ceiling ?? null,
    buckets: {
      verified: verified.length,
      failed: cache.itemsByBucket.failed.length,
      unverified: cache.itemsByBucket.unverified.length,
      quarantined: cache.itemsByBucket.quarantined.length,
    },
    sizeStats: {
      promptBytes,
      targetBytes,
      totalBytes: promptBytes + targetBytes,
      replayFlaggedCount,
      replayCuratedCount:
        typeof cache.replayAudit?.replay_curated_count === 'number'
          ? cache.replayAudit.replay_curated_count
          : typeof cache.replayAudit?.selected_count === 'number'
            ? cache.replayAudit.selected_count
            : null,
    },
    breakdown: {
      milestone: byMilestone,
      originType: byOrigin,
      difficulty: byDifficulty,
      kind: byKind,
      taskType: byTaskType,
      domain: byDomain,
    },
    splitIntegrity: cache.splitReport,
    dedupReport: cache.dedupReport,
    licensingAudit: cache.licensingAudit,
    replayAudit: cache.replayAudit,
    checksumSummary: {
      totalManifests: cache.audit.length,
      passed: auditPassCount,
      incompleteMissingLogs: auditMissingLogCount,
      failed: auditFailCount,
    },
    manifests: cache.audit,
  };
}

export function queryDatasetItems(params: {
  bucket?: string;
  q?: string;
  milestone?: string;
  origin?: string;
  difficulty?: string;
  kind?: string;
  taskType?: string;
  domain?: string;
  replayOnly?: boolean;
  page?: number;
  limit?: number;
}) {
  const cache = loadCache(false);
  const bucketKey: DatasetBucket =
    params.bucket === 'failed' || params.bucket === 'unverified' || params.bucket === 'quarantined'
      ? params.bucket
      : 'verified';
  const source = cache.itemsByBucket[bucketKey];
  const q = (params.q ?? '').trim().toLowerCase();
  const milestone = (params.milestone ?? '').trim().toLowerCase();
  const origin = (params.origin ?? '').trim().toUpperCase();
  const difficulty = (params.difficulty ?? '').trim().toLowerCase();
  const kind = (params.kind ?? '').trim().toLowerCase();
  const taskType = (params.taskType ?? '').trim().toLowerCase();
  const domain = (params.domain ?? '').trim().toLowerCase();

  const filtered = source.filter((item) => {
    if (milestone && milestone !== 'all' && item.milestone.toLowerCase() !== milestone) return false;
    if (origin && origin !== 'ALL' && item.origin_type.toUpperCase() !== origin) return false;
    if (difficulty && difficulty !== 'all' && item.difficulty.toLowerCase() !== difficulty) return false;
    if (kind && kind !== 'all' && item.kind.toLowerCase() !== kind) return false;
    if (taskType && taskType !== 'all' && item.task_type.toLowerCase() !== taskType) return false;
    if (domain && domain !== 'all' && item.domain.toLowerCase() !== domain) return false;
    if (params.replayOnly && !item.is_replay_candidate) return false;
    if (q) {
      const hay = `${item.task_id} ${item.domain} ${item.source} ${item.prompt} ${item.target} ${item.tags.join(' ')}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const limit = Math.min(Math.max(Math.floor(params.limit ?? 25) || 25, 1), 100);
  const total = filtered.length;
  const totalPages = Math.max(Math.ceil(total / limit), 1);
  const page = Math.min(Math.max(Math.floor(params.page ?? 1) || 1, 1), totalPages);
  const start = (page - 1) * limit;
  const items = filtered.slice(start, start + limit).map((item) => ({
    task_id: item.task_id,
    bucket: item.bucket,
    milestone: item.milestone,
    origin_type: item.origin_type,
    difficulty: item.difficulty,
    kind: item.kind,
    domain: item.domain,
    task_type: item.task_type,
    source_id: item.source_id,
    prompt_preview: item.prompt.length > 180 ? `${item.prompt.slice(0, 180)}…` : item.prompt,
    target_preview: item.target.length > 120 ? `${item.target.slice(0, 120)}…` : item.target,
    is_replay_candidate: item.is_replay_candidate,
    content_sha256: item.content_sha256,
    created_at: item.created_at,
    verification_status: item.verification_status,
    reason: item.reason ?? null,
  }));

  const milestones = Array.from(new Set(source.map((i) => i.milestone))).sort();
  const origins = Array.from(new Set(source.map((i) => i.origin_type))).sort();
  const difficulties = Array.from(new Set(source.map((i) => i.difficulty))).sort();
  const kinds = Array.from(new Set(source.map((i) => i.kind))).sort();
  const taskTypes = Array.from(new Set(source.map((i) => i.task_type))).sort();

  return {
    ok: true,
    readOnly: true,
    bucket: bucketKey,
    total,
    page,
    limit,
    totalPages,
    items,
    facets: { milestones, origins, difficulties, kinds, taskTypes },
  };
}

const datasetRouter = express.Router();

datasetRouter.get('/summary', (_req: Request, res: Response) => {
  try {
    return res.json(buildDatasetSummary(false));
  } catch {
    return res.status(500).json({ ok: false, code: 'DATASET_SUMMARY_FAILED' });
  }
});

datasetRouter.get('/audit', (req: Request, res: Response) => {
  try {
    const fresh = req.query.fresh === '1' || req.query.fresh === 'true';
    const cache = loadCache(fresh);
    const manifests = fresh ? verifyManifestsReadOnly() : cache.audit;
    if (fresh && cachedData) {
      cachedData.audit = manifests;
      cachedData.loadedAt = Date.now();
    }
    return res.json({
      ok: true,
      readOnly: true,
      verifiedAt: new Date().toISOString(),
      checksumSummary: {
        totalManifests: manifests.length,
        passed: manifests.filter((m) => m.status === 'PASS').length,
        incompleteMissingLogs: manifests.filter((m) => m.status === 'INCOMPLETE_MISSING_LOGS').length,
        failed: manifests.filter((m) => m.status === 'FAILED' || m.status === 'MISSING_MANIFEST').length,
      },
      manifests,
    });
  } catch {
    return res.status(500).json({ ok: false, code: 'DATASET_AUDIT_FAILED' });
  }
});

datasetRouter.get('/items', (req: Request, res: Response) => {
  try {
    const bucket = typeof req.query.bucket === 'string' ? req.query.bucket : 'verified';
    const q = typeof req.query.q === 'string' ? req.query.q.slice(0, 200) : '';
    const milestone = typeof req.query.milestone === 'string' ? req.query.milestone.slice(0, 32) : '';
    const origin = typeof req.query.origin === 'string' ? req.query.origin.slice(0, 48) : '';
    const difficulty = typeof req.query.difficulty === 'string' ? req.query.difficulty.slice(0, 32) : '';
    const kind = typeof req.query.kind === 'string' ? req.query.kind.slice(0, 48) : '';
    const taskType = typeof req.query.taskType === 'string' ? req.query.taskType.slice(0, 64) : '';
    const domain = typeof req.query.domain === 'string' ? req.query.domain.slice(0, 64) : '';
    const replayOnly = req.query.replayOnly === '1' || req.query.replayOnly === 'true';
    const pageRaw = typeof req.query.page === 'string' ? Number(req.query.page) : 1;
    const limitRaw = typeof req.query.limit === 'string' ? Number(req.query.limit) : 25;

    return res.json(
      queryDatasetItems({
        bucket,
        q,
        milestone,
        origin,
        difficulty,
        kind,
        taskType,
        domain,
        replayOnly,
        page: Number.isFinite(pageRaw) ? pageRaw : 1,
        limit: Number.isFinite(limitRaw) ? limitRaw : 25,
      }),
    );
  } catch {
    return res.status(500).json({ ok: false, code: 'DATASET_QUERY_FAILED' });
  }
});

datasetRouter.get('/items/:taskId', (req: Request, res: Response) => {
  const taskId = typeof req.params.taskId === 'string' ? req.params.taskId.trim() : '';
  if (!/^[A-Za-z0-9._:-]{1,128}$/.test(taskId)) {
    return res.status(400).json({ ok: false, code: 'INVALID_TASK_ID' });
  }
  try {
    const cache = loadCache(false);
    const item = cache.itemsById.get(taskId);
    if (!item) {
      return res.status(404).json({ ok: false, code: 'TASK_NOT_FOUND' });
    }
    return res.json({ ok: true, readOnly: true, item });
  } catch {
    return res.status(500).json({ ok: false, code: 'DATASET_ITEM_FAILED' });
  }
});

export default datasetRouter;
