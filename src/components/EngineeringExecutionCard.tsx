import { useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock3,
  Code2,
  ExternalLink,
  FileCheck2,
  FolderGit2,
  GitBranch,
  Shield,
  ShieldCheck,
  TestTube2,
  XCircle,
} from 'lucide-react';
import { ApiError, apiRequest } from '../lib/api';
import type { AppScreen, IntelligenceWorkflowRun, UserRole } from '../types';

interface EngineeringExecutionCardProps {
  token: string | null;
  userRole: UserRole;
  run: IntelligenceWorkflowRun | null;
  defaultExpanded?: boolean;
  onRunUpdated?: (updatedRun: IntelligenceWorkflowRun) => void;
  onNavigate?: (screen: AppScreen) => void;
}

type CardTab = 'summary' | 'diff' | 'evidence';

function normalizeStatus(raw: string | undefined | null): string {
  const up = String(raw || 'UNVERIFIED').toUpperCase();
  if (up === 'NO_EVIDENCE') return 'NO EVIDENCE';
  if (up === 'NOT_RUN') return 'NOT RUN';
  return up;
}

function statusPillClasses(raw: string | undefined | null): string {
  const up = normalizeStatus(raw);
  if (up === 'PASS' || up === 'VERIFIED' || up === 'COMPLETED' || up === 'ACTIVE') {
    return 'border-[var(--color-success)]/40 bg-[var(--color-success-bg)] text-[var(--color-success)]';
  }
  if (up === 'FAIL' || up === 'BLOCKED' || up === 'REJECTED') {
    return 'border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] text-[var(--color-danger)]';
  }
  if (up === 'PENDING_APPROVAL' || up === 'NO EVIDENCE') {
    return 'border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] text-[var(--color-warning)]';
  }
  return 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)]';
}

function StatusGlyph({ status }: { status: string | undefined | null }) {
  const up = normalizeStatus(status);
  if (up === 'PASS' || up === 'VERIFIED' || up === 'COMPLETED' || up === 'ACTIVE') {
    return <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-success)]" aria-hidden="true" />;
  }
  if (up === 'FAIL' || up === 'BLOCKED' || up === 'REJECTED') {
    return <XCircle className="h-3.5 w-3.5 shrink-0 text-[var(--color-danger)]" aria-hidden="true" />;
  }
  if (up === 'PENDING_APPROVAL' || up === 'NO EVIDENCE') {
    return <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--color-warning)]" aria-hidden="true" />;
  }
  return <Clock3 className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />;
}

