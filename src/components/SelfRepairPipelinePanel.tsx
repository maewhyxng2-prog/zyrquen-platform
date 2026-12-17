import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Cpu,
  Download,
  FolderGit2,
  Lock,
  RefreshCw,
  Search,
  ShieldCheck,
  Terminal,
  TestTube2,
  Volume2,
  VolumeX,
  X,
  XCircle,
} from 'lucide-react';
import { jsPDF } from 'jspdf';
import { apiRequest, ApiError } from '../lib/api';
import {
  downloadFormattedJson,
  playVerificationAlertSound,
  readAudioMutePreference,
  writeAudioMutePreference,
  type VerificationToastItem,
} from '../lib/verificationAlerts';
import type {
  LifecycleStage,
  SelfRepairOverviewResponse,
  SelfRepairVerificationStatus,
  UserRole,
} from '../types';
import { VerificationToast } from './VerificationToast';

export type SelfRepairSectionTab =
  | 'mining'
  | 'verification'
  | 'environment'
  | 'training'
  | 'security';

interface SelfRepairPipelinePanelProps {
  token?: string | null;
  userRole?: UserRole;
  initialSection?: SelfRepairSectionTab;
  compact?: boolean;
}

const SECTION_TABS: Array<{ id: SelfRepairSectionTab; label: string; icon: typeof Activity }> = [
  { id: 'mining', label: 'Mining Dashboard', icon: FolderGit2 },
  { id: 'verification', label: 'Repair Verification', icon: TestTube2 },
  { id: 'environment', label: 'Environment Status', icon: Terminal },
  { id: 'training', label: 'Training Monitor', icon: Cpu },
  { id: 'security', label: 'Security & Lifecycle', icon: ShieldCheck },
];

const LIFECYCLE_FILTERS: Array<'ALL' | LifecycleStage> = [
  'ALL',
  'TRAINING',
  'EVALUATION',
  'BACKUP',
  'RESTORE',
];

type VerificationStatusFilter = 'ALL' | 'PASS' | 'FAIL' | 'BLOCKED' | 'UNVERIFIED' | 'NOT RUN';

const VERIFICATION_STATUS_FILTERS: VerificationStatusFilter[] = [
  'ALL',
  'PASS',
  'FAIL',
  'BLOCKED',
  'UNVERIFIED',
  'NOT RUN',
];

function normalizeVerificationStatus(raw: string | null | undefined): string {
  const norm = String(raw || 'UNVERIFIED').trim().toUpperCase().replace(/_/g, ' ');
  return norm;
}

function StatusMark({ status }: { status: SelfRepairVerificationStatus | string }) {
  const norm = String(status || 'UNVERIFIED').toUpperCase();
  const isOk = norm === 'PASS' || norm === 'READY' || norm === 'VERIFIED' || norm === 'AUTHORIZED';
  const isBad = norm === 'FAIL' || norm === 'BLOCKED';
  const isWarn = norm === 'WAITING_FOR_CUDA' || norm === 'ATTENTION' || norm === 'PENDING';
  const Icon = isOk ? CheckCircle2 : isBad ? XCircle : isWarn ? AlertTriangle : Clock3;
  const tone = isOk
    ? 'text-[var(--color-success)]'
    : isBad
      ? 'text-[var(--color-danger)]'
      : isWarn
        ? 'text-[var(--color-warning)]'
        : 'text-[var(--color-text-secondary)]';

  return (
    <span className={`inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold tabular-nums ${tone}`}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{norm}</span>
    </span>
  );
}

