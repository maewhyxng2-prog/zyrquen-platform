import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Code2,
  Copy,
  FileCheck2,
  FolderGit2,
  GitBranch,
  History,
  Lock,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Workflow,
  Wrench,
  XCircle,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type {
  AdminGitSyncStatus,
  AppScreen,
  AuditLogItem,
  DatasetVerifyResult,
  DeveloperOverview,
  IntelligenceWorkflowOverview,
  IntelligenceWorkflowRun,
  ToolsOverview,
  UserRole,
} from '../types';
import { SelfRepairPipelinePanel } from './SelfRepairPipelinePanel';
import { WorkflowLogsConsole } from './WorkflowLogsConsole';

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
  selectedRunId?: string | null;
  onSelectRunId?: (runId: string | null) => void;
  onNavigate: (screen: AppScreen) => void;
}

interface SplitDiffLine {
  leftNum: string;
  leftText: string;
  leftKind: 'remove' | 'context' | 'empty';
  rightNum: string;
  rightText: string;
  rightKind: 'add' | 'context' | 'empty';
}

function parseUnifiedDiffToSplit(diffText: string): SplitDiffLine[] {
  const rows: SplitDiffLine[] = [];
  let leftLine = 0;
  let rightLine = 0;
  const rawLines = diffText.endsWith('\n') ? diffText.slice(0, -1).split('\n') : diffText.split('\n');
  for (const raw of rawLines) {
    if (raw.startsWith('--- ') || raw.startsWith('+++ ') || raw.startsWith('diff --git') || raw.startsWith('index ')) {
      continue;
    }
    const hunkMatch = raw.match(/^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (hunkMatch) {
      leftLine = Number(hunkMatch[1]);
      rightLine = Number(hunkMatch[2]);
      rows.push({
        leftNum: '···',
        leftText: raw,
        leftKind: 'context',
        rightNum: '···',
        rightText: raw,
        rightKind: 'context',
      });
      continue;
    }
    if (raw.startsWith('-')) {
      rows.push({
        leftNum: String(leftLine || ''),
        leftText: raw.slice(1),
        leftKind: 'remove',
        rightNum: '',
        rightText: '',
        rightKind: 'empty',
      });
      if (leftLine > 0) leftLine += 1;
    } else if (raw.startsWith('+')) {
      rows.push({
        leftNum: '',
        leftText: '',
        leftKind: 'empty',
        rightNum: String(rightLine || ''),
        rightText: raw.slice(1),
        rightKind: 'add',
      });
      if (rightLine > 0) rightLine += 1;
    } else if (raw.startsWith(' ') || raw === '') {
      const content = raw.startsWith(' ') ? raw.slice(1) : raw;
      if (!content && rows.length === 0) continue;
      rows.push({
        leftNum: String(leftLine || ''),
        leftText: content,
        leftKind: 'context',
        rightNum: String(rightLine || ''),
        rightText: content,
        rightKind: 'context',
      });
      if (leftLine > 0) leftLine += 1;
      if (rightLine > 0) rightLine += 1;
    }
  }
  return rows;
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
    eyebrow: 'Workspace / Git Repository',
    title: 'Repository Workspace',
    description: 'เชื่อม Git Repository จริง, ตรวจ Branch/HEAD, ไล่โครงสร้างไฟล์, AST, Dependency Graph และบริบทโค้ดในโหมดอ่านอย่างเดียว',
    icon: Search,
  },
  diff: {
    eyebrow: 'Workspace / Code Diff Viewer',
    title: 'Code Diff Viewer',
    description: 'ตรวจ Unified Diff, เปรียบเทียบไฟล์แบบ Before/After และยืนยัน SHA-256 Checksum จาก Isolated Workspace เท่านั้น',
    icon: Code2,
  },
  test: {
    eyebrow: 'Workspace / Workflow Orchestrator',
    title: 'Workflow Orchestrator',
    description: 'ควบคุมลำดับ DAG 5 ขั้นตอน, ตรวจสถานะงาน Backend จริง, และดูผลรัน Syntax/AST/Test Suite พร้อม Exit Code',
    icon: Workflow,
  },
  evidence: {
    eyebrow: 'Workspace / Evidence Center',
    title: 'Evidence Center',
    description: 'รวบรวม Test Results, Audit Trail และ Immutable Manifest พร้อม SHA-256 Ledger ที่ล็อกถาวรหลังจบงาน',
    icon: FileCheck2,
  },
  approval: {
    eyebrow: 'Workspace / Governance Console',
    title: 'Governance Console',
    description: 'Fail-Closed Tier-2 HMAC Governance — ตรวจสิทธิ์การแก้ไข, คิวรออนุมัติ และลงนามอนุมัติผูกกับ Diff SHA-256 จริง',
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

  const manifestComplete = Boolean(
    run?.evidence_manifest &&
      run.evidence_manifest.workflow_id &&
      run.evidence_manifest.repo_identity &&
      run.evidence_manifest.original_head &&
      run.evidence_manifest.diff_sha256 &&
      run.evidence_manifest.test_results?.status &&
      run.evidence_manifest.test_results.status !== 'NOT RUN'
  );

  const evidenceStatus: VerificationStatus = !run
    ? 'NO EVIDENCE'
    : run.status === 'NO_EVIDENCE' || run.evidence.length === 0
      ? 'NO EVIDENCE'
      : run.evidence_manifest
        ? manifestComplete
          ? 'VERIFIED'
          : 'UNVERIFIED'
        : 'VERIFIED';

  const evidenceDiffs = (run?.evidence || []).filter(
    (ev) => ev.kind === 'diff_preview' || ev.kind === 'applied_diff'
  );
  const diffStatus: VerificationStatus = !run
    ? 'NO EVIDENCE'
    : run.diff_summary
      ? !run.diff_summary.is_empty && Boolean(run.diff_summary.diff_sha256)
        ? 'VERIFIED'
        : 'NO EVIDENCE'
      : evidenceDiffs.length > 0 ||
          (run.tool_activity || []).some(
            (t) => Boolean(t.output && typeof t.output === 'object' && ('diffs' in t.output || 'changed_files' in t.output))
          )
        ? 'VERIFIED'
        : 'NO EVIDENCE';

  const approvalStatus: VerificationStatus = run
    ? run.status === 'PENDING_APPROVAL'
      ? 'PENDING_APPROVAL'
      : run.status === 'BLOCKED'
        ? 'BLOCKED'
        : run.approved_by && run.status === 'PASS'
          ? 'PASS'
          : run.approved_by && run.status === 'FAIL'
            ? 'FAIL'
            : 'PENDING'
    : 'PENDING';

  const testVerifyStatus: VerificationStatus = !run
    ? 'NOT RUN'
    : stageMap.get('VERIFY') || verificationStatus;

  const steps: Array<{ label: string; screen?: AppScreen; status: VerificationStatus }> = [
    { label: 'Understand', screen: 'overview', status: stageMap.get('UNDERSTAND') || 'BLOCKED' },
    { label: 'Inspect Repo', screen: 'inspect', status: stageMap.get('REASON') || 'BLOCKED' },
    { label: 'Execute / Act', screen: 'test', status: stageMap.get('ACT') || 'PENDING' },
    { label: 'Review Diff', screen: 'diff', status: diffStatus },
    { label: 'Test & Verify', screen: 'test', status: testVerifyStatus },
    { label: 'Evidence', screen: 'evidence', status: evidenceStatus },
    { label: 'Governance Gate', screen: 'approval', status: approvalStatus },
    { label: 'Verified Memory', screen: 'memory', status: stageMap.get('LEARN') || 'UNVERIFIED' },
  ];

  return (
    <section aria-labelledby="repair-workflow-title" className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--color-border)]/70 pb-3">
        <div>
          <p className="text-[11px] font-semibold tracking-wide text-[var(--color-accent)]">Core Engineering Pipeline</p>
          <h2 id="repair-workflow-title" className="mt-0.5 text-base font-semibold text-[var(--color-text)]">
            Understand → Inspect → Act → Verify → Govern → Memory
          </h2>
        </div>
        <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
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
  selectedRunId = null,
  onSelectRunId,
  onNavigate,
}: RepositoryRepairViewProps) {
  const copy = SCREEN_COPY[screen];
  const Icon = copy.icon;

  const [overview, setOverview] = useState<IntelligenceWorkflowOverview | null>(null);
  const [internalRunId, setInternalRunId] = useState<string | null>(selectedRunId);
  const [loading, setLoading] = useState(false);
  const [acting, setActing] = useState(false);
  const [submittingRepo, setSubmittingRepo] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [repoPathInput, setRepoPathInput] = useState('');
  const [commandInput, setCommandInput] = useState('');
  const [testPathsInput, setTestPathsInput] = useState('');
  const [workflowMode, setWorkflowMode] = useState<'auto' | 'inspect'>('auto');
  const [approvalReason, setApprovalReason] = useState('');

  // Workspace-specific control states
  const [selectedInspectedFile, setSelectedInspectedFile] = useState<string | null>(null);
  const [diffViewMode, setDiffViewMode] = useState<'unified' | 'split'>('unified');
  const [selectedDiffFile, setSelectedDiffFile] = useState<string>('ALL');
  const [copiedSha, setCopiedSha] = useState(false);
  const [showBackendLogs, setShowBackendLogs] = useState(false);

  // Real optional probes (fail-closed, never fabricated)
  const [liveGitStatus, setLiveGitStatus] = useState<AdminGitSyncStatus | null>(null);
  const [probingGit, setProbingGit] = useState(false);
  const [auditLogs, setAuditLogs] = useState<AuditLogItem[] | null>(null);
  const [loadingAudit, setLoadingAudit] = useState(false);
  const [step10056Status, setStep10056Status] = useState<Record<string, unknown> | null>(null);
  const [loadingStep10056, setLoadingStep10056] = useState(false);

  // Evidence Registry state (aggregated strictly from real backend data)
  const [registrySearch, setRegistrySearch] = useState('');
  const [registryCategory, setRegistryCategory] = useState<string>('ALL');
  const [selectedEvidenceId, setSelectedEvidenceId] = useState<string | null>(null);
  const [devDatasets, setDevDatasets] = useState<DeveloperOverview['datasets']>([]);
  const [toolsOverview, setToolsOverview] = useState<ToolsOverview | null>(null);
  const [verifyingDsId, setVerifyingDsId] = useState<string | null>(null);
  const [verifiedDsMap, setVerifiedDsMap] = useState<Record<string, DatasetVerifyResult>>({});
  const [evidencePollInterval, setEvidencePollInterval] = useState<number>(0);
  const [lastEvidenceRefresh, setLastEvidenceRefresh] = useState<string | null>(null);
  const [evidenceRefreshError, setEvidenceRefreshError] = useState<string | null>(null);
  const evidenceRefreshInFlight = useRef(false);

  const effectiveRunId = onSelectRunId ? selectedRunId : internalRunId;
  const selectRun = useCallback(
    (runId: string | null) => {
      setInternalRunId(runId);
      onSelectRunId?.(runId);
    },
    [onSelectRunId]
  );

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
    if (!token || screen === 'evidence') return undefined;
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
  }, [screen, token]);

  const refreshLiveEvidence = useCallback(async () => {
    if (!token || screen !== 'evidence' || evidenceRefreshInFlight.current) return;
    evidenceRefreshInFlight.current = true;
    const [workflowResult, datasetsResult, toolsResult] = await Promise.allSettled([
      apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', { token }),
      apiRequest<DeveloperOverview>('/api/developer/overview', { token }),
      apiRequest<ToolsOverview>('/api/developer/tools', { token }),
    ]);
    const failures: string[] = [];
    if (workflowResult.status === 'fulfilled' && workflowResult.value?.ok) {
      setOverview(workflowResult.value);
    } else {
      failures.push('workflow overview');
    }
    if (datasetsResult.status === 'fulfilled' && Array.isArray(datasetsResult.value?.datasets)) {
      const datasets = datasetsResult.value.datasets;
      setDevDatasets(datasets);
      const verificationResults = await Promise.allSettled(
        datasets.slice(0, 20).map((dataset) =>
          apiRequest<DatasetVerifyResult>(`/api/developer/datasets/${encodeURIComponent(dataset.id)}/verify`, { token })
        )
      );
      const nextVerified: Record<string, DatasetVerifyResult> = {};
      verificationResults.forEach((result, index) => {
        const dataset = datasets[index];
        if (result.status === 'fulfilled') {
          nextVerified[dataset.id] = result.value;
        } else {
          nextVerified[dataset.id] = {
            ok: false,
            dataset_id: dataset.id,
            verified: false,
            error: 'Automatic evidence refresh failed; status is UNVERIFIED until a fresh check succeeds.',
          };
          failures.push(`dataset verification: ${dataset.name || dataset.id}`);
        }
      });
      if (datasets.length > 20) {
        datasets.slice(20).forEach((dataset) => {
          nextVerified[dataset.id] = {
            ok: false,
            dataset_id: dataset.id,
            verified: false,
            error: 'Not checked: automatic refresh is capped at 20 datasets per cycle.',
          };
        });
        failures.push(`dataset verification capped at 20 of ${datasets.length}`);
      }
      setVerifiedDsMap((previous) => ({ ...previous, ...nextVerified }));
    } else {
      failures.push('dataset registry');
    }
    if (toolsResult.status === 'fulfilled' && toolsResult.value) {
      setToolsOverview(toolsResult.value);
    } else {
      failures.push('tool registry');
    }
    setLastEvidenceRefresh(new Date().toISOString());
    setEvidenceRefreshError(failures.length === 3
      ? 'ไม่สามารถดึงหลักฐานล่าสุดจาก API ได้ทุกแหล่ง — คงข้อมูลเดิมและสถานะเดิมไว้'
      : failures.length > 0
        ? `รีเฟรชได้บางส่วน; แหล่งข้อมูลที่ยังอ่านไม่ได้: ${failures.join(', ')}`
        : null);
    evidenceRefreshInFlight.current = false;
  }, [screen, token]);

  useEffect(() => {
    if (!token || screen !== 'evidence') return undefined;
    let active = true;
    const refresh = () => {
      if (!active || document.visibilityState === 'hidden') return;
      void refreshLiveEvidence();
    };
    refresh();
    if (evidencePollInterval <= 0) return () => { active = false; };
    const timer = window.setInterval(refresh, evidencePollInterval);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [evidencePollInterval, refreshLiveEvidence, screen, token]);

  const activeRun: IntelligenceWorkflowRun | null = useMemo(() => {
    if (!overview) return null;
    if (effectiveRunId) {
      const found = overview.runs.find((r) => r.id === effectiveRunId);
      if (found) return found;
    }
    return overview.latest_run || null;
  }, [effectiveRunId, overview]);

  async function handleRunRepoWorkflow(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    const trimmedPath = repoPathInput.trim();
    const trimmedCmd = commandInput.trim();
    if (!trimmedPath || !trimmedCmd) {
      setFeedback('กรุณาระบุทั้ง Repository Path และคำสั่งซ่อม/ตรวจสอบก่อนเริ่ม Workflow');
      return;
    }
    setSubmittingRepo(true);
    setFeedback(null);
    try {
      const testPaths = testPathsInput
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun; status?: string; error?: string }>(
        '/api/intelligence-workflow/repo-repair',
        {
          method: 'POST',
          token,
          body: {
            repoPath: trimmedPath,
            command: trimmedCmd,
            mode: workflowMode,
            permissionPolicy: workflowMode === 'inspect' ? 'read_only' : 'approval_required',
            testPaths: testPaths.length > 0 ? testPaths : undefined,
          },
        }
      );
      if (res.run) {
        selectRun(res.run.id);
        setFeedback(`สร้าง Repository Workflow Run ${res.run.id.slice(0, 8)} สถานะ ${res.run.status} (Original repo ยังไม่ถูกแก้ไข)`);
      }
      await loadOverview();
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถรัน Repository Workflow ได้');
    } finally {
      setSubmittingRepo(false);
    }
  }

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

  async function handleClaimIntegrityCheck() {
    if (!token || !activeRun) return;
    setActing(true);
    setFeedback(null);
    try {
      const res = await apiRequest<{ ok: boolean; status?: string; error?: string }>(
        `/api/intelligence-workflow/runs/${activeRun.id}/verify`,
        {
          method: 'POST',
          token,
          body: { action: 'claim_success' },
        }
      );
      setFeedback(
        res.ok
          ? `PASS: Evidence Manifest และ SHA-256 Ledger ผ่านการทวนสอบสมบูรณ์ (${res.status || 'PASS'})`
          : `REJECTED: ${res.error || res.status || 'UNVERIFIED'}`
      );
    } catch (err) {
      setFeedback(err instanceof ApiError ? `REJECTED: ${err.message}` : 'FAIL-CLOSED: ไม่สามารถยืนยันหลักฐานได้');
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
        body: {
          decision,
          approvalId: activeRun.tier2_approval?.approval_id,
          expectedDiffSha256: activeRun.diff_summary?.diff_sha256 || undefined,
          reason: approvalReason.trim() || undefined,
        },
      });
      await loadOverview();
      setFeedback(
        decision === 'approve'
          ? 'อนุมัติผ่าน Tier-2 HMAC และรัน Verification Suite หลังแก้ไขไฟล์เรียบร้อยแล้ว (ไม่มีการ auto-commit/push)'
          : 'ปฏิเสธคำขอแก้ไขไฟล์ตามหลัก Fail-Closed ApprovalGate แล้ว'
      );
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถส่งคำตัดสิน ApprovalGate ได้');
    } finally {
      setActing(false);
    }
  }

  async function handleProbeLiveGit() {
    if (!token || userRole !== 'admin') return;
    setProbingGit(true);
    try {
      const res = await apiRequest<AdminGitSyncStatus>('/api/admin/git-status?refresh=1', { token });
      setLiveGitStatus(res);
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถตรวจสถานะ Git Repository จากเซิร์ฟเวอร์ได้');
    } finally {
      setProbingGit(false);
    }
  }

  async function handleLoadAuditLogs() {
    if (!token || userRole !== 'admin') return;
    setLoadingAudit(true);
    try {
      const res = await apiRequest<AuditLogItem[] | { logs?: AuditLogItem[] }>('/api/admin/audit-logs?limit=20', { token });
      const parsed = Array.isArray(res) ? res : Array.isArray(res?.logs) ? res.logs : [];
      setAuditLogs(parsed);
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถโหลด Audit Trail จากฐานข้อมูลได้');
    } finally {
      setLoadingAudit(false);
    }
  }

  async function handleLoadStep10056Status() {
    if (!token) return;
    setLoadingStep10056(true);
    try {
      const res = await apiRequest<Record<string, unknown>>('/api/native/v2/step10056/status', { token });
      setStep10056Status(res);
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'ไม่สามารถตรวจสถานะ Step-10056 Governance ได้');
    } finally {
      setLoadingStep10056(false);
    }
  }

  const diffItems = (activeRun?.tool_activity || [])
    .map((item) => {
      const out = item.output as { diffs?: Record<string, string> } | undefined;
      const diffs = out?.diffs && typeof out.diffs === 'object' ? out.diffs : null;
      if (!diffs || Object.keys(diffs).length === 0) return null;
      return {
        tool_id: item.tool_id,
        status: item.status,
        diffs,
        renderedDiff: Object.entries(diffs)
          .map(([file, diffText]) => `# ${file}\n${diffText}`)
          .join('\n\n'),
      };
    })
    .filter((x): x is { tool_id: string; status: string; diffs: Record<string, string>; renderedDiff: string } => Boolean(x && x.renderedDiff));

  const diffSummary = activeRun?.diff_summary || null;
  const hasRealDiff = Boolean(diffSummary && !diffSummary.is_empty && diffSummary.diff_sha256);
  const diffCount = hasRealDiff
    ? diffSummary!.changed_files.length || diffItems.length
    : diffItems.length;
  const verification = activeRun?.verification || null;
  const repoContext = activeRun?.repo_context || null;
  const inspection = activeRun?.inspection || null;
  const manifest = activeRun?.evidence_manifest || null;
  const tier2Approval = activeRun?.tier2_approval || null;
  const pendingApprovalRuns = useMemo(
    () => (overview?.runs || []).filter((r) => r.status === 'PENDING_APPROVAL'),
    [overview]
  );

  const unitTestDetail = verification?.unit_tests as {
    status?: string;
    command?: string;
    stdout?: string;
    stderr?: string;
    exit_code?: number | null;
    timestamp?: string | null;
    workspace?: string;
    tail?: string;
  } | undefined;

  const availableDiffFiles = useMemo(() => {
    const names = new Set<string>();
    if (diffSummary?.diffs) {
      Object.keys(diffSummary.diffs).forEach((k) => names.add(k));
    }
    diffItems.forEach((item) => {
      Object.keys(item.diffs).forEach((k) => names.add(k));
    });
    return Array.from(names);
  }, [diffItems, diffSummary]);

  const activeUnifiedDiffText = useMemo(() => {
    if (selectedDiffFile !== 'ALL') {
      if (diffSummary?.diffs?.[selectedDiffFile]) {
        return diffSummary.diffs[selectedDiffFile];
      }
      for (const item of diffItems) {
        if (item.diffs[selectedDiffFile]) {
          return item.diffs[selectedDiffFile];
        }
      }
    }
    if (diffSummary?.unified_diff) return diffSummary.unified_diff;
    return diffItems.map((i) => i.renderedDiff).join('\n\n');
  }, [diffItems, diffSummary, selectedDiffFile]);

  const splitDiffRows = useMemo(
    () => (diffViewMode === 'split' && activeUnifiedDiffText ? parseUnifiedDiffToSplit(activeUnifiedDiffText) : []),
    [activeUnifiedDiffText, diffViewMode]
  );

  const activeSourceContexts = useMemo(() => {
    if (!inspection?.source_context?.length) return [];
    if (!selectedInspectedFile) return inspection.source_context;
    return inspection.source_context.filter((ctx) => ctx.file === selectedInspectedFile);
  }, [inspection, selectedInspectedFile]);

  const evidenceRegistryRows = useMemo(() => {
    type RegistryRow = {
      id: string;
      filename: string;
      source: string;
      category: 'workflow_evidence' | 'manifest' | 'dataset' | 'workspace_file' | 'tool_invocation';
      sha256: string | null;
      shaVerified: boolean | null;
      status: string;
      datasetId?: string;
      detail: Record<string, unknown>;
    };
    const rows: RegistryRow[] = [];

    if (activeRun?.evidence_manifest) {
      const m = activeRun.evidence_manifest;
      rows.push({
        id: `manifest:${m.workflow_id}`,
        filename: `workflow_manifest_${m.workflow_id.slice(0, 8)}.json`,
        source: `Workflow ${activeRun.id.slice(0, 8)} (${m.repo_identity || activeRun.target_path})`,
        category: 'manifest',
        sha256: m.manifest_sha256 || m.diff_sha256 || null,
        shaVerified: Boolean(m.manifest_sha256),
        status: m.immutable ? 'SEALED' : 'STAGED',
        detail: {
          workflow_id: m.workflow_id,
          repo_identity: m.repo_identity,
          original_head: m.original_head,
          diff_sha256: m.diff_sha256,
          manifest_sha256: m.manifest_sha256,
          test_status: m.test_results?.status,
          immutable: m.immutable,
        },
      });
    }

    for (const ev of activeRun?.evidence || []) {
      rows.push({
        id: `ev:${ev.id}`,
        filename: ev.label || ev.id,
        source: ev.source || `Workflow ${activeRun?.id.slice(0, 8) || ''}`,
        category: 'workflow_evidence',
        sha256: ev.sha256 || null,
        shaVerified: Boolean(ev.verified),
        status: ev.verified ? 'VERIFIED' : 'UNVERIFIED',
        detail: {
          id: ev.id,
          kind: ev.kind,
          label: ev.label,
          source: ev.source,
          sha256: ev.sha256,
          created_at: ev.created_at,
          payload: ev.payload,
        },
      });
    }

    const dsList = devDatasets.length > 0 ? devDatasets : overview?.dataset_manifests || [];
    for (const ds of dsList) {
      const verifiedRes = verifiedDsMap[ds.id];
      const digest = ('content_sha256' in ds && ds.content_sha256) ? String(ds.content_sha256) : ds.manifest_hash;
      rows.push({
        id: `dataset:${ds.id}`,
        filename: ds.name,
        source: ('provenance' in ds && ds.provenance ? String(ds.provenance) : 'dataset_registry'),
        category: 'dataset',
        sha256: digest || null,
        shaVerified: verifiedRes ? verifiedRes.verified : (!ds.leakage_detected && Boolean(digest)),
        status: verifiedRes
          ? verifiedRes.verified
            ? 'VERIFIED'
            : 'MISMATCH'
          : ds.leakage_detected
            ? 'BLOCKED'
            : ds.status || 'VERIFIED',
        datasetId: ds.id,
        detail: {
          dataset_id: ds.id,
          name: ds.name,
          manifest_hash: ds.manifest_hash,
          content_sha256: 'content_sha256' in ds ? ds.content_sha256 : undefined,
          total_records: ds.total_records,
          splits: { train: ds.train_count, val: ds.val_count, test: ds.test_count },
          leakage_detected: ds.leakage_detected,
          verified_detail: verifiedRes || null,
        },
      });
    }

    for (const wf of toolsOverview?.workspace_files || []) {
      rows.push({
        id: `file:${wf.name}`,
        filename: wf.name,
        source: 'workspace_files',
        category: 'workspace_file',
        sha256: null,
        shaVerified: null,
        status: `${wf.size_bytes} B`,
        detail: {
          name: wf.name,
          size_bytes: wf.size_bytes,
          modified_at: wf.modified_at,
        },
      });
    }

    for (const inv of (toolsOverview?.invocations || []).slice(0, 10)) {
      rows.push({
        id: `tool:${inv.id}`,
        filename: `${inv.tool_id} (${inv.id.slice(0, 8)})`,
        source: 'tool_invocations',
        category: 'tool_invocation',
        sha256: null,
        shaVerified: null,
        status: inv.status,
        detail: {
          id: inv.id,
          tool_id: inv.tool_id,
          status: inv.status,
          latency_ms: inv.latency_ms,
          analysis_summary: inv.analysis_summary,
          created_at: inv.created_at,
        },
      });
    }

    return rows;
  }, [activeRun, devDatasets, overview?.dataset_manifests, toolsOverview, verifiedDsMap]);

  const filteredEvidenceRows = useMemo(() => {
    const q = registrySearch.trim().toLowerCase();
    return evidenceRegistryRows.filter((row) => {
      if (registryCategory !== 'ALL' && row.category !== registryCategory) return false;
      if (!q) return true;
      return [row.filename, row.source, row.category, row.sha256 || '', row.status]
        .join(' ')
        .toLowerCase()
        .includes(q);
    });
  }, [evidenceRegistryRows, registryCategory, registrySearch]);

  const selectedEvidenceRow = useMemo(
    () => evidenceRegistryRows.find((r) => r.id === selectedEvidenceId) || null,
    [evidenceRegistryRows, selectedEvidenceId]
  );

  async function handleVerifyEvidenceDataset(datasetId: string) {
    if (!token) return;
    setVerifyingDsId(datasetId);
    try {
      const res = await apiRequest<DatasetVerifyResult>(`/api/developer/datasets/${datasetId}/verify`, {
        token,
      });
      setVerifiedDsMap((prev) => ({ ...prev, [datasetId]: res }));
    } catch (err) {
      setFeedback(err instanceof ApiError ? err.message : 'Unable to verify dataset SHA-256');
    } finally {
      setVerifyingDsId(null);
    }
  }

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
        <div className="flex shrink-0 flex-wrap items-center gap-2.5">
          <StatusIndicator status={nativeReady ? 'PASS' : 'BLOCKED'} />
          <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
          <span className="text-xs text-[var(--color-text-muted)]">ZYRQUEN Native Core</span>
          {overview && overview.runs.length > 0 && (
            <select
              aria-label="Select Workflow Run"
              value={activeRun?.id || ''}
              onChange={(e) => {
                setSelectedDiffFile('ALL');
                setSelectedInspectedFile(null);
                selectRun(e.target.value || null);
              }}
              className="min-h-[36px] max-w-[230px] truncate rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 font-mono text-[11px] text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            >
              {overview.runs.slice(0, 15).map((r) => (
                <option key={r.id} value={r.id}>
                  {r.id.slice(0, 8)} · {normalizeStatus(r.status)} · {r.repo_context?.branch || r.target_path}
                </option>
              ))}
            </select>
          )}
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

      {screen === 'evidence' && token && (
        <section aria-label="Live evidence refresh controls" className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">Live verification evidence</h2>
              <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
                อ่าน Workflow, Dataset Registry และ Tool Registry จาก API จริงเท่านั้น; ไม่รัน Verification ซ้ำและไม่แก้ไขไฟล์/ข้อมูล
              </p>
              <p className="mt-1 text-[11px] text-[var(--color-text-muted)]" aria-live="polite">
                {lastEvidenceRefresh ? `อัปเดตล่าสุด: ${new Date(lastEvidenceRefresh).toLocaleTimeString()}` : 'ยังไม่มีการรีเฟรชสำเร็จ'}
                {evidenceRefreshError ? ` · ${evidenceRefreshError}` : ''}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="evidence-poll-interval" className="text-xs text-[var(--color-text-secondary)]">Auto refresh</label>
              <select
                id="evidence-poll-interval"
                aria-label="Evidence refresh interval"
                value={evidencePollInterval}
                onChange={(event) => setEvidencePollInterval(Number(event.target.value))}
                className="min-h-[40px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)]"
              >
                <option value={0}>ปิด</option>
                <option value={15000}>ทุก 15 วินาที</option>
                <option value={30000}>ทุก 30 วินาที</option>
                <option value={60000}>ทุก 1 นาที</option>
                <option value={300000}>ทุก 5 นาที</option>
              </select>
              <button
                type="button"
                onClick={() => void refreshLiveEvidence()}
                disabled={evidenceRefreshInFlight.current}
                className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] px-3 text-xs font-medium text-[var(--color-text)] disabled:opacity-50"
              >
                <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                Refresh now
              </button>
            </div>
          </div>
        </section>
      )}

      <WorkflowStatusRail run={activeRun} onNavigate={onNavigate} />

      {token && (
        <form
          onSubmit={handleRunRepoWorkflow}
          aria-label="Real Repository Workflow Runner"
          className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-[var(--color-text)]">
              <FolderGit2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <span>Run Real Repository Workflow (Isolated Workspace First)</span>
            </div>
            <span className="font-mono text-[10px] text-[var(--color-text-muted)]">
              Original repo preserved until Tier-2 HMAC Approval
            </span>
          </div>
          <div className="grid gap-2.5 lg:grid-cols-[220px_1fr_180px_165px_auto]">
            <input
              type="text"
              aria-label="Repository Path"
              value={repoPathInput}
              onChange={(e) => setRepoPathInput(e.target.value)}
              placeholder="/path/to/git/repo"
              className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 font-mono text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            />
            <input
              type="text"
              aria-label="Repository Workflow Command"
              value={commandInput}
              onChange={(e) => setCommandInput(e.target.value)}
              placeholder="คำสั่ง เช่น Fix failing add() bug in calc.py"
              className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            />
            <input
              type="text"
              aria-label="Test Paths"
              value={testPathsInput}
              onChange={(e) => setTestPathsInput(e.target.value)}
              placeholder="tests (auto-discover)"
              className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 font-mono text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            />
            <select
              aria-label="Workflow Mode"
              value={workflowMode}
              onChange={(e) => setWorkflowMode(e.target.value as 'auto' | 'inspect')}
              className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
            >
              <option value="auto">Repair + Diff + Test</option>
              <option value="inspect">Inspect Only (Read-Only)</option>
            </select>
            <button
              type="submit"
              disabled={submittingRepo}
              className="inline-flex min-h-[38px] items-center justify-center gap-1.5 rounded-xl bg-[var(--color-primary)] px-4 text-xs font-semibold text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-60 whitespace-nowrap"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {submittingRepo ? 'กำลังรัน...' : 'Run Workflow'}
            </button>
          </div>
        </form>
      )}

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
        <section className="grid min-w-0 gap-4 lg:grid-cols-3">
          <div className="min-w-0 overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5 lg:col-span-2">
            {/* 1. REPOSITORY WORKSPACE */}
            {screen === 'inspect' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--color-text)]">
                      Git & AST Repository Inspection ({repoContext?.repo_path || activeRun.target_path || 'python_core'})
                    </h2>
                    <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
                      Intent: {activeRun.plan.intent} · Dependency edges: {activeRun.plan.dependency_analysis.edges.length}
                    </p>
                  </div>
                  {token && userRole === 'admin' && (
                    <button
                      type="button"
                      disabled={probingGit}
                      onClick={() => void handleProbeLiveGit()}
                      className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60 whitespace-nowrap"
                    >
                      <GitBranch className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                      {probingGit ? 'กำลังตรวจ Git...' : 'Probe Live Git Status'}
                    </button>
                  )}
                </div>

                {liveGitStatus && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--color-text)]">Host Git Repository Sync Probe</span>
                      <span className="font-mono text-[11px] text-[var(--color-accent)]">{liveGitStatus.sync_status}</span>
                    </div>
                    <p className="mt-1 font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                      branch={liveGitStatus.branch || 'N/A'} · head={liveGitStatus.local_short_sha || liveGitStatus.local_sha?.slice(0, 12) || 'N/A'} · ahead={liveGitStatus.ahead_count ?? 'N/A'} · behind={liveGitStatus.behind_count ?? 'N/A'} · {liveGitStatus.dirty_worktree ? 'DIRTY' : liveGitStatus.dirty_worktree === false ? 'CLEAN' : 'UNKNOWN'}
                    </p>
                  </div>
                )}

                {inspection && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-mono font-semibold text-[var(--color-text)]">
                        <Terminal className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                        {inspection.command}
                      </span>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-secondary)]">
                        exit={inspection.exit_status} · {inspection.inspected_files.length} file(s)
                      </span>
                    </div>
                    {inspection.inspected_files.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                        <button
                          type="button"
                          onClick={() => setSelectedInspectedFile(null)}
                          className={`rounded border px-2 py-0.5 transition-colors ${
                            selectedInspectedFile === null
                              ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                              : 'border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                          }`}
                        >
                          All ({inspection.inspected_files.length})
                        </button>
                        {inspection.inspected_files.map((f) => (
                          <button
                            key={f}
                            type="button"
                            onClick={() => setSelectedInspectedFile(f === selectedInspectedFile ? null : f)}
                            className={`rounded border px-2 py-0.5 transition-colors ${
                              selectedInspectedFile === f
                                ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                                : 'border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                            }`}
                          >
                            {f}
                          </button>
                        ))}
                      </div>
                    )}
                    {inspection.output && (
                      <pre className="zyrq-code-scroll max-h-40 rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)] p-2.5 font-mono text-[11px] text-[var(--color-text)]">
                        {inspection.output}
                      </pre>
                    )}
                    {activeSourceContexts.length > 0 && (
                      <div className="space-y-2">
                        <p className="font-semibold text-[var(--color-text)]">Localized Source Context</p>
                        {activeSourceContexts.map((ctx, i) => (
                          <div key={`${ctx.file}-${i}`} className="min-w-0 overflow-hidden rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)] p-2.5">
                            <p className="truncate font-mono text-[11px] font-semibold text-[var(--color-accent)]">
                              {ctx.file}:{ctx.line}
                            </p>
                            {ctx.excerpt && (
                              <pre className="zyrq-code-scroll mt-1 max-h-40 font-mono text-[10px] leading-4 text-[var(--color-text-secondary)]">
                                {ctx.excerpt}
                              </pre>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                <div className="divide-y divide-[var(--color-border)]/60 text-xs">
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

            {/* 2. CODE DIFF VIEWER */}
            {screen === 'diff' && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-[var(--color-text)]">
                    Proposed / Applied Code Diffs ({diffCount})
                  </h2>
                  {(hasRealDiff || diffItems.length > 0) && (
                    <div className="inline-flex rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-0.5 text-[11px]">
                      <button
                        type="button"
                        onClick={() => setDiffViewMode('unified')}
                        className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                          diffViewMode === 'unified'
                            ? 'bg-[var(--color-primary)] text-white'
                            : 'text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                        }`}
                      >
                        Unified
                      </button>
                      <button
                        type="button"
                        onClick={() => setDiffViewMode('split')}
                        className={`rounded-md px-2.5 py-1 font-medium transition-colors ${
                          diffViewMode === 'split'
                            ? 'bg-[var(--color-primary)] text-white'
                            : 'text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                        }`}
                      >
                        Split Compare
                      </button>
                    </div>
                  )}
                </div>

                {hasRealDiff && diffSummary && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-3 font-mono tabular-nums">
                        <span className="text-[var(--color-text)]">{diffSummary.changed_files.length} changed file(s)</span>
                        <span className="text-[var(--color-success)]">+{diffSummary.additions} additions</span>
                        <span className="text-[var(--color-danger)]">-{diffSummary.deletions} deletions</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          if (diffSummary.diff_sha256 && navigator.clipboard?.writeText) {
                            void navigator.clipboard.writeText(diffSummary.diff_sha256);
                            setCopiedSha(true);
                            window.setTimeout(() => setCopiedSha(false), 1500);
                          }
                        }}
                        className="inline-flex items-center gap-1 rounded-md border border-[var(--color-border)] px-2 py-1 font-mono text-[10px] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]"
                      >
                        <Copy className="h-3 w-3" aria-hidden="true" />
                        {copiedSha ? 'Copied SHA-256' : 'Copy SHA-256'}
                      </button>
                    </div>
                    <p className="break-all font-mono text-[11px] tabular-nums text-[var(--color-success)]">
                      diff_sha256: {diffSummary.diff_sha256}
                    </p>
                    {diffSummary.files_stats && diffSummary.files_stats.length > 0 && (
                      <div className="flex flex-wrap gap-2 font-mono text-[10px]">
                        {diffSummary.files_stats.map((fsItem) => (
                          <button
                            key={fsItem.file}
                            type="button"
                            onClick={() => setSelectedDiffFile(fsItem.file === selectedDiffFile ? 'ALL' : fsItem.file)}
                            className={`rounded border px-2 py-0.5 transition-colors ${
                              selectedDiffFile === fsItem.file
                                ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                                : 'border-[var(--color-border)] text-[var(--color-text-secondary)] hover:text-[var(--color-text)]'
                            }`}
                          >
                            {fsItem.file} (+{fsItem.additions}/-{fsItem.deletions})
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}

                {availableDiffFiles.length > 1 && (
                  <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                    <button
                      type="button"
                      onClick={() => setSelectedDiffFile('ALL')}
                      className={`rounded border px-2 py-0.5 ${
                        selectedDiffFile === 'ALL'
                          ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                          : 'border-[var(--color-border)] text-[var(--color-text-secondary)]'
                      }`}
                    >
                      All Files ({availableDiffFiles.length})
                    </button>
                    {availableDiffFiles.map((fname) => (
                      <button
                        key={fname}
                        type="button"
                        onClick={() => setSelectedDiffFile(fname)}
                        className={`rounded border px-2 py-0.5 ${
                          selectedDiffFile === fname
                            ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                            : 'border-[var(--color-border)] text-[var(--color-text-secondary)]'
                        }`}
                      >
                        {fname}
                      </button>
                    ))}
                  </div>
                )}

                {diffItems.length === 0 && !hasRealDiff ? (
                  <p className="text-xs text-[var(--color-warning)]">
                    NO EVIDENCE — รอบการทำงานนี้ไม่มีการแก้ไขไฟล์หรือสร้าง Diff Preview
                  </p>
                ) : diffViewMode === 'split' ? (
                  <div className="zyrq-code-scroll rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]">
                    <div className="grid min-w-[640px] grid-cols-2 border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] font-mono text-[10px] font-semibold text-[var(--color-text-muted)]">
                      <div className="border-r border-[var(--color-border)] px-3 py-1.5">Original (Before)</div>
                      <div className="px-3 py-1.5">Patched (Isolated Workspace)</div>
                    </div>
                    <div className="max-h-80 overflow-y-auto font-mono text-[11px] leading-5">
                      {splitDiffRows.map((row, idx) => (
                        <div key={idx} className="grid min-w-[640px] grid-cols-2 border-b border-[var(--color-border)]/30 last:border-b-0">
                          <div
                            className={`flex gap-2 border-r border-[var(--color-border)] px-2.5 py-0.5 ${
                              row.leftKind === 'remove'
                                ? 'bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
                                : row.leftKind === 'empty'
                                  ? 'bg-[var(--color-surface-raised)]/40 text-[var(--color-text-muted)]'
                                  : 'text-[var(--color-text-secondary)]'
                            }`}
                          >
                            <span className="w-7 shrink-0 select-none text-right tabular-nums opacity-60">{row.leftNum}</span>
                            <span className="whitespace-pre">{row.leftKind === 'remove' ? `- ${row.leftText}` : row.leftText}</span>
                          </div>
                          <div
                            className={`flex gap-2 px-2.5 py-0.5 ${
                              row.rightKind === 'add'
                                ? 'bg-[var(--color-success-bg)] text-[var(--color-success)]'
                                : row.rightKind === 'empty'
                                  ? 'bg-[var(--color-surface-raised)]/40 text-[var(--color-text-muted)]'
                                  : 'text-[var(--color-text-secondary)]'
                            }`}
                          >
                            <span className="w-7 shrink-0 select-none text-right tabular-nums opacity-60">{row.rightNum}</span>
                            <span className="whitespace-pre">{row.rightKind === 'add' ? `+ ${row.rightText}` : row.rightText}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="space-y-3">
                    {diffItems.length > 0 && selectedDiffFile === 'ALL' ? (
                      diffItems.map((item, idx) => (
                        <div key={idx} className="border-t border-[var(--color-border)]/60 pt-3 first:border-t-0 first:pt-0">
                          <div className="flex items-center justify-between text-xs">
                            <span className="font-mono font-semibold text-[var(--color-text)]">{item.tool_id}</span>
                            <StatusIndicator status={normalizeStatus(item.status)} />
                          </div>
                          <pre className="zyrq-code-scroll mt-2 max-h-64 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-[11px] leading-5 text-[var(--color-text)]">
                            {item.renderedDiff}
                          </pre>
                        </div>
                      ))
                    ) : (
                      <pre className="zyrq-code-scroll max-h-72 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-[11px] leading-5 text-[var(--color-text)]">
                        {activeUnifiedDiffText}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            )}

            {/* 3. WORKFLOW ORCHESTRATOR */}
            {screen === 'test' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--color-text)]">
                      DAG Orchestrator & Verification Runner
                    </h2>
                    <p className="mt-0.5 font-mono text-[11px] text-[var(--color-text-muted)]">
                      acyclic={String(activeRun.plan.dependency_analysis.acyclic)} · nodes={activeRun.plan.dependency_analysis.nodes.length} · edges={activeRun.plan.dependency_analysis.edges.length}
                      {activeRun.plan.dependency_analysis.critical_path.length > 0
                        ? ` · critical=${activeRun.plan.dependency_analysis.critical_path.join('→')}`
                        : ''}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {token && (
                      <button
                        type="button"
                        onClick={() => setShowBackendLogs((prev) => !prev)}
                        className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 whitespace-nowrap shrink-0"
                      >
                        <Terminal className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                        {showBackendLogs ? 'ซ่อน Backend Logs' : 'Live Backend Logs'}
                      </button>
                    )}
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
                </div>

                {/* DAG Steps */}
                <div className="grid gap-2 sm:grid-cols-2">
                  {activeRun.plan.decomposition.map((step) => {
                    const isCritical = activeRun.plan.dependency_analysis.critical_path.includes(step.step_id);
                    return (
                      <div key={step.step_id} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-semibold text-[var(--color-accent)]">
                            {step.step_id} · {step.tool_id}
                          </span>
                          <span className="font-mono text-[10px] text-[var(--color-text-muted)]">
                            {step.mutating ? 'MUTATING' : 'READ-ONLY'}
                            {isCritical ? ' · CRITICAL' : ''}
                          </span>
                        </div>
                        <p className="mt-1 font-semibold text-[var(--color-text)]">{step.title}</p>
                        <p className="mt-0.5 text-[11px] text-[var(--color-text-secondary)]">{step.rationale}</p>
                        <p className="mt-1.5 font-mono text-[10px] text-[var(--color-text-muted)]">
                          depends_on: {step.depends_on.length > 0 ? step.depends_on.join(', ') : 'ROOT'}
                        </p>
                      </div>
                    );
                  })}
                </div>

                {/* Verification Matrix */}
                <dl className="divide-y divide-[var(--color-border)]/60 text-xs">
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

                {unitTestDetail && (unitTestDetail.command || unitTestDetail.stdout || unitTestDetail.stderr) && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-mono font-semibold text-[var(--color-text)]">
                        {unitTestDetail.command || 'Test Command'}
                      </span>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                        exit_code={unitTestDetail.exit_code ?? 'null'} · workspace={unitTestDetail.workspace || 'isolated_workspace'}
                        {unitTestDetail.timestamp ? ` · ${unitTestDetail.timestamp}` : ''}
                      </span>
                    </div>
                    {(unitTestDetail.stdout || unitTestDetail.stderr || unitTestDetail.tail) && (
                      <pre className="zyrq-code-scroll max-h-52 rounded-lg border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)] p-2.5 font-mono text-[11px] text-[var(--color-text)]">
                        {[
                          unitTestDetail.stdout ? `[stdout]\n${unitTestDetail.stdout}` : '',
                          unitTestDetail.stderr ? `[stderr]\n${unitTestDetail.stderr}` : '',
                          !unitTestDetail.stdout && !unitTestDetail.stderr && unitTestDetail.tail ? unitTestDetail.tail : '',
                        ]
                          .filter(Boolean)
                          .join('\n\n')}
                      </pre>
                    )}
                  </div>
                )}

                {showBackendLogs && token && (
                  <div className="border-t border-[var(--color-border)]/60 pt-3">
                    <WorkflowLogsConsole token={token} />
                  </div>
                )}
              </div>
            )}

            {/* 4. EVIDENCE CENTER & SEARCHABLE REGISTRY */}
            {screen === 'evidence' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-[var(--color-text)]">
                    Test Results, Immutable Manifest & Audit Trail
                  </h2>
                  {token && (
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => void handleClaimIntegrityCheck()}
                      className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60 whitespace-nowrap"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                      Verify Claim Integrity
                    </button>
                  )}
                </div>

                {/* Searchable, filterable Evidence Registry Table */}
                <div className="space-y-2.5">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
                    <div className="relative flex-1">
                      <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-text-muted)]" />
                      <input
                        type="search"
                        value={registrySearch}
                        onChange={(e) => setRegistrySearch(e.target.value)}
                        placeholder="Search evidence filename, source, SHA-256, or status..."
                        aria-label="Search evidence registry"
                        className="h-8 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] pr-3 pl-8 text-xs text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:border-[var(--color-focus)] focus:outline-none"
                      />
                    </div>
                    <select
                      aria-label="Filter evidence category"
                      value={registryCategory}
                      onChange={(e) => setRegistryCategory(e.target.value)}
                      className="h-8 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
                    >
                      <option value="ALL">All Categories ({evidenceRegistryRows.length})</option>
                      <option value="manifest">Manifest</option>
                      <option value="workflow_evidence">Workflow Evidence</option>
                      <option value="dataset">Dataset</option>
                      <option value="workspace_file">Workspace File</option>
                      <option value="tool_invocation">Tool Invocation</option>
                    </select>
                  </div>

                  {filteredEvidenceRows.length > 0 && (
                    <div className="overflow-x-auto rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)]">
                      <table className="w-full min-w-[600px] text-left text-xs">
                        <thead className="border-b border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[11px] font-medium text-[var(--color-text-muted)]">
                          <tr>
                            <th className="px-3 py-2">Filename / Artifact</th>
                            <th className="px-3 py-2">Source</th>
                            <th className="px-3 py-2">Category</th>
                            <th className="px-3 py-2">SHA-256</th>
                            <th className="px-3 py-2">Status</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[var(--color-border)]/60">
                          {filteredEvidenceRows.map((row) => {
                            const selected = selectedEvidenceId === row.id;
                            return (
                              <tr
                                key={row.id}
                                onClick={() => setSelectedEvidenceId(selected ? null : row.id)}
                                className={`cursor-pointer transition-colors ${
                                  selected
                                    ? 'bg-[var(--color-surface-hover)]'
                                    : 'hover:bg-[var(--color-surface-hover)]/50'
                                }`}
                              >
                                <td className="px-3 py-2 font-medium text-[var(--color-text)]">
                                  {row.filename}
                                </td>
                                <td className="max-w-[160px] truncate px-3 py-2 text-[var(--color-text-secondary)]">
                                  {row.source}
                                </td>
                                <td className="px-3 py-2 font-mono text-[11px] text-[var(--color-text-muted)]">
                                  {row.category}
                                </td>
                                <td className="px-3 py-2 font-mono text-[11px] text-[var(--color-text-secondary)]">
                                  {row.sha256 ? `${row.sha256.slice(0, 12)}…` : '—'}
                                  {row.shaVerified === true && ' (OK)'}
                                  {row.shaVerified === false && ' (FAIL)'}
                                </td>
                                <td className="px-3 py-2 font-mono text-[11px] text-[var(--color-text)]">
                                  {row.status}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  )}

                  {selectedEvidenceRow && (
                    <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--color-border)]/60 pb-2">
                        <span className="font-semibold text-[var(--color-text)]">
                          Evidence Detail: {selectedEvidenceRow.filename}
                        </span>
                        <div className="flex items-center gap-2">
                          {selectedEvidenceRow.datasetId && token && (
                            <button
                              type="button"
                              disabled={verifyingDsId === selectedEvidenceRow.datasetId}
                              onClick={() => void handleVerifyEvidenceDataset(selectedEvidenceRow.datasetId!)}
                              className="rounded border border-[var(--color-border)] px-2 py-0.5 text-[11px] text-[var(--color-text)] hover:bg-[var(--color-surface-hover)] disabled:opacity-50"
                            >
                              {verifyingDsId === selectedEvidenceRow.datasetId ? 'Verifying…' : 'Verify Dataset SHA-256'}
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => setSelectedEvidenceId(null)}
                            className="text-[11px] text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                          >
                            Close
                          </button>
                        </div>
                      </div>
                      <pre className="zyrq-code-scroll max-h-56 font-mono text-[11px] text-[var(--color-text-secondary)]">
                        {JSON.stringify(selectedEvidenceRow.detail, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>

                {manifest ? (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5 text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--color-text)]">
                        <Lock className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                        Workflow Evidence Manifest
                      </span>
                      <span className={`font-mono text-[10px] font-semibold ${manifest.immutable ? 'text-[var(--color-success)]' : 'text-[var(--color-warning)]'}`}>
                        {manifest.immutable ? 'IMMUTABLE SEALED' : 'STAGED (PRE-APPROVAL)'}
                      </span>
                    </div>
                    <dl className="divide-y divide-[var(--color-border)]/50 font-mono text-[11px]">
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">workflow_id</dt><dd className="truncate text-[var(--color-text)]">{manifest.workflow_id}</dd></div>
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">repo_identity</dt><dd className="truncate text-[var(--color-text)]">{manifest.repo_identity}</dd></div>
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">original_head</dt><dd className="truncate text-[var(--color-text)]">{manifest.original_head}</dd></div>
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">diff_sha256</dt><dd className="truncate text-[var(--color-success)]">{manifest.diff_sha256 || 'NO EVIDENCE'}</dd></div>
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">test_results</dt><dd className="truncate text-[var(--color-text)]">{manifest.test_results?.status} (exit={manifest.test_results?.exit_code ?? 'null'})</dd></div>
                      <div className="flex justify-between gap-2 py-1.5"><dt className="text-[var(--color-text-muted)]">manifest_sha256</dt><dd className="truncate text-[var(--color-accent)]">{manifest.manifest_sha256}</dd></div>
                    </dl>
                  </div>
                ) : (
                  <p className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs text-[var(--color-warning)]">
                    UNVERIFIED MANIFEST — รอบงานนี้ยังไม่มี Immutable Workflow Manifest จาก Repository Repair Engine
                  </p>
                )}

                <div>
                  <h3 className="text-sm font-semibold text-[var(--color-text)]">
                    SHA-256 Evidence Ledger ({activeRun.evidence.length})
                  </h3>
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

                {/* Real Backend Audit Trail */}
                <div className="border-t border-[var(--color-border)]/60 pt-3">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold text-[var(--color-text)]">Platform Audit Trail</h3>
                    {token && userRole === 'admin' && (
                      <button
                        type="button"
                        disabled={loadingAudit}
                        onClick={() => void handleLoadAuditLogs()}
                        className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60"
                      >
                        <History className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                        {loadingAudit ? 'กำลังโหลด...' : auditLogs ? 'อัปเดต Audit Trail' : 'โหลด Audit Trail'}
                      </button>
                    )}
                  </div>
                  {userRole !== 'admin' ? (
                    <p className="mt-2 font-mono text-[11px] text-[var(--color-text-muted)]">
                      ADMIN ONLY: บันทึก Audit Trail ระดับระบบสงวนสิทธิ์ให้ผู้ดูแลระบบเท่านั้น
                    </p>
                  ) : !auditLogs ? (
                    <p className="mt-2 text-xs text-[var(--color-text-secondary)]">
                      กด &ldquo;โหลด Audit Trail&rdquo; เพื่อดึงบันทึกเหตุการณ์จริงจากฐานข้อมูล SQLite
                    </p>
                  ) : auditLogs.length === 0 ? (
                    <p className="mt-2 text-xs text-[var(--color-text-muted)]">ยังไม่มีบันทึก Audit Log</p>
                  ) : (
                    <div className="mt-2 max-h-52 divide-y divide-[var(--color-border)]/50 overflow-y-auto rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3">
                      {auditLogs.map((log) => (
                        <div key={log.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-[11px]">
                          <div className="min-w-0">
                            <span className="font-mono font-semibold text-[var(--color-text)]">{log.action}</span>
                            <span className="ml-2 text-[var(--color-text-secondary)]">{log.target}</span>
                          </div>
                          <div className="font-mono text-[10px] tabular-nums text-[var(--color-text-muted)]">
                            {log.outcome} · {log.actor_email || log.actor_id}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* 5. GOVERNANCE CONSOLE */}
            {screen === 'approval' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h2 className="text-sm font-semibold text-[var(--color-text)]">Fail-Closed Tier-2 HMAC Governance Console</h2>
                    <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">
                      Run Status: <span className="font-mono font-semibold">{activeRun.status}</span> · Policy: <span className="font-mono">{activeRun.permission_policy}</span>
                    </p>
                  </div>
                  {token && (
                    <button
                      type="button"
                      disabled={loadingStep10056}
                      onClick={() => void handleLoadStep10056Status()}
                      className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-[11px] font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]/60 disabled:opacity-60"
                    >
                      <Lock className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                      {loadingStep10056 ? 'กำลังตรวจ...' : 'Check Step-10056 Governance'}
                    </button>
                  )}
                </div>

                {step10056Status && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 font-mono text-[11px] text-[var(--color-text-secondary)]">
                    <p className="font-semibold text-[var(--color-text)]">
                      Step-10056 Tier-2 Governance Status: {String(step10056Status.status || (step10056Status.ok ? 'READY' : 'UNVERIFIED'))}
                    </p>
                    <p className="mt-1 break-all text-[10px]">
                      {JSON.stringify(step10056Status)}
                    </p>
                  </div>
                )}

                {tier2Approval && (
                  <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-xs space-y-1 font-mono">
                    <p className="text-[var(--color-text)]">Tier-2 Ticket: {tier2Approval.approval_id} · status={tier2Approval.status}</p>
                    <p className="truncate text-[var(--color-text-muted)]">scope={tier2Approval.scope}</p>
                    {diffSummary?.diff_sha256 && (
                      <p className="truncate text-[var(--color-success)]">bound_diff_sha256={diffSummary.diff_sha256}</p>
                    )}
                  </div>
                )}

                {activeRun.status === 'PENDING_APPROVAL' ? (
                  <div className="space-y-3 border-t border-[var(--color-border)]/60 pt-3">
                    <p className="text-xs text-[var(--color-text-secondary)]">
                      มีคำขอแก้ไขไฟล์ที่ผ่านการทดสอบใน Isolated Workspace แล้ว รอการอนุมัติผ่าน Tier-2 HMAC จากผู้ดูแลระบบ (จะเขียนลง Working Tree เท่านั้น ไม่ commit/push อัตโนมัติ)
                    </p>
                    {userRole === 'admin' ? (
                      <div className="space-y-2.5">
                        <input
                          type="text"
                          aria-label="Approval Reason"
                          value={approvalReason}
                          onChange={(e) => setApprovalReason(e.target.value)}
                          placeholder="เหตุผลในการอนุมัติหรือปฏิเสธ (optional)"
                          className="min-h-[36px] w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
                        />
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
                      </div>
                    ) : (
                      <p className="font-mono text-xs font-semibold text-[var(--color-danger)]">
                        BLOCKED: ต้องใช้สิทธิ์ Admin ในการอนุมัติคำขอนี้
                      </p>
                    )}
                  </div>
                ) : (
                  <p className="text-xs text-[var(--color-text-secondary)]">
                    ไม่มีรายการรอตัดสินใจในรอบที่เลือก ({activeRun.approved_by ? `ผู้ตัดสิน: ${activeRun.approved_by} (${activeRun.status})` : activeRun.status})
                  </p>
                )}

                {pendingApprovalRuns.length > 0 && (
                  <div className="border-t border-[var(--color-border)]/60 pt-3">
                    <h3 className="text-xs font-semibold text-[var(--color-text)]">
                      Pending Approvals Queue ({pendingApprovalRuns.length})
                    </h3>
                    <div className="mt-2 divide-y divide-[var(--color-border)]/50 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3">
                      {pendingApprovalRuns.map((pr) => (
                        <div key={pr.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                          <div className="min-w-0">
                            <p className="truncate font-medium text-[var(--color-text)]">{pr.command}</p>
                            <p className="font-mono text-[10px] text-[var(--color-text-muted)]">
                              {pr.id.slice(0, 8)} · {pr.repo_context?.repo_path || pr.target_path}
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={() => selectRun(pr.id)}
                            className="rounded-lg border border-[var(--color-border)] px-2.5 py-1 text-[11px] font-medium text-[var(--color-accent)] hover:border-[var(--color-accent)]"
                          >
                            ตรวจและตัดสิน
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Edit Rights & Policy Guardrails */}
                <div className="border-t border-[var(--color-border)]/60 pt-3">
                  <h3 className="text-xs font-semibold text-[var(--color-text)]">Edit Rights & Policy Boundaries</h3>
                  <dl className="mt-2 divide-y divide-[var(--color-border)]/50 text-xs">
                    <div className="flex items-center justify-between py-1.5">
                      <dt className="text-[var(--color-text-secondary)]">read_only</dt>
                      <dd className="font-mono text-[11px] text-[var(--color-text)]">Inspect + AST + Read-Only Probes</dd>
                    </div>
                    <div className="flex items-center justify-between py-1.5">
                      <dt className="text-[var(--color-text-secondary)]">approval_required</dt>
                      <dd className="font-mono text-[11px] text-[var(--color-warning)]">Isolated Workspace → Tier-2 HMAC Gate</dd>
                    </div>
                    <div className="flex items-center justify-between py-1.5">
                      <dt className="text-[var(--color-text-secondary)]">Auto Commit / Push / Deploy</dt>
                      <dd className="font-mono text-[11px] text-[var(--color-danger)]">BLOCKED (Human Required)</dd>
                    </div>
                  </dl>
                </div>
              </div>
            )}
          </div>

          {/* Right Context Panel: Repository Context + Intelligence Source Separation */}
          <div className="min-w-0 space-y-4">
            {repoContext && (
              <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
                <div className="flex items-center gap-2 text-[var(--color-text)]">
                  <FolderGit2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
                  <h2 className="text-sm font-semibold">Repository Context</h2>
                </div>
                <dl className="mt-3 divide-y divide-[var(--color-border)]/60 text-xs">
                  <div className="flex items-center justify-between gap-2 py-2">
                    <dt className="text-[var(--color-text-muted)]">Branch</dt>
                    <dd className="font-mono text-[var(--color-text)]">{repoContext.branch}</dd>
                  </div>
                  <div className="flex items-center justify-between gap-2 py-2">
                    <dt className="text-[var(--color-text-muted)]">HEAD</dt>
                    <dd className="max-w-[160px] truncate font-mono text-[var(--color-text)]" title={repoContext.head}>
                      {repoContext.head}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2 py-2">
                    <dt className="text-[var(--color-text-muted)]">Working Tree</dt>
                    <dd className={`font-mono ${repoContext.dirty ? 'text-[var(--color-warning)]' : 'text-[var(--color-success)]'}`}>
                      {repoContext.working_tree_status}
                    </dd>
                  </div>
                  <div className="flex items-center justify-between gap-2 py-2">
                    <dt className="text-[var(--color-text-muted)]">Identity</dt>
                    <dd className="max-w-[160px] truncate font-mono text-[var(--color-accent)]" title={repoContext.repo_identity}>
                      {repoContext.repo_identity}
                    </dd>
                  </div>
                </dl>
              </div>
            )}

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
          </div>
        </section>
      )}

      {/* Compact Verification Status Row */}
      <dl
        className="grid gap-x-6 gap-y-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs sm:grid-cols-2 lg:grid-cols-4"
        aria-label="สถานะการตรวจสอบ"
      >
        {[
          {
            label: 'Inspect output',
            status: activeRun ? normalizeStatus(activeRun.cycle.find((s) => s.stage === 'REASON')?.status) : ('BLOCKED' as VerificationStatus),
          },
          {
            label: 'Patch / diff',
            status: hasRealDiff || diffItems.length > 0 ? ('VERIFIED' as VerificationStatus) : ('NO EVIDENCE' as VerificationStatus),
          },
          {
            label: 'Test execution',
            status: verification?.unit_tests?.status
              ? normalizeStatus(verification.unit_tests.status)
              : verification?.overall_status
                ? normalizeStatus(verification.overall_status)
                : ('NOT RUN' as VerificationStatus),
          },
          {
            label: 'Audit trail',
            status: activeRun && activeRun.evidence.length > 0 ? ('VERIFIED' as VerificationStatus) : ('PENDING' as VerificationStatus),
          },
        ].map((item) => (
          <div key={item.label} className="flex items-center justify-between gap-2 py-1">
            <dt className="text-[var(--color-text-secondary)]">{item.label}</dt>
            <dd>
              <StatusIndicator status={item.status} />
            </dd>
          </div>
        ))}
      </dl>

      {screen !== 'diff' && (
        <details className="group rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]">
          <summary className="flex min-h-[48px] cursor-pointer list-none items-center justify-between gap-2 px-4 py-3 text-xs font-semibold text-[var(--color-text)] transition-colors hover:bg-[var(--color-surface-hover)]">
            <span className="flex items-center gap-2">
              <Wrench className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <span>การตรวจสอบสภาพแวดล้อมและ Pipeline เชิงลึก (Self-Repair & Environment)</span>
            </span>
            <span className="font-mono text-[11px] text-[var(--color-accent)] group-open:hidden">
              แสดงรายละเอียด
            </span>
            <span className="hidden font-mono text-[11px] text-[var(--color-text-muted)] group-open:inline">
              ซ่อนรายละเอียด
            </span>
          </summary>
          <div className="border-t border-[var(--color-border)]/70 p-3 sm:p-4">
            <SelfRepairPipelinePanel
              token={token}
              userRole={userRole}
              initialSection={
                screen === 'test'
                  ? 'verification'
                  : screen === 'approval'
                    ? 'security'
                    : screen === 'inspect'
                      ? 'environment'
                      : 'mining'
              }
            />
          </div>
        </details>
      )}
    </div>
  );
}