export function EngineeringExecutionCard({
  token,
  userRole,
  run,
  defaultExpanded = false,
  onRunUpdated,
  onNavigate,
}: EngineeringExecutionCardProps) {
  const [expanded, setExpanded] = useState(defaultExpanded);
  const [activeTab, setActiveTab] = useState<CardTab>('summary');
  const [acting, setActing] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'info' | 'error'; text: string } | null>(null);

  const unifiedDiffText = useMemo(() => {
    if (!run) return '';
    if (run.diff_summary?.unified_diff) return run.diff_summary.unified_diff;
    const toolDiffs = (run.tool_activity || [])
      .map((item) => {
        const out = item.output as { diffs?: Record<string, string> } | undefined;
        if (!out?.diffs) return '';
        return Object.entries(out.diffs)
          .map(([file, text]) => `# ${file}\n${text}`)
          .join('\n\n');
      })
      .filter(Boolean);
    return toolDiffs.join('\n\n');
  }, [run]);

  if (!run) {
    return null;
  }

  const normalizedRunStatus = normalizeStatus(run.status);
  const hasRealDiff = Boolean(
    unifiedDiffText.trim().length > 0 &&
      (!run.diff_summary || !run.diff_summary.is_empty)
  );
  const unitTests = run.verification?.unit_tests as
    | {
        status?: string;
        command?: string;
        stdout?: string;
        stderr?: string;
        exit_code?: number | null;
      }
    | undefined;
  const canCurate =
    normalizedRunStatus === 'PASS' && Boolean(run.verification?.can_claim_success);

  async function handleApprovalDecision(decision: 'approve' | 'reject') {
    if (!token || !run) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
        `/api/intelligence-workflow/runs/${run.id}/approve`,
        {
          method: 'POST',
          token,
          body: {
            decision,
            approvalId: run.tier2_approval?.approval_id,
            expectedDiffSha256: run.diff_summary?.diff_sha256 || undefined,
          },
        }
      );
      if (res.run) {
        onRunUpdated?.(res.run);
        setExpanded(true);
        setActiveTab('evidence');
      }
      setFeedback({
        kind: 'info',
        text:
          decision === 'approve'
            ? 'อนุมัติผ่าน Tier-2 HMAC และรัน Verification Suite เรียบร้อยแล้ว'
            : 'ปฏิเสธการแก้ไขตามหลัก Fail-Closed ApprovalGate แล้ว',
      });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof ApiError ? err.message : 'ไม่สามารถดำเนินการ ApprovalGate ได้',
      });
    } finally {
      setActing(false);
    }
  }

  async function handleReverify() {
    if (!token || !run) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
        `/api/intelligence-workflow/runs/${run.id}/verify`,
        {
          method: 'POST',
          token,
          body: { action: 'reverify' },
        }
      );
      if (res.run) {
        onRunUpdated?.(res.run);
      }
      setFeedback({ kind: 'info', text: 'ทวนสอบและตรวจ SHA-256 Evidence ใหม่เรียบร้อยแล้ว' });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof ApiError ? err.message : 'ไม่สามารถทวนสอบซ้ำได้',
      });
    } finally {
      setActing(false);
    }
  }

  async function handleCurateToMemory() {
    if (!token || !run || !canCurate) return;
    setActing(true);
    setFeedback(null);
    try {
      await apiRequest('/api/intelligence-workflow/learning/curate', {
        method: 'POST',
        token,
        body: {
          runId: run.id,
          verifiedByRunner: true,
          independentVerificationPassed: true,
        },
      });
      setFeedback({ kind: 'info', text: 'บันทึกเข้า Verified Memory Queue เรียบร้อยแล้ว' });
    } catch (err) {
      setFeedback({
        kind: 'error',
        text: err instanceof ApiError ? err.message : 'ไม่สามารถบันทึกเข้า Verified Memory ได้',
      });
    } finally {
      setActing(false);
    }
  }

  return (
    <section
      aria-label="Autonomous Engineering Execution Status"
      className="zyrq-glass-card min-w-0 w-full overflow-hidden rounded-2xl px-3.5 py-3 text-xs text-[var(--color-text)]"
    >
      {/* Compact Header Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">
          <span
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold ${statusPillClasses(normalizedRunStatus)}`}
          >
            <StatusGlyph status={normalizedRunStatus} />
            <span>{normalizedRunStatus}</span>
          </span>

          <div className="min-w-0 flex-1">
            <p className="truncate font-medium text-[var(--color-text)]">{run.command}</p>
            <p className="truncate font-mono text-[10px] text-[var(--color-text-muted)] tabular-nums">
              {run.repo_context?.repo_path || run.target_path || 'python_core'}
              {run.repo_context?.branch ? ` · ${run.repo_context.branch}` : ''}
              {run.repo_context?.head ? ` (${run.repo_context.head.slice(0, 7)})` : ''}
            </p>
          </div>
        </div>

        {/* Compact 5-Stage Progress Indicator + Expand Toggle */}
        <div className="flex shrink-0 items-center gap-2">
          <div
            aria-label="Workflow 5-stage progress"
            className="hidden items-center gap-1 sm:flex"
          >
            {(run.cycle || []).map((st) => {
              const stLabel = normalizeStatus(st.status);
              const dotClass =
                stLabel === 'PASS' || stLabel === 'VERIFIED' || stLabel === 'COMPLETED'
                  ? 'bg-[var(--color-success)]'
                  : stLabel === 'FAIL' || stLabel === 'BLOCKED' || stLabel === 'REJECTED'
                    ? 'bg-[var(--color-danger)]'
                    : stLabel === 'PENDING_APPROVAL'
                      ? 'bg-[var(--color-warning)]'
                      : 'bg-[var(--color-text-muted)]/50';
              return (
                <span
                  key={st.stage}
                  title={`${st.stage}: ${stLabel}`}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)]/70 bg-[var(--color-surface)]/80 px-1.5 py-0.5 font-mono text-[9px] text-[var(--color-text-secondary)]"
                >
                  <span className={`h-1.5 w-1.5 rounded-full ${dotClass}`} />
                  {st.stage.slice(0, 1)}
                </span>
              );
            })}
          </div>

          <button
            type="button"
            aria-expanded={expanded}
            onClick={() => setExpanded((prev) => !prev)}
            className="inline-flex min-h-[36px] items-center gap-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/85 px-2.5 text-[11px] font-medium text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-accent)] whitespace-nowrap"
          >
            <span>{expanded ? 'ซ่อนรายละเอียด' : 'Diff & Evidence'}</span>
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {/* Inline Fail-Closed ApprovalGate when patch awaits admin */}
      {normalizedRunStatus === 'PENDING_APPROVAL' && (
        <div className="mt-2.5 flex flex-col gap-2 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] px-3 py-2.5 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <p className="font-semibold text-[var(--color-text)]">
              Fail-Closed ApprovalGate · รอผู้ดูแลอนุมัติก่อนแก้ไฟล์จริง
            </p>
            <p className="mt-0.5 truncate font-mono text-[10px] text-[var(--color-text-secondary)]">
              {run.diff_summary?.diff_sha256
                ? `diff_sha256: ${run.diff_summary.diff_sha256.slice(0, 16)}…`
                : 'Isolated workspace patch prepared'}
            </p>
          </div>
          {userRole === 'admin' && token ? (
            <div className="flex shrink-0 flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={acting}
                onClick={() => void handleApprovalDecision('approve')}
                className="min-h-[36px] rounded-lg bg-[var(--color-success)] px-3 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50 whitespace-nowrap"
              >
                {acting ? 'กำลังดำเนินการ...' : 'Approve & Verify'}
              </button>
              <button
                type="button"
                disabled={acting}
                onClick={() => void handleApprovalDecision('reject')}
                className="min-h-[36px] rounded-lg border border-[var(--color-danger)]/50 bg-[var(--color-surface)] px-3 text-[11px] font-semibold text-[var(--color-danger)] hover:bg-[var(--color-danger-bg)] disabled:opacity-50 whitespace-nowrap"
              >
                Reject
              </button>
            </div>
          ) : (
            <span className="font-mono text-[10px] font-semibold text-[var(--color-danger)]">
              ADMIN APPROVAL REQUIRED
            </span>
          )}
        </div>
      )}

      {feedback && (
        <p
          role={feedback.kind === 'error' ? 'alert' : 'status'}
          className={`mt-2 rounded-lg border px-2.5 py-1.5 text-[11px] ${
            feedback.kind === 'error'
              ? 'border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
              : 'border-[var(--color-success)]/40 bg-[var(--color-success-bg)] text-[var(--color-success)]'
          }`}
        >
          {feedback.text}
        </p>
      )}

      {/* Expandable Diff, Tests & Evidence */}
      {expanded && (
        <div className="mt-3 space-y-3 border-t border-[var(--color-border)]/70 pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1" role="tablist" aria-label="Execution Details">
              {(
                [
                  { id: 'summary', label: '5-Stage Cycle' },
                  { id: 'diff', label: `Code Diff${hasRealDiff ? ` (${run.diff_summary?.changed_files?.length || 1})` : ''}` },
                  { id: 'evidence', label: `Tests & Evidence (${run.evidence?.length || 0})` },
                ] as Array<{ id: CardTab; label: string }>
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`min-h-[32px] rounded-lg border px-2.5 text-[11px] font-medium transition-colors ${
                    activeTab === tab.id
                      ? 'border-[var(--color-accent)]/50 bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface)] hover:text-[var(--color-text)]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {onNavigate && (
              <div className="flex flex-wrap items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => onNavigate('inspect')}
                  className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2 text-[10px] font-medium text-[var(--color-text-secondary)] hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
                >
                  <FolderGit2 className="h-3 w-3" aria-hidden="true" />
                  Repo
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('diff')}
                  className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2 text-[10px] font-medium text-[var(--color-text-secondary)] hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
                >
                  <Code2 className="h-3 w-3" aria-hidden="true" />
                  Diff
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('evidence')}
                  className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2 text-[10px] font-medium text-[var(--color-text-secondary)] hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
                >
                  <FileCheck2 className="h-3 w-3" aria-hidden="true" />
                  Evidence
                </button>
                {normalizedRunStatus === 'PENDING_APPROVAL' && (
                  <button
                    type="button"
                    onClick={() => onNavigate('approval')}
                    className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] px-2 text-[10px] font-medium text-[var(--color-warning)]"
                  >
                    <Shield className="h-3 w-3" aria-hidden="true" />
                    Governance
                  </button>
                )}
              </div>
            )}
          </div>

          {activeTab === 'summary' && (
            <div className="space-y-2">
              <div className="grid gap-1.5 sm:grid-cols-5">
                {(run.cycle || []).map((st) => (
                  <div
                    key={st.stage}
                    className="rounded-xl border border-[var(--color-border)]/80 bg-[var(--color-surface)]/80 p-2"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-mono text-[10px] font-bold text-[var(--color-text)]">
                        {st.stage}
                      </span>
                      <StatusGlyph status={st.status} />
                    </div>
                    <p className="mt-1 line-clamp-2 text-[10px] leading-4 text-[var(--color-text-secondary)]">
                      {st.summary}
                    </p>
                  </div>
                ))}
              </div>
              {run.plan?.tool_orchestration && (
                <div className="rounded-xl border border-[var(--color-border)]/80 bg-[var(--color-surface)]/80 px-3 py-2.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold text-[11px] text-[var(--color-text)]">
                      Chat Orchestrator · {run.plan.tool_orchestration.step_count || 0} Tool step(s)
                    </p>
                    <span className="font-mono text-[9px] text-[var(--color-text-muted)]">
                      {run.plan.tool_orchestration.execution_policy || 'Governed execution'}
                    </span>
                  </div>
                  {(run.plan.tool_orchestration.selected_capabilities || []).length > 0 ? (
                    <ul className="mt-2 space-y-1.5">
                      {run.tool_activity
                        .filter((item) => Boolean(item.orchestration_run_id))
                        .map((item) => (
                          <li
                            key={item.step_id || item.tool_id}
                            className="flex min-w-0 items-start justify-between gap-2 rounded-lg border border-[var(--color-border)]/60 bg-[var(--color-background)]/50 px-2.5 py-2"
                          >
                            <div className="min-w-0">
                              <p className="break-all font-mono text-[10px] font-semibold text-[var(--color-text)]">
                                {item.tool_id}
                              </p>
                              <p className="mt-0.5 text-[10px] leading-4 text-[var(--color-text-secondary)]">
                                {item.summary}
                              </p>
                              {item.evidence_sha256 && (
                                <p className="mt-1 break-all font-mono text-[9px] text-[var(--color-text-muted)]">
                                  SHA-256 {item.evidence_sha256.slice(0, 16)}…
                                </p>
                              )}
                            </div>
                            <span className="inline-flex shrink-0 items-center gap-1 font-mono text-[9px]">
                              <StatusGlyph status={item.status} />
                              {normalizeStatus(item.status)}
                            </span>
                          </li>
                        ))}
                    </ul>
                  ) : (
                    <p className="mt-1 text-[10px] text-[var(--color-text-secondary)]">
                      ยังไม่มี Tool invocation ที่บันทึกได้ในรอบนี้
                    </p>
                  )}
                  {(run.plan.tool_orchestration.skipped_candidates || []).length > 0 && (
                    <p className="mt-2 text-[10px] text-[var(--color-text-muted)]">
                      ข้าม Capability ที่ไม่ผ่านเงื่อนไขความปลอดภัย {run.plan.tool_orchestration.skipped_candidates.length} รายการ
                    </p>
                  )}
                </div>
              )}
              {run.plan?.root_cause_analysis?.length > 0 && (
                <div className="rounded-xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] px-3 py-2 text-[11px]">
                  <p className="font-semibold text-[var(--color-danger)]">Root Cause Findings</p>
                  <ul className="mt-1 space-y-0.5 font-mono text-[10px] text-[var(--color-text)]">
                    {run.plan.root_cause_analysis.map((rc, idx) => (
                      <li key={idx}>
                        • {rc.root_cause || 'defect'}: {rc.detail || rc.target_file}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {activeTab === 'diff' && (
            <div className="space-y-2">
              {run.diff_summary?.diff_sha256 && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface)] px-2.5 py-1.5 font-mono text-[10px]">
                  <span className="text-[var(--color-text-secondary)]">
                    +{run.diff_summary.additions} / -{run.diff_summary.deletions} ·{' '}
                    {run.diff_summary.changed_files.join(', ')}
                  </span>
                  <span className="truncate text-[var(--color-success)]">
                    sha256:{run.diff_summary.diff_sha256.slice(0, 16)}
                  </span>
                </div>
              )}
              {hasRealDiff ? (
                <pre className="zyrq-code-scroll max-h-60 overflow-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-2.5 font-mono text-[11px] leading-5">
                  {unifiedDiffText.split('\n').map((line, i) => {
                    const lineClass = line.startsWith('+')
                      ? 'text-[var(--color-success)]'
                      : line.startsWith('-')
                        ? 'text-[var(--color-danger)]'
                        : line.startsWith('@@')
                          ? 'text-[var(--color-accent)]'
                          : 'text-[var(--color-text-secondary)]';
                    return (
                      <div key={i} className={lineClass}>
                        {line}
                      </div>
                    );
                  })}
                </pre>
              ) : (
                <p className="rounded-xl border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] px-3 py-2 text-[11px] text-[var(--color-warning)]">
                  NO EVIDENCE — ยังไม่มี Code Diff ที่สร้างจาก Isolated Workspace สำหรับรอบนี้
                </p>
              )}
              {onNavigate && (
                <button
                  type="button"
                  onClick={() => onNavigate('diff')}
                  className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-accent)] hover:border-[var(--color-accent)]"
                >
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                  <span>เปิด Code Diff Viewer เต็ม</span>
                </button>
              )}
            </div>
          )}

          {activeTab === 'evidence' && (
            <div className="space-y-2.5">
              <div className="grid gap-1.5 sm:grid-cols-2">
                {[
                  { label: 'Syntax Check', status: run.verification?.syntax?.status || 'NO_EVIDENCE' },
                  { label: 'AST & Safety', status: run.verification?.ast?.status || 'NO_EVIDENCE' },
                  { label: 'Unit Tests', status: unitTests?.status || 'NOT RUN' },
                  { label: 'Regression Baseline', status: run.verification?.regression?.status || 'UNVERIFIED' },
                  { label: 'Evidence Integrity', status: run.verification?.evidence_integrity?.status || 'NO_EVIDENCE' },
                ].map((chk) => (
                  <div
                    key={chk.label}
                    className="flex items-center justify-between rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface)] px-2.5 py-1.5"
                  >
                    <span className="text-[11px] text-[var(--color-text-secondary)]">{chk.label}</span>
                    <span className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold">
                      <StatusGlyph status={chk.status} />
                      {normalizeStatus(chk.status)}
                    </span>
                  </div>
                ))}
              </div>

              {unitTests?.command && (
                <div className="rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface)] p-2.5 font-mono text-[10px]">
                  <div className="flex items-center justify-between gap-2 text-[var(--color-text)]">
                    <span className="inline-flex items-center gap-1 font-semibold">
                      <TestTube2 className="h-3 w-3 text-[var(--color-accent)]" aria-hidden="true" />
                      {unitTests.command}
                    </span>
                    {unitTests.exit_code !== undefined && unitTests.exit_code !== null && (
                      <span>exit={unitTests.exit_code}</span>
                    )}
                  </div>
                  {(unitTests.stdout || unitTests.stderr) && (
                    <pre className="mt-1.5 max-h-28 overflow-auto whitespace-pre-wrap text-[10px] text-[var(--color-text-secondary)]">
                      {unitTests.stdout || unitTests.stderr}
                    </pre>
                  )}
                </div>
              )}

              {run.evidence_manifest?.manifest_sha256 && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--color-success)]/30 bg-[var(--color-success-bg)] px-2.5 py-1.5 font-mono text-[10px]">
                  <span className="inline-flex items-center gap-1 font-semibold text-[var(--color-success)]">
                    <GitBranch className="h-3 w-3" aria-hidden="true" />
                    Immutable Manifest SHA-256
                  </span>
                  <span className="truncate text-[var(--color-text)]">
                    {run.evidence_manifest.manifest_sha256}
                  </span>
                </div>
              )}

              {token && (
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    disabled={acting}
                    onClick={() => void handleReverify()}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-50"
                  >
                    <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    <span>ทวนสอบซ้ำ (Reverify)</span>
                  </button>
                  <button
                    type="button"
                    disabled={acting || !canCurate}
                    onClick={() => void handleCurateToMemory()}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] disabled:opacity-45"
                  >
                    <BookOpen className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    <span>Curate เข้า Verified Memory</span>
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
