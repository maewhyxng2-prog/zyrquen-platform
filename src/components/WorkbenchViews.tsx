import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Download,
  GitCompare,
  Lock,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import { runNativeCapabilityBenchmark } from '../lib/benchmark';
import type {
  AppScreen,
  CheckpointItem,
  CodeCorpusCurateResult,
  CodeModelEvaluationResult,
  CodeTrainingExperimentResult,
  ConversationSummary,
  DatasetVerifyResult,
  DeveloperOverview,
  ExperimentItem,
  IntelligenceWorkflowOverview,
  ModelVariantId,
  NativeBenchmarkEvaluation,
  SelfRepairOverviewResponse,
  User,
} from '../types';
import { MODEL_VARIANTS } from '../types';
import { WorkbenchEvidenceIntegrityCard } from './EvidenceViewerPanel';
import { Model800MStatusCard } from './Model800MStatusCard';
import { ModelRegistryModal, type ModelRegistryModalTab } from './ModelRegistryModal';
import { SelfRepairPipelinePanel } from './SelfRepairPipelinePanel';

function formatDate(iso: string | undefined | null): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-US', {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

function shortHash(hash: string | null | undefined, length = 16): string {
  if (!hash) return '—';
  if (hash.length <= length) return hash;
  return `${hash.slice(0, length)}…`;
}

function StatusText({
  status,
  ok,
}: {
  status: string;
  ok?: boolean | null;
}) {
  const norm = String(status || 'UNKNOWN').toUpperCase();
  const isOk =
    ok === true ||
    norm === 'PASS' ||
    norm === 'VERIFIED' ||
    norm === 'READY' ||
    norm === 'APPROVED' ||
    norm === 'CLEAN';
  const isBad =
    ok === false ||
    norm === 'FAIL' ||
    norm === 'BLOCKED' ||
    norm === 'REJECTED' ||
    norm.includes('LEAK');

  const tone = isOk
    ? 'text-[var(--color-success)]'
    : isBad
      ? 'text-[var(--color-danger)]'
      : 'text-[var(--color-text-secondary)]';

  return (
    <span className={`inline-flex items-center gap-1.5 font-mono text-[11px] font-medium ${tone}`}>
      {isOk ? (
        <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />
      ) : isBad ? (
        <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" />
      ) : null}
      <span>{status}</span>
    </span>
  );
}

/* ============================================================================
   1. RESEARCH HUB VIEW
   Unifies Projects, Memory & KG, Analysis, Artifacts, Tasks, Create, Drive,
   and Repository Inspect/Diff inside a calm sub-navigation bar.
   ============================================================================ */

export type ResearchSubTab =
  | 'projects'
  | 'memory'
  | 'analysis'
  | 'artifacts'
  | 'tasks'
  | 'create'
  | 'drive';

interface ResearchHubViewProps {
  activeSubTab: ResearchSubTab;
  onChangeSubTab: (tab: ResearchSubTab) => void;
  onNavigate: (screen: AppScreen) => void;
  conversations: ConversationSummary[];
  onOpenConversation: (cid: string) => void;
  children: React.ReactNode;
}

const RESEARCH_TABS: ReadonlyArray<{ id: ResearchSubTab; label: string }> = [
  { id: 'projects', label: 'Projects' },
  { id: 'memory', label: 'Memory & KG' },
  { id: 'analysis', label: 'Analysis' },
  { id: 'artifacts', label: 'Artifacts' },
  { id: 'tasks', label: 'Tasks & Activity' },
  { id: 'create', label: 'Create Artifact' },
  { id: 'drive', label: 'Google Drive' },
];

