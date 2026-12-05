import { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Code2,
  FileCheck2,
  GitBranch,
  History,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  TestTube2,
  Wrench,
  XCircle,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type {
  AppScreen,
  IntelligenceWorkflowOverview,
  IntelligenceWorkflowRun,
  UserRole,
} from '../types';

export type VerificationStatus =
  | 'PASS'
  | 'FAIL'
  | 'BLOCKED'
  | 'PENDING'
  | 'PENDING_APPROVAL'
  | 'COMPLETED'
  | 'VERIFIED'
  | 'NOT RUN'
  | 'NO EVIDENCE'
  | 'UNVERIFIED';

interface RepositoryRepairViewProps {
  screen: Extract<AppScreen, 'inspect' | 'diff' | 'test' | 'evidence' | 'approval'>;
  nativeReady: boolean;
  token?: string | null;
  userRole?: UserRole;
  onNavigate: (screen: AppScreen) => void;
}

function normalizeStatus(raw: string | undefined | null): VerificationStatus {
  const up = String(raw || 'UNVERIFIED').toUpperCase();
  if (up === 'NO_EVIDENCE') return 'NO EVIDENCE';
  if (up === 'NOT_RUN') return 'NOT RUN';
  if (
    up === 'PASS' ||
    up === 'FAIL' ||
    up === 'BLOCKED' ||
    up === 'PENDING' ||
    up === 'PENDING_APPROVAL' ||
    up === 'COMPLETED' ||
    up === 'VERIFIED' ||
    up === 'NOT RUN' ||
    up === 'NO EVIDENCE' ||
    up === 'UNVERIFIED'
  ) {
    return up;
  }
  return 'UNVERIFIED';
}

function statusTextClass(status: VerificationStatus): string {
  if (status === 'PASS' || status === 'COMPLETED' || status === 'VERIFIED') {
    return 'text-[var(--color-success)]';
  }
  if (status === 'FAIL' || status === 'BLOCKED') {
    return 'text-[var(--color-danger)]';
  }
  if (status === 'PENDING' || status === 'PENDING_APPROVAL' || status === 'NO EVIDENCE') {
    return 'text-[var(--color-warning)]';
  }
  return 'text-[var(--color-text-secondary)]';
}

function StatusIndicator({ status }: { status: VerificationStatus }) {
  const Icon =
    status === 'PASS' || status === 'COMPLETED' || status === 'VERIFIED'
      ? CheckCircle2
      : status === 'FAIL' || status === 'BLOCKED'
        ? XCircle
        : status === 'PENDING' || status === 'PENDING_APPROVAL' || status === 'NO EVIDENCE'
          ? AlertTriangle
          : Clock3;
  return (
    <span className={`inline-flex items-center gap-1.5 font-mono text-[11px] font-semibold tabular-nums ${statusTextClass(status)}`}>
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{status}</span>
    </span>
  );
}

const SCREEN_COPY: Record<RepositoryRepairViewProps['screen'], {
  eyebrow: string;
  title: string;
  description: string;
  icon: typeof Search;
}> = {
  inspect: {
    eyebrow: 'Repository / Inspect',
    title: 'Inspect Repository',
    description: 'ตรวจโครงสร้าง AST, Dependency Graph และจุดบกพร่องจากฐานโค้ดจริงก่อนเสนอการซ่อม',
    icon: Search,
  },
  diff: {
    eyebrow: 'Repair / Review Diff',
    title: 'Code Diff Viewer',
    description: 'ตรวจ Diff และ SHA-256 Checksum จากการแก้ไขจริงเท่านั้น ก่อนอนุมัติให้นำไปใช้งาน',
    icon: Code2,
  },
  test: {
    eyebrow: 'Repair / Test Center',
    title: 'Test Center',
    description: 'ผลรัน Syntax, AST, Unit/Integration Tests และ Runtime Probe จริงจาก Workflow Engine',
    icon: TestTube2,
  },
  evidence: {
    eyebrow: 'Repair / Evidence',
    title: 'Evidence Center',
    description: 'รวบรวมหลักฐานที่มี SHA-256 ตรวจสอบย้อนกลับได้ หากไม่มีหลักฐานจะแสดง NO EVIDENCE',
    icon: FileCheck2,
  },
  approval: {
    eyebrow: 'Repair / Approval',
    title: 'Approval Center',
    description: 'Fail-Closed ApprovalGate — อนุมัติหรือปฏิเสธการแก้ไขไฟล์โดยอ้างอิง Diff และ Evidence จริง',
    icon: ShieldAlert,
  },
};

export function WorkflowStatusRail({
  run,
  onNavigate,
}: {
  run?: IntelligenceWorkflowRun | null;
  onNavigate: (screen: AppScreen) => void;
}) {
  const stageMap = new Map((run?.cycle || []).map((st) => [st.stage, normalizeStatus(st.status)]));
  const verificationStatus = run?.verification?.overall_status
    ? normalizeStatus(run.verification.overall_status)
    : 'NOT RUN';
  const evidenceStatus: VerificationStatus =
    run && run.evidence.length > 0 ? 'VERIFIED' : 'NO EVIDENCE';
  const evidenceDiffs = (run?.evidence || []).filter(
    (ev) => ev.kind === 'diff_preview' || ev.kind === 'applied_diff'
  );
  const diffStatus: VerificationStatus =
    evidenceDiffs.length > 0 ||
    (run?.tool_activity || []).some(
      (t) => Boolean(t.output && typeof t.output === 'object' && ('diffs' in t.output || 'changed_files' in t.output))
    )
      ? 'VERIFIED'
      : 'NO EVIDENCE';
  const approvalStatus: VerificationStatus = run
    ? run.status === 'PENDING_APPROVAL'
      ? 'PENDING_APPROVAL'
      : run.approved_by
        ? run.status === 'BLOCKED'
          ? 'BLOCKED'
          : 'PASS'
        : normalizeStatus(run.status)
    : 'PENDING';

  const steps: Array<{ label: string; screen?: AppScreen; status: VerificationStatus }> = [
    { label: 'Understand', status: stageMap.get('UNDERSTAND') || 'BLOCKED' },
    { label: 'Inspect', screen: 'inspect', status: stageMap.get('REASON') || 'BLOCKED' },
    { label: 'Execute / Act', screen: 'workspace', status: stageMap.get('ACT') || 'PENDING' },
    { label: 'Review Diff', screen: 'diff', status: diffStatus },
    { label: 'Test & Verify', screen: 'test', status: stageMap.get('VERIFY') || verificationStatus },
    { label: 'Evidence', screen: 'evidence', status: evidenceStatus },
    { label: 'Approval Gate', screen: 'approval', status: approvalStatus },
    { label: 'Verified Learn', status: stageMap.get('LEARN') || 'UNVERIFIED' },
  ];

  return (
    <section aria-labelledby="repair-workflow-title" className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)]/70 pb-3">
        <div>
          <p className="text-[11px] font-semibold tracking-wide text-[var(--color-accent)]">Core Intelligence Cycle</p>
          <h2 id="repair-workflow-title" className="mt-0.5 text-base font-semibold text-[var(--color-text)]">
            Understand → Reason → Act → Verify → Learn
          </h2>
        </div>
        <span className="font-mono text-[11px] text-[var(--color-text-muted)]">
          {run ? `Run ${run.id.slice(0, 8)} · ${run.permission_policy}` : 'fail-closed · NO EVIDENCE'}
        </span>
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {steps.map((step, index) => (
          <button
            key={step.label}
            type="button"
            disabled={!step.screen}
            onClick={() => step.screen && onNavigate(step.screen)}
            className="group flex min-h-[64px] min-w-0 items-start gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-left transition-colors enabled:hover:border-[var(--color-accent)]/50 enabled:hover:bg-[var(--color-surface-hover)] disabled:cursor-default"
          >
            <span className="font-mono text-xs font-semibold tabular-nums text-[var(--color-text-muted)]">
              0{index + 1}.
            </span>
            <span className="min-w-0 flex-1">
              <span className="block truncate text-xs font-semibold text-[var(--color-text)]">{step.label}</span>
              <span className="mt-1 block">
                <StatusIndicator status={step.status} />
              </span>
            </span>
            {step.screen && (
              <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)] transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            )}
          </button>
        ))}
      </div>
    </section>
  );
}

