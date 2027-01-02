import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Database,
  Lock,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  X,
} from 'lucide-react';
import {
  fetchDatasetAudit,
  fetchDatasetItemDetail,
  fetchDatasetItems,
  fetchDatasetSummary,
  type DatasetBucket,
  type DatasetItemDetail,
  type DatasetItemSummary,
  type DatasetItemsResponse,
  type DatasetSummaryResponse,
  type ManifestAuditResult,
} from '../services/datasetApi';
import { formatBytes } from '../utils/formatters';

interface DatasetExplorerViewProps {
  onNotify?: (message: string) => void;
}

type ExplorerTab = 'overview' | 'items' | 'audit';

const BUCKET_OPTIONS: ReadonlyArray<{ key: DatasetBucket; label: string }> = [
  { key: 'verified', label: 'VERIFIED' },
  { key: 'failed', label: 'FAILED' },
  { key: 'unverified', label: 'UNVERIFIED' },
  { key: 'quarantined', label: 'QUARANTINED' },
];

const ORIGIN_LABELS: Record<string, string> = {
  SOURCE_FACT: 'SOURCE_FACT (ข้อเท็จจริงจากต้นฉบับ)',
  DERIVED_EXAMPLE: 'DERIVED_EXAMPLE (ตัวอย่างสังเคราะห์จากมาตรฐาน)',
  SYNTHETIC_TASK: 'SYNTHETIC_TASK (งานตรรกะ/โค้ด)',
  UNCLASSIFIED_LEGACY: 'Legacy M5.2–M6.3',
};

const SPLIT_COLORS: Record<string, string> = {
  train: 'bg-[#7c4dff]',
  replay: 'bg-[#2563eb]',
  validation: 'bg-[#0ea5e9]',
  unseen_test: 'bg-[#10b981]',
};

const ORIGIN_COLORS: Record<string, string> = {
  SOURCE_FACT: 'bg-[#10b981]',
  DERIVED_EXAMPLE: 'bg-[#3b82f6]',
  SYNTHETIC_TASK: 'bg-[#8b5cf6]',
  UNCLASSIFIED_LEGACY: 'bg-[#475569]',
};

function DistributionBarRow({
  label,
  value,
  total,
  barColor,
}: {
  label: string;
  value: number;
  total: number;
  barColor: string;
}) {
  const pct = total > 0 ? Math.max((value / total) * 100, value > 0 ? 0.8 : 0) : 0;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-3 text-xs">
        <span className="text-[#d6dcf0] truncate">{label}</span>
        <span className="text-[#9aa7cc] tabular-nums shrink-0 font-mono">
          {value.toLocaleString('en-US')} ({total > 0 ? ((value / total) * 100).toFixed(1) : '0.0'}%)
        </span>
      </div>
      <div className="h-2 rounded-full bg-[#13192f] overflow-hidden">
        <div
          className={`h-full rounded-full ${barColor} transition-all duration-200`}
          style={{ width: `${Math.min(pct, 100)}%` }}
        />
      </div>
    </div>
  );
}