export function ResearchHubView({
  activeSubTab,
  onChangeSubTab,
  onNavigate,
  children,
}: ResearchHubViewProps) {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-5 px-4 py-6 pb-24 sm:px-6 md:pb-10">
      <header className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN · งานวิจัย
          </p>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-[var(--color-text)]">
            พื้นที่วิจัยและคลังผลงาน
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => onNavigate('inspect')}
            className="min-h-[32px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            ตรวจสอบโค้ด
          </button>
          <button
            type="button"
            onClick={() => onNavigate('diff')}
            className="min-h-[32px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            เปรียบเทียบ Diff
          </button>
          <button
            type="button"
            onClick={() => onNavigate('test')}
            className="min-h-[32px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            ทดสอบ DAG
          </button>
          <button
            type="button"
            onClick={() => onNavigate('approval')}
            className="min-h-[32px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            ศูนย์อนุมัติ
          </button>
        </div>
      </header>

      <nav
        aria-label="หมวดหมู่งานวิจัย"
        className="flex items-center gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-2"
      >
        {RESEARCH_TABS.map((tab) => {
          const active = activeSubTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChangeSubTab(tab.id)}
              className={`min-h-[34px] shrink-0 rounded-lg border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                active
                  ? 'zyrq-nav-active'
                  : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </nav>

      <div className="min-w-0">{children}</div>
    </div>
  );
}

/* ============================================================================
   2. MODELS WORKBENCH VIEW
   Structured technical architecture & checkpoint lineage without merging
   incompatible architectures (Pure V2 vs BPE Transformer vs N-Gram vs Symbolic).
   ============================================================================ */

interface ModelsWorkbenchViewProps {
  token: string;
  onNavigate: (screen: AppScreen) => void;
}

export function ModelsWorkbenchView({ token, onNavigate }: ModelsWorkbenchViewProps) {
  const [devData, setDevData] = useState<DeveloperOverview | null>(null);
  const [wfOverview, setWfOverview] = useState<IntelligenceWorkflowOverview | null>(null);
  const [srOverview, setSrOverview] = useState<SelfRepairOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});
  const [downloadingArtifact, setDownloadingArtifact] = useState<'logs' | 'manifest' | null>(null);
  const [artifactNotice, setArtifactNotice] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [registryModalOpen, setRegistryModalOpen] = useState(false);
  const [registryModalTab, setRegistryModalTab] = useState<ModelRegistryModalTab>('registry');

  const loadModels = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [devRes, wfRes, srRes] = await Promise.all([
        apiRequest<DeveloperOverview>('/api/developer/overview', { token }),
        apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', { token }).catch(() => null),
        apiRequest<SelfRepairOverviewResponse>('/api/self-repair/overview', { token }).catch(() => null),
      ]);
      setDevData(devRes);
      setWfOverview(wfRes);
      setSrOverview(srRes);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load model lineage from server');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadModels();
  }, [loadModels]);

  async function handleDownloadArtifact(kind: 'logs' | 'manifest', versionLabel: string) {
    setDownloadingArtifact(kind);
    setArtifactNotice(null);
    try {
      const headers: Record<string, string> = {};
      if (token && token !== 'cookie-session' && token !== '__cookie__') {
        headers.Authorization = `Bearer ${token}`;
      }
      const res = await fetch(
        `/api/developer/artifacts/${encodeURIComponent(versionLabel)}/download?kind=${encodeURIComponent(kind)}`,
        { method: 'GET', headers, credentials: 'include' }
      );
      if (!res.ok) {
        const payload = (await res.json().catch(() => ({}))) as { error?: string };
        throw new ApiError(payload.error || `Failed to download ${kind} (${res.status})`, res.status);
      }
      const disposition = res.headers.get('content-disposition') || '';
      const match = disposition.match(/filename="?([^";\n]+)"?/i);
      const filename =
        match?.[1] ||
        (kind === 'logs'
          ? `zyrquen-${versionLabel}-training-logs.jsonl`
          : `zyrquen-${versionLabel}-manifest.json`);
      const text = await res.text();
      const blob = new Blob([text], {
        type: kind === 'logs' ? 'application/x-ndjson;charset=utf-8' : 'application/json;charset=utf-8',
      });
      if (typeof URL !== 'undefined' && typeof URL.createObjectURL === 'function') {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      }
      setArtifactNotice({ type: 'success', text: `Downloaded ${filename}` });
    } catch (err) {
      setArtifactNotice({
        type: 'error',
        text: err instanceof ApiError ? err.message : 'Unable to download model artifact',
      });
    } finally {
      setDownloadingArtifact(null);
    }
  }

  const monitorMap = useMemo(() => {
    const map = new Map<
      string,
      SelfRepairOverviewResponse['training_monitor']['checkpoints'][number]
    >();
    for (const row of srOverview?.training_monitor?.checkpoints || []) {
      map.set(row.id, row);
      map.set(`v${row.version}`, row);
    }
    return map;
  }, [srOverview]);

  const experimentByCandidate = useMemo(() => {
    const map = new Map<string, { exp: ExperimentItem; paramCount: number | null }>();
    for (const exp of devData?.experiments || []) {
      if (!exp.candidate_ckpt_id) continue;
      let paramCount: number | null = null;
      try {
        const parsed = JSON.parse(exp.candidate_metrics_json) as { param_count?: number };
        if (typeof parsed.param_count === 'number') paramCount = parsed.param_count;
      } catch {
        // Ignore parse failures cleanly
      }
      map.set(exp.candidate_ckpt_id, { exp, paramCount });
    }
    return map;
  }, [devData]);

  const evalByVersion = useMemo(() => {
    const map = new Map<number, DeveloperOverview['evaluations']>();
    for (const ev of devData?.evaluations || []) {
      if (ev.checkpoint_version == null) continue;
      const list = map.get(ev.checkpoint_version) || [];
      list.push(ev);
      map.set(ev.checkpoint_version, list);
    }
    return map;
  }, [devData]);

  const datasetNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const ds of devData?.datasets || []) {
      map.set(ds.id, ds.name);
    }
    return map;
  }, [devData]);

  const { neuralCheckpoints, ngramCheckpoints } = useMemo(() => {
    const all = devData?.checkpoints || [];
    const q = query.trim().toLowerCase();
    const filtered = q
      ? all.filter((ck) => {
          const mon = monitorMap.get(ck.id);
          const dsName = datasetNameMap.get(ck.dataset_id) || ck.dataset_id;
          return [
            `v${ck.version}`,
            ck.id,
            dsName,
            ck.eval_status,
            mon?.weights_path || ck.weights_path || '',
            mon?.sha256 || '',
          ]
            .join(' ')
            .toLowerCase()
            .includes(q);
        })
      : all;
    return {
      neuralCheckpoints: filtered.filter((ck) => ck.ngram_order < 0),
      ngramCheckpoints: filtered.filter((ck) => ck.ngram_order >= 0),
    };
  }, [datasetNameMap, devData, monitorMap, query]);

  const v2Info = wfOverview?.native_model_status?.v2_step10056 || srOverview?.training_monitor?.native_status?.v2_step10056;
  const latestEval = (devData?.evaluations || [])[0] || null;

  function toggleRow(id: string) {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  function renderCheckpointTable(rows: CheckpointItem[], architectureLabel: string, emptyLabel: string) {
    if (rows.length === 0) {
      return (
        <p className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-4 text-xs text-[var(--color-text-muted)]">
          {emptyLabel}
        </p>
      );
    }

    return (
      <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
        <table className="w-full min-w-[680px] text-left text-xs">
          <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
            <tr>
              <th className="w-8 px-3 py-2.5"></th>
              <th className="px-3 py-2.5">Model Identity</th>
              <th className="px-3 py-2.5">Parameters</th>
              <th className="px-3 py-2.5">Checkpoint Path</th>
              <th className="px-3 py-2.5">SHA-256</th>
              <th className="px-3 py-2.5">Lineage / Metrics</th>
              <th className="px-3 py-2.5">Provenance</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--color-border)]">
            {rows.map((ck) => {
              const expanded = Boolean(expandedIds[ck.id]);
              const mon = monitorMap.get(ck.id) || monitorMap.get(`v${ck.version}`);
              const expMatch = experimentByCandidate.get(ck.id);
              const evalList = evalByVersion.get(ck.version) || [];
              const ckPath = mon?.weights_path || ck.weights_path || '—';
              const sha = mon?.sha256 || null;
              const dsName = datasetNameMap.get(ck.dataset_id) || ck.dataset_id || '—';
              const versionLabel = `v${ck.version}`;

              return (
                <React.Fragment key={ck.id}>
                  <tr className="hover:bg-[var(--color-surface-hover)]/60">
                    <td className="px-3 py-2.5">
                      <button
                        type="button"
                        aria-expanded={expanded}
                        aria-label={`Toggle details for ${versionLabel}`}
                        onClick={() => toggleRow(ck.id)}
                        className="flex h-6 w-6 items-center justify-center rounded text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                      >
                        {expanded ? (
                          <ChevronDown className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" />
                        )}
                      </button>
                    </td>
                    <td className="px-3 py-2.5">
                      <button
                        type="button"
                        onClick={() => toggleRow(ck.id)}
                        className="text-left font-medium text-[var(--color-text)] hover:underline"
                      >
                        {versionLabel} · {architectureLabel}
                      </button>
                      <p className="font-mono text-[10px] text-[var(--color-text-muted)]">{ck.id}</p>
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                      {expMatch?.paramCount ? expMatch.paramCount.toLocaleString() : '—'}
                    </td>
                    <td className="max-w-[180px] truncate px-3 py-2.5 font-mono text-[11px] text-[var(--color-text-secondary)]" title={ckPath}>
                      {ckPath}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px]">
                      {sha ? (
                        <StatusText
                          status={mon?.sha256_verified ? `${shortHash(sha, 10)} (OK)` : shortHash(sha, 10)}
                          ok={mon?.sha256_verified ? true : undefined}
                        />
                      ) : (
                        <span className="text-[var(--color-text-muted)]">—</span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                      val {Number(ck.val_loss).toFixed(3)} · ppl {Number(ck.perplexity).toFixed(2)}
                    </td>
                    <td className="px-3 py-2.5">
                      <StatusText status={ck.eval_status} />
                    </td>
                  </tr>
                  {expanded && (
                    <tr className="bg-[var(--color-surface-raised)]/50">
                      <td colSpan={7} className="px-5 py-4">
                        <div className="grid gap-4 text-xs md:grid-cols-2">
                          <dl className="divide-y divide-[var(--color-border)]/70">
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Model Identity</dt>
                              <dd className="font-mono text-[var(--color-text)]">{versionLabel} ({architectureLabel})</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Parameter Count</dt>
                              <dd className="font-mono tabular-nums text-[var(--color-text)]">
                                {expMatch?.paramCount ? expMatch.paramCount.toLocaleString() : 'Not recorded in overview'}
                              </dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Checkpoint Path</dt>
                              <dd className="break-all font-mono text-[11px] text-[var(--color-text)]">{ckPath}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">SHA-256 Digest</dt>
                              <dd className="break-all font-mono text-[11px] text-[var(--color-text)]">{sha || 'Unavailable'}</dd>
                            </div>
                          </dl>
                          <dl className="divide-y divide-[var(--color-border)]/70">
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Training Lineage (Dataset)</dt>
                              <dd className="font-mono text-[var(--color-text)]">{dsName}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Loss / Vocab</dt>
                              <dd className="font-mono tabular-nums text-[var(--color-text)]">
                                train {Number(ck.train_loss).toFixed(4)} · val {Number(ck.val_loss).toFixed(4)} · vocab {ck.vocab_size}
                              </dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Evaluation Provenance</dt>
                              <dd className="font-mono text-[var(--color-text)]">
                                {evalList.length > 0
                                  ? `${evalList[0].suite_name} (${evalList[0].overall_status})`
                                  : ck.eval_status}
                              </dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1.5">
                              <dt className="text-[var(--color-text-muted)]">Created</dt>
                              <dd className="font-mono text-[11px] text-[var(--color-text-secondary)]">{formatDate(ck.created_at)}</dd>
                            </div>
                          </dl>
                        </div>
                        <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-[var(--color-border)]/70 pt-3">
                          <button
                            type="button"
                            disabled={downloadingArtifact !== null}
                            onClick={() => void handleDownloadArtifact('logs', versionLabel)}
                            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                          >
                            <Download className="h-3 w-3" aria-hidden="true" />
                            <span>Raw Training Logs</span>
                          </button>
                          <button
                            type="button"
                            disabled={downloadingArtifact !== null}
                            onClick={() => void handleDownloadArtifact('manifest', versionLabel)}
                            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                          >
                            <Download className="h-3 w-3" aria-hidden="true" />
                            <span>Manifest JSON</span>
                          </button>
                          <button
                            type="button"
                            onClick={() => onNavigate('evaluation')}
                            className="inline-flex min-h-[30px] items-center rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                          >
                            View Evaluations
                          </button>
                        </div>
                      </td>
                    </tr>
                  )}
                </React.Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 pb-24 sm:px-6 md:pb-10">
      <header className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN · โมเดล
          </p>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-[var(--color-text)]">
            สถาปัตยกรรมโมเดลและลำดับ Checkpoint
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setRegistryModalTab('compare');
              setRegistryModalOpen(true);
            }}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]"
          >
            <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
            <span>เปรียบเทียบเวอร์ชัน</span>
          </button>
          <button
            type="button"
            disabled={loading}
            onClick={() => void loadModels()}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>รีเฟรช</span>
          </button>
        </div>
      </header>

      <Model800MStatusCard token={token} />

      <WorkbenchEvidenceIntegrityCard
        token={token}
        contextLabel="Models"
        onNavigate={onNavigate}
      />

      <div className="relative">
        <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="ค้นหา Checkpoint ตามเวอร์ชัน, SHA-256, พาธ หรือชุดข้อมูล..."
          aria-label="กรองรายการ Checkpoint"
          className="h-9 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] pr-3 pl-9 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
        />
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]">
          {error}
        </div>
      )}

      {artifactNotice && (
        <div role="status" className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs text-[var(--color-text)]">
          {artifactNotice.text}
        </div>
      )}

      {loading && !devData ? (
        <p className="text-xs text-[var(--color-text-muted)]">กำลังโหลดข้อมูลลำดับโมเดล…</p>
      ) : (
        <div className="space-y-7">
          {/* Architecture 1: Pure V2 */}
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">
                1. Pure V2 Native Transformer ({v2Info?.model_class || 'PureNativeTransformerLMV2'})
              </h2>
              <span className="font-mono text-[11px] text-[var(--color-text-muted)]">
                Isolated Pure-Python / V2 Checkpoint Family
              </span>
            </div>
            <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
              <dl className="divide-y divide-[var(--color-border)]/70">
                <div className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Model / Trainer</dt>
                  <dd className="font-mono text-[var(--color-text)]">
                    {v2Info?.model_class || 'PureNativeTransformerLMV2'} / {v2Info?.trainer_class || 'PureContinualTrainerV2'}
                  </dd>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Parameter Count / Step</dt>
                  <dd className="font-mono tabular-nums text-[var(--color-text)]">
                    {v2Info?.param_count ? v2Info.param_count.toLocaleString() : '—'}
                    {v2Info?.step !== undefined ? ` · step ${v2Info.step}` : ''}
                  </dd>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Checkpoint Path</dt>
                  <dd className="break-all font-mono text-[11px] text-[var(--color-text-secondary)]">
                    {v2Info?.checkpoint_path || 'No Pure V2 checkpoint mounted'}
                  </dd>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">SHA-256 Verification</dt>
                  <dd className="break-all font-mono text-[11px] text-[var(--color-text)]">
                    {v2Info?.sha256 ? (
                      <StatusText
                        status={`${v2Info.sha256} (${v2Info.sha256_verified ? 'VERIFIED' : 'UNVERIFIED'})`}
                        ok={Boolean(v2Info.sha256_verified)}
                      />
                    ) : (
                      <StatusText status={v2Info?.checkpoint_present ? 'UNVERIFIED' : 'NOT PRESENT'} ok={false} />
                    )}
                  </dd>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Runtime &amp; Governance</dt>
                  <dd className="font-mono text-[11px] text-[var(--color-text-secondary)]">
                    CUDA={String(Boolean(v2Info?.cuda_available))} · Tier2={String(Boolean(v2Info?.tier2_secret_configured))}
                  </dd>
                </div>
              </dl>
            </div>
          </section>

          {/* Architecture 2: Native Neural Transformer (BPE) */}
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">
                2. Native Neural Transformer (NativeTransformerLM · BPE)
              </h2>
              <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                {neuralCheckpoints.length} checkpoint(s)
              </span>
            </div>
            {renderCheckpointTable(
              neuralCheckpoints,
              'NativeTransformerLM (BPE)',
              'No NativeTransformerLM (BPE) checkpoints registered.'
            )}
          </section>

          {/* Architecture 3: Statistical N-Gram */}
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">
                3. Statistical N-Gram Language Models
              </h2>
              <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                {ngramCheckpoints.length} checkpoint(s)
              </span>
            </div>
            {renderCheckpointTable(
              ngramCheckpoints,
              'Statistical N-Gram',
              'No N-Gram checkpoints registered.'
            )}
          </section>

          {/* Architecture 4: Symbolic & Deterministic Cores */}
          <section className="space-y-2.5">
            <div className="flex items-baseline justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">
                4. Deterministic &amp; Symbolic Reasoning Cores
              </h2>
              <span className="font-mono text-[11px] text-[var(--color-text-muted)]">
                Separate from neural checkpoint weights
              </span>
            </div>
            <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
              <table className="w-full min-w-[540px] text-left text-xs">
                <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
                  <tr>
                    <th className="px-3 py-2.5">Core Identity</th>
                    <th className="px-3 py-2.5">Architecture Class</th>
                    <th className="px-3 py-2.5">Weight Storage</th>
                    <th className="px-3 py-2.5">Evaluation Provenance</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--color-border)]">
                  {MODEL_VARIANTS.filter((m) => m.id !== 'zyrquen-neural-v1' && m.id !== 'zyrquen-ngram-ckpt').map((m) => (
                    <tr key={m.id}>
                      <td className="px-3 py-2.5 font-medium text-[var(--color-text)]">
                        {m.label}
                        <span className="ml-2 font-mono text-[10px] text-[var(--color-text-muted)]">{m.id}</span>
                      </td>
                      <td className="px-3 py-2.5 text-[var(--color-text-secondary)]">{m.description}</td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-[var(--color-text-muted)]">
                        Symbolic / Deterministic (No neural weight file)
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-[var(--color-text-secondary)]">
                        {latestEval ? `${latestEval.suite_name}: ${latestEval.overall_status}` : 'Unverified / No suite run'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      <ModelRegistryModal
        open={registryModalOpen}
        initialTab={registryModalTab}
        checkpoints={devData?.checkpoints || []}
        evaluations={devData?.evaluations || []}
        experiments={devData?.experiments || []}
        datasets={devData?.datasets || []}
        downloadingArtifact={downloadingArtifact}
        artifactNotice={artifactNotice}
        onDownloadArtifact={handleDownloadArtifact}
        onClose={() => setRegistryModalOpen(false)}
      />
    </div>
  );
}

/* ============================================================================
   3. DATASETS WORKBENCH VIEW
   Searchable, filterable dataset registry with real SHA-256 verification and
   audit-logged ingestion.
   ============================================================================ */

interface DatasetsWorkbenchViewProps {
  token: string;
  onNavigate: (screen: AppScreen) => void;
}

export function DatasetsWorkbenchView({ token, onNavigate }: DatasetsWorkbenchViewProps) {
  const [devData, setDevData] = useState<DeveloperOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [leakageFilter, setLeakageFilter] = useState<'ALL' | 'CLEAN' | 'LEAKAGE'>('ALL');
  const [verifyMap, setVerifyMap] = useState<Record<string, DatasetVerifyResult>>({});
  const [verifyingId, setVerifyingId] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  const [showIngest, setShowIngest] = useState(false);
  const [dsName, setDsName] = useState('');
  const [dsProvenance, setDsProvenance] = useState('developer_manual_corpus');
  const [dsFormat, setDsFormat] = useState<'auto' | 'text' | 'jsonl' | 'json' | 'csv'>('auto');
  const [dsContent, setDsContent] = useState('');
  const [dsNotice, setDsNotice] = useState<string | null>(null);
  const [curatingCode, setCuratingCode] = useState(false);

  const loadDatasets = useCallback(async (showSpinner = true) => {
    if (showSpinner) {
      setLoading(true);
      setError(null);
    }
    try {
      const res = await apiRequest<DeveloperOverview>('/api/developer/overview', { token });
      setDevData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load datasets');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadDatasets(false);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadDatasets]);

  async function handleVerifyChecksum(datasetId: string) {
    setVerifyingId(datasetId);
    setError(null);
    try {
      const res = await apiRequest<DatasetVerifyResult>(`/api/developer/datasets/${datasetId}/verify`, {
        token,
      });
      setVerifyMap((prev) => ({ ...prev, [datasetId]: res }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Checksum verification failed');
    } finally {
      setVerifyingId(null);
    }
  }

  async function handleIngest(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setDsNotice(null);
    try {
      const res = await apiRequest<{
        dataset: { name: string; total_records: number; train_count: number; val_count: number; test_count: number };
      }>('/api/developer/datasets', {
        method: 'POST',
        token,
        body: {
          name: dsName.trim(),
          content: dsContent,
          provenance: dsProvenance.trim() || 'developer_manual_corpus',
          format: dsFormat,
        },
      });
      setDsNotice(
        `Ingested ${res.dataset.name}: ${res.dataset.total_records} records (Train ${res.dataset.train_count} / Val ${res.dataset.val_count} / Test ${res.dataset.test_count})`
      );
      setDsName('');
      setDsContent('');
      setShowIngest(false);
      await loadDatasets();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Dataset ingestion failed');
    }
  }

  async function handleCurateCodeCorpus() {
    setCuratingCode(true);
    setError(null);
    setDsNotice(null);
    try {
      const res = await apiRequest<CodeCorpusCurateResult>('/api/developer/code-training/curate', {
        method: 'POST',
        token,
        body: { name: 'code-problem-solving-corpus' },
      });
      const verified = res.code_verification?.verified_tasks ?? 0;
      const total = res.code_verification?.total_tasks ?? 0;
      setDsNotice(
        `Curated AST & Sandbox corpus "${res.dataset?.name || 'code-problem-solving-corpus'}" (${verified}/${total} verified tasks)`
      );
      await loadDatasets();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to curate code corpus');
    } finally {
      setCuratingCode(false);
    }
  }

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (devData?.datasets || []).filter((ds) => {
      if (leakageFilter === 'CLEAN' && ds.leakage_detected) return false;
      if (leakageFilter === 'LEAKAGE' && !ds.leakage_detected) return false;
      if (!q) return true;
      return [
        ds.name,
        ds.id,
        ds.manifest_hash,
        ds.content_sha256 || '',
        ds.provenance || '',
        ds.source_format || '',
      ]
        .join(' ')
        .toLowerCase()
        .includes(q);
    });
  }, [devData, leakageFilter, search]);

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 pb-24 sm:px-6 md:pb-10">
      <header className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN · ชุดข้อมูล
          </p>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-[var(--color-text)]">
            ทะเบียนชุดข้อมูลและการตรวจ Data Leakage
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={curatingCode}
            onClick={() => void handleCurateCodeCorpus()}
            className="min-h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-50"
          >
            {curatingCode ? 'กำลังจัดเตรียม…' : 'จัดเตรียมคลังโค้ด AST'}
          </button>
          <button
            type="button"
            onClick={() => setShowIngest((v) => !v)}
            className="min-h-[34px] rounded-lg bg-[var(--color-primary)] px-3 text-xs font-medium text-white hover:bg-[var(--color-primary-hover)]"
          >
            {showIngest ? 'ปิดฟอร์มนำเข้า' : 'นำเข้าชุดข้อมูล'}
          </button>
        </div>
      </header>

      <WorkbenchEvidenceIntegrityCard
        token={token}
        contextLabel="Datasets"
        onNavigate={onNavigate}
      />

      {error && (
        <div role="alert" className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]">
          {error}
        </div>
      )}
      {dsNotice && (
        <div role="status" className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs text-[var(--color-text)]">
          {dsNotice}
        </div>
      )}

      {showIngest && (
        <form
          onSubmit={handleIngest}
          className="space-y-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs"
        >
          <p className="font-semibold text-[var(--color-text)]">นำเข้าและแบ่งชุดข้อมูล (Train / Val / Test)</p>
          <div className="grid gap-2.5 sm:grid-cols-3">
            <input
              type="text"
              required
              value={dsName}
              onChange={(e) => setDsName(e.target.value)}
              placeholder="ชื่อชุดข้อมูล (เช่น sympy-verified-v1)"
              className="h-9 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            />
            <input
              type="text"
              value={dsProvenance}
              onChange={(e) => setDsProvenance(e.target.value)}
              placeholder="ที่มาของข้อมูล (Provenance)"
              className="h-9 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            />
            <select
              value={dsFormat}
              onChange={(e) => setDsFormat(e.target.value as 'auto' | 'text' | 'jsonl' | 'json' | 'csv')}
              className="h-9 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            >
              <option value="auto">ตรวจรูปแบบอัตโนมัติ</option>
              <option value="text">Text</option>
              <option value="jsonl">JSONL</option>
              <option value="json">JSON</option>
              <option value="csv">CSV</option>
            </select>
          </div>
          <textarea
            rows={4}
            required
            value={dsContent}
            onChange={(e) => setDsContent(e.target.value)}
            placeholder="วางข้อมูลอย่างน้อย 5 บรรทัดหรือรายการที่ไม่ซ้ำกัน..."
            className="w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-3 font-mono text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
          />
          <button
            type="submit"
            className="min-h-[34px] rounded-lg bg-[var(--color-primary)] px-4 text-xs font-medium text-white hover:bg-[var(--color-primary-hover)]"
          >
            บันทึกและตรวจ Leakage
          </button>
        </form>
      )}

      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="ค้นหาชื่อชุดข้อมูล, SHA-256 หรือที่มา..."
            aria-label="ค้นหาชุดข้อมูล"
            className="h-9 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] pr-3 pl-9 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
          />
        </div>
        <div className="flex items-center gap-1" role="group" aria-label="ตัวกรอง Leakage">
          {(['ALL', 'CLEAN', 'LEAKAGE'] as const).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setLeakageFilter(f)}
              className={`min-h-[34px] rounded-lg border px-2.5 font-mono text-[11px] transition-colors ${
                leakageFilter === f
                  ? 'border-[var(--color-border-strong)] bg-[var(--color-surface-hover)] text-[var(--color-text)]'
                  : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-muted)] hover:text-[var(--color-text)]'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {loading && !devData ? (
        <p className="text-xs text-[var(--color-text-muted)]">Loading datasets…</p>
      ) : filtered.length === 0 ? (
        <p className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-6 text-center text-xs text-[var(--color-text-muted)]">
          No datasets matching the current filter.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
              <tr>
                <th className="px-3 py-2.5">Name</th>
                <th className="px-3 py-2.5">Format</th>
                <th className="px-3 py-2.5">Split (T / V / Test)</th>
                <th className="px-3 py-2.5">Leakage</th>
                <th className="px-3 py-2.5">Manifest SHA-256</th>
                <th className="px-3 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border)]">
              {filtered.map((ds) => {
                const verify = verifyMap[ds.id];
                const isExpanded = expandedId === ds.id;
                return (
                  <React.Fragment key={ds.id}>
                    <tr className="hover:bg-[var(--color-surface-hover)]/60">
                      <td className="px-3 py-2.5">
                        <button
                          type="button"
                          onClick={() => setExpandedId(isExpanded ? null : ds.id)}
                          className="text-left font-medium text-[var(--color-text)] hover:underline"
                        >
                          {ds.name}
                        </button>
                        <p className="font-mono text-[10px] text-[var(--color-text-muted)]">
                          {ds.provenance || ds.source_name || '—'}
                        </p>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-[var(--color-text-secondary)]">
                        {ds.source_format || 'auto'}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                        {ds.train_count} / {ds.val_count} / {ds.test_count} ({ds.total_records})
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusText
                          status={ds.leakage_detected ? 'LEAKAGE DETECTED' : 'CLEAN'}
                          ok={!ds.leakage_detected}
                        />
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] text-[var(--color-text-secondary)]">
                        {verify ? (
                          <StatusText
                            status={verify.verified ? 'SHA VERIFIED' : 'MISMATCH'}
                            ok={verify.verified}
                          />
                        ) : (
                          shortHash(ds.manifest_hash, 14)
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={verifyingId === ds.id}
                            onClick={() => void handleVerifyChecksum(ds.id)}
                            className="min-h-[28px] rounded border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2 text-[11px] text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                          >
                            {verifyingId === ds.id ? 'Checking…' : 'Verify SHA'}
                          </button>
                          <button
                            type="button"
                            onClick={() => onNavigate('training')}
                            className="min-h-[28px] rounded border border-[var(--color-border)] px-2 text-[11px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                          >
                            Training Gate
                          </button>
                        </div>
                      </td>
                    </tr>
                    {isExpanded && (
                      <tr className="bg-[var(--color-surface-raised)]/50">
                        <td colSpan={6} className="px-4 py-3 text-xs">
                          <dl className="divide-y divide-[var(--color-border)]/70 font-mono text-[11px]">
                            <div className="flex justify-between gap-2 py-1">
                              <dt className="text-[var(--color-text-muted)]">dataset_id</dt>
                              <dd className="text-[var(--color-text)]">{ds.id}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1">
                              <dt className="text-[var(--color-text-muted)]">manifest_hash</dt>
                              <dd className="break-all text-[var(--color-text)]">{ds.manifest_hash}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1">
                              <dt className="text-[var(--color-text-muted)]">content_sha256</dt>
                              <dd className="break-all text-[var(--color-text)]">{ds.content_sha256 || verify?.content_sha256 || '—'}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1">
                              <dt className="text-[var(--color-text-muted)]">license</dt>
                              <dd className="text-[var(--color-text)]">{ds.license || '—'}</dd>
                            </div>
                            <div className="flex justify-between gap-2 py-1">
                              <dt className="text-[var(--color-text-muted)]">created_at</dt>
                              <dd className="text-[var(--color-text-secondary)]">{formatDate(ds.created_at)}</dd>
                            </div>
                          </dl>
                        </td>
                      </tr>
                    )}
                  </React.Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/* ============================================================================
   4. TRAINING WORKBENCH VIEW
   Permission-gated training controls: Canonical model, Dataset selection,
   Authorization status, Training configuration, Validation configuration.
   Never bypasses approval or auto-starts training.
   ============================================================================ */

interface TrainingWorkbenchViewProps {
  token: string;
  user: User;
  onNavigate: (screen: AppScreen, settingsTab?: 'account' | 'developer' | 'admin') => void;
}

export function TrainingWorkbenchView({ token, user, onNavigate }: TrainingWorkbenchViewProps) {
  const [devData, setDevData] = useState<DeveloperOverview | null>(null);
  const [wfOverview, setWfOverview] = useState<IntelligenceWorkflowOverview | null>(null);
  const [srOverview, setSrOverview] = useState<SelfRepairOverviewResponse | null>(null);
  const [selectedDatasetId, setSelectedDatasetId] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [submittingGate, setSubmittingGate] = useState(false);
  const [runningExperiment, setRunningExperiment] = useState(false);
  const [runningCodeExperiment, setRunningCodeExperiment] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadTrainingState = useCallback(async (showSpinner = true) => {
    if (showSpinner) {
      setLoading(true);
      setError(null);
    }
    try {
      const [devRes, wfRes, srRes] = await Promise.all([
        apiRequest<DeveloperOverview>('/api/developer/overview', { token }),
        apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', { token }).catch(() => null),
        apiRequest<SelfRepairOverviewResponse>('/api/self-repair/overview', { token }).catch(() => null),
      ]);
      setDevData(devRes);
      setWfOverview(wfRes);
      setSrOverview(srRes);
      setError(null);
      const cleanList = (devRes.datasets || []).filter((d) => !d.leakage_detected);
      if (cleanList.length > 0) {
        setSelectedDatasetId((prev) =>
          prev && cleanList.some((d) => d.id === prev) ? prev : cleanList[0].id
        );
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load training configuration');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadTrainingState(false);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadTrainingState]);

  const selectedDataset = useMemo(
    () => (devData?.datasets || []).find((d) => d.id === selectedDatasetId) || null,
    [devData, selectedDatasetId]
  );

  async function handleSubmitTrainingGate() {
    if (!selectedDataset) return;
    setSubmittingGate(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await apiRequest<{ run: { id: string; status: string; summary: string } }>(
        '/api/workflows/native_training/run',
        {
          method: 'POST',
          token,
          body: { datasetId: selectedDataset.id },
        }
      );
      setStatusMessage(
        res.run.status === 'PENDING_APPROVAL'
          ? `Training request for "${selectedDataset.name}" submitted to Approval Gate (${res.run.id}). Admin Tier-2 approval required before execution.`
          : res.run.summary
      );
      await loadTrainingState();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Failed to submit training request');
    } finally {
      setSubmittingGate(false);
    }
  }

  async function handleRunGatedExperiment() {
    if (!selectedDataset) return;
    setRunningExperiment(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await apiRequest<{ improved: boolean; experiment: { approval_status: string } }>(
        '/api/developer/experiments',
        {
          method: 'POST',
          token,
          body: { datasetId: selectedDataset.id, epochs: 8 },
        }
      );
      setStatusMessage(
        `Candidate experiment logged (status: ${res.experiment.approval_status}${res.improved ? ', val_loss improved — awaiting admin promotion approval' : ''}).`
      );
      await loadTrainingState();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Experiment submission failed');
    } finally {
      setRunningExperiment(false);
    }
  }

  async function handleRunGatedCodeExperiment() {
    if (!selectedDataset) return;
    setRunningCodeExperiment(true);
    setError(null);
    setStatusMessage(null);
    try {
      const res = await apiRequest<CodeTrainingExperimentResult>(
        '/api/developer/code-training/experiment',
        {
          method: 'POST',
          token,
          body: { datasetId: selectedDataset.id, epochs: 3, seed: 42 },
        }
      );
      setStatusMessage(
        `Code sandbox experiment completed (approval_status: ${res.experiment.approval_status}). Promotion remains gated.`
      );
      await loadTrainingState();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Code experiment failed');
    } finally {
      setRunningCodeExperiment(false);
    }
  }

  const v2Info = wfOverview?.native_model_status?.v2_step10056;
  const activeCkpt = (devData?.checkpoints || [])[0] || null;
  const sec = srOverview?.security_status;
  const cleanDatasets = (devData?.datasets || []).filter((d) => !d.leakage_detected);

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 pb-24 sm:px-6 md:pb-10">
      <header className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN · การฝึกโมเดล
          </p>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-[var(--color-text)]">
            การควบคุมการฝึกโมเดลแบบต้องขออนุมัติ
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => onNavigate('approval')}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]"
          >
            <Lock className="h-3.5 w-3.5" aria-hidden="true" />
            <span>คิวอนุมัติ</span>
          </button>
          {user.role === 'admin' && (
            <button
              type="button"
              onClick={() => onNavigate('settings', 'admin')}
              className="min-h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
            >
              แท็บอนุมัติผู้ดูแลระบบ
            </button>
          )}
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]">
          {error}
        </div>
      )}
      {statusMessage && (
        <div role="status" className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2.5 text-xs text-[var(--color-text)]">
          {statusMessage}
        </div>
      )}

      {loading && !devData ? (
        <p className="text-xs text-[var(--color-text-muted)]">กำลังโหลดสถานะการกำกับดูแลการฝึก…</p>
      ) : (
        <div className="space-y-5">
          {/* 1. Canonical Model */}
          <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
              1. โมเดลหลักปัจจุบัน (Canonical Model)
            </h2>
            <dl className="mt-2 divide-y divide-[var(--color-border)]/70 text-xs">
              <div className="flex flex-wrap justify-between gap-2 py-2">
                <dt className="text-[var(--color-text-muted)]">Pure V2 Canonical</dt>
                <dd className="font-mono text-[var(--color-text)]">
                  {v2Info?.model_class || 'PureNativeTransformerLMV2'} ·{' '}
                  {v2Info?.checkpoint_path || 'ยังไม่ได้ mount'}
                </dd>
              </div>
              <div className="flex flex-wrap justify-between gap-2 py-2">
                <dt className="text-[var(--color-text-muted)]">Checkpoint ล่าสุดที่ลงทะเบียน</dt>
                <dd className="font-mono text-[var(--color-text)]">
                  {activeCkpt
                    ? `v${activeCkpt.version} (${activeCkpt.ngram_order < 0 ? 'NativeTransformerLM' : `N-Gram order ${activeCkpt.ngram_order}`}) · val_loss ${Number(activeCkpt.val_loss).toFixed(4)}`
                    : 'ไม่มี'}
                </dd>
              </div>
            </dl>
          </section>

          {/* 2. Dataset Selection */}
          <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                2. เลือกชุดข้อมูล
              </h2>
              <button
                type="button"
                onClick={() => onNavigate('datasets')}
                className="text-xs text-[var(--color-text-secondary)] underline underline-offset-2 hover:text-[var(--color-text)]"
              >
                จัดการชุดข้อมูล
              </button>
            </div>
            {cleanDatasets.length === 0 ? (
              <p className="text-xs text-[var(--color-warning)]">
                ยังไม่มีชุดข้อมูลที่ผ่านการตรวจสอบและปลอด Leakage กรุณานำเข้าและตรวจชุดข้อมูลก่อนขอฝึกโมเดล
              </p>
            ) : (
              <>
                <select
                  aria-label="เลือกชุดข้อมูลที่สะอาด"
                  value={selectedDatasetId}
                  onChange={(e) => setSelectedDatasetId(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
                >
                  {cleanDatasets.map((ds) => (
                    <option key={ds.id} value={ds.id}>
                      {ds.name} (Train {ds.train_count} / Val {ds.val_count} / Test {ds.test_count})
                    </option>
                  ))}
                </select>
                {selectedDataset && (
                  <p className="font-mono text-[11px] text-[var(--color-text-muted)]">
                    manifest={shortHash(selectedDataset.manifest_hash, 20)} · provenance={selectedDataset.provenance || '—'} · leakage=0
                  </p>
                )}
              </>
            )}
          </section>

          {/* 3. Authorization Status */}
          <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                3. Authorization Status
              </h2>
              <StatusText
                status={sec?.status || 'APPROVAL_REQUIRED'}
                ok={sec?.status === 'AUTHORIZED' || sec?.status === 'PASS'}
              />
            </div>
            <p className="mt-2 text-xs leading-5 text-[var(--color-text-secondary)]">
              Fail-Closed Governance: Web requests create a gated ticket (<code className="font-mono">PENDING_APPROVAL</code>).
              Autonomous promotion or silent weight overwrites are blocked without explicit Tier-2 Admin approval.
            </p>
            <dl className="mt-3 divide-y divide-[var(--color-border)]/70 text-xs">
              <div className="flex justify-between gap-2 py-1.5">
                <dt className="text-[var(--color-text-muted)]">Read-Only Web Governance</dt>
                <dd className="font-mono text-[var(--color-text)]">{String(sec?.read_only_web_governance ?? true)}</dd>
              </div>
              <div className="flex justify-between gap-2 py-1.5">
                <dt className="text-[var(--color-text-muted)]">Tier-2 HMAC Secret Configured</dt>
                <dd className="font-mono text-[var(--color-text)]">{String(sec?.tier2_secret_configured ?? false)}</dd>
              </div>
              <div className="flex justify-between gap-2 py-1.5">
                <dt className="text-[var(--color-text-muted)]">Admin Approved Check</dt>
                <dd><StatusText status={sec?.checks?.admin_approved ? 'APPROVED' : 'PENDING'} ok={sec?.checks?.admin_approved} /></dd>
              </div>
            </dl>
          </section>

          {/* 4 & 5: Training Config & Validation Config */}
          <div className="grid gap-4 md:grid-cols-2">
            <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                4. Training Configuration
              </h2>
              <dl className="mt-2 divide-y divide-[var(--color-border)]/70 text-xs">
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Backend</dt>
                  <dd className="font-mono text-[var(--color-text)]">{srOverview?.training_monitor?.active_backend || 'pure_python'}</dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">CUDA Probe</dt>
                  <dd className="font-mono text-[var(--color-text)]">
                    {srOverview?.training_monitor?.cuda_probe?.cuda_available
                      ? srOverview.training_monitor.cuda_probe.device_name || 'CUDA Ready'
                      : 'Unavailable / Explicit --cpu only'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Silent CPU Fallback</dt>
                  <dd className="font-mono text-[var(--color-text)]">
                    {srOverview?.training_monitor?.fallback_to_cpu_allowed ? 'ALLOWED' : 'BLOCKED'}
                  </dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Max Governance Context</dt>
                  <dd className="font-mono tabular-nums text-[var(--color-text)]">{sec?.max_context ?? 256}</dd>
                </div>
              </dl>
            </section>

            <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                5. Validation Configuration
              </h2>
              <dl className="mt-2 divide-y divide-[var(--color-border)]/70 text-xs">
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Zero Data Leakage</dt>
                  <dd><StatusText status={sec?.checks?.leakage_detected ? 'LEAKAGE' : 'ENFORCED'} ok={!sec?.checks?.leakage_detected} /></dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Manifest SHA-256 Gate</dt>
                  <dd><StatusText status={sec?.checks?.manifest_sha256_verified ? 'VERIFIED' : 'REQUIRED'} ok={sec?.checks?.manifest_sha256_verified} /></dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Unseen Test Holdout</dt>
                  <dd className="font-mono text-[var(--color-text)]">Strict Train/Val/Test Isolation</dd>
                </div>
                <div className="flex justify-between gap-2 py-1.5">
                  <dt className="text-[var(--color-text-muted)]">Catastrophic Forgetting</dt>
                  <dd className="font-mono text-[var(--color-text)]">Anchor Retention Gate</dd>
                </div>
              </dl>
            </section>
          </div>

          {/* Explicit Permission-Gated Actions */}
          <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                disabled={!selectedDataset || submittingGate}
                onClick={() => void handleSubmitTrainingGate()}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--color-primary)] px-4 text-xs font-medium text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-45"
              >
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{submittingGate ? 'กำลังส่งคำขอ…' : 'ส่งคำขอฝึกโมเดล (Approval Gate)'}</span>
              </button>
              <button
                type="button"
                disabled={!selectedDataset || runningExperiment}
                onClick={() => void handleRunGatedExperiment()}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3.5 text-xs font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-45"
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{runningExperiment ? 'กำลังรันการทดลอง…' : 'รันการทดลองภายใต้การควบคุม'}</span>
              </button>
              <button
                type="button"
                disabled={!selectedDataset || runningCodeExperiment}
                onClick={() => void handleRunGatedCodeExperiment()}
                className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3.5 text-xs font-medium text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-45"
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{runningCodeExperiment ? 'Running Code Eval…' : 'Run Gated Code Experiment'}</span>
              </button>
            </div>
          </section>

          <SelfRepairPipelinePanel token={token} userRole={user.role} initialSection="training" />
        </div>
      )}
    </div>
  );
}

/* ============================================================================
   5. EVALUATION WORKBENCH VIEW
   Structured evaluation provenance, source verification, abstention, and
   honest capability ledger tables backed strictly by backend data.
   ============================================================================ */

interface EvaluationWorkbenchViewProps {
  token: string;
}

export function EvaluationWorkbenchView({ token }: EvaluationWorkbenchViewProps) {
  const [devData, setDevData] = useState<DeveloperOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [runningBaseline, setRunningBaseline] = useState(false);
  const [runningBenchmark, setRunningBenchmark] = useState(false);
  const [evaluatingCode, setEvaluatingCode] = useState(false);
  const [benchmarkModel, setBenchmarkModel] = useState<ModelVariantId>('zyrquen-omega-v1');
  const [benchmarkEval, setBenchmarkEval] = useState<NativeBenchmarkEvaluation | null>(null);
  const [codeEval, setCodeEval] = useState<CodeModelEvaluationResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadEvaluations = useCallback(async (showSpinner = true) => {
    if (showSpinner) {
      setLoading(true);
      setError(null);
    }
    try {
      const res = await apiRequest<DeveloperOverview>('/api/developer/overview', { token });
      setDevData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load evaluation records');
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadEvaluations(false);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadEvaluations]);

  async function handleRunBaseline() {
    setRunningBaseline(true);
    setError(null);
    try {
      await apiRequest('/api/developer/evaluate', {
        method: 'POST',
        token,
        body: { suiteName: 'ZYRQUEN Scientific Benchmark v1' },
      });
      await loadEvaluations();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Baseline evaluation failed');
    } finally {
      setRunningBaseline(false);
    }
  }

  async function handleRunBenchmark() {
    setRunningBenchmark(true);
    setError(null);
    try {
      const res = await runNativeCapabilityBenchmark(token, {
        modelVersion: benchmarkModel,
        logToConsole: false,
      });
      setBenchmarkEval(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Capability benchmark failed');
    } finally {
      setRunningBenchmark(false);
    }
  }

  async function handleEvaluateCodeModel() {
    setEvaluatingCode(true);
    setError(null);
    try {
      const res = await apiRequest<CodeModelEvaluationResult>('/api/developer/code-training/evaluate', {
        method: 'POST',
        token,
        body: {},
      });
      setCodeEval(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unseen code evaluation failed');
    } finally {
      setEvaluatingCode(false);
    }
  }

  const evaluations = devData?.evaluations || [];
  const ledgerDomains = useMemo(
    () => Object.values(benchmarkEval?.report.capability_ledger?.domains || {}),
    [benchmarkEval]
  );

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-6 pb-24 sm:px-6 md:pb-10">
      <header className="flex flex-col gap-3 border-b border-[var(--color-border)] pb-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN · ประเมินผล
          </p>
          <h1 className="mt-1 text-lg font-semibold tracking-tight text-[var(--color-text)]">
            หลักฐานการประเมินและการยืนยันขีดความสามารถ
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="เลือกรุ่นโมเดลสำหรับ Benchmark"
            value={benchmarkModel}
            onChange={(e) => setBenchmarkModel(e.target.value as ModelVariantId)}
            className="h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
          >
            {MODEL_VARIANTS.map((v) => (
              <option key={v.id} value={v.id}>
                {v.shortLabel}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={runningBenchmark}
            onClick={() => void handleRunBenchmark()}
            className="min-h-[34px] rounded-lg bg-[var(--color-primary)] px-3 text-xs font-medium text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-50"
          >
            {runningBenchmark ? 'กำลังรัน Benchmark…' : 'รัน Capability Benchmark'}
          </button>
          <button
            type="button"
            disabled={runningBaseline}
            onClick={() => void handleRunBaseline()}
            className="min-h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
          >
            {runningBaseline ? 'กำลังประเมิน…' : 'รัน Baseline Suite'}
          </button>
          <button
            type="button"
            disabled={evaluatingCode}
            onClick={() => void handleEvaluateCodeModel()}
            className="min-h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-50"
          >
            {evaluatingCode ? 'กำลังประเมินโค้ด…' : 'ประเมินโค้ด (Unseen)'}
          </button>
        </div>
      </header>

      {error && (
        <div role="alert" className="rounded-lg border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]">
          {error}
        </div>
      )}

      {/* Recorded Server Evaluation Provenance Table */}
      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-[var(--color-text)]">ชุดการประเมินที่บันทึกไว้</h2>
        {loading && !devData ? (
          <p className="text-xs text-[var(--color-text-muted)]">กำลังโหลดประวัติการประเมิน…</p>
        ) : evaluations.length === 0 ? (
          <p className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-5 text-xs text-[var(--color-text-muted)]">
            ยังไม่มีชุดการประเมินที่บันทึกไว้ กรุณากดรัน Baseline Suite เพื่อสร้างตัวชี้วัดจริง
          </p>
        ) : (
          <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
                <tr>
                  <th className="px-3 py-2.5">ชุดการทดสอบ</th>
                  <th className="px-3 py-2.5">Checkpoint</th>
                  <th className="px-3 py-2.5">สถานะ</th>
                  <th className="px-3 py-2.5">Math / Knowledge / Plan</th>
                  <th className="px-3 py-2.5">Test Acc / PPL</th>
                  <th className="px-3 py-2.5">เวลาที่บันทึก</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--color-border)] font-mono text-[11px] tabular-nums">
                {evaluations.map((ev) => (
                  <tr key={ev.id}>
                    <td className="px-3 py-2.5 font-sans text-xs font-medium text-[var(--color-text)]">{ev.suite_name}</td>
                    <td className="px-3 py-2.5 text-[var(--color-text-secondary)]">
                      {ev.checkpoint_version != null ? `v${ev.checkpoint_version}` : '—'}
                    </td>
                    <td className="px-3 py-2.5">
                      <StatusText status={ev.overall_status} />
                    </td>
                    <td className="px-3 py-2.5 text-[var(--color-text-secondary)]">
                      {Math.round(ev.math_score * 100)}% / {Math.round(ev.knowledge_score * 100)}% / {Math.round(ev.planning_score * 100)}%
                    </td>
                    <td className="px-3 py-2.5 text-[var(--color-text-secondary)]">
                      {ev.test_accuracy !== null ? `${(ev.test_accuracy * 100).toFixed(1)}%` : '—'} ·{' '}
                      {ev.perplexity !== null ? ev.perplexity.toFixed(2) : '—'}
                    </td>
                    <td className="px-3 py-2.5 text-[var(--color-text-muted)]">{formatDate(ev.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Unseen Code Evaluation Result */}
      {codeEval && (
        <section className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs">
          <div className="flex items-center justify-between gap-2">
            <h2 className="font-semibold text-[var(--color-text)]">Unseen Code Benchmark Result</h2>
            <StatusText status={codeEval.status} />
          </div>
          {codeEval.status === 'NOT_RUN' ? (
            <p className="mt-2 text-[var(--color-text-secondary)]">{codeEval.reason || 'Not run.'}</p>
          ) : (
            <dl className="mt-2 divide-y divide-[var(--color-border)]/70 font-mono text-[11px]">
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Checkpoint Version</dt>
                <dd className="text-[var(--color-text)]">{codeEval.checkpoint_version ? `v${codeEval.checkpoint_version}` : '—'}</dd>
              </div>
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Unseen Loss / Perplexity</dt>
                <dd className="text-[var(--color-text)]">
                  {codeEval.unseen_test_loss?.toFixed(4) ?? '—'} / {codeEval.unseen_test_perplexity?.toFixed(2) ?? '—'}
                </dd>
              </div>
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Contrastive Bug-Fix Probe</dt>
                <dd className="text-[var(--color-text)]">
                  {codeEval.contrastive_probe
                    ? `${codeEval.contrastive_probe.passed}/${codeEval.contrastive_probe.total} (${(codeEval.contrastive_probe.accuracy * 100).toFixed(0)}%)`
                    : '—'}
                </dd>
              </div>
            </dl>
          )}
        </section>
      )}

      {/* Capability Benchmark Matrix */}
      {benchmarkEval && (
        <section className="space-y-4">
          <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-semibold text-[var(--color-text)]">
                Native Capability Benchmark ({benchmarkEval.report.environment.model_version})
              </h2>
              <StatusText
                status={benchmarkEval.integrityVerified ? 'INTEGRITY VERIFIED' : 'CHECK FAILED'}
                ok={benchmarkEval.integrityVerified}
              />
            </div>
            <dl className="mt-3 divide-y divide-[var(--color-border)]/70 font-mono text-[11px]">
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Overall Cases</dt>
                <dd className="text-[var(--color-text)]">
                  {benchmarkEval.report.summary.passed}/{benchmarkEval.report.summary.total_cases} ({(benchmarkEval.report.summary.overall_score * 100).toFixed(1)}%)
                </dd>
              </div>
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Source Verification Gate</dt>
                <dd><StatusText status={benchmarkEval.sourceVerification.status} /></dd>
              </div>
              <div className="flex justify-between py-1.5">
                <dt className="text-[var(--color-text-muted)]">Abstention / False-Positive Control</dt>
                <dd className="text-[var(--color-text)]">
                  {(benchmarkEval.abstentionAccuracy.overallAbstentionAccuracy * 100).toFixed(1)}% (FP {benchmarkEval.abstentionAccuracy.falsePositives})
                </dd>
              </div>
            </dl>
          </div>

          {ledgerDomains.length > 0 && (
            <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
              <table className="w-full min-w-[600px] text-left text-xs">
                <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
                  <tr>
                    <th className="px-3 py-2.5">Domain</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Score</th>
                    <th className="px-3 py-2.5">Criteria</th>
                    <th className="px-3 py-2.5">Disclosed Gap</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--color-border)] font-mono text-[11px]">
                  {ledgerDomains.map((dom) => (
                    <tr key={dom.domain}>
                      <td className="px-3 py-2.5 font-sans text-xs font-medium text-[var(--color-text)]">{dom.label}</td>
                      <td className="px-3 py-2.5"><StatusText status={dom.status} /></td>
                      <td className="px-3 py-2.5 tabular-nums text-[var(--color-text-secondary)]">
                        {dom.passed}/{dom.total} ({(dom.score * 100).toFixed(1)}%)
                      </td>
                      <td className="px-3 py-2.5 text-[var(--color-text-muted)]">
                        U:{dom.criteria.has_unseen_dataset ? '✓' : '✗'} E:{dom.criteria.has_e2e_probe ? '✓' : '✗'} P:{dom.criteria.has_postcondition_check ? '✓' : '✗'}
                      </td>
                      <td className="px-3 py-2.5 font-sans text-[11px] text-[var(--color-text-secondary)]">
                        {dom.disclosed_gaps[0] || '—'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {benchmarkEval.report.failures.length > 0 && (
            <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
              <p className="text-xs font-semibold text-[var(--color-text)]">
                Recorded Failures ({benchmarkEval.report.failures.length})
              </p>
              <div className="mt-2 divide-y divide-[var(--color-border)]/70">
                {benchmarkEval.report.failures.map((f) => (
                  <div key={f.id} className="py-2 text-xs">
                    <p className="font-mono text-[11px] text-[var(--color-text)]">
                      [{f.id}] ({f.failure_type || 'FAIL'}) — {f.input}
                    </p>
                    <p className="mt-0.5 font-mono text-[10px] text-[var(--color-text-muted)]">
                      expected: {f.expected} | actual: {f.actual}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
