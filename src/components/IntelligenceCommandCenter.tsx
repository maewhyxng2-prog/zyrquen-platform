import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  Clock3,
  Code2,
  Cpu,
  Database,
  FileCheck2,
  FolderGit2,
  GitBranch,
  Play,
  RefreshCw,
  Shield,
  ShieldCheck,
  Terminal,
  TestTube2,
  Wrench,
  XCircle,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type {
  AppScreen,
  IntelligenceCycleItem,
  IntelligenceSourceSeparation,
  IntelligenceWorkflowOverview,
  IntelligenceWorkflowRun,
  UserRole,
} from '../types';

interface IntelligenceCommandCenterProps {
  token: string | null;
  userRole: UserRole;
  nativeReady: boolean;
  selectedRunId?: string | null;
  onSelectRunId?: (runId: string | null) => void;
  onNavigate: (screen: AppScreen) => void;
}

type CenterTab = 'plan' | 'tools' | 'verify' | 'learning';

function normalizeStatusLabel(raw: string | undefined | null): string {
  const up = String(raw || 'UNVERIFIED').toUpperCase();
  if (up === 'NO_EVIDENCE') return 'NO EVIDENCE';
  return up;
}

function statusToneClass(raw: string | undefined | null): string {
  const up = normalizeStatusLabel(raw);
  if (up === 'PASS' || up === 'VERIFIED' || up === 'COMPLETED' || up === 'ACTIVE' || up === 'READY' || up === 'PROMOTED') {
    return 'text-[var(--color-success)]';
  }
  if (up === 'FAIL' || up === 'BLOCKED' || up === 'REJECTED') {
    return 'text-[var(--color-danger)]';
  }
  if (up === 'PENDING_APPROVAL' || up === 'NO EVIDENCE' || up === 'ADVISORY_ONLY') {
    return 'text-[var(--color-warning)]';
  }
  return 'text-[var(--color-text-secondary)]';
}

function StatusIcon({ status }: { status: string | undefined | null }) {
  const up = normalizeStatusLabel(status);
  if (up === 'PASS' || up === 'VERIFIED' || up === 'COMPLETED' || up === 'ACTIVE' || up === 'READY' || up === 'PROMOTED') {
    return <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-success)]" aria-hidden="true" />;
  }
  if (up === 'FAIL' || up === 'BLOCKED' || up === 'REJECTED') {
    return <XCircle className="h-3.5 w-3.5 shrink-0 text-[var(--color-danger)]" aria-hidden="true" />;
  }
  if (up === 'PENDING_APPROVAL' || up === 'NO EVIDENCE' || up === 'ADVISORY_ONLY') {
    return <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--color-warning)]" aria-hidden="true" />;
  }
  return <Clock3 className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />;
}