export function DatasetExplorerView({ onNotify }: DatasetExplorerViewProps) {
  const [tab, setTab] = useState<ExplorerTab>('overview');
  const [summary, setSummary] = useState<DatasetSummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  // Items explorer state
  const [bucket, setBucket] = useState<DatasetBucket>('verified');
  const [searchInput, setSearchInput] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [milestone, setMilestone] = useState('all');
  const [origin, setOrigin] = useState('ALL');
  const [difficulty, setDifficulty] = useState('all');
  const [kind, setKind] = useState('all');
  const [taskType, setTaskType] = useState('all');
  const [replayOnly, setReplayOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [itemsData, setItemsData] = useState<DatasetItemsResponse | null>(null);
  const [itemsLoading, setItemsLoading] = useState(false);
  const [itemsError, setItemsError] = useState<string | null>(null);

  // Detail drawer state
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
  const [detail, setDetail] = useState<DatasetItemDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Audit tab state
  const [auditList, setAuditList] = useState<ManifestAuditResult[] | null>(null);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditVerifiedAt, setAuditVerifiedAt] = useState<string | null>(null);
  const [expandedManifest, setExpandedManifest] = useState<string | null>(null);

  // Debounce search input
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(searchInput);
      setPage(1);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const loadSummary = useCallback(async (signal?: AbortSignal) => {
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const data = await fetchDatasetSummary(signal);
      if (signal?.aborted) return;
      setSummary(data);
      setAuditList(data.manifests);
      setAuditVerifiedAt(data.updatedAt);
    } catch (err) {
      if (signal?.aborted) return;
      setSummaryError(err instanceof Error ? err.message : 'โหลดสรุปชุดข้อมูลไม่สำเร็จ');
    } finally {
      if (!signal?.aborted) setSummaryLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadSummary(controller.signal);
    return () => controller.abort();
  }, [loadSummary]);

  // Fetch filtered items whenever items tab is open or filters change
  useEffect(() => {
    if (tab !== 'items') return;
    const controller = new AbortController();
    setItemsLoading(true);
    setItemsError(null);
    fetchDatasetItems(
      {
        bucket,
        q: debouncedQuery,
        milestone,
        origin,
        difficulty,
        kind,
        taskType,
        replayOnly,
        page,
        limit: 25,
      },
      controller.signal,
    )
      .then((res) => {
        if (!controller.signal.aborted) setItemsData(res);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setItemsError(err instanceof Error ? err.message : 'โหลดรายการข้อมูลไม่สำเร็จ');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setItemsLoading(false);
      });
    return () => controller.abort();
  }, [tab, bucket, debouncedQuery, milestone, origin, difficulty, kind, taskType, replayOnly, page]);

  // Fetch single item detail when selected
  useEffect(() => {
    if (!selectedTaskId) {
      setDetail(null);
      return;
    }
    const controller = new AbortController();
    setDetailLoading(true);
    fetchDatasetItemDetail(selectedTaskId, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setDetail(res.item);
      })
      .catch(() => {
        if (!controller.signal.aborted) setDetail(null);
      })
      .finally(() => {
        if (!controller.signal.aborted) setDetailLoading(false);
      });
    return () => controller.abort();
  }, [selectedTaskId]);

  // Escape closes detail drawer
  useEffect(() => {
    if (!selectedTaskId) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setSelectedTaskId(null);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [selectedTaskId]);

  const handleRunFreshAudit = async () => {
    setAuditLoading(true);
    try {
      const res = await fetchDatasetAudit(true);
      setAuditList(res.manifests);
      setAuditVerifiedAt(res.verifiedAt);
      setSummary((prev) =>
        prev ? { ...prev, checksumSummary: res.checksumSummary, manifests: res.manifests } : prev,
      );
      onNotify?.(
        `ตรวจ SHA-256 ครบ ${res.checksumSummary.totalManifests} Manifest (ผ่านเต็ม ${res.checksumSummary.passed})`,
      );
    } catch {
      onNotify?.('ไม่สามารถตรวจสอบ SHA-256 ใหม่ได้ในขณะนี้');
    } finally {
      setAuditLoading(false);
    }
  };

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1600);
      onNotify?.('คัดลอกไปยังคลิปบอร์ดแล้ว');
    } catch {
      onNotify?.('เบราว์เซอร์ไม่อนุญาตให้คัดลอกอัตโนมัติ');
    }
  };

  const handleResetFilters = () => {
    setSearchInput('');
    setDebouncedQuery('');
    setMilestone('all');
    setOrigin('ALL');
    setDifficulty('all');
    setKind('all');
    setTaskType('all');
    setReplayOnly(false);
    setPage(1);
  };

  const sortedMilestones = useMemo(() => {
    if (!summary) return [];
    return Object.entries(summary.breakdown.milestone).sort(([a], [b]) => a.localeCompare(b));
  }, [summary]);

  const sortedOrigins = useMemo(() => {
    if (!summary) return [];
    const order = ['SOURCE_FACT', 'DERIVED_EXAMPLE', 'SYNTHETIC_TASK', 'UNCLASSIFIED_LEGACY'];
    return Object.entries(summary.breakdown.originType).sort(
      ([a], [b]) => (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) - (order.indexOf(b) === -1 ? 99 : order.indexOf(b)),
    );
  }, [summary]);

  const sortedTaskTypes = useMemo(() => {
    if (!summary) return [];
    return Object.entries(summary.breakdown.taskType).sort(([, a], [, b]) => b - a);
  }, [summary]);

  const splitEntries = useMemo(() => {
    const raw = summary?.splitIntegrity?.splits;
    if (!raw) return [];
    const order = ['train', 'replay', 'validation', 'unseen_test'];
    return order
      .filter((k) => raw[k])
      .map((k) => ({ key: k, entry: raw[k] }));
  }, [summary]);

  const manifestsToDisplay = auditList ?? summary?.manifests ?? [];
  const totalVerified = summary?.buckets.verified ?? 0;

  return (
    <main className="max-w-[1440px] mx-auto px-4 sm:px-6 py-6 space-y-6 text-[#eef2ff]">
      {/* Page Header */}
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[rgba(148,163,214,0.12)] pb-5">
        <div className="space-y-1.5 min-w-0">
          <div className="flex items-center gap-2 text-xs text-[#8f9bc2]">
            <span>ZYRQUEN Research</span>
            <span aria-hidden="true">·</span>
            <span>Read-only API</span>
            <span aria-hidden="true">·</span>
            <span className="tabular-nums">{summary?.milestone ?? 'M6.8'} Baseline</span>
          </div>
          <h1
            className="text-2xl sm:text-3xl font-semibold tracking-tight text-white flex items-center gap-2.5"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            <Database className="w-6 h-6 text-[#8b7cff] shrink-0" />
            <span>Dataset Explorer</span>
          </h1>
          <p className="text-sm text-[#a1abc7] max-w-2xl leading-relaxed">
            สำรวจชุดข้อมูลวิจัย M5.2–{summary?.milestone ?? 'M6.8'} จากไฟล์จริงในโหมดอ่านอย่างเดียว (Read-only)
            แยก Bucket ชัดเจน ไม่แก้ไข Baseline และไม่เริ่มฝึกโมเดล
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <div className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-amber-400/25 bg-amber-950/25 text-xs font-medium text-amber-200 whitespace-nowrap">
            <Lock className="w-3.5 h-3.5 shrink-0" />
            <span>Training: {summary?.trainingReadiness ?? 'BLOCKED'} ({summary?.modelTraining ?? 'NOT RUN'})</span>
          </div>
          <button
            type="button"
            onClick={() => void loadSummary()}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] hover:bg-[#1b2442] text-xs font-medium text-[#e2e8ff] transition-colors cursor-pointer whitespace-nowrap"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${summaryLoading ? 'animate-spin' : ''}`} />
            <span>รีเฟรชข้อมูล</span>
          </button>
        </div>
      </header>

      {/* Primary Tabs */}
      <div
        role="tablist"
        aria-label="มุมมอง Dataset Explorer"
        className="inline-flex w-full sm:w-auto overflow-x-auto rounded-xl border border-[rgba(148,163,214,0.16)] bg-[#0b1021] p-1 gap-1"
      >
        {(
          [
            { key: 'overview', label: 'ภาพรวม & Split' },
            { key: 'items', label: `สำรวจรายการ (${totalVerified.toLocaleString('en-US')})` },
            {
              key: 'audit',
              label: `ตรวจ SHA-256 (${summary?.checksumSummary.passed ?? 0}/${summary?.checksumSummary.totalManifests ?? 15})`,
            },
          ] as const
        ).map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={tab === item.key}
            onClick={() => setTab(item.key)}
            className={`px-3.5 py-2 rounded-lg text-xs sm:text-[13px] font-medium whitespace-nowrap shrink-0 transition-colors cursor-pointer ${
              tab === item.key
                ? 'bg-[#6d4aff] text-white'
                : 'text-[#a1abc7] hover:text-white'
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {/* Error State */}
      {summaryError && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/35 bg-rose-950/30 px-4 py-3 text-sm text-rose-200 flex items-center gap-2.5"
        >
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>ไม่สามารถอ่านข้อมูลจาก /api/datasets/summary ได้ ({summaryError})</span>
        </div>
      )}

      {/* TAB 1: OVERVIEW & SPLIT */}
      {tab === 'overview' && (
        <div className="space-y-6">
          {/* Headline KPI Strip */}
          <section className="grid grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 space-y-1">
              <p className="text-xs text-[#9aa7cc]">VERIFIED สะสม</p>
              <p className="text-2xl sm:text-3xl font-semibold text-white tabular-nums font-mono">
                {summaryLoading ? '—' : summary?.buckets.verified.toLocaleString('en-US')}
              </p>
              <p className="text-xs text-[#7f8cb0]">
                ไม่จำกัดเพดาน · ถัดไป {summary?.nextMilestone ?? 'M6.9'}
              </p>
            </div>

            <div className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 space-y-1">
              <p className="text-xs text-[#9aa7cc]">ขนาดรวม (UTF-8)</p>
              <p className="text-2xl sm:text-3xl font-semibold text-white tabular-nums font-mono">
                {summaryLoading || !summary ? '—' : formatBytes(summary.sizeStats.totalBytes)}
              </p>
              <p className="text-xs text-[#7f8cb0] tabular-nums">
                Replay curated {summary?.sizeStats.replayCuratedCount ?? 440} รายการ
              </p>
            </div>

            <div className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 space-y-1">
              <p className="text-xs text-[#9aa7cc]">Bucket แยกกักกัน</p>
              <p className="text-2xl sm:text-3xl font-semibold text-white tabular-nums font-mono">
                {summaryLoading || !summary
                  ? '—'
                  : (summary.buckets.failed + summary.buckets.unverified + summary.buckets.quarantined).toLocaleString('en-US')}
              </p>
              <p className="text-xs text-[#7f8cb0] tabular-nums">
                F {summary?.buckets.failed ?? 0} · U {summary?.buckets.unverified ?? 0} · Q {summary?.buckets.quarantined ?? 0}
              </p>
            </div>

            <div className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 space-y-1">
              <p className="text-xs text-[#9aa7cc]">SHA-256 Manifests</p>
              <p className="text-2xl sm:text-3xl font-semibold text-emerald-300 tabular-nums font-mono">
                {summaryLoading || !summary
                  ? '—'
                  : `${summary.checksumSummary.passed}/${summary.checksumSummary.totalManifests}`}
              </p>
              <p className="text-xs text-[#7f8cb0] tabular-nums">
                ครบเต็ม {summary?.checksumSummary.passed ?? 0} · ขาด .log {summary?.checksumSummary.incompleteMissingLogs ?? 0}
              </p>
            </div>
          </section>

          {/* Distributions Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            {/* Origin Type */}
            <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-5 space-y-4">
              <div>
                <h2 className="text-[15px] font-semibold text-white">แหล่งที่มาของข้อมูล (Origin Type)</h2>
                <p className="text-xs text-[#8f9bc2] mt-0.5">
                  แยกข้อเท็จจริงต้นฉบับ (SOURCE_FACT) ออกจากตัวอย่างสังเคราะห์อย่างเคร่งครัด
                </p>
              </div>
              <div className="space-y-3.5">
                {sortedOrigins.map(([key, count]) => (
                  <DistributionBarRow
                    key={key}
                    label={ORIGIN_LABELS[key] ?? key}
                    value={count}
                    total={totalVerified}
                    barColor={ORIGIN_COLORS[key] ?? 'bg-[#64748b]'}
                  />
                ))}
              </div>
            </section>

            {/* Split Integrity */}
            <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-5 space-y-4">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-[15px] font-semibold text-white">การแบ่งชุดข้อมูล (Splits)</h2>
                  <p className="text-xs text-[#8f9bc2] mt-0.5">
                    Seed {summary?.splitIntegrity?.seed ?? 68} · ตรวจการรั่วไหลข้ามชุดแล้ว
                  </p>
                </div>
                <span
                  className={`text-xs font-semibold font-mono ${
                    summary?.splitIntegrity?.status === 'PASS' ? 'text-emerald-300' : 'text-amber-300'
                  }`}
                >
                  {summary?.splitIntegrity?.status ?? '—'}
                </span>
              </div>

              <div className="space-y-3.5">
                {splitEntries.map(({ key, entry }) => (
                  <DistributionBarRow
                    key={key}
                    label={`${key} (+${entry.expansion_count ?? 0} ใน ${summary?.milestone ?? 'M6.8'})`}
                    value={entry.cumulative_count ?? 0}
                    total={summary?.splitIntegrity?.total_cumulative ?? totalVerified}
                    barColor={SPLIT_COLORS[key] ?? 'bg-[#64748b]'}
                  />
                ))}
              </div>

              <div className="pt-3 border-t border-[rgba(148,163,214,0.1)] text-xs text-[#9aa7cc] space-y-1 tabular-nums">
                <p>
                  Semantic leakage ชุดใหม่ (train vs validation):{' '}
                  <span className="text-emerald-300 font-mono">
                    {summary?.splitIntegrity?.semantic_leakage?.train_vs_validation?.batch_pairs_ge_0_85 ?? 0} คู่
                  </span>
                </p>
                <p>
                  Semantic leakage ชุดใหม่ (train vs unseen_test):{' '}
                  <span className="text-emerald-300 font-mono">
                    {summary?.splitIntegrity?.semantic_leakage?.train_vs_unseen_test?.batch_pairs_ge_0_85 ?? 0} คู่
                  </span>
                  {' · '}คงเหลือเฉพาะ Baseline m5.6 เดิม{' '}
                  <span className="text-amber-200 font-mono">
                    {summary?.splitIntegrity?.semantic_leakage?.train_vs_unseen_test?.immutable_baseline_only_pairs_ge_0_85 ?? 48} คู่
                  </span>
                </p>
              </div>
            </section>

            {/* Milestones */}
            <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-5 space-y-4">
              <div>
                <h2 className="text-[15px] font-semibold text-white">การสะสมราย Milestone</h2>
                <p className="text-xs text-[#8f9bc2] mt-0.5">
                  กดเลือกแท็บ &ldquo;สำรวจรายการ&rdquo; เพื่อกรองดูราย Milestone ได้ทันที
                </p>
              </div>
              <div className="space-y-2.5">
                {sortedMilestones.map(([ms, count]) => (
                  <button
                    key={ms}
                    type="button"
                    onClick={() => {
                      setMilestone(ms);
                      setBucket('verified');
                      setPage(1);
                      setTab('items');
                    }}
                    className="block w-full text-left hover:opacity-90 transition-opacity cursor-pointer"
                  >
                    <DistributionBarRow
                      label={ms.toUpperCase()}
                      value={count}
                      total={totalVerified}
                      barColor="bg-gradient-to-r from-[#7c4dff] to-[#2563eb]"
                    />
                  </button>
                ))}
              </div>
            </section>

            {/* Task Types & Difficulty */}
            <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-5 space-y-4">
              <div>
                <h2 className="text-[15px] font-semibold text-white">ประเภทงานและระดับความยาก</h2>
                <p className="text-xs text-[#8f9bc2] mt-0.5">
                  ครอบคลุมเหตุผล, การวางแผนใช้ Tools, การแก้บั๊ก Python และการทวนสอบ
                </p>
              </div>
              <div className="space-y-2.5">
                {sortedTaskTypes.map(([tt, count]) => (
                  <DistributionBarRow
                    key={tt}
                    label={tt}
                    value={count}
                    total={totalVerified}
                    barColor="bg-[#38bdf8]"
                  />
                ))}
              </div>
              <div className="pt-3 border-t border-[rgba(148,163,214,0.1)] flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#9aa7cc] tabular-nums">
                {summary &&
                  Object.entries(summary.breakdown.difficulty)
                    .sort(([, a], [, b]) => b - a)
                    .map(([diff, count]) => (
                      <span key={diff}>
                        {diff}: <strong className="text-[#eef2ff] font-mono">{count}</strong>
                      </span>
                    ))}
              </div>
            </section>
          </div>
        </div>
      )}

      {/* TAB 2: SEARCH & FILTER ITEMS */}
      {tab === 'items' && (
        <div className="space-y-4">
          {/* Filters Toolbar */}
          <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              {/* Bucket Segmented Buttons */}
              <div className="inline-flex flex-wrap items-center gap-1 p-1 rounded-lg bg-[#090d1b] border border-[rgba(148,163,214,0.14)]">
                {BUCKET_OPTIONS.map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => {
                      setBucket(opt.key);
                      setPage(1);
                    }}
                    className={`px-2.5 py-1 rounded-md text-xs font-medium cursor-pointer transition-colors whitespace-nowrap tabular-nums ${
                      bucket === opt.key
                        ? 'bg-[#6d4aff] text-white'
                        : 'text-[#a1abc7] hover:text-white'
                    }`}
                  >
                    {opt.label}
                    {summary ? ` (${summary.buckets[opt.key]})` : ''}
                  </button>
                ))}
              </div>

              <button
                type="button"
                onClick={handleResetFilters}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] hover:bg-[#1b2442] text-xs text-[#d6dcf0] cursor-pointer whitespace-nowrap"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>ล้างตัวกรอง</span>
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
              <div className="relative sm:col-span-2">
                <Search className="w-4 h-4 text-[#707c9e] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="search"
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder="ค้นหา task_id, RFC, คำถาม, คำตอบ..."
                  aria-label="ค้นหารายการในชุดข้อมูล"
                  className="w-full h-9 pl-9 pr-3 rounded-lg bg-[#080c18] border border-[rgba(148,163,214,0.2)] text-xs sm:text-sm text-[#eef2ff] placeholder:text-[#6f7c9e] focus:border-[#7c5cff] focus:outline-none"
                />
              </div>

              <select
                value={milestone}
                onChange={(e) => {
                  setMilestone(e.target.value);
                  setPage(1);
                }}
                aria-label="กรองตาม Milestone"
                className="h-9 px-2.5 rounded-lg bg-[#080c18] border border-[rgba(148,163,214,0.2)] text-xs text-[#d6dcf0] focus:border-[#7c5cff] focus:outline-none"
              >
                <option value="all">ทุก Milestone</option>
                {(itemsData?.facets.milestones ?? []).map((ms) => (
                  <option key={ms} value={ms}>{ms.toUpperCase()}</option>
                ))}
              </select>

              <select
                value={origin}
                onChange={(e) => {
                  setOrigin(e.target.value);
                  setPage(1);
                }}
                aria-label="กรองตาม Origin Type"
                className="h-9 px-2.5 rounded-lg bg-[#080c18] border border-[rgba(148,163,214,0.2)] text-xs text-[#d6dcf0] focus:border-[#7c5cff] focus:outline-none"
              >
                <option value="ALL">ทุก Origin Type</option>
                {(itemsData?.facets.origins ?? []).map((org) => (
                  <option key={org} value={org}>{org}</option>
                ))}
              </select>

              <select
                value={difficulty}
                onChange={(e) => {
                  setDifficulty(e.target.value);
                  setPage(1);
                }}
                aria-label="กรองตามระดับความยาก"
                className="h-9 px-2.5 rounded-lg bg-[#080c18] border border-[rgba(148,163,214,0.2)] text-xs text-[#d6dcf0] focus:border-[#7c5cff] focus:outline-none"
              >
                <option value="all">ทุกระดับความยาก</option>
                {(itemsData?.facets.difficulties ?? []).map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>

              <select
                value={taskType}
                onChange={(e) => {
                  setTaskType(e.target.value);
                  setPage(1);
                }}
                aria-label="กรองตามประเภทงาน"
                className="h-9 px-2.5 rounded-lg bg-[#080c18] border border-[rgba(148,163,214,0.2)] text-xs text-[#d6dcf0] focus:border-[#7c5cff] focus:outline-none"
              >
                <option value="all">ทุก Task Type</option>
                {(itemsData?.facets.taskTypes ?? []).map((tt) => (
                  <option key={tt} value={tt}>{tt}</option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#9aa7cc] tabular-nums">
              <label className="inline-flex items-center gap-2 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={replayOnly}
                  onChange={(e) => {
                    setReplayOnly(e.target.checked);
                    setPage(1);
                  }}
                  className="accent-[#6d4aff]"
                />
                <span>แสดงเฉพาะ Replay Candidates</span>
              </label>
              <span>
                พบ <strong className="text-white font-mono">{itemsData?.total.toLocaleString('en-US') ?? 0}</strong> รายการ · หน้า {itemsData?.page ?? 1}/{itemsData?.totalPages ?? 1}
              </span>
            </div>
          </section>

          {itemsError && (
            <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-950/30 px-4 py-3 text-sm text-rose-200">
              เกิดข้อผิดพลาดในการโหลดรายการ: {itemsError}
            </div>
          )}

          {/* Data Table */}
          <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs min-w-[780px]">
                <thead>
                  <tr className="border-b border-[rgba(148,163,214,0.14)] bg-[#0a0e1f] text-[#9aa7cc]">
                    <th className="py-3 px-4 font-medium">Task ID</th>
                    <th className="py-3 px-3 font-medium">Milestone · Origin</th>
                    <th className="py-3 px-3 font-medium">Difficulty · Type</th>
                    <th className="py-3 px-4 font-medium">Prompt ตัวอย่าง</th>
                    <th className="py-3 px-3 font-medium text-right">ดู</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,163,214,0.08)]">
                  {itemsLoading ? (
                    Array.from({ length: 6 }).map((_, idx) => (
                      <tr key={idx} className="animate-pulse">
                        <td className="py-3 px-4"><div className="h-3.5 w-32 bg-[#1a2240] rounded" /></td>
                        <td className="py-3 px-3"><div className="h-3.5 w-28 bg-[#1a2240] rounded" /></td>
                        <td className="py-3 px-3"><div className="h-3.5 w-24 bg-[#1a2240] rounded" /></td>
                        <td className="py-3 px-4"><div className="h-3.5 w-full bg-[#1a2240] rounded" /></td>
                        <td className="py-3 px-3"><div className="h-3.5 w-10 ml-auto bg-[#1a2240] rounded" /></td>
                      </tr>
                    ))
                  ) : !itemsData || itemsData.items.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-14 px-4 text-center">
                        <div className="mx-auto max-w-sm space-y-2">
                          <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-[#131c2c] border border-[rgba(148,163,214,0.18)] text-[#8f9bc2]">
                            <Search className="h-4 w-4" />
                          </div>
                          <p className="text-sm font-medium text-[#e2e8ff]">ไม่พบรายการที่ตรงกับตัวกรองปัจจุบัน</p>
                          <p className="text-xs text-[#8f9bc2]">ลองเปลี่ยนคำค้นหา bucket หรือรีเซ็ตตัวกรอง milestone และ domain</p>
                        </div>
                      </td>
                    </tr>
                  ) : (
                    itemsData.items.map((item: DatasetItemSummary) => (
                      <tr
                        key={`${item.bucket}-${item.task_id}`}
                        onClick={() => setSelectedTaskId(item.task_id)}
                        className={`cursor-pointer transition-colors hover:bg-[#151d38] ${
                          selectedTaskId === item.task_id ? 'bg-[#192247]' : ''
                        }`}
                      >
                        <td className="py-3 px-4 font-mono text-[#e2e8ff] whitespace-nowrap">
                          {item.task_id}
                        </td>
                        <td className="py-3 px-3 text-[#b6c0df] whitespace-nowrap">
                          <span>{item.milestone.toUpperCase()}</span>
                          <span className="text-[#566385] mx-1.5">·</span>
                          <span
                            className={
                              item.origin_type === 'SOURCE_FACT'
                                ? 'text-emerald-300'
                                : item.origin_type === 'DERIVED_EXAMPLE'
                                  ? 'text-sky-300'
                                  : item.origin_type === 'SYNTHETIC_TASK'
                                    ? 'text-violet-300'
                                    : 'text-[#8f9bc2]'
                            }
                          >
                            {item.origin_type}
                          </span>
                        </td>
                        <td className="py-3 px-3 text-[#9aa7cc] whitespace-nowrap">
                          <span>{item.difficulty}</span>
                          <span className="text-[#566385] mx-1.5">·</span>
                          <span className="font-mono text-[11px]">{item.task_type}</span>
                        </td>
                        <td className="py-3 px-4 text-[#c7d0ee] max-w-[420px] truncate">
                          {item.prompt_preview}
                        </td>
                        <td className="py-3 px-3 text-right whitespace-nowrap">
                          <span className="text-[#9b8aff] font-medium">รายละเอียด</span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            {itemsData && itemsData.totalPages > 1 && (
              <div className="px-4 py-3 border-t border-[rgba(148,163,214,0.12)] bg-[#0a0e1f] flex items-center justify-between gap-3 text-xs text-[#9aa7cc] tabular-nums">
                <span>
                  แสดง {((itemsData.page - 1) * itemsData.limit + 1).toLocaleString('en-US')}–
                  {Math.min(itemsData.page * itemsData.limit, itemsData.total).toLocaleString('en-US')} จาก{' '}
                  {itemsData.total.toLocaleString('en-US')} รายการ
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    disabled={itemsData.page <= 1}
                    onClick={() => setPage((p) => Math.max(1, p - 1))}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] hover:bg-[#1c2544] disabled:opacity-40 text-[#e2e8ff] cursor-pointer"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                    <span>ก่อนหน้า</span>
                  </button>
                  <button
                    type="button"
                    disabled={itemsData.page >= itemsData.totalPages}
                    onClick={() => setPage((p) => Math.min(itemsData.totalPages, p + 1))}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] hover:bg-[#1c2544] disabled:opacity-40 text-[#e2e8ff] cursor-pointer"
                  >
                    <span>ถัดไป</span>
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            )}
          </section>
        </div>
      )}

      {/* TAB 3: SHA-256 CHECKSUM AUDIT */}
      {tab === 'audit' && (
        <div className="space-y-4">
          <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
            <div className="space-y-1">
              <h2 className="text-[16px] font-semibold text-white flex items-center gap-2">
                <ShieldCheck className="w-5 h-5 text-emerald-300" />
                <span>การตรวจสอบ SHA-256 Read-back (M5.2–{summary?.milestone ?? 'M6.8'})</span>
              </h2>
              <p className="text-xs text-[#9aa7cc]">
                คำนวณแฮชจากไฟล์จริงบนเซิร์ฟเวอร์แบบ Read-only · ไฟล์ .log บางรายการถูก .gitignore จึงแสดงสถานะตามจริงไม่ปลอมเป็น PASS
              </p>
              {auditVerifiedAt && (
                <p className="text-[11px] text-[#7f8cb0] tabular-nums">
                  ตรวจสอบล่าสุด: {new Date(auditVerifiedAt).toLocaleString('th-TH')}
                </p>
              )}
            </div>
            <button
              type="button"
              disabled={auditLoading}
              onClick={() => void handleRunFreshAudit()}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-[#6d4aff] hover:bg-[#7c5cff] disabled:opacity-50 text-white text-xs font-semibold cursor-pointer whitespace-nowrap"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${auditLoading ? 'animate-spin' : ''}`} />
              <span>{auditLoading ? 'กำลังตรวจ SHA-256...' : 'ตรวจ SHA-256 ใหม่'}</span>
            </button>
          </section>

          <section className="rounded-xl border border-[rgba(148,163,214,0.14)] bg-[#0f1428] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs min-w-[680px]">
                <thead>
                  <tr className="border-b border-[rgba(148,163,214,0.14)] bg-[#0a0e1f] text-[#9aa7cc]">
                    <th className="py-3 px-4 font-medium">Manifest</th>
                    <th className="py-3 px-3 font-medium">เส้นทางไฟล์</th>
                    <th className="py-3 px-3 font-medium text-right">ผ่าน / ทั้งหมด</th>
                    <th className="py-3 px-4 font-medium">สถานะจริง</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[rgba(148,163,214,0.08)]">
                  {manifestsToDisplay.map((m) => {
                    const isExpanded = expandedManifest === m.name;
                    const hasDetails = m.missingLogs.length > 0 || m.errors.length > 0;
                    return (
                      <tr
                        key={m.name}
                        onClick={() => hasDetails && setExpandedManifest(isExpanded ? null : m.name)}
                        className={`${hasDetails ? 'cursor-pointer hover:bg-[#151d38]' : ''}`}
                      >
                        <td className="py-3 px-4 font-mono font-medium text-white whitespace-nowrap">
                          {m.name.toUpperCase()}
                        </td>
                        <td className="py-3 px-3 font-mono text-[#9aa7cc]">
                          {m.manifestPath}
                          {isExpanded && hasDetails && (
                            <div className="mt-2 space-y-1 text-[11px] text-amber-200/90">
                              {m.missingLogs.map((log) => (
                                <p key={log}>ขาดไฟล์ .log (.gitignore): {log}</p>
                              ))}
                              {m.errors.map((err) => (
                                <p key={err} className="text-rose-300">{err}</p>
                              ))}
                            </div>
                          )}
                        </td>
                        <td className="py-3 px-3 text-right font-mono tabular-nums text-[#eef2ff] whitespace-nowrap">
                          {m.verified}/{m.total}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          {m.status === 'PASS' ? (
                            <span className="inline-flex items-center gap-1.5 text-emerald-300 font-medium">
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              <span>PASS</span>
                            </span>
                          ) : m.status === 'INCOMPLETE_MISSING_LOGS' ? (
                            <span className="inline-flex items-center gap-1.5 text-amber-200 font-medium">
                              <AlertTriangle className="w-3.5 h-3.5" />
                              <span>ขาด .log (.gitignore)</span>
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 text-rose-300 font-medium">
                              <AlertTriangle className="w-3.5 h-3.5" />
                              <span>{m.status}</span>
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* Slide-over Detail Drawer */}
      {selectedTaskId && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div
            className="absolute inset-0 bg-[#040610]/75 backdrop-blur-[2px]"
            onClick={() => setSelectedTaskId(null)}
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label={`รายละเอียด ${selectedTaskId}`}
            className="relative w-full max-w-[640px] h-full bg-[#0b1021] border-l border-[rgba(148,163,214,0.2)] flex flex-col overflow-hidden shadow-2xl"
          >
            <div className="px-5 py-4 border-b border-[rgba(148,163,214,0.14)] flex items-start justify-between gap-3 shrink-0">
              <div className="min-w-0">
                <p className="text-xs text-[#8f9bc2] font-mono truncate">{detail?.milestone.toUpperCase() ?? ''} · {detail?.bucket.toUpperCase() ?? ''}</p>
                <h2 className="text-base font-semibold text-white font-mono truncate mt-0.5">
                  {selectedTaskId}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setSelectedTaskId(null)}
                aria-label="ปิดรายละเอียด"
                className="w-8 h-8 rounded-lg flex items-center justify-center text-[#9aa7cc] hover:text-white hover:bg-[#192140] cursor-pointer shrink-0"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs sm:text-sm">
              {detailLoading ? (
                <p className="text-[#8f9bc2]">กำลังโหลดรายละเอียดรายการ...</p>
              ) : !detail ? (
                <p className="text-rose-300">ไม่พบรายละเอียดสำหรับ {selectedTaskId}</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-[#9aa7cc]">
                    <span className="text-white font-medium">{detail.origin_type}</span>
                    <span aria-hidden="true">·</span>
                    <span>{detail.difficulty}</span>
                    <span aria-hidden="true">·</span>
                    <span>{detail.kind}</span>
                    <span aria-hidden="true">·</span>
                    <span className="font-mono">{detail.task_type}</span>
                    {detail.is_replay_candidate && (
                      <>
                        <span aria-hidden="true">·</span>
                        <span className="text-sky-300">replay candidate</span>
                      </>
                    )}
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold text-[#cbd5e1]">Prompt</h3>
                      <button
                        type="button"
                        onClick={() => void handleCopy('prompt', detail.prompt)}
                        className="inline-flex items-center gap-1 text-[11px] text-[#9b8aff] hover:text-white cursor-pointer"
                      >
                        {copiedKey === 'prompt' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                        <span>{copiedKey === 'prompt' ? 'คัดลอกแล้ว' : 'คัดลอก'}</span>
                      </button>
                    </div>
                    <pre className="whitespace-pre-wrap break-words rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#070a14] p-3.5 text-xs text-[#e2e8ff] leading-relaxed font-mono">
                      {detail.prompt || '(ไม่มี prompt)'}
                    </pre>
                  </div>

                  {detail.target && (
                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold text-[#cbd5e1]">Target / Expected Output</h3>
                      <pre className="whitespace-pre-wrap break-words rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#070a14] p-3.5 text-xs text-emerald-200 leading-relaxed font-mono">
                        {detail.target}
                      </pre>
                    </div>
                  )}

                  {detail.reason && (
                    <div className="space-y-1">
                      <h3 className="text-xs font-semibold text-[#cbd5e1]">เหตุผล (Audit Reason)</h3>
                      <p className="text-xs text-amber-200 font-mono">{detail.reason}</p>
                    </div>
                  )}

                  <div className="space-y-1.5 pt-2 border-t border-[rgba(148,163,214,0.12)]">
                    <h3 className="text-xs font-semibold text-[#cbd5e1]">Source &amp; License</h3>
                    <p className="text-xs text-[#c7d0ee] break-words">{detail.source}</p>
                  </div>

                  {detail.content_sha256 && (
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-xs font-semibold text-[#cbd5e1]">Content SHA-256</h3>
                        <button
                          type="button"
                          onClick={() => void handleCopy('sha', detail.content_sha256!)}
                          className="inline-flex items-center gap-1 text-[11px] text-[#9b8aff] hover:text-white cursor-pointer"
                        >
                          {copiedKey === 'sha' ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                          <span>{copiedKey === 'sha' ? 'คัดลอกแล้ว' : 'คัดลอก'}</span>
                        </button>
                      </div>
                      <p className="text-[11px] font-mono text-[#9aa7cc] break-all bg-[#070a14] border border-[rgba(148,163,214,0.12)] rounded-lg px-3 py-2">
                        {detail.content_sha256}
                      </p>
                    </div>
                  )}

                  {detail.verification_evidence != null && (
                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold text-[#cbd5e1]">Verification Evidence</h3>
                      <pre className="overflow-x-auto rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#070a14] p-3 text-[11px] text-[#b6c0df] font-mono">
                        {JSON.stringify(detail.verification_evidence, null, 2)}
                      </pre>
                    </div>
                  )}

                  {detail.tags.length > 0 && (
                    <div className="space-y-1.5">
                      <h3 className="text-xs font-semibold text-[#cbd5e1]">Tags</h3>
                      <p className="text-[11px] text-[#8f9bc2] font-mono break-words leading-relaxed">
                        {detail.tags.join(' · ')}
                      </p>
                    </div>
                  )}
                </>
              )}
            </div>
          </aside>
        </div>
      )}
    </main>
  );
}
