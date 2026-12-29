export type DatasetBucket = 'verified' | 'failed' | 'unverified' | 'quarantined';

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

export interface SplitEntry {
  baseline_count?: number;
  cumulative_count?: number;
  expansion_count?: number;
  sha256?: string;
  size_bytes?: number;
}

export interface DatasetSummaryResponse {
  ok: boolean;
  readOnly: boolean;
  milestone: string;
  nextMilestone: string;
  manifestId: string | null;
  updatedAt: string | null;
  modelTraining: string;
  trainingReadiness: string;
  overwritesAnyBaseline: boolean;
  targetCeiling: number | null;
  buckets: {
    verified: number;
    failed: number;
    unverified: number;
    quarantined: number;
  };
  sizeStats: {
    promptBytes: number;
    targetBytes: number;
    totalBytes: number;
    replayFlaggedCount: number;
    replayCuratedCount: number | null;
  };
  breakdown: {
    milestone: Record<string, number>;
    originType: Record<string, number>;
    difficulty: Record<string, number>;
    kind: Record<string, number>;
    taskType: Record<string, number>;
    domain: Record<string, number>;
  };
  splitIntegrity: {
    status?: string;
    seed?: number;
    total_cumulative?: number;
    splits?: Record<string, SplitEntry>;
    semantic_leakage?: {
      train_vs_unseen_test?: {
        batch_pairs_ge_0_85?: number;
        immutable_baseline_only_pairs_ge_0_85?: number;
        batch_max_jaccard?: number;
        max_jaccard?: number;
      };
      train_vs_validation?: {
        batch_pairs_ge_0_85?: number;
        immutable_baseline_only_pairs_ge_0_85?: number;
        batch_max_jaccard?: number;
        max_jaccard?: number;
      };
    };
  } | null;
  dedupReport: Record<string, unknown> | null;
  licensingAudit: Record<string, unknown> | null;
  replayAudit: Record<string, unknown> | null;
  checksumSummary: {
    totalManifests: number;
    passed: number;
    incompleteMissingLogs: number;
    failed: number;
  };
  manifests: ManifestAuditResult[];
}

export interface DatasetItemSummary {
  task_id: string;
  bucket: DatasetBucket;
  milestone: string;
  origin_type: string;
  difficulty: string;
  kind: string;
  domain: string;
  task_type: string;
  source_id: string;
  prompt_preview: string;
  target_preview: string;
  is_replay_candidate: boolean;
  content_sha256: string | null;
  created_at: string | null;
  verification_status: string;
  reason: string | null;
}

export interface DatasetItemDetail extends Omit<DatasetItemSummary, 'prompt_preview' | 'target_preview'> {
  source: string;
  prompt: string;
  target: string;
  tags: string[];
  verification_evidence: unknown;
}

export interface DatasetItemsResponse {
  ok: boolean;
  readOnly: boolean;
  bucket: DatasetBucket;
  total: number;
  page: number;
  limit: number;
  totalPages: number;
  items: DatasetItemSummary[];
  facets: {
    milestones: string[];
    origins: string[];
    difficulties: string[];
    kinds: string[];
    taskTypes: string[];
  };
}

export interface DatasetAuditResponse {
  ok: boolean;
  readOnly: boolean;
  verifiedAt: string;
  checksumSummary: {
    totalManifests: number;
    passed: number;
    incompleteMissingLogs: number;
    failed: number;
  };
  manifests: ManifestAuditResult[];
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!res.ok) {
    throw new Error(`HTTP_${res.status}`);
  }
  return (await res.json()) as T;
}

export function fetchDatasetSummary(signal?: AbortSignal): Promise<DatasetSummaryResponse> {
  return fetchJson<DatasetSummaryResponse>('/api/datasets/summary', signal);
}

export function fetchDatasetItems(
  params: {
    bucket: DatasetBucket;
    q?: string;
    milestone?: string;
    origin?: string;
    difficulty?: string;
    kind?: string;
    taskType?: string;
    replayOnly?: boolean;
    page?: number;
    limit?: number;
  },
  signal?: AbortSignal,
): Promise<DatasetItemsResponse> {
  const sp = new URLSearchParams();
  sp.set('bucket', params.bucket);
  if (params.q?.trim()) sp.set('q', params.q.trim());
  if (params.milestone && params.milestone !== 'all') sp.set('milestone', params.milestone);
  if (params.origin && params.origin !== 'ALL') sp.set('origin', params.origin);
  if (params.difficulty && params.difficulty !== 'all') sp.set('difficulty', params.difficulty);
  if (params.kind && params.kind !== 'all') sp.set('kind', params.kind);
  if (params.taskType && params.taskType !== 'all') sp.set('taskType', params.taskType);
  if (params.replayOnly) sp.set('replayOnly', '1');
  sp.set('page', String(params.page ?? 1));
  sp.set('limit', String(params.limit ?? 25));
  return fetchJson<DatasetItemsResponse>(`/api/datasets/items?${sp.toString()}`, signal);
}

export function fetchDatasetItemDetail(taskId: string, signal?: AbortSignal): Promise<{ ok: boolean; item: DatasetItemDetail }> {
  return fetchJson<{ ok: boolean; item: DatasetItemDetail }>(`/api/datasets/items/${encodeURIComponent(taskId)}`, signal);
}

export function fetchDatasetAudit(fresh = false, signal?: AbortSignal): Promise<DatasetAuditResponse> {
  return fetchJson<DatasetAuditResponse>(`/api/datasets/audit${fresh ? '?fresh=1' : ''}`, signal);
}