export function SelfRepairPipelinePanel({
  token,
  userRole = 'user',
  initialSection = 'mining',
  compact = false,
}: SelfRepairPipelinePanelProps) {
  const [section, setSection] = useState<SelfRepairSectionTab>(initialSection);
  const [lifecycleFilter, setLifecycleFilter] = useState<'ALL' | LifecycleStage>('ALL');
  const [historySearch, setHistorySearch] = useState('');
  const [statusFilter, setStatusFilter] = useState<VerificationStatusFilter>('ALL');
  const [data, setData] = useState<SelfRepairOverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [probingEnv, setProbingEnv] = useState(false);
  const [probeMessage, setProbeMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [soundMuted, setSoundMuted] = useState<boolean>(() => readAudioMutePreference());
  const [toast, setToast] = useState<VerificationToastItem | null>(null);

  function handleToggleSound() {
    setSoundMuted((prev) => {
      const next = !prev;
      writeAudioMutePreference(next);
      return next;
    });
  }

  const loadOverview = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const q = lifecycleFilter === 'ALL' ? '' : `?lifecycle=${encodeURIComponent(lifecycleFilter)}`;
      const res = await apiRequest<SelfRepairOverviewResponse>(`/api/self-repair/overview${q}`, { token });
      if (res && res.summary && res.workspace_environment && res.training_monitor) {
        setData(res);
      } else {
        setData(null);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดสถานะ Self-Repair Pipeline ได้');
    } finally {
      setLoading(false);
    }
  }, [lifecycleFilter, token]);

  useEffect(() => {
    if (!token) return undefined;
    let cancelled = false;
    const q = lifecycleFilter === 'ALL' ? '' : `?lifecycle=${encodeURIComponent(lifecycleFilter)}`;
    apiRequest<SelfRepairOverviewResponse>(`/api/self-repair/overview${q}`, { token })
      .then((res) => {
        if (cancelled) return;
        setError(null);
        if (res && res.summary && res.workspace_environment && res.training_monitor) {
          setData(res);
        } else {
          setData(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : 'ไม่สามารถโหลดสถานะ Self-Repair Pipeline ได้');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [lifecycleFilter, token]);

  const handleProbeEnvironment = async () => {
    if (!token || userRole !== 'admin') return;
    setProbingEnv(true);
    setProbeMessage(null);
    setError(null);
    try {
      const res = await apiRequest<{ ok: boolean; status: string; target_path: string }>(
        '/api/self-repair/probe-environment',
        {
          method: 'POST',
          token,
          body: { targetPath: '.' },
        }
      );
      const msg = `Environment Probe (${res.target_path}): ${res.status}`;
      setProbeMessage(msg);
      const isPass = String(res.status).toUpperCase() === 'READY' || String(res.status).toUpperCase() === 'PASS';
      playVerificationAlertSound(isPass ? 'pass' : 'fail', soundMuted);
      setToast({
        id: `${Date.now()}_probe`,
        outcome: isPass ? 'pass' : 'fail',
        title: isPass ? 'Workspace Environment พร้อมทำงาน' : `Environment Probe: ${res.status}`,
        detail: msg,
        timestamp: new Date().toISOString(),
      });
      await loadOverview();
    } catch (err) {
      const errText = err instanceof ApiError ? err.message : 'Environment probe failed';
      setError(errText);
      playVerificationAlertSound('fail', soundMuted);
      setToast({
        id: `${Date.now()}_probe_err`,
        outcome: 'fail',
        title: 'Environment Probe ล้มเหลว',
        detail: errText,
        timestamp: new Date().toISOString(),
      });
    } finally {
      setProbingEnv(false);
    }
  };

  const runs = useMemo(() => data?.runs || [], [data]);
  const latestRun = data?.latest_run || null;
  const attempts = useMemo(() => latestRun?.attempts || [], [latestRun]);

  const filteredRuns = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    return runs.filter((run) => {
      const normStatus = normalizeVerificationStatus(run.verification_status);
      if (statusFilter !== 'ALL' && normStatus !== statusFilter) return false;
      if (!q) return true;
      const haystack = [
        run.id,
        run.repo_name,
        run.repo_path,
        run.lifecycle_stage,
        run.verification_status,
        run.backend,
        run.manifest_sha256 || '',
        run.created_by,
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [historySearch, runs, statusFilter]);

  const filteredAttempts = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    return attempts.filter((att) => {
      const normStatus = normalizeVerificationStatus(att.verification.status);
      if (statusFilter !== 'ALL' && normStatus !== statusFilter) return false;
      if (!q) return true;
      const haystack = [
        att.parent_commit,
        att.child_commit,
        att.changed_files.join(' '),
        att.verification.reason,
        att.verification.status,
      ]
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [attempts, historySearch, statusFilter]);

  function handleExportJson() {
    if (!data) return;
    downloadFormattedJson('zyrquen_self_repair_verification_report.json', {
      schema: 'zyrquen.self-repair-verification-report.v1',
      exported_at: new Date().toISOString(),
      lifecycle_filter: lifecycleFilter,
      status_filter: statusFilter,
      search_query: historySearch || null,
      summary: data.summary,
      workspace_environment: data.workspace_environment,
      training_monitor: {
        active_backend: data.training_monitor.active_backend,
        fallback_to_cpu_allowed: data.training_monitor.fallback_to_cpu_allowed,
        cuda_probe: data.training_monitor.cuda_probe,
        checkpoints: data.training_monitor.checkpoints,
      },
      security_status: data.security_status,
      runs: filteredRuns,
      latest_run_attempts: filteredAttempts,
    });
    setProbeMessage(`ส่งออกรายงาน Self-Repair JSON (${filteredRuns.length} รอบ) เรียบร้อย`);
  }

  function handleExportPdf() {
    if (!data) return;
    const doc = new jsPDF({ unit: 'pt', format: 'a4' });
    let y = 46;
    const writeLine = (text: string, size = 10, bold = false) => {
      doc.setFont('helvetica', bold ? 'bold' : 'normal');
      doc.setFontSize(size);
      const wrapped = doc.splitTextToSize(text, 500);
      for (const line of wrapped) {
        if (y > 780) {
          doc.addPage();
          y = 46;
        }
        doc.text(String(line), 46, y);
        y += size + 5;
      }
    };

    writeLine('ZYRQUEN - Self-Repair Verification & Test Results Report', 15, true);
    writeLine(
      `Exported: ${new Date().toISOString()} | Lifecycle: ${lifecycleFilter} | Status Filter: ${statusFilter}`
    );
    y += 4;
    writeLine(
      `Summary: Runs=${data.summary.total_runs} | Commits=${data.summary.commits_seen} | Candidates=${data.summary.candidate_commits} | FilteredTestOnly=${data.summary.filtered_test_only_commits}`,
      10,
      true
    );
    writeLine(
      `Tests: TEST_BEFORE=${data.summary.test_before_total} | TEST_AFTER=${data.summary.test_after_total} | VerifiedPairs=${data.summary.verified_pairs_total} | PASS=${data.summary.pass_count} | FAIL=${data.summary.fail_count} | BLOCKED=${data.summary.blocked_count}`
    );
    writeLine(
      `Backend: ${data.training_monitor.active_backend} | CUDA Available: ${data.training_monitor.cuda_probe.cuda_available} (${data.training_monitor.cuda_probe.detail})`
    );
    y += 6;
    writeLine(`Verification Run History (${filteredRuns.length} matched):`, 12, true);
    if (filteredRuns.length === 0) {
      writeLine('- No verification runs matching current filters.');
    } else {
      for (const run of filteredRuns.slice(0, 25)) {
        writeLine(
          `- [${run.verification_status}] ${run.repo_name} (${run.lifecycle_stage}) | BEFORE=${run.test_before_count} | AFTER=${run.test_after_count} | Verified=${run.verified_pairs_count} | ${run.created_at}`
        );
      }
    }
    if (filteredAttempts.length > 0) {
      y += 6;
      writeLine(`Latest Run Test Attempts (${filteredAttempts.length} matched):`, 12, true);
      for (const att of filteredAttempts.slice(0, 25)) {
        writeLine(
          `- [${att.verification.status}] ${att.parent_commit.slice(0, 8)} -> ${att.child_commit.slice(0, 8)} | BEFORE=${att.verification.test_before_count} AFTER=${att.verification.test_after_count} | ${att.verification.reason} | Files: ${att.changed_files.join(', ') || '-'}`
        );
      }
    }
    doc.save('zyrquen_self_repair_verification_report.pdf');
    setProbeMessage(`ส่งออกรายงาน Self-Repair PDF (${filteredRuns.length} รอบ) เรียบร้อย`);
  }

  if (!token) {
    return (
      <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4">
        <p className="text-xs text-[var(--color-text-secondary)]">
          เข้าสู่ระบบเพื่อดูข้อมูล Mining Dashboard, Verification, CUDA Training Monitor และ Audit Lifecycle
        </p>
      </section>
    );
  }

  return (
    <section
      aria-label="Self-Repair Mining & GPU Training Console"
      className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5 space-y-4"
    >
      {/* Header + Lifecycle Filter */}
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)]/70 pb-3">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-wider text-[var(--color-text-muted)]">
            ZYRQUEN Ω∞ · Self-Repair Pipeline &amp; Dual-Backend Monitor
          </p>
          <h2 className="mt-0.5 text-sm font-semibold text-[var(--color-text)]">
            Mining, Verification, Environment, GPU Trainer &amp; Governance Status
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="tablist"
            aria-label="ตัวกรอง Lifecycle"
            className="inline-flex flex-wrap gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-0.5"
          >
            {LIFECYCLE_FILTERS.map((lf) => (
              <button
                key={lf}
                type="button"
                role="tab"
                aria-selected={lifecycleFilter === lf}
                onClick={() => setLifecycleFilter(lf)}
                className={`rounded-md px-2 py-1 font-mono text-[10px] font-semibold transition-colors ${
                  lifecycleFilter === lf
                    ? 'bg-[var(--color-surface-hover)] text-[var(--color-text)]'
                    : 'text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                }`}
              >
                {lf}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={handleToggleSound}
            aria-pressed={!soundMuted}
            aria-label={soundMuted ? 'เปิดเสียงแจ้งเตือน' : 'ปิดเสียงแจ้งเตือน'}
            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]"
          >
            {soundMuted ? (
              <VolumeX className="h-3 w-3 text-[var(--color-text-muted)]" aria-hidden="true" />
            ) : (
              <Volume2 className="h-3 w-3 text-[var(--color-accent)]" aria-hidden="true" />
            )}
            <span>{soundMuted ? 'ปิดเสียง' : 'เสียง'}</span>
          </button>

          <button
            type="button"
            disabled={!data}
            onClick={handleExportJson}
            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-45"
          >
            <Download className="h-3 w-3 text-[var(--color-accent)]" aria-hidden="true" />
            <span>Export JSON</span>
          </button>

          <button
            type="button"
            disabled={!data}
            onClick={handleExportPdf}
            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-primary)]/60 disabled:opacity-45"
          >
            <Download className="h-3 w-3 text-[var(--color-primary)]" aria-hidden="true" />
            <span>Export PDF</span>
          </button>

          <button
            type="button"
            disabled={loading}
            onClick={() => void loadOverview()}
            className="inline-flex min-h-[30px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60"
          >
            <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>รีเฟรช</span>
          </button>
        </div>
      </div>

      {/* 5-View Switcher */}
      <nav aria-label="มุมมอง Self-Repair" className="flex flex-wrap gap-1.5">
        {SECTION_TABS.map((tab) => {
          const Icon = tab.icon;
          const active = section === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setSection(tab.id)}
              className={`inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors ${
                active
                  ? 'border-[var(--color-accent)] bg-[var(--color-accent-soft)] text-[var(--color-text)]'
                  : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
              }`}
            >
              <Icon className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </nav>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]"
        >
          {error}
        </div>
      )}

      {probeMessage && (
        <div className="rounded-xl border border-[var(--color-success)]/40 bg-[var(--color-surface)] px-3 py-2 font-mono text-xs text-[var(--color-success)]">
          {probeMessage}
        </div>
      )}

      {loading && !data ? (
        <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
          กำลังโหลดสถานะ pipeline จริงจาก backend...
        </div>
      ) : data && (
        <>
          {(section === 'mining' || section === 'verification') && (
            <div className="space-y-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div className="relative flex-1">
                  <Search
                    className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]"
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={historySearch}
                    onChange={(e) => setHistorySearch(e.target.value)}
                    aria-label="ค้นหาประวัติ Self-Repair Verification Run"
                    placeholder="ค้นหาชื่อ repo, commit SHA, ไฟล์ที่แก้, backend, หรือเหตุผล..."
                    className="h-8 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] pr-8 pl-8 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
                  />
                  {historySearch && (
                    <button
                      type="button"
                      onClick={() => setHistorySearch('')}
                      aria-label="ล้างคำค้นหา Self-Repair"
                      className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-0.5 text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                    >
                      <X className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
                <span className="font-mono text-[11px] text-[var(--color-text-muted)] tabular-nums">
                  {section === 'mining'
                    ? `แสดง ${filteredRuns.length} / ${runs.length} runs`
                    : `แสดง ${filteredAttempts.length} / ${attempts.length} attempts`}
                </span>
              </div>

              <div className="flex flex-wrap gap-1.5" role="group" aria-label="ตัวกรองสถานะ Verification">
                {VERIFICATION_STATUS_FILTERS.map((st) => (
                  <button
                    key={st}
                    type="button"
                    aria-pressed={statusFilter === st}
                    onClick={() => setStatusFilter(st)}
                    className={`rounded-lg px-2.5 py-1 font-mono text-[10px] font-semibold transition-colors ${
                      statusFilter === st
                        ? 'bg-[var(--color-accent)] text-white'
                        : 'border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    {st}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* 1. MINING DASHBOARD */}
          {section === 'mining' && (
            <div className="space-y-3">
              <dl className={`grid gap-x-6 gap-y-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-2.5 text-xs ${compact ? 'sm:grid-cols-3' : 'sm:grid-cols-5'}`}>
                {[
                  { label: 'Commits Scanned', value: data.summary.commits_seen },
                  { label: 'Candidate Commits', value: data.summary.candidate_commits },
                  { label: 'TEST_BEFORE Ran', value: data.summary.test_before_total },
                  { label: 'TEST_AFTER Ran', value: data.summary.test_after_total },
                  { label: 'Verified Pairs', value: data.summary.verified_pairs_total },
                ].map((kpi) => (
                  <div key={kpi.label} className="flex items-center justify-between gap-2 sm:block py-0.5">
                    <dt className="text-[11px] text-[var(--color-text-muted)]">{kpi.label}</dt>
                    <dd className="font-mono text-xs font-semibold tabular-nums text-[var(--color-text)]">
                      {kpi.value}
                    </dd>
                  </div>
                ))}
              </dl>

              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-medium text-[var(--color-text)]">
                    Test-Only Commits Filtered (Candidate Selection)
                  </span>
                  <span className="font-mono font-semibold tabular-nums text-[var(--color-accent)]">
                    {data.summary.filtered_test_only_commits} commits skipped (test suites kept intact for verification)
                  </span>
                </div>
              </div>

              {runs.length === 0 ? (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
                  ยังไม่มีบันทึก Self-Repair Mining Run ในตัวกรอง lifecycle นี้ — เมื่อรัน{' '}
                  <code className="font-mono text-[var(--color-text)]">omega_pack.py mine --record-db</code>{' '}
                  ข้อมูลจริงจะปรากฏที่นี่โดยอัตโนมัติ
                </div>
              ) : filteredRuns.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-center text-xs text-[var(--color-text-secondary)]">
                  ไม่พบ Self-Repair Run ที่ตรงกับตัวกรองสถานะ {statusFilter}
                  {historySearch ? ` และคำค้น "${historySearch}"` : ''}
                </div>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--color-border)] text-[11px] text-[var(--color-text-muted)]">
                      <tr>
                        <th className="px-3 py-2 font-medium">Repository</th>
                        <th className="px-3 py-2 font-medium">Lifecycle</th>
                        <th className="px-3 py-2 font-medium">Candidates</th>
                        <th className="px-3 py-2 font-medium">TEST_BEFORE</th>
                        <th className="px-3 py-2 font-medium">TEST_AFTER</th>
                        <th className="px-3 py-2 font-medium">Verified</th>
                        <th className="px-3 py-2 font-medium">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--color-border)]/60 font-mono text-[11px] tabular-nums">
                      {filteredRuns.slice(0, 20).map((run) => (
                        <tr key={run.id}>
                          <td className="px-3 py-2 text-[var(--color-text)]">{run.repo_name}</td>
                          <td className="px-3 py-2 text-[var(--color-accent)]">{run.lifecycle_stage}</td>
                          <td className="px-3 py-2 text-[var(--color-text-secondary)]">{run.candidate_commits}</td>
                          <td className="px-3 py-2 text-[var(--color-text-secondary)]">{run.test_before_count}</td>
                          <td className="px-3 py-2 text-[var(--color-text-secondary)]">{run.test_after_count}</td>
                          <td className="px-3 py-2 font-semibold text-[var(--color-text)]">{run.verified_pairs_count}</td>
                          <td className="px-3 py-2">
                            <StatusMark status={run.verification_status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* 2. REPAIR VERIFICATION */}
          {section === 'verification' && (
            <div className="space-y-3">
              <dl className="grid gap-x-6 gap-y-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-2.5 text-xs sm:grid-cols-4">
                {[
                  { label: 'PASS', val: data.summary.pass_count, cls: 'text-[var(--color-success)]' },
                  { label: 'FAIL', val: data.summary.fail_count, cls: 'text-[var(--color-danger)]' },
                  { label: 'BLOCKED', val: data.summary.blocked_count, cls: 'text-[var(--color-danger)]' },
                  { label: 'UNVERIFIED / NOT RUN', val: data.summary.unverified_count, cls: 'text-[var(--color-text-secondary)]' },
                ].map((c) => (
                  <div key={c.label} className="flex items-center justify-between gap-2 sm:block py-0.5">
                    <dt className="font-mono text-[10px] text-[var(--color-text-muted)]">{c.label}</dt>
                    <dd className={`font-mono text-xs font-semibold tabular-nums ${c.cls}`}>{c.val}</dd>
                  </div>
                ))}
              </dl>

              <p className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs text-[var(--color-text-secondary)]">
                เกณฑ์ตัดสิน 6 สถานะ: <span className="font-mono text-[var(--color-text)]">TEST_AFTER &gt; 0</span>{' '}
                เป็นเงื่อนไขเบื้องต้นเท่านั้น — สถานะ <span className="font-mono text-[var(--color-success)]">PASS</span>{' '}
                ต้องเกิดจาก Before ล้มเหลว, After ผ่านครบทุกเทสต์, และไม่มี regression
              </p>

              {attempts.length === 0 ? (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
                  ยังไม่มีรายละเอียด verification attempt ในรอบล่าสุด
                </div>
              ) : filteredAttempts.length === 0 ? (
                <div className="rounded-xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-center text-xs text-[var(--color-text-secondary)]">
                  ไม่พบ verification attempt ที่ตรงกับตัวกรองสถานะ {statusFilter}
                  {historySearch ? ` และคำค้น "${historySearch}"` : ''}
                </div>
              ) : (
                <div className="divide-y divide-[var(--color-border)]/60 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3">
                  {filteredAttempts.slice(0, 20).map((att, idx) => (
                    <div key={`${att.child_commit}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs">
                      <div className="min-w-0">
                        <p className="font-mono text-[11px] font-semibold text-[var(--color-text)]">
                          {att.parent_commit.slice(0, 8)} → {att.child_commit.slice(0, 8)}
                        </p>
                        <p className="truncate font-mono text-[10px] text-[var(--color-text-muted)]">
                          {att.changed_files.join(', ') || '—'} · reason={att.verification.reason || 'n/a'}
                        </p>
                      </div>
                      <div className="flex items-center gap-3 font-mono text-[11px] tabular-nums">
                        <span className="text-[var(--color-text-secondary)]">
                          BEFORE={att.verification.test_before_count}
                        </span>
                        <span className="text-[var(--color-text-secondary)]">
                          AFTER={att.verification.test_after_count}
                        </span>
                        <StatusMark status={att.verification.status} />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* 3. ENVIRONMENT STATUS */}
          {section === 'environment' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
                <div>
                  <p className="text-xs font-semibold text-[var(--color-text)]">
                    Isolated Workspace Environment &amp; PYTHONPATH Detection
                  </p>
                  <p className="font-mono text-[11px] text-[var(--color-text-muted)]">
                    {data.workspace_environment.repo_path || '.'}
                  </p>
                </div>
                {userRole === 'admin' && (
                  <button
                    type="button"
                    disabled={probingEnv}
                    onClick={() => void handleProbeEnvironment()}
                    className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-60"
                  >
                    <Terminal className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    <span>{probingEnv ? 'กำลังตรวจสอบ...' : 'Probe Workspace Env'}</span>
                  </button>
                )}
              </div>

              <dl className="divide-y divide-[var(--color-border)]/60 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs">
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Readiness</dt>
                  <dd><StatusMark status={data.workspace_environment.ready ? 'READY' : 'ATTENTION'} /></dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">src/ Layout Detected</dt>
                  <dd className="font-mono text-[var(--color-text)]">{data.workspace_environment.src_detected ? 'YES' : 'NO'}</dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">PYTHONPATH Entries</dt>
                  <dd className="font-mono text-[11px] text-[var(--color-accent)]">
                    {(data.workspace_environment.pythonpath_entries || []).join(', ') || '—'}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Local venv Detected</dt>
                  <dd className="font-mono text-[11px] text-[var(--color-text)]">
                    {data.workspace_environment.venv_detected ? 'YES (isolated)' : 'ON-DEMAND (per-repo during mining)'}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Tests vs Implementation Files</dt>
                  <dd className="font-mono tabular-nums text-[var(--color-text)]">
                    {data.workspace_environment.test_files_count ?? 0} tests / {data.workspace_environment.impl_files_count ?? 0} impl
                  </dd>
                </div>
              </dl>
            </div>
          )}

          {/* 4. TRAINING MONITOR */}
          {section === 'training' && (
            <div className="space-y-3">
              <dl className="divide-y divide-[var(--color-border)]/60 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs">
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Active Training Backend</dt>
                  <dd className="font-mono font-semibold text-[var(--color-text)]">
                    {data.training_monitor.active_backend}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">CUDA Hardware Gate</dt>
                  <dd>
                    <StatusMark
                      status={data.training_monitor.cuda_probe.cuda_available ? 'READY' : 'WAITING_FOR_CUDA'}
                    />
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">GPU Device / CUDA</dt>
                  <dd className="font-mono text-[11px] text-[var(--color-text-secondary)]">
                    {data.training_monitor.cuda_probe.cuda_available
                      ? `${data.training_monitor.cuda_probe.device_name || 'CUDA'} (CUDA ${data.training_monitor.cuda_probe.cuda_version || '?'})`
                      : data.training_monitor.cuda_probe.detail}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 py-2">
                  <dt className="text-[var(--color-text-muted)]">Silent CPU Fallback</dt>
                  <dd className="font-mono text-[11px] font-semibold text-[var(--color-danger)]">
                    {data.training_monitor.fallback_to_cpu_allowed ? 'ALLOWED' : 'BLOCKED (Explicit --cpu Only)'}
                  </dd>
                </div>
              </dl>

              {data.training_monitor.checkpoints.length === 0 ? (
                <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-xs text-[var(--color-text-secondary)]">
                  ยังไม่มี Checkpoint ที่ถูกฝึกในระบบ
                </div>
              ) : (
                <div className="overflow-x-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-[var(--color-border)] text-[11px] text-[var(--color-text-muted)]">
                      <tr>
                        <th className="px-3 py-2 font-medium">Checkpoint</th>
                        <th className="px-3 py-2 font-medium">Train / Val Loss</th>
                        <th className="px-3 py-2 font-medium">Status</th>
                        <th className="px-3 py-2 font-medium">SHA-256</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--color-border)]/60 font-mono text-[11px] tabular-nums">
                      {data.training_monitor.checkpoints.slice(0, 8).map((ck) => (
                        <tr key={ck.id}>
                          <td className="px-3 py-2 text-[var(--color-text)]">v{ck.version} · {ck.id.slice(0, 12)}</td>
                          <td className="px-3 py-2 text-[var(--color-text-secondary)]">
                            {Number(ck.train_loss || 0).toFixed(3)} / {Number(ck.val_loss || 0).toFixed(3)}
                          </td>
                          <td className="px-3 py-2 text-[var(--color-text-secondary)]">{ck.eval_status}</td>
                          <td className="px-3 py-2">
                            <StatusMark status={ck.sha256_verified ? 'VERIFIED' : 'UNVERIFIED'} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}

          {/* 5. SECURITY STATUS & LIFECYCLE AUDIT */}
          {section === 'security' && (
            <div className="space-y-3">
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-text)]">
                  <Lock className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                  <span>Read-Only Web Governance (ห้าม auto-approve Tier-2 หรือ git push/deploy จากหน้าเว็บ)</span>
                </div>
                <StatusMark status={data.security_status.status} />
              </div>

              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                {[
                  { label: 'PR Merged', ok: data.security_status.checks.pr_merged },
                  { label: 'Training Ticket Present', ok: data.security_status.checks.training_ticket_present },
                  { label: 'Admin Approved', ok: data.security_status.checks.admin_approved },
                  { label: 'Context <= 256', ok: data.security_status.checks.context_within_governance },
                  { label: 'CUDA GPU Ready', ok: data.security_status.checks.gpu_available },
                  { label: 'Manifest SHA-256', ok: data.security_status.checks.manifest_sha256_verified },
                  { label: 'Zero Data Leakage', ok: !data.security_status.checks.leakage_detected },
                  { label: 'Tier-2 Secret Configured', ok: data.security_status.tier2_secret_configured },
                ].map((chk) => (
                  <div
                    key={chk.label}
                    className="flex items-center justify-between rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-xs"
                  >
                    <span className="text-[var(--color-text-secondary)]">{chk.label}</span>
                    <StatusMark status={chk.ok ? 'PASS' : 'BLOCKED'} />
                  </div>
                ))}
              </div>

              {/* Lifecycle-partitioned Audit Counts & Events */}
              <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-[var(--color-text)]">
                    Audit Trail Partitioned by Lifecycle (TRAINING / EVALUATION / BACKUP / RESTORE)
                  </p>
                  <div className="flex flex-wrap gap-3 font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                    {(['TRAINING', 'EVALUATION', 'BACKUP', 'RESTORE'] as LifecycleStage[]).map((stage) => (
                      <span key={stage}>
                        {stage}: <strong className="text-[var(--color-text)]">{data.audit_lifecycle.counts[stage] ?? 0}</strong>
                      </span>
                    ))}
                  </div>
                </div>

                {data.audit_lifecycle.restricted_to_admin ? (
                  <p className="font-mono text-[11px] text-[var(--color-text-muted)]">
                    ADMIN ONLY: รายละเอียด Audit Log ถูกจำกัดสิทธิ์เฉพาะผู้ดูแลระบบ (ไม่มีการเปิดเผย secret หรือ ticket)
                  </p>
                ) : (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {(['TRAINING', 'EVALUATION', 'BACKUP', 'RESTORE'] as LifecycleStage[])
                      .filter((st) => lifecycleFilter === 'ALL' || lifecycleFilter === st)
                      .map((stage) => {
                        const rows = data.audit_lifecycle.events_by_stage[stage] || [];
                        return (
                          <div key={stage} className="rounded-lg border border-[var(--color-border)]/70 p-2.5">
                            <p className="font-mono text-[10px] font-semibold text-[var(--color-accent)]">
                              {stage} ({rows.length})
                            </p>
                            {rows.length === 0 ? (
                              <p className="mt-1 text-[11px] text-[var(--color-text-muted)]">ไม่มีเหตุการณ์ในหมวดนี้</p>
                            ) : (
                              <ul className="mt-1.5 space-y-1">
                                {rows.slice(0, 4).map((ev) => (
                                  <li key={ev.id} className="flex items-center justify-between gap-2 font-mono text-[10px]">
                                    <span className="truncate text-[var(--color-text)]">{ev.action}</span>
                                    <span className="shrink-0 text-[var(--color-text-muted)]">{ev.outcome}</span>
                                  </li>
                                ))}
                              </ul>
                            )}
                          </div>
                        );
                      })}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}

      <VerificationToast toast={toast} onDismiss={() => setToast(null)} />
    </section>
  );
}