const DEFAULT_CYCLE: IntelligenceCycleItem[] = [
  { stage: 'UNDERSTAND', status: 'NOT RUN', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Awaiting command input', started_at: '', finished_at: '', evidence_hash: null },
  { stage: 'REASON', status: 'NOT RUN', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Awaiting problem decomposition', started_at: '', finished_at: '', evidence_hash: null },
  { stage: 'ACT', status: 'NOT RUN', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Permission-gated execution', started_at: '', finished_at: '', evidence_hash: null },
  { stage: 'VERIFY', status: 'NO_EVIDENCE', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'NO EVIDENCE: Test runner has not executed yet', started_at: '', finished_at: '', evidence_hash: null },
  { stage: 'LEARN', status: 'UNVERIFIED', intelligence_source: 'Verified Memory', intelligence_class: 'Validated Context and Knowledge', summary: 'Learns only after verification passes', started_at: '', finished_at: '', evidence_hash: null },
];

export function IntelligenceCommandCenter({
  token,
  userRole,
  nativeReady,
  selectedRunId = null,
  onSelectRunId,
  onNavigate,
}: IntelligenceCommandCenterProps) {
  const [overview, setOverview] = useState<IntelligenceWorkflowOverview | null>(null);
  const [internalRunId, setInternalRunId] = useState<string | null>(selectedRunId);
  const [activeTab, setActiveTab] = useState<CenterTab>('plan');

  const [command, setCommand] = useState('');
  const [targetPath, setTargetPath] = useState('python_core');
  const [permissionPolicy, setPermissionPolicy] = useState<'approval_required' | 'read_only'>('approval_required');
  const [submitting, setSubmitting] = useState(false);
  const [acting, setActing] = useState(false);
  const [tier2Confirmed, setTier2Confirmed] = useState(false);
  const [feedback, setFeedback] = useState<{ kind: 'error' | 'info'; message: string } | null>(null);

  const effectiveRunId = onSelectRunId ? selectedRunId : internalRunId;
  const selectRun = useCallback(
    (runId: string | null) => {
      setInternalRunId(runId);
      onSelectRunId?.(runId);
    },
    [onSelectRunId]
  );

  const activeRun: IntelligenceWorkflowRun | null =
    (effectiveRunId && overview?.runs.find((r) => r.id === effectiveRunId)) ||
    overview?.latest_run ||
    null;

  const loadOverview = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', {
        token,
      });
      if (data && data.ok) {
        setOverview(data);
      }
    } catch {
      // Fail closed when endpoint is absent or unreachable in isolated test harnesses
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
        // Fail closed when endpoint is absent or unreachable in isolated test harnesses
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function handleRunWorkflow(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    const trimmed = command.trim();
    if (!trimmed) {
      setFeedback({ kind: 'error', message: 'กรุณาระบุคำสั่งวิศวกรรมก่อนเริ่ม Intelligence Cycle' });
      return;
    }
    setSubmitting(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun; error?: string }>(
        '/api/intelligence-workflow/commands',
        {
          method: 'POST',
          token,
          body: {
            command: trimmed,
            targetPath: targetPath.trim() || 'python_core',
            permissionPolicy,
            mode: 'auto',
          },
        }
      );
      if (res.run) {
        selectRun(res.run.id);
        setCommand('');
        if (res.run.status === 'PENDING_APPROVAL') {
          setActiveTab('tools');
        } else if (res.run.status === 'FAIL' || res.run.status === 'NO_EVIDENCE') {
          setActiveTab('verify');
        }
      }
      await loadOverview();
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: err instanceof ApiError ? err.message : 'ไม่สามารถดำเนิน Intelligence Workflow ได้',
      });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApprovalDecision(decision: 'approve' | 'reject') {
    if (!token || !activeRun) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
        `/api/intelligence-workflow/runs/${activeRun.id}/approve`,
        {
          method: 'POST',
          token,
          body: { decision },
        }
      );
      if (res.run) {
        selectRun(res.run.id);
        setActiveTab('verify');
      }
      await loadOverview();
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: err instanceof ApiError ? err.message : 'การอนุมัติไม่สำเร็จ',
      });
    } finally {
      setActing(false);
    }
  }

  async function handleReverify() {
    if (!token || !activeRun) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
        `/api/intelligence-workflow/runs/${activeRun.id}/verify`,
        {
          method: 'POST',
          token,
          body: { action: 'reverify' },
        }
      );
      if (res.run) selectRun(res.run.id);
      await loadOverview();
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: err instanceof ApiError ? err.message : 'ไม่สามารถทวนสอบซ้ำได้',
      });
    } finally {
      setActing(false);
    }
  }

  async function handleTrainCandidate() {
    if (!token) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; candidate_checkpoint?: { id?: string; version?: number }; retention_evaluation?: { retention_score?: number; catastrophic_forgetting_detected?: boolean } }>(
        '/api/intelligence-workflow/learning/train',
        {
          method: 'POST',
          token,
          body: { tier2Authorized: tier2Confirmed },
        }
      );
      setFeedback({
        kind: 'info',
        message: `สร้าง Candidate Checkpoint ${res.candidate_checkpoint?.id || ''} (retention=${res.retention_evaluation?.retention_score ?? 'N/A'}) โดยยังไม่แตะ Active Weights`,
      });
      await loadOverview();
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: err instanceof ApiError ? err.message : 'ไม่สามารถฝึก Candidate Checkpoint ได้',
      });
    } finally {
      setActing(false);
    }
  }

  async function handlePromoteCandidate() {
    if (!token) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; active_checkpoint_id?: string }>(
        '/api/intelligence-workflow/learning/promote',
        {
          method: 'POST',
          token,
          body: {
            tier2Authorized: tier2Confirmed,
            candidateCheckpointId: overview?.native_model_status.candidate_checkpoint?.id,
          },
        }
      );
      setFeedback({
        kind: 'info',
        message: `โปรโมต Active Checkpoint เป็น ${res.active_checkpoint_id || ''} แล้วโดยรักษา Checkpoint เดิมไว้ทั้งหมด`,
      });
      await loadOverview();
    } catch (err) {
      setFeedback({
        kind: 'error',
        message: err instanceof ApiError ? err.message : 'ไม่สามารถโปรโมต Candidate Checkpoint ได้',
      });
    } finally {
      setActing(false);
    }
  }

  const cycleStages = activeRun?.cycle?.length ? activeRun.cycle : DEFAULT_CYCLE;
  const sources: IntelligenceSourceSeparation | null =
    activeRun?.source_attribution || overview?.source_separation || null;
  const verification = activeRun?.verification || null;
  const evidenceItems = activeRun?.evidence || [];
  const learningQueue = overview?.learning_queue;
  const nativeModel = overview?.native_model_status;
  const overallRunStatus = activeRun ? normalizeStatusLabel(activeRun.status) : 'NO EVIDENCE';

  return (
    <section
      aria-labelledby="engineering-console-title"
      className="mb-5 w-full max-w-6xl rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]/95 p-4 sm:p-5"
    >
      {/* Header + Live Core Status */}
      <div className="flex flex-col gap-3 border-b border-[var(--color-border)]/70 pb-4 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--color-accent)]">
            ZYRQUEN Ω∞ · NATIVE INTELLIGENCE WORKFLOW
          </p>
          <h2 id="engineering-console-title" className="mt-1 text-lg font-bold tracking-tight text-[var(--color-text)] sm:text-xl">
            Command Center
          </h2>
          <p className="mt-0.5 text-xs leading-5 text-[var(--color-text-secondary)]">
            UNDERSTAND → REASON → ACT → VERIFY → LEARN · ทำงานบนหลักฐานและตัวรันทดสอบจริงเท่านั้น (Zero Mock Evidence)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-4 text-xs">
          <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
            <StatusIcon status={nativeReady ? 'PASS' : 'BLOCKED'} />
            <span className={nativeReady ? 'text-[var(--color-success)]' : 'text-[var(--color-danger)]'}>
              Core {nativeReady ? 'PASS' : 'BLOCKED'}
            </span>
          </span>
          <span className="inline-flex items-center gap-1.5 font-mono tabular-nums">
            <StatusIcon status={overallRunStatus} />
            <span className={statusToneClass(overallRunStatus)}>Run {overallRunStatus}</span>
          </span>
          {overview && overview.runs.length > 1 && (
            <select
              aria-label="Active Workflow Run"
              value={activeRun?.id || ''}
              onChange={(e) => selectRun(e.target.value || null)}
              className="min-h-[34px] max-w-[220px] truncate rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 font-mono text-[11px] text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            >
              {overview.runs.slice(0, 12).map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id.slice(0, 8)} · {normalizeStatusLabel(r.status)} · {r.repo_context?.branch || r.target_path}
                </option>
              ))}
            </select>
          )}
          <button
            type="button"
            onClick={() => void loadOverview()}
            className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 whitespace-nowrap shrink-0"
          >
            <RefreshCw className="h-3 w-3" aria-hidden="true" />
            รีเฟรช
          </button>
        </div>
      </div>

      {/* Natural Language Command Bar */}
      <form onSubmit={handleRunWorkflow} className="mt-4 grid gap-2.5 lg:grid-cols-[1fr_180px_190px_auto]">
        <div className="flex items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 focus-within:border-[var(--color-focus)]">
          <Terminal className="h-4 w-4 shrink-0 text-[var(--color-accent)]" aria-hidden="true" />
          <input
            type="text"
            value={command}
            onChange={(e) => setCommand(e.target.value)}
            aria-label="คำสั่ง Natural Language Workflow"
            placeholder="เช่น ตรวจสอบ AST และ unit tests ของ python_core หรือวิเคราะห์ข้อผิดพลาด..."
            className="min-h-[42px] w-full bg-transparent text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none sm:text-sm"
          />
        </div>
        <input
          type="text"
          value={targetPath}
          onChange={(e) => setTargetPath(e.target.value)}
          aria-label="Target path"
          placeholder="target_path"
          className="min-h-[42px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 font-mono text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
        />
        <select
          aria-label="Permission Control Policy"
          value={permissionPolicy}
          onChange={(e) => setPermissionPolicy(e.target.value as 'approval_required' | 'read_only')}
          className="min-h-[42px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
        >
          <option value="approval_required">ApprovalGate (Safe)</option>
          <option value="read_only">Read-Only (Strict)</option>
        </select>
        <button
          type="submit"
          disabled={submitting}
          className="inline-flex min-h-[42px] items-center justify-center gap-2 rounded-xl bg-[var(--color-primary)] px-4 text-xs font-semibold text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-60 whitespace-nowrap"
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {submitting ? 'กำลังประมวลผล...' : 'รัน Intelligence Cycle'}
        </button>
      </form>

      {feedback && (
        <div
          role={feedback.kind === 'error' ? 'alert' : 'status'}
          className={`mt-3 rounded-xl border px-3.5 py-2.5 text-xs ${
            feedback.kind === 'error'
              ? 'border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
              : 'border-[var(--color-success)]/40 bg-[var(--color-success-bg)] text-[var(--color-success)]'
          }`}
        >
          {feedback.message}
        </div>
      )}

      {/* Native-First Intelligence Architecture */}
      <div className="mt-4 grid gap-2 sm:grid-cols-3" aria-label="Intelligence Source Separation">
        {[
          {
            key: 'native_model',
            title: 'ZYRQUEN Native Model',
            sub: 'Primary Intelligence',
            status: sources?.native_model?.status || (nativeModel?.has_active_neural_checkpoint ? 'READY' : 'UNVERIFIED'),
            detail: sources?.native_model?.active_checkpoint_id
              ? `Active: ${sources.native_model.active_checkpoint_id}`
              : 'No promoted neural weights yet · Zero external fallback',
            icon: Cpu,
          },
          {
            key: 'workflow_engine',
            title: 'Workflow Engine',
            sub: 'Orchestration & Execution',
            status: sources?.workflow_engine?.status || 'ACTIVE',
            detail: 'Deterministic AST, tool & test runner',
            icon: Wrench,
          },
          {
            key: 'verified_memory',
            title: 'Verified Memory',
            sub: 'Validated Context & Knowledge',
            status: sources?.verified_memory?.status || (learningQueue?.verified_count ? 'ACTIVE' : 'NO_MATCHES'),
            detail: `${learningQueue?.verified_count ?? 0} verified queue / triples`,
            icon: Database,
          },
        ].map((src) => {
          const SrcIcon = src.icon;
          return (
            <div key={src.key} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-[var(--color-text)]">
                  <SrcIcon className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                  {src.title}
                </span>
                <span className={`font-mono text-[10px] font-semibold ${statusToneClass(src.status)}`}>
                  {normalizeStatusLabel(src.status)}
                </span>
              </div>
              <p className="mt-0.5 text-[10px] font-medium text-[var(--color-text-muted)]">{src.sub}</p>
              <p className="mt-1 truncate font-mono text-[11px] text-[var(--color-text-secondary)]">{src.detail}</p>
            </div>
          );
        })}
      </div>

      {/* 5-Stage Core Intelligence Cycle Timeline */}
      <div className="mt-4" aria-label="Execution Timeline">
        <div className="mb-2 flex items-center justify-between text-[11px] text-[var(--color-text-muted)]">
          <span className="font-mono uppercase tracking-[0.14em]">5-Stage Core Intelligence Cycle</span>
          {activeRun && (
            <span className="font-mono tabular-nums">
              Run {activeRun.id.slice(0, 8)} · Policy {activeRun.permission_policy}
            </span>
          )}
        </div>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {cycleStages.map((st, idx) => (
            <div key={st.stage} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[11px] font-bold text-[var(--color-text)]">
                  {idx + 1}. {st.stage}
                </span>
                <span className={`inline-flex items-center gap-1 font-mono text-[10px] font-semibold ${statusToneClass(st.status)}`}>
                  <StatusIcon status={st.status} />
                  {normalizeStatusLabel(st.status)}
                </span>
              </div>
              <p className="mt-1 text-[10px] text-[var(--color-accent)]">{st.intelligence_source}</p>
              <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-[var(--color-text-secondary)]">{st.summary}</p>
              {st.evidence_hash && (
                <p className="mt-1.5 truncate font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                  sha256:{st.evidence_hash.slice(0, 12)}
                </p>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Focused Detail Tabs */}
      <div className="mt-4 border-t border-[var(--color-border)]/70 pt-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Command Center Inspection Tabs">
            {(
              [
                { id: 'plan', label: 'Reasoning Plan' },
                { id: 'tools', label: `Tool Activity (${activeRun?.tool_activity?.length ?? 0})` },
                { id: 'verify', label: `Verification & Evidence (${evidenceItems.length})` },
                { id: 'learning', label: `Learning Queue & Model (${learningQueue?.verified_count ?? 0})` },
              ] as Array<{ id: CenterTab; label: string }>
            ).map((tab) => (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={activeTab === tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`min-h-[36px] rounded-lg px-3 text-xs font-medium transition-colors ${
                  activeTab === tab.id
                    ? 'bg-[var(--color-primary)]/15 text-[var(--color-accent)] border border-[var(--color-accent)]/40'
                    : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface)] hover:text-[var(--color-text)] border border-transparent'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {(
              [
                {
                  screen: 'inspect' as AppScreen,
                  label: 'Repository Workspace',
                  status: activeRun ? (activeRun.repo_context ? 'VERIFIED' : activeRun.cycle.find((s) => s.stage === 'REASON')?.status || 'BLOCKED') : 'BLOCKED',
                  icon: FolderGit2,
                },
                {
                  screen: 'diff' as AppScreen,
                  label: 'Code Diff Viewer',
                  status: activeRun?.diff_summary && !activeRun.diff_summary.is_empty && activeRun.diff_summary.diff_sha256 ? 'VERIFIED' : 'NO EVIDENCE',
                  icon: Code2,
                },
                {
                  screen: 'test' as AppScreen,
                  label: 'Workflow Orchestrator',
                  status: activeRun?.verification?.unit_tests?.status || activeRun?.verification?.overall_status || 'NOT RUN',
                  icon: TestTube2,
                },
                {
                  screen: 'evidence' as AppScreen,
                  label: 'Evidence Center',
                  status: activeRun?.evidence?.length ? (activeRun.evidence_sealed ? 'VERIFIED' : 'VERIFIED') : 'NO EVIDENCE',
                  icon: FileCheck2,
                },
                {
                  screen: 'approval' as AppScreen,
                  label: 'Governance Console',
                  status: activeRun?.status === 'PENDING_APPROVAL' ? 'PENDING_APPROVAL' : activeRun?.status === 'BLOCKED' ? 'BLOCKED' : activeRun?.approved_by ? 'PASS' : 'PENDING',
                  icon: Shield,
                },
                {
                  screen: 'memory' as AppScreen,
                  label: 'Verified Memory',
                  status: learningQueue?.verified_count ? 'ACTIVE' : 'UNVERIFIED',
                  icon: BookOpen,
                },
              ]
            ).map((ws) => {
              const WsIcon = ws.icon;
              return (
                <button
                  key={ws.screen}
                  type="button"
                  onClick={() => onNavigate(ws.screen)}
                  className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 whitespace-nowrap shrink-0"
                >
                  <WsIcon className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                  <span>{ws.label}</span>
                  <span className={`font-mono text-[10px] ${statusToneClass(ws.status)}`}>
                    {normalizeStatusLabel(ws.status)}
                  </span>
                  <ArrowRight className="h-3 w-3 text-[var(--color-text-muted)]" aria-hidden="true" />
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => onNavigate('workspace')}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 whitespace-nowrap shrink-0"
            >
              <GitBranch className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
              Repair Session
            </button>
          </div>
        </div>

        {/* Tab 1: Reasoning Plan */}
        {activeTab === 'plan' && (
          <div className="mt-3 grid gap-3 lg:grid-cols-3">
            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 lg:col-span-2">
              <div className="flex items-center justify-between text-xs font-semibold text-[var(--color-text)]">
                <span>Problem Decomposition & Dependency Plan</span>
                <span className="font-mono text-[10px] text-[var(--color-text-muted)]">
                  {activeRun ? activeRun.plan.intent : 'NO RUN SELECTED'}
                </span>
              </div>
              {!activeRun ? (
                <p className="mt-2 text-xs text-[var(--color-text-secondary)]">
                  ยังไม่มี Workflow Run — ป้อนคำสั่งด้านบนเพื่อให้ Workflow Engine วิเคราะห์และสร้างแผนงานจริง
                </p>
              ) : (
                <div className="mt-2.5 space-y-2">
                  {activeRun.plan.decomposition.map((step) => (
                    <div key={step.step_id} className="flex items-start justify-between gap-3 border-b border-[var(--color-border)]/50 pb-2 last:border-b-0 last:pb-0 text-xs">
                      <div className="min-w-0">
                        <p className="font-medium text-[var(--color-text)]">
                          <span className="font-mono text-[var(--color-accent)]">{step.step_id}</span> · {step.title}
                        </p>
                        <p className="mt-0.5 text-[11px] text-[var(--color-text-secondary)]">{step.rationale}</p>
                      </div>
                      <span className="shrink-0 font-mono text-[10px] text-[var(--color-text-muted)]">
                        {step.mutating ? 'MUTATING' : 'READ-ONLY'}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 space-y-3">
              <div>
                <p className="text-xs font-semibold text-[var(--color-text)]">Root Cause & Honesty Guard</p>
                <p className="mt-1 text-[11px] leading-5 text-[var(--color-text-secondary)]">
                  {activeRun?.plan.capability_honesty_audit.rule ||
                    nativeModel?.honesty_guard ||
                    'ห้ามอ้างว่า Native Model รองรับความสามารถใดหากยังไม่มี Evaluation ยืนยัน'}
                </p>
              </div>
              <div className="border-t border-[var(--color-border)]/60 pt-2.5 text-[11px]">
                <p className="font-semibold text-[var(--color-text)]">Root Cause Findings ({activeRun?.plan.root_cause_analysis?.length ?? 0})</p>
                {activeRun?.plan.root_cause_analysis?.length ? (
                  <ul className="mt-1 space-y-1 text-[var(--color-text-secondary)]">
                    {activeRun.plan.root_cause_analysis.map((rc, i) => (
                      <li key={i} className="font-mono text-[10px] text-[var(--color-danger)]">
                        • {rc.root_cause || 'defect'}: {rc.detail || rc.target_file}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-1 font-mono text-[10px] text-[var(--color-text-muted)]">
                    {activeRun ? 'No static syntax/traceback defects detected.' : 'NO EVIDENCE'}
                  </p>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Tab 2: Tool Activity & Permission Gate */}
        {activeTab === 'tools' && (
          <div className="mt-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
            {activeRun?.status === 'PENDING_APPROVAL' && (
              <div className="mb-3 flex flex-col gap-2.5 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] p-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="text-xs">
                  <p className="font-semibold text-[var(--color-text)]">Fail-Closed ApprovalGate: รอผู้ดูแลระบบอนุมัติก่อนแก้ไขไฟล์</p>
                  <p className="mt-0.5 text-[11px] text-[var(--color-text-secondary)]">
                    ระบบจะไม่เปลี่ยนแปลงไฟล์หรือฝึกโมเดลจนกว่าผู้ดูแลระบบจะตรวจสอบ Diff และกดอนุมัติ
                  </p>
                </div>
                {userRole === 'admin' ? (
                  <div className="flex shrink-0 gap-2">
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => void handleApprovalDecision('approve')}
                      className="min-h-[36px] rounded-lg bg-[var(--color-success)] px-3 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
                    >
                      Approve & Verify
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => void handleApprovalDecision('reject')}
                      className="min-h-[36px] rounded-lg border border-[var(--color-danger)]/50 bg-[var(--color-surface)] px-3 text-xs font-semibold text-[var(--color-danger)] hover:bg-[var(--color-danger-bg)] disabled:opacity-60"
                    >
                      Reject
                    </button>
                  </div>
                ) : (
                  <span className="font-mono text-[11px] font-semibold text-[var(--color-danger)]">ADMIN APPROVAL REQUIRED</span>
                )}
              </div>
            )}

            {!activeRun?.tool_activity?.length ? (
              <p className="text-xs text-[var(--color-text-muted)]">NO EVIDENCE: ยังไม่มีการเรียกใช้เครื่องมือในรอบนี้</p>
            ) : (
              <div className="divide-y divide-[var(--color-border)]/60">
                {activeRun.tool_activity.map((act, idx) => (
                  <div key={`${act.tool_id}-${idx}`} className="flex flex-col gap-1 py-2.5 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0">
                      <p className="font-mono text-xs font-semibold text-[var(--color-text)]">{act.tool_id}</p>
                      <p className="mt-0.5 text-[11px] text-[var(--color-text-secondary)]">{act.summary}</p>
                    </div>
                    <div className="flex shrink-0 items-center gap-3 font-mono text-[10px] tabular-nums">
                      <span className="text-[var(--color-text-muted)]">{act.latency_ms.toFixed(1)} ms</span>
                      {act.evidence_sha256 && (
                        <span className="text-[var(--color-text-muted)]">sha256:{act.evidence_sha256.slice(0, 10)}</span>
                      )}
                      <span className={`inline-flex items-center gap-1 font-semibold ${statusToneClass(act.status)}`}>
                        <StatusIcon status={act.status} />
                        {normalizeStatusLabel(act.status)}
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Tab 3: Verification Results & Evidence Viewer */}
        {activeTab === 'verify' && (
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[var(--color-text)]">Verification Engine Checks</span>
                {activeRun && (
                  <button
                    type="button"
                    disabled={acting}
                    onClick={() => void handleReverify()}
                    className="inline-flex min-h-[30px] items-center gap-1 rounded-lg border border-[var(--color-border)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60"
                  >
                    <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    ทวนสอบซ้ำ
                  </button>
                )}
              </div>
              <dl className="mt-2.5 divide-y divide-[var(--color-border)]/60 text-xs">
                {[
                  { label: 'Syntax Check', status: verification?.syntax?.status || 'NO_EVIDENCE' },
                  { label: 'AST Structure & Safety', status: verification?.ast?.status || 'NO_EVIDENCE' },
                  { label: 'Type Annotations', status: verification?.typecheck?.status || 'UNVERIFIED' },
                  { label: 'Unit Tests', status: verification?.unit_tests?.status || 'NOT RUN' },
                  { label: 'Integration Tests', status: verification?.integration_tests?.status || 'NOT RUN' },
                  { label: 'Regression Baseline', status: verification?.regression?.status || 'UNVERIFIED' },
                  { label: 'Runtime Probe', status: verification?.runtime_results?.status || 'NOT RUN' },
                  { label: 'Evidence Integrity (SHA-256)', status: verification?.evidence_integrity?.status || 'NO_EVIDENCE' },
                ].map((chk) => (
                  <div key={chk.label} className="flex items-center justify-between py-1.5">
                    <dt className="text-[var(--color-text-secondary)]">{chk.label}</dt>
                    <dd className={`inline-flex items-center gap-1 font-mono text-[11px] font-semibold ${statusToneClass(chk.status)}`}>
                      <StatusIcon status={chk.status} />
                      {normalizeStatusLabel(chk.status)}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>

            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-[var(--color-text)]">
                  <FileCheck2 className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                  Evidence Viewer
                </span>
                <span className="font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                  {evidenceItems.length} artifact(s)
                </span>
              </div>
              {evidenceItems.length === 0 ? (
                <div className="mt-3 rounded-lg border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] p-3 text-xs text-[var(--color-warning)]">
                  NO EVIDENCE — ยังไม่มีหลักฐาน SHA-256 สำหรับรอบการทำงานนี้ จึงไม่สามารถรายงานผลเป็น PASS ได้
                </div>
              ) : (
                <div className="mt-2.5 max-h-60 space-y-2 overflow-y-auto pr-1">
                  {evidenceItems.map((ev) => (
                    <div key={ev.id} className="rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)] p-2.5 text-[11px]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--color-text)]">{ev.label}</span>
                        <span className="font-mono text-[10px] text-[var(--color-text-muted)]">{ev.source}</span>
                      </div>
                      <p className="mt-1 truncate font-mono text-[10px] tabular-nums text-[var(--color-success)]">
                        sha256:{ev.sha256}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Tab 4: Learning Queue & Native Model Checkpoint Lifecycle */}
        {activeTab === 'learning' && (
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[var(--color-text)]">Verified Learning Queue & OHEM</span>
                <span className="font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                  Train {learningQueue?.split_counts.train ?? 0} · Val {learningQueue?.split_counts.validation ?? 0} · Unseen {learningQueue?.split_counts.unseen_test ?? 0} · Blocked {learningQueue?.leakage_blocked_count ?? 0}
                </span>
              </div>
              {!learningQueue?.items?.length ? (
                <p className="mt-2.5 text-xs text-[var(--color-text-muted)]">
                  ยังไม่มี Verified Samples หรือ Failure Cases ในคิวเรียนรู้
                </p>
              ) : (
                <div className="mt-2.5 max-h-56 divide-y divide-[var(--color-border)]/60 overflow-y-auto">
                  {learningQueue.items.slice(0, 8).map((item) => (
                    <div key={item.id} className="py-2 text-[11px]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium text-[var(--color-text)]">{item.input_text}</span>
                        <span className={`shrink-0 font-mono text-[10px] font-semibold ${statusToneClass(item.verification_status)}`}>
                          {item.verification_status}
                        </span>
                      </div>
                      <p className="mt-0.5 font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                        {item.record_kind} · split={item.split_assignment} · OHEM={item.ohem_weight.toFixed(2)} · src={item.source_origin}
                      </p>
                      {item.root_cause && (
                        <p className="mt-0.5 font-mono text-[10px] text-[var(--color-warning)]">root_cause: {item.root_cause}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
              {overview?.dataset_manifests?.[0] && (
                <p className="mt-2 border-t border-[var(--color-border)]/60 pt-2 truncate font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                  Latest Manifest SHA-256: {overview.dataset_manifests[0].manifest_hash}
                </p>
              )}
            </div>

            <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-[var(--color-text)]">Native Model Status & Tier-2 Gate</span>
                <span className="font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                  {nativeModel?.total_checkpoints ?? 0} checkpoints
                </span>
              </div>
              <dl className="space-y-1.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[var(--color-text-secondary)]">Active Checkpoint</dt>
                  <dd className="font-mono text-[var(--color-text)]">
                    {nativeModel?.active_checkpoint ? `${String(nativeModel.active_checkpoint.id)} (v${String(nativeModel.active_checkpoint.version)})` : 'NONE (UNVERIFIED)'}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[var(--color-text-secondary)]">Candidate Checkpoint</dt>
                  <dd className="font-mono text-[var(--color-accent)]">
                    {nativeModel?.candidate_checkpoint ? `${String(nativeModel.candidate_checkpoint.id)} (v${String(nativeModel.candidate_checkpoint.version)})` : 'NONE'}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-[var(--color-text-secondary)]">Retention / Forgetting</dt>
                  <dd className="font-mono tabular-nums text-[var(--color-text)]">
                    {nativeModel?.last_retention_eval
                      ? `retention=${nativeModel.last_retention_eval.retention_score} · forgetting=${nativeModel.last_retention_eval.catastrophic_forgetting_detected ? 'FAIL' : 'PASS'}`
                      : 'NO EVIDENCE'}
                  </dd>
                </div>
              </dl>

              {userRole === 'admin' ? (
                <div className="border-t border-[var(--color-border)]/60 pt-2.5 space-y-2">
                  <label className="flex items-center gap-2 text-[11px] text-[var(--color-text-secondary)]">
                    <input
                      type="checkbox"
                      checked={tier2Confirmed}
                      onChange={(e) => setTier2Confirmed(e.target.checked)}
                      className="rounded border-[var(--color-border)]"
                    />
                    ยืนยันสิทธิ์ Tier-2 Admin Authorization สำหรับฝึก Candidate หรือโปรโมต Active Weights
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={acting || !tier2Confirmed}
                      onClick={() => void handleTrainCandidate()}
                      className="min-h-[34px] rounded-lg bg-[var(--color-primary)] px-3 text-[11px] font-semibold text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-50"
                    >
                      Train Candidate (Tier-2)
                    </button>
                    <button
                      type="button"
                      disabled={acting || !tier2Confirmed || !nativeModel?.candidate_checkpoint}
                      onClick={() => void handlePromoteCandidate()}
                      className="min-h-[34px] rounded-lg border border-[var(--color-success)]/50 bg-[var(--color-success-bg)] px-3 text-[11px] font-semibold text-[var(--color-success)] disabled:opacity-50"
                    >
                      Promote Candidate → Active
                    </button>
                  </div>
                </div>
              ) : (
                <p className="border-t border-[var(--color-border)]/60 pt-2 font-mono text-[10px] text-[var(--color-danger)]">
                  BLOCKED FOR NON-ADMIN: Tier-2 Administrator Authorization required for training & promotion.
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