export function RepositoryRepairView({
  screen,
  nativeReady,
  token = null,
  userRole = 'user',
  onNavigate,
}: RepositoryRepairViewProps) {
  const copy = SCREEN_COPY[screen];
  const Icon = copy.icon;

  const [overview, setOverview] = useState<IntelligenceWorkflowOverview | null>(null);
  const [loading, setLoading] = useState(false);
  const [acting, setActing] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadOverview = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    try {
      const data = await apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', {
        token,
      });
      if (data && data.ok) {
        setOverview(data);
      }
    } catch {
      // Fail closed when offline or endpoint unavailable
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (!token) return undefined;
    let active = true;
    apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', { token })
      .then((data) => {
        if (!active || !data || !data.ok) return;
        setOverview(data);
      })
      .catch(() => {
        // Fail closed when offline or endpoint unavailable
      });
    return () => {
      active = false;
    };
  }, [token]);

  const activeRun = overview?.latest_run || null;

  async function handleReverify() {
    if (!token || !activeRun) return;
    setActing(true);
    setFeedback(null);
    try {
      await apiRequest(`/api/intelligence-workflow/runs/${activeRun.id}/verify`, {
        method: 'POST',
        token,
        body: { action: 'reverify' },
      });
      await loadOverview();
      setFeedback('ดำเนินการทวนสอบและตรวจ SHA-256 Evidence ใหม่เรียบร้อยแล้ว');
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถทวนสอบซ้ำได้');
    } finally {
      setActing(false);
    }
  }

  async function handleApproval(decision: 'approve' | 'reject') {
    if (!token || !activeRun) return;
    setActing(true);
    setFeedback(null);
    try {
      await apiRequest(`/api/intelligence-workflow/runs/${activeRun.id}/approve`, {
        method: 'POST',
        token,
        body: { decision },
      });
      await loadOverview();
      setFeedback(
        decision === 'approve'
          ? 'อนุมัติและรัน Verification Suite หลังแก้ไขไฟล์เรียบร้อยแล้ว'
          : 'ปฏิเสธคำขอแก้ไขไฟล์ตามหลัก Fail-Closed ApprovalGate แล้ว'
      );
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถส่งคำตัดสิน ApprovalGate ได้');
    } finally {
      setActing(false);
    }
  }

  const diffItems = (activeRun?.tool_activity || [])
    .map((item) => {
      const out = item.output as { diffs?: Record<string, string> } | undefined;
      const diffs = out?.diffs && typeof out.diffs === 'object' ? out.diffs : null;
      if (!diffs) return null;
      return {
        tool_id: item.tool_id,
        status: item.status,
        renderedDiff: Object.entries(diffs)
          .map(([file, diffText]) => `# ${file}\n${diffText}`)
          .join('\n\n'),
      };
    })
    .filter((x): x is { tool_id: string; status: string; renderedDiff: string } => Boolean(x && x.renderedDiff));
  const verification = activeRun?.verification || null;

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-5 px-4 py-5 pb-24 sm:px-6 sm:py-7 md:pb-8 lg:px-8">
      <header className="flex flex-col gap-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold tracking-wide text-[var(--color-accent)]">{copy.eyebrow}</p>
          <div className="mt-1.5 flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-accent)]">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h1 className="text-xl font-bold tracking-tight text-[var(--color-text)] sm:text-2xl">{copy.title}</h1>
              <p className="mt-1 max-w-2xl text-sm leading-6 text-[var(--color-text-secondary)]">{copy.description}</p>
            </div>
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-3">
          <StatusIndicator status={nativeReady ? 'PASS' : 'BLOCKED'} />
          <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
          <span className="text-xs text-[var(--color-text-muted)]">ZYRQUEN Native Core</span>
          {token && (
            <button
              type="button"
              disabled={loading}
              onClick={() => void loadOverview()}
              className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 whitespace-nowrap shrink-0"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              รีเฟรช
            </button>
          )}
        </div>
      </header>

      <WorkflowStatusRail run={activeRun} onNavigate={onNavigate} />

      {feedback && (
        <div role="status" className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 py-3 text-xs text-[var(--color-text)]">
          {feedback}
        </div>
      )}

      {/* Primary View-Specific Section */}
      {!activeRun ? (
        <section className="grid gap-4 lg:grid-cols-3">
          <div className="rounded-2xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] p-4 sm:p-5 lg:col-span-2">
            <div className="flex items-start gap-3">
              <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[var(--color-danger)]" aria-hidden="true" />
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-[var(--color-text)]">NO EVIDENCE — ยังไม่มี Workflow Run ที่ผ่านการตรวจสอบ</h2>
                <p className="mt-2 text-sm leading-6 text-[var(--color-text-secondary)]">
                  ยังไม่มีข้อมูล repository inspect, diff, test run หรือ SHA-256 evidence จาก backend จึงคงสถานะ BLOCKED / NO EVIDENCE / NOT RUN และไม่สร้างข้อมูลจำลองแทน
                </p>
              </div>
            </div>
          </div>
          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
            <div className="flex items-center gap-2 text-[var(--color-text)]">
              <GitBranch className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <h2 className="text-sm font-semibold">Repository Context</h2>
            </div>
            <dl className="mt-4 divide-y divide-[var(--color-border)]/60 text-xs">
              <div className="flex items-center justify-between py-2"><dt className="text-[var(--color-text-muted)]">Source</dt><dd className="font-mono text-[var(--color-warning)]">UNVERIFIED</dd></div>
              <div className="flex items-center justify-between py-2"><dt className="text-[var(--color-text-muted)]">Diff / Patch</dt><dd className="font-mono text-[var(--color-text-secondary)]">NO EVIDENCE</dd></div>
              <div className="flex items-center justify-between py-2"><dt className="text-[var(--color-text-muted)]">Tests</dt><dd className="font-mono text-[var(--color-text-secondary)]">NOT RUN</dd></div>
            </dl>
          </div>
        </section>
      ) : (
        <section className="grid gap-4 lg:grid-cols-3">
          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5 lg:col-span-2">
            {screen === 'inspect' && (
              <div>
                <h2 className="text-sm font-semibold text-[var(--color-text)]">
                  AST & Dependency Inspection ({activeRun.target_path || 'python_core'})
                </h2>
                <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
                  Intent: {activeRun.plan.intent} · Dependency edges: {activeRun.plan.dependency_analysis.edges.length}
                </p>
                <div className="mt-3 divide-y divide-[var(--color-border)]/60 text-xs">
                  {activeRun.plan.decomposition.map((step) => (
                    <div key={step.step_id} className="flex items-start justify-between gap-3 py-2.5">
                      <div>
                        <p className="font-semibold text-[var(--color-text)]">
                          <span className="font-mono text-[var(--color-accent)]">{step.step_id}</span> · {step.title}
                        </p>
                        <p className="mt-0.5 text-[var(--color-text-secondary)]">{step.rationale}</p>
                      </div>
                      <span className="shrink-0 font-mono text-[11px] text-[var(--color-text-muted)]">
                        {step.mutating ? 'MUTATING' : 'READ-ONLY'}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {screen === 'diff' && (
              <div>
                <h2 className="text-sm font-semibold text-[var(--color-text)]">
                  Proposed / Applied Code Diffs ({diffItems.length})
                </h2>
                {diffItems.length === 0 ? (
                  <p className="mt-3 text-xs text-[var(--color-warning)]">
                    NO EVIDENCE — รอบการทำงานนี้ไม่มีการแก้ไขไฟล์หรือสร้าง Diff Preview
                  </p>
                ) : (
                  <div className="mt-3 space-y-3">
                    {diffItems.map((item, idx) => (
                      <div key={idx} className="border-t border-[var(--color-border)]/60 pt-3 first:border-t-0 first:pt-0">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-mono font-semibold text-[var(--color-text)]">{item.tool_id}</span>
                          <StatusIndicator status={normalizeStatus(item.status)} />
                        </div>
                        <pre className="mt-2 max-h-64 overflow-x-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-[11px] leading-5 text-[var(--color-text)]">
                          {item.renderedDiff}
                        </pre>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {screen === 'test' && (
              <div>
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-[var(--color-text)]">Verification Engine Results</h2>
                  <button
                    type="button"
                    disabled={acting}
                    onClick={() => void handleReverify()}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60 whitespace-nowrap shrink-0"
                  >
                    <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    รันทวนสอบซ้ำ
                  </button>
                </div>
                <dl className="mt-3 divide-y divide-[var(--color-border)]/60 text-xs">
                  {[
                    { label: 'Syntax Check', status: verification?.syntax?.status },
                    { label: 'AST Structure', status: verification?.ast?.status },
                    { label: 'Type Annotations', status: verification?.typecheck?.status },
                    { label: 'Unit Tests', status: verification?.unit_tests?.status },
                    { label: 'Integration Tests', status: verification?.integration_tests?.status },
                    { label: 'Regression Baseline', status: verification?.regression?.status },
                    { label: 'Runtime Probe', status: verification?.runtime_results?.status },
                    { label: 'Evidence Integrity (SHA-256)', status: verification?.evidence_integrity?.status },
                  ].map((chk) => (
                    <div key={chk.label} className="flex items-center justify-between py-2">
                      <dt className="text-[var(--color-text-secondary)]">{chk.label}</dt>
                      <dd><StatusIndicator status={normalizeStatus(chk.status)} /></dd>
                    </div>
                  ))}
                </dl>
              </div>
            )}

            {screen === 'evidence' && (
              <div>
                <h2 className="text-sm font-semibold text-[var(--color-text)]">
                  SHA-256 Evidence Ledger ({activeRun.evidence.length})
                </h2>
                {activeRun.evidence.length === 0 ? (
                  <p className="mt-3 text-xs text-[var(--color-warning)]">
                    NO EVIDENCE — ไม่พบหลักฐาน SHA-256 สำหรับรอบการทำงานนี้
                  </p>
                ) : (
                  <div className="mt-3 divide-y divide-[var(--color-border)]/60">
                    {activeRun.evidence.map((ev) => (
                      <div key={ev.id} className="py-2.5 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[var(--color-text)]">{ev.label}</span>
                          <span className="font-mono text-[11px] text-[var(--color-text-muted)]">{ev.source}</span>
                        </div>
                        <p className="mt-1 truncate font-mono text-[11px] tabular-nums text-[var(--color-success)]">
                          sha256:{ev.sha256}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            {screen === 'approval' && (
              <div>
                <h2 className="text-sm font-semibold text-[var(--color-text)]">Fail-Closed ApprovalGate</h2>
                <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
                  Run Status: <span className="font-mono font-semibold">{activeRun.status}</span> · Policy: <span className="font-mono">{activeRun.permission_policy}</span>
                </p>
                {activeRun.status === 'PENDING_APPROVAL' ? (
                  <div className="mt-4 space-y-3 border-t border-[var(--color-border)]/60 pt-3">
                    <p className="text-xs text-[var(--color-text-secondary)]">
                      มีคำขอแก้ไขไฟล์หรือทรัพยากรที่รอการอนุมัติจากผู้ดูแลระบบก่อนดำเนินการจริง
                    </p>
                    {userRole === 'admin' ? (
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={acting}
                          onClick={() => void handleApproval('approve')}
                          className="min-h-[38px] rounded-xl bg-[var(--color-success)] px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60 whitespace-nowrap"
                        >
                          Approve & Verify
                        </button>
                        <button
                          type="button"
                          disabled={acting}
                          onClick={() => void handleApproval('reject')}
                          className="min-h-[38px] rounded-xl border border-[var(--color-danger)]/50 bg-[var(--color-surface)] px-4 text-xs font-semibold text-[var(--color-danger)] hover:bg-[var(--color-danger-bg)] disabled:opacity-60 whitespace-nowrap"
                        >
                          Reject
                        </button>
                      </div>
                    ) : (
                      <p className="font-mono text-xs font-semibold text-[var(--color-danger)]">
                        BLOCKED: ต้องใช้สิทธิ์ Admin ในการอนุมัติคำขอนี้
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="mt-3 text-xs text-[var(--color-text-secondary)]">
                    ไม่มีรายการรอตัดสินใจในรอบล่าสุด ({activeRun.approved_by ? `ผู้ตัดสิน: ${activeRun.approved_by} (${activeRun.status})` : activeRun.status})
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Right Context Panel: Source Separation & Run Metadata */}
          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
            <div className="flex items-center gap-2 text-[var(--color-text)]">
              <GitBranch className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <h2 className="text-sm font-semibold">Intelligence Source Separation</h2>
            </div>
            <dl className="mt-3 divide-y divide-[var(--color-border)]/60 text-xs">
              <div className="flex items-center justify-between py-2">
                <dt className="text-[var(--color-text-muted)]">Native Model</dt>
                <dd className="font-mono text-[var(--color-text)]">{activeRun.source_attribution.native_model.status}</dd>
              </div>
              <div className="flex items-center justify-between py-2">
                <dt className="text-[var(--color-text-muted)]">Workflow Engine</dt>
                <dd className="font-mono text-[var(--color-success)]">{activeRun.source_attribution.workflow_engine.status}</dd>
              </div>
              <div className="flex items-center justify-between py-2">
                <dt className="text-[var(--color-text-muted)]">Verified Memory</dt>
                <dd className="font-mono text-[var(--color-text)]">{activeRun.source_attribution.verified_memory.status}</dd>
              </div>
              <div className="flex items-center justify-between py-2">
                <dt className="text-[var(--color-text-muted)]">Execution Mode</dt>
                <dd className="font-mono text-[var(--color-accent)]">
                  {activeRun.source_attribution.provenance?.execution_mode || 'NATIVE_FIRST'}
                </dd>
              </div>
              {activeRun.source_attribution.external_runtime?.used && (
                <div className="flex items-center justify-between py-2">
                  <dt className="text-[var(--color-text-muted)]">External Advisory</dt>
                  <dd className="font-mono text-[var(--color-warning)]">ADVISORY_ONLY</dd>
                </div>
              )}
            </dl>
          </div>
        </section>
      )}

      {/* Bottom 4 Summary Cards */}
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="สถานะการตรวจสอบ">
        {[
          {
            label: 'Inspect output',
            status: activeRun ? normalizeStatus(activeRun.cycle.find((s) => s.stage === 'REASON')?.status) : ('BLOCKED' as VerificationStatus),
            icon: Search,
          },
          {
            label: 'Patch / diff',
            status: diffItems.length > 0 ? ('VERIFIED' as VerificationStatus) : ('NO EVIDENCE' as VerificationStatus),
            icon: Wrench,
          },
          {
            label: 'Test execution',
            status: verification?.overall_status ? normalizeStatus(verification.overall_status) : ('NOT RUN' as VerificationStatus),
            icon: TestTube2,
          },
          {
            label: 'Audit trail',
            status: activeRun && activeRun.evidence.length > 0 ? ('VERIFIED' as VerificationStatus) : ('PENDING' as VerificationStatus),
            icon: History,
          },
        ].map((item) => {
          const ItemIcon = item.icon;
          return (
            <div key={item.label} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4">
              <ItemIcon className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <p className="mt-3 text-xs font-medium text-[var(--color-text-secondary)]">{item.label}</p>
              <div className="mt-1.5">
                <StatusIndicator status={item.status} />
              </div>
            </div>
          );
        })}
      </section>
    </div>
  );
}
