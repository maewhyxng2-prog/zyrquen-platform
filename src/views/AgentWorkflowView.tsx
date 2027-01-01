import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ChevronRight,
  Clock,
  FileCode2,
  GitBranch,
  History,
  Lock,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldCheck,
  Square,
  Wrench,
  XCircle,
} from 'lucide-react';
import { formatDurationMs } from '../components/agent/agentShortcuts';
import { fetchAuthConfig, type AuthConfig } from '../services/authApi';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import {
  WorkflowApiError,
  cancelWorkflowRun,
  decideWorkflowApproval,
  fetchAuthMe,
  getWorkflowProjectStatus,
  getWorkflowRun,
  listWorkflowApprovals,
  listWorkflowFileVersions,
  listWorkflowRunEvents,
  listWorkflowRuns,
  listWorkflowTools,
  mapRunStateToDisplay,
  planWorkflowGoal,
  resumeWorkflowRun,
  retryWorkflowStep,
  submitWorkflowGoal,
  type AuthMeResponse,
  type WorkflowApproval,
  type WorkflowDisplayStatus,
  type WorkflowEvent,
  type WorkflowFileVersion,
  type WorkflowProjectStatus,
  type WorkflowRunDetail,
  type WorkflowRunSummary,
  type WorkflowToolsResponse,
} from '../services/workflowApi';

interface AgentProject {
  id: string;
  name: string;
  isDemoData?: boolean;
}

interface AgentFile {
  id: string;
  projectId: string;
  name: string;
  isDemoData?: boolean;
}

export type AgentWorkspaceTab = 'chat' | 'terminal' | 'workflow';

interface AgentWorkflowViewProps {
  projects: AgentProject[];
  files: AgentFile[];
  dataMode: 'local' | 'remote';
  getAccessToken: () => string | null;
  onNotify: (message: string) => void;
  agentChat?: ReactNode;
  terminalPanel?: ReactNode;
  activeTab?: AgentWorkspaceTab;
  onTabChange?: (tab: AgentWorkspaceTab) => void;
}

interface PlanStepPreview {
  key?: string;
  title?: string;
  kind?: string;
  toolName?: string | null;
  dependsOn?: string[];
}

const inputClass =
  'w-full rounded-xl border border-[rgba(148,163,214,0.22)] bg-[#080c18] px-3 py-2 text-sm text-[#eef2ff] focus:border-[#7c5cff] focus:outline-none';
const buttonClass =
  'inline-flex items-center justify-center gap-1.5 rounded-xl border border-[rgba(148,163,214,0.24)] bg-[#13192f] px-3 py-1.5 text-xs sm:text-sm font-medium text-[#e2e8ff] hover:bg-[#1c2544] disabled:opacity-45 transition-colors cursor-pointer whitespace-nowrap';
const primaryButtonClass =
  'inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] px-3.5 py-2 text-xs sm:text-sm font-semibold text-white hover:brightness-110 disabled:opacity-45 transition-all cursor-pointer whitespace-nowrap';

const PIPELINE_STAGES = [
  'Workspace',
  'Planner',
  'Orchestrator',
  'Registered Tools',
  'ApprovalGate',
  'Execution',
  'Results',
] as const;

const GOAL_PRESETS = [
  { label: 'ตรวจสอบโปรเจกต์', goal: 'inspect project', hint: 'สแกนโครงสร้างและไฟล์ในโปรเจกต์' },
  { label: 'ตรวจความถูกต้อง', goal: 'validate project', hint: 'ตรวจ schema และความสมบูรณ์' },
  { label: 'วิเคราะห์โปรเจกต์', goal: 'project analytics', hint: 'สรุปสถิติและภาพรวมงาน' },
  { label: 'ต่อท้ายไฟล์', goal: 'append files', hint: 'เพิ่มเนื้อหาต่อท้ายไฟล์ที่เลือก (ต้องอนุมัติ)' },
  { label: 'สรุปไฟล์', goal: 'summarize files', hint: 'สรุปสาระสำคัญของไฟล์เป้าหมาย' },
] as const;

function displayStatusStyle(status: WorkflowDisplayStatus): string {
  switch (status) {
    case 'COMPLETED':
      return 'border-emerald-400/35 bg-emerald-950/35 text-emerald-300';
    case 'RUNNING':
      return 'border-sky-400/35 bg-sky-950/35 text-sky-300';
    case 'BLOCKED':
      return 'border-amber-400/35 bg-amber-950/35 text-amber-200';
    case 'QUEUED':
      return 'border-indigo-400/35 bg-indigo-950/35 text-indigo-200';
    case 'FAILED':
      return 'border-red-400/35 bg-red-950/35 text-red-300';
    case 'CANCELLED':
      return 'border-slate-400/30 bg-slate-900/50 text-slate-300';
    default:
      return 'border-slate-400/25 bg-slate-900/40 text-slate-300';
  }
}

function extractPlannedSteps(planPayload: Record<string, unknown> | null): PlanStepPreview[] {
  if (!planPayload) return [];
  const agentPlan = planPayload.agentPlan;
  if (!agentPlan || typeof agentPlan !== 'object' || Array.isArray(agentPlan)) return [];
  const steps = (agentPlan as Record<string, unknown>).steps;
  if (!Array.isArray(steps)) return [];
  return steps
    .filter((step): step is Record<string, unknown> => Boolean(step && typeof step === 'object' && !Array.isArray(step)))
    .map((step) => ({
      key: typeof step.key === 'string' ? step.key : undefined,
      title: typeof step.title === 'string' ? step.title : undefined,
      kind: typeof step.kind === 'string' ? step.kind : undefined,
      toolName: typeof step.toolName === 'string' ? step.toolName : null,
      dependsOn: Array.isArray(step.dependsOn)
        ? step.dependsOn.filter((d): d is string => typeof d === 'string')
        : [],
    }));
}

function formatErrorMessage(err: unknown): string {
  if (err instanceof WorkflowApiError) {
    const parts = [`${err.message}${err.status ? ` (HTTP ${err.status})` : ''}`];
    if (err.details.missingNames?.length) {
      parts.push(`ไม่พบไฟล์: ${err.details.missingNames.join(', ')}`);
    }
    if (err.details.invalidNames?.length) {
      parts.push(`ชื่อไฟล์ไม่ถูกต้อง: ${err.details.invalidNames.join(', ')}`);
    }
    if (err.details.candidates?.length) {
      const names = err.details.candidates.map((c) => c.name || c.id).filter(Boolean);
      if (names.length) parts.push(`ตัวเลือกที่พบ: ${names.join(', ')}`);
    }
    if (err.details.missing?.length) {
      const fields = err.details.missing
        .flatMap((m) => m.fields ?? [])
        .filter(Boolean);
      if (fields.length) parts.push(`ต้องระบุข้อมูลเพิ่ม: ${fields.join(', ')}`);
    }
    return parts.join(' · ');
  }
  return err instanceof Error ? err.message : 'WORKFLOW_ACTION_FAILED';
}

function formatJsonPreview(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function AgentWorkflowView({
  projects,
  files,
  dataMode,
  getAccessToken,
  onNotify,
  agentChat,
  terminalPanel,
  activeTab: controlledTab,
  onTabChange,
}: AgentWorkflowViewProps) {
  const [internalTab, setInternalTab] = useState<AgentWorkspaceTab>(agentChat ? 'chat' : 'workflow');
  const activeTab = controlledTab ?? internalTab;
  const setActiveTab = useCallback(
    (tab: AgentWorkspaceTab) => {
      if (onTabChange) {
        onTabChange(tab);
      } else {
        setInternalTab(tab);
      }
    },
    [onTabChange],
  );
  const realProjects = useMemo(
    () => projects.filter((project) => !project.isDemoData),
    [projects],
  );
  const [projectId, setProjectId] = useState('');
  const [fileId, setFileId] = useState('');
  const [goal, setGoal] = useState('inspect project');
  const [content, setContent] = useState('');
  const [runs, setRuns] = useState<WorkflowRunSummary[]>([]);
  const [approvals, setApprovals] = useState<WorkflowApproval[]>([]);
  const [selectedRunId, setSelectedRunId] = useState('');
  const [selectedRun, setSelectedRun] = useState<WorkflowRunDetail | null>(null);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [projectStatus, setProjectStatus] = useState<WorkflowProjectStatus | null>(null);
  const [fileVersions, setFileVersions] = useState<WorkflowFileVersion[]>([]);
  const [toolsData, setToolsData] = useState<WorkflowToolsResponse | null>(null);
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null);
  const [planResult, setPlanResult] = useState<Record<string, unknown> | null>(null);
  const [showRawPlan, setShowRawPlan] = useState(false);
  const [showTools, setShowTools] = useState(false);
  const [toolSearch, setToolSearch] = useState('');
  const [toolFilter, setToolFilter] = useState<'all' | 'read' | 'write'>('all');
  const [busy, setBusy] = useState(false);
  const [actionPhase, setActionPhase] = useState<{ label: string; startedAt: number } | null>(null);
  const [actionElapsedMs, setActionElapsedMs] = useState(0);
  const [error, setError] = useState<string | null>(null);

  // Live diagnostics shown honestly when local mode prevents real execution
  const [localWsStatus, setLocalWsStatus] = useState<WorkspaceStatus | null>(null);
  const [localAuthConfig, setLocalAuthConfig] = useState<AuthConfig | null>(null);
  const [localCheckError, setLocalCheckError] = useState<string | null>(null);

  const projectFiles = useMemo(
    () => files.filter((file) => file.projectId === projectId && !file.isDemoData),
    [files, projectId],
  );

  const requireToken = useCallback((): string => {
    const token = getAccessToken();
    if (!token) throw new Error('AUTH_NOT_CONFIGURED');
    return token;
  }, [getAccessToken]);

  const loadRunEvidence = useCallback(
    async (runId: string) => {
      const token = requireToken();
      const [detail, runEvents] = await Promise.all([
        getWorkflowRun(token, runId),
        listWorkflowRunEvents(token, runId),
      ]);
      setSelectedRunId(runId);
      setSelectedRun(detail);
      setEvents(runEvents);
    },
    [requireToken],
  );

  const refreshProjectContext = useCallback(
    async (targetProjectId: string, targetFileId: string) => {
      if (dataMode !== 'remote') return;
      const token = getAccessToken();
      if (!token) return;
      if (targetProjectId) {
        try {
          setProjectStatus(await getWorkflowProjectStatus(token, targetProjectId));
        } catch {
          setProjectStatus(null);
        }
      } else {
        setProjectStatus(null);
      }
      if (targetFileId) {
        try {
          setFileVersions(await listWorkflowFileVersions(token, targetFileId));
        } catch {
          setFileVersions([]);
        }
      } else {
        setFileVersions([]);
      }
    },
    [dataMode, getAccessToken],
  );

  const refresh = useCallback(async () => {
    if (dataMode !== 'remote') return;
    const token = getAccessToken();
    if (!token) {
      setError('AUTH_NOT_CONFIGURED: กรุณาเข้าสู่ระบบก่อนใช้ เวิร์กโฟลว์ Agent');
      return;
    }
    try {
      const [nextRuns, nextApprovals, nextTools, nextMe] = await Promise.all([
        listWorkflowRuns(token),
        listWorkflowApprovals(token),
        listWorkflowTools(token).catch(() => null),
        fetchAuthMe(token).catch(() => null),
      ]);
      setRuns(nextRuns);
      setApprovals(nextApprovals);
      if (nextTools) setToolsData(nextTools);
      if (nextMe) setAuthMe(nextMe);
      setError(null);
    } catch (err) {
      setError(formatErrorMessage(err));
    }
  }, [dataMode, getAccessToken]);

  useEffect(() => {
    if (dataMode === 'remote') {
      void refresh();
      return;
    }
    let cancelled = false;
    Promise.all([
      fetchWorkspaceStatus({ timeoutMs: 5000 }),
      fetchAuthConfig({ timeoutMs: 5000 }),
    ])
      .then(([ws, auth]) => {
        if (cancelled) return;
        setLocalWsStatus(ws);
        setLocalAuthConfig(auth);
        setLocalCheckError(null);
      })
      .catch((err) => {
        if (!cancelled) {
          setLocalCheckError(err instanceof Error ? err.message : 'BACKEND_CHECK_FAILED');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [dataMode, refresh]);

  useEffect(() => {
    if (!projectId && realProjects.length > 0) setProjectId(realProjects[0].id);
  }, [projectId, realProjects]);

  useEffect(() => {
    void refreshProjectContext(projectId, fileId);
  }, [projectId, fileId, refreshProjectContext]);

  // Poll orchestrator automatically only when a real run is active
  const hasActiveRun = useMemo(
    () => runs.some((run) => run.state === 'running' || run.state === 'queued'),
    [runs],
  );

  useEffect(() => {
    if (dataMode !== 'remote' || !hasActiveRun) return;
    const timer = window.setInterval(() => {
      void refresh();
      if (selectedRunId) {
        void loadRunEvidence(selectedRunId).catch(() => {});
      }
    }, 5000);
    return () => window.clearInterval(timer);
  }, [dataMode, hasActiveRun, refresh, selectedRunId, loadRunEvidence]);

  useEffect(() => {
    if (!actionPhase) {
      setActionElapsedMs(0);
      return;
    }
    const tick = () => setActionElapsedMs(Math.max(0, Date.now() - actionPhase.startedAt));
    tick();
    const timer = window.setInterval(tick, 100);
    return () => window.clearInterval(timer);
  }, [actionPhase]);

  function goalInput() {
    const input: Record<string, unknown> = {};
    if (fileId) input.files = [{ fileId }];
    if (content) input.content = content;
    return { projectId, goal: goal.trim(), input };
  }

  async function runAction(action: () => Promise<void>, label = 'กำลังประมวลผลกับ Backend…') {
    setBusy(true);
    setActionPhase({ label, startedAt: Date.now() });
    setError(null);
    try {
      await action();
      await refresh();
      await refreshProjectContext(projectId, fileId);
    } catch (err) {
      const message = formatErrorMessage(err);
      setError(message);
      onNotify(message);
    } finally {
      setActionPhase(null);
      setBusy(false);
    }
  }

  const plannedSteps = useMemo(() => extractPlannedSteps(planResult), [planResult]);

  const filteredTools = useMemo(() => {
    const list = toolsData?.tools ?? [];
    const needle = toolSearch.trim().toLowerCase();
    return list.filter((tool) => {
      if (toolFilter === 'read' && !tool.readOnly) return false;
      if (toolFilter === 'write' && tool.readOnly) return false;
      if (needle && !tool.name.toLowerCase().includes(needle)) return false;
      return true;
    });
  }, [toolsData, toolSearch, toolFilter]);

  const localBlockers = [
    ...(localWsStatus?.blockers ?? []),
    ...(localAuthConfig && !localAuthConfig.configured ? localAuthConfig.blockers : []),
  ];
  const uniqueLocalBlockers = [...new Set(localBlockers)];
  const showTabBar = Boolean(agentChat || terminalPanel);

  return (
    <section
      className={`max-w-[1440px] mx-auto px-3 sm:px-6 text-[#eef2ff] ${
        activeTab === 'terminal' && terminalPanel
          ? 'flex flex-col gap-4 h-[calc(100dvh-3.5rem)] py-4'
          : activeTab === 'chat' && agentChat
            ? 'py-2.5 space-y-2.5'
            : 'py-4 space-y-4'
      }`}
    >
      {showTabBar && (
        <div className="flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div
            role="tablist"
            aria-label="พื้นที่ทำงาน Agent"
            className="inline-flex w-full sm:w-auto overflow-x-auto rounded-xl border border-[rgba(148,163,214,0.2)] bg-[#0b1021] p-1 gap-1 shrink-0"
          >
            {agentChat && (
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'chat'}
                onClick={() => setActiveTab('chat')}
                className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                  activeTab === 'chat'
                    ? 'bg-[#6d4aff] text-white'
                    : 'text-[#a1abc7] hover:text-white'
                }`}
              >
                แชท Agent
              </button>
            )}
            {terminalPanel && (
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'terminal'}
                onClick={() => setActiveTab('terminal')}
                className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                  activeTab === 'terminal'
                    ? 'bg-[#6d4aff] text-white'
                    : 'text-[#a1abc7] hover:text-white'
                }`}
              >
                Terminal
              </button>
            )}
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'workflow'}
              onClick={() => setActiveTab('workflow')}
              className={`shrink-0 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                activeTab === 'workflow'
                  ? 'bg-[#6d4aff] text-white'
                  : 'text-[#a1abc7] hover:text-white'
              }`}
            >
              Orchestrator &amp; Tools
            </button>
          </div>
          <a
            href="#/datasets"
            className="text-xs font-medium text-[#9b8aff] hover:text-white transition-colors whitespace-nowrap px-1"
          >
            เปิด Dataset Explorer →
          </a>
        </div>
      )}

      {/* Persistent Chat Panel (never unmounts on tab switch) */}
      {agentChat && (
        <div role="tabpanel" className={activeTab === 'chat' ? 'block' : 'hidden'}>
          {agentChat}
        </div>
      )}

      {/* Persistent Terminal Panel (never unmounts on tab switch) */}
      {terminalPanel && (
        <div role="tabpanel" className={activeTab === 'terminal' ? 'flex-1 min-h-0' : 'hidden'}>
          {terminalPanel}
        </div>
      )}

      {/* Persistent Workflow Panel (never unmounts on tab switch) */}
      <div
        role="tabpanel"
        className={activeTab === 'workflow' || !showTabBar ? 'space-y-5' : 'hidden'}
      >
        {dataMode !== 'remote' ? (
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-6 space-y-4 max-w-[1160px]">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h1 className="text-xl font-semibold text-white">Agent Workflow</h1>
                <p className="mt-1 text-sm text-[#a1abc7]">
                  ระบบ Orchestration จริง: Workspace → Planner → Orchestrator → Tools → ApprovalGate → Execution → Results
                </p>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/35 bg-amber-950/35 px-3 py-1.5 text-xs font-semibold text-amber-200">
                <Lock className="w-3.5 h-3.5" />
                approved=false · executionAllowed=false
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2 pt-2">
              {PIPELINE_STAGES.map((stage, idx) => (
                <span key={stage} className="inline-flex items-center gap-1.5 text-xs text-[#9aa7cc]">
                  <span className="rounded-lg border border-[rgba(148,163,214,0.18)] bg-[#13192f] px-2.5 py-1 font-medium text-[#dce4ff]">
                    {stage}
                  </span>
                  {idx < PIPELINE_STAGES.length - 1 && (
                    <ChevronRight className="w-3.5 h-3.5 text-[#5b6787]" aria-hidden="true" />
                  )}
                </span>
              ))}
            </div>

            <div className="rounded-xl border border-amber-400/25 bg-[#121627] p-4 space-y-2">
              <p className="flex items-center gap-2 text-sm font-semibold text-amber-200">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>ยังไม่ได้เชื่อม Workspace จริง (โหมด Local Browser)</span>
              </p>
              <p className="text-sm text-[#a1abc7] leading-relaxed">
                Agent Workflow เชื่อมต่อกับ PostgreSQL, OIDC Auth และ ApprovalGate จริงใน Backend เท่านั้น
                จะไม่ใช้ Mock, Demo Data หรือคำตอบ AI ปลอมแทนผลจริง
              </p>
              {localCheckError && (
                <p className="text-xs text-red-300">ตรวจสอบสถานะเซิร์ฟเวอร์ไม่สำเร็จ: {localCheckError}</p>
              )}
              {uniqueLocalBlockers.length > 0 && (
                <div className="pt-2">
                  <p className="text-xs font-medium text-[#cbd5e1] mb-1.5">
                    เงื่อนไขที่ยังไม่พร้อม ({uniqueLocalBlockers.length} รายการ):
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {uniqueLocalBlockers.map((blocker) => (
                      <span
                        key={blocker}
                        className="rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#0b1021] px-2.5 py-1 text-[11px] text-[#fbbf24]"
                        style={{ fontFamily: 'var(--font-mono)' }}
                      >
                        {blocker}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              <div className="pt-3 flex flex-wrap gap-2.5">
                <a href="#/settings" className={primaryButtonClass}>
                  ไปหน้า Settings เพื่อเข้าสู่ระบบ
                </a>
                <a href="#/system" className={buttonClass}>
                  ตรวจสอบสถานะระบบ (RestoreProof)
                </a>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-5">
          {/* Header + Fail-closed Pipeline Posture */}
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold text-white">Agent Workflow</h1>
            <p className="text-sm text-[#a1abc7] mt-1">
              Workspace → Planner → Orchestrator → Registered Tools → ApprovalGate → Execution → Results
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-xl border border-amber-400/35 bg-amber-950/35 px-2.5 py-1.5 text-xs font-medium text-amber-200">
              <Lock className="w-3.5 h-3.5" />
              approved=false · executionAllowed=false
            </span>
            <span
              className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-medium ${
                authMe?.isAdmin
                  ? 'border-emerald-400/35 bg-emerald-950/35 text-emerald-300'
                  : 'border-[rgba(148,163,214,0.2)] bg-[#13192f] text-[#a1abc7]'
              }`}
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              {authMe?.isAdmin ? 'Admin Verified' : 'Standard User'}
            </span>
            <button
              type="button"
              className={buttonClass}
              disabled={busy}
              onClick={() => void refresh()}
            >
              <RefreshCw className={`w-3.5 h-3.5 ${busy ? 'animate-spin' : ''}`} />
              <span>รีเฟรช</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {PIPELINE_STAGES.map((stage, idx) => (
            <span key={stage} className="inline-flex items-center gap-1.5 text-[11px]">
              <span className="rounded-lg border border-[rgba(148,163,214,0.18)] bg-[#13192f] px-2.5 py-1 font-medium text-[#dce4ff]">
                {stage}
              </span>
              {idx < PIPELINE_STAGES.length - 1 && (
                <ChevronRight className="w-3.5 h-3.5 text-[#5b6787]" aria-hidden="true" />
              )}
            </span>
          ))}
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-400/40 bg-red-950/45 px-4 py-3 text-sm text-red-200 flex items-start gap-2.5"
        >
          <XCircle className="w-4 h-4 mt-0.5 shrink-0 text-red-300" />
          <span className="break-words">{error}</span>
        </div>
      )}

      {/* Workspace Context + Planner */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div className="xl:col-span-8 space-y-5 min-w-0">
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] overflow-hidden">
            {actionPhase && (
              <div className="stream-progress-track" role="progressbar" aria-label={actionPhase.label}>
                <div className="stream-progress-bar" />
              </div>
            )}
            <div className="p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-0.5">
                <h2 className="text-[16px] font-semibold text-white">Planner &amp; Target Workspace</h2>
                {actionPhase && (
                  <p className="text-xs text-[#a78bfa] tabular-nums flex items-center gap-2" role="status" aria-live="polite">
                    <span className="inline-flex items-center gap-1" aria-hidden="true">
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#a78bfa]" />
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#818cf8]" />
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#60a5fa]" />
                    </span>
                    <span>{actionPhase.label} · {formatDurationMs(actionElapsedMs)}</span>
                  </p>
                )}
              </div>
              <button
                type="button"
                className={buttonClass}
                onClick={() => setShowTools((prev) => !prev)}
              >
                <Wrench className="w-3.5 h-3.5" />
                <span>
                  Registered Tools ({toolsData?.summary.total ?? '…'})
                </span>
              </button>
            </div>

            <div className="grid gap-3 md:grid-cols-2">
              <label className="text-xs font-medium text-[#a1abc7] space-y-1.5">
                <span>โปรเจกต์จริง</span>
                <select
                  className={inputClass}
                  value={projectId}
                  onChange={(event) => {
                    setProjectId(event.target.value);
                    setFileId('');
                    setPlanResult(null);
                  }}
                >
                  {realProjects.length === 0 && (
                    <option value="">ไม่พบโปรเจกต์จริง</option>
                  )}
                  {realProjects.map((project) => (
                    <option key={project.id} value={project.id}>
                      {project.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="text-xs font-medium text-[#a1abc7] space-y-1.5">
                <span className="flex items-center justify-between gap-2">
                  <span>ไฟล์เป้าหมาย (ถ้ามี)</span>
                  {projectFiles.length > 0 && !fileId && (
                    <button
                      type="button"
                      onClick={() => setFileId(projectFiles[0].id)}
                      className="text-[11px] font-medium text-[#a78bfa] hover:text-white cursor-pointer"
                    >
                      แนบไฟล์ล่าสุด
                    </button>
                  )}
                  {fileId && (
                    <button
                      type="button"
                      onClick={() => setFileId('')}
                      className="text-[11px] font-medium text-[#8f9bc2] hover:text-white cursor-pointer"
                    >
                      ล้างไฟล์แนบ
                    </button>
                  )}
                </span>
                <select
                  className={inputClass}
                  value={fileId}
                  onChange={(event) => setFileId(event.target.value)}
                >
                  <option value="">ไม่ระบุไฟล์</option>
                  {projectFiles.map((file) => (
                    <option key={file.id} value={file.id}>
                      {file.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="text-xs font-medium text-[#a1abc7] space-y-1.5">
                <span>เป้าหมาย (Ctrl/Cmd+Enter เพื่อดูแผน)</span>
                <input
                  className={inputClass}
                  value={goal}
                  onChange={(event) => setGoal(event.target.value)}
                  onKeyDown={(event) => {
                    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter' && !busy && projectId && goal.trim()) {
                      event.preventDefault();
                      void runAction(async () => {
                        const plan = await planWorkflowGoal(requireToken(), goalInput());
                        setPlanResult(plan);
                        onNotify('สร้างแผนงานจาก Backend Planner แล้ว (ยังไม่ได้ Execute)');
                      }, 'กำลังสร้างแผนงานจาก Backend Planner…');
                    }
                  }}
                  placeholder="เช่น inspect project, validate project, append files"
                />
              </label>

              <label className="text-xs font-medium text-[#a1abc7] space-y-1.5">
                <span>เนื้อหาที่จะเขียน (ถ้ามี)</span>
                <input
                  className={inputClass}
                  value={content}
                  onChange={(event) => setContent(event.target.value)}
                  placeholder="ระบุข้อความสำหรับ tool ที่แก้ไขไฟล์"
                />
              </label>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {GOAL_PRESETS.map((preset) => {
                const isActive = goal.trim().toLowerCase() === preset.goal;
                return (
                  <button
                    key={preset.goal}
                    type="button"
                    title={preset.hint}
                    onClick={() => setGoal(preset.goal)}
                    className={`rounded-lg border px-2.5 py-1 text-xs transition-colors cursor-pointer whitespace-nowrap ${
                      isActive
                        ? 'border-[#7c5cff] bg-[#1e1b44] text-white font-medium'
                        : 'border-[rgba(148,163,214,0.18)] bg-[#13192f] text-[#c7d2fe] hover:border-[#7c5cff]/60'
                    }`}
                  >
                    {preset.label}
                  </button>
                );
              })}
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="button"
                className={buttonClass}
                disabled={busy || !projectId || !goal.trim()}
                onClick={() =>
                  void runAction(async () => {
                    const plan = await planWorkflowGoal(requireToken(), goalInput());
                    setPlanResult(plan);
                    onNotify('สร้างแผนงานจาก Backend Planner แล้ว (ยังไม่ได้ Execute)');
                  }, 'กำลังสร้างแผนงานจาก Backend Planner…')
                }
              >
                <GitBranch className="w-3.5 h-3.5" />
                <span>ดูแผนก่อน</span>
              </button>

              <button
                type="button"
                className={primaryButtonClass}
                disabled={busy || !projectId || !goal.trim()}
                onClick={() =>
                  void runAction(async () => {
                    const key =
                      typeof crypto !== 'undefined' && 'randomUUID' in crypto
                        ? crypto.randomUUID()
                        : String(Date.now());
                    const response = await submitWorkflowGoal(requireToken(), {
                      ...goalInput(),
                      idempotencyKey: 'ui-' + key,
                    });
                    const createdRun =
                      response.run && typeof response.run === 'object' && !Array.isArray(response.run)
                        ? (response.run as Record<string, unknown>)
                        : null;
                    if (createdRun && typeof createdRun.id === 'string') {
                      await loadRunEvidence(createdRun.id);
                    }
                    onNotify('ส่งเป้าหมายให้ Orchestrator แล้ว');
                  }, 'กำลังส่งเป้าหมายเข้า Orchestrator…')
                }
              >
                <Play className="w-3.5 h-3.5" />
                <span>ส่งเป้าหมาย</span>
              </button>

              {agentChat && (
                <button
                  type="button"
                  onClick={() => setActiveTab('chat')}
                  className="text-xs font-medium text-[#9b8aff] hover:text-white transition-colors cursor-pointer px-1 whitespace-nowrap"
                >
                  ไปแชท Agent →
                </button>
              )}
            </div>

            {/* Structured Plan Preview */}
            {planResult && (
              <div className="rounded-xl border border-[rgba(124,92,255,0.3)] bg-[#090e1c] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs text-[#c7d2fe]">
                    <span className="font-semibold text-white">แผนงานที่ตรวจสอบได้</span>
                    {' · Template: '}
                    <span style={{ fontFamily: 'var(--font-mono)' }}>
                      {String(planResult.routedTemplate ?? 'unknown')}
                    </span>
                    {typeof planResult.routeReason === 'string' && (
                      <span className="text-[#8f9bc2]"> ({planResult.routeReason})</span>
                    )}
                  </div>
                  <button
                    type="button"
                    className="text-xs text-[#9075ff] hover:text-white cursor-pointer"
                    onClick={() => setShowRawPlan((prev) => !prev)}
                  >
                    {showRawPlan ? 'ซ่อน JSON' : 'ดู JSON ดิบ'}
                  </button>
                </div>

                {plannedSteps.length > 0 && (
                  <ol className="space-y-2">
                    {plannedSteps.map((step, idx) => (
                      <li
                        key={step.key ?? String(idx)}
                        className="rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#10162b] px-3 py-2 text-xs flex flex-wrap items-center justify-between gap-2"
                      >
                        <div className="min-w-0">
                          <p className="font-medium text-white">
                            {idx + 1}. {step.title ?? step.key ?? 'step'}
                          </p>
                          <p className="text-[#8f9bc2] mt-0.5" style={{ fontFamily: 'var(--font-mono)' }}>
                            {step.toolName ?? 'approval_gate'}
                            {step.dependsOn?.length ? ` · dependsOn: ${step.dependsOn.join(', ')}` : ''}
                          </p>
                        </div>
                        <span
                          className={`rounded-lg border px-2 py-0.5 text-[11px] font-medium ${
                            step.kind === 'approval'
                              ? 'border-amber-400/35 bg-amber-950/35 text-amber-200'
                              : 'border-sky-400/30 bg-sky-950/30 text-sky-200'
                          }`}
                        >
                          {step.kind === 'approval' ? 'ApprovalGate' : 'Tool'}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}

                {showRawPlan && (
                  <pre
                    className="max-h-64 overflow-auto rounded-lg bg-[#050812] p-3 text-xs text-[#cbd5e1]"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  >
                    {formatJsonPreview(planResult)}
                  </pre>
                )}
              </div>
            )}

            {/* Registered Tools Inspector */}
            {showTools && (
              <div className="rounded-xl border border-[rgba(148,163,214,0.16)] bg-[#090e1c] p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-white">
                    Registered Tools จาก Backend Registry
                    {toolsData && (
                      <span className="font-normal text-[#8f9bc2]">
                        {' '}· Read-only {toolsData.summary.readOnly} · Write (ต้องอนุมัติ) {toolsData.summary.writeApprovalRequired}
                      </span>
                    )}
                  </p>
                  <div className="flex items-center gap-1.5">
                    {(['all', 'read', 'write'] as const).map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => setToolFilter(mode)}
                        className={`rounded-lg px-2.5 py-1 text-[11px] font-medium cursor-pointer ${
                          toolFilter === mode
                            ? 'bg-[#6d4aff] text-white'
                            : 'bg-[#13192f] text-[#a1abc7] hover:text-white'
                        }`}
                      >
                        {mode === 'all' ? 'ทั้งหมด' : mode === 'read' ? 'Read-only' : 'Write + Approval'}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[#707c9e] absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="search"
                    value={toolSearch}
                    onChange={(e) => setToolSearch(e.target.value)}
                    placeholder="ค้นหาชื่อ tool เช่น workspace.read_file"
                    className={`${inputClass} pl-8 py-1.5 text-xs`}
                  />
                </div>

                <div className="max-h-60 overflow-y-auto divide-y divide-[rgba(148,163,214,0.08)]">
                  {filteredTools.map((tool) => (
                    <div
                      key={tool.name}
                      className="py-2 flex flex-wrap items-center justify-between gap-2 text-xs"
                    >
                      <span className="text-[#e2e8ff]" style={{ fontFamily: 'var(--font-mono)' }}>
                        {tool.name}
                      </span>
                      <span className="flex items-center gap-2 text-[11px] tabular-nums">
                        <span className="text-[#8f9bc2]">{Math.round(tool.timeoutMs / 1000)}s</span>
                        <span className="text-[#8f9bc2]">{tool.idempotencyClass}</span>
                        <span
                          className={`rounded-md border px-2 py-0.5 ${
                            tool.approvalRequired
                              ? 'border-amber-400/30 bg-amber-950/30 text-amber-200'
                              : 'border-emerald-400/30 bg-emerald-950/30 text-emerald-300'
                          }`}
                        >
                          {tool.approvalRequired ? 'Approval Required' : 'Safe Read'}
                        </span>
                      </span>
                    </div>
                  ))}
                  {filteredTools.length === 0 && (
                    <p className="py-4 text-center text-xs text-[#7f8cb0]">
                      {toolsData ? 'ไม่พบ tool ที่ตรงกับเงื่อนไข' : 'ยังโหลด registry ไม่ได้'}
                    </p>
                  )}
                </div>
              </div>
            )}
            </div>
          </div>

          {/* Orchestrator Runs & Step Evidence */}
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-[16px] font-semibold text-white">
                <Activity className="w-4 h-4 text-[#8b7cff]" />
                <span>Orchestrator Runs ({runs.length})</span>
              </h2>
              {hasActiveRun && (
                <span className="text-xs text-sky-300">กำลังซิงก์สถานะอัตโนมัติทุก 5 วินาที</span>
              )}
            </div>

            {runs.length === 0 ? (
              <p className="py-5 text-center text-sm text-[#8f9bc2]">
                ยังไม่มีประวัติงานใน Backend สำหรับบัญชีนี้
              </p>
            ) : (
              <ul className="space-y-2.5">
                {runs.map((run) => {
                  const display = mapRunStateToDisplay(run.state);
                  const isSelected = selectedRunId === run.id;
                  const canCancel = !['succeeded', 'failed', 'cancelled'].includes(run.state);
                  const canResume = !['succeeded', 'cancelled'].includes(run.state);

                  return (
                    <li
                      key={run.id}
                      className={`rounded-xl border px-3.5 py-3 text-sm transition-colors ${
                        isSelected
                          ? 'border-[#7c5cff]/60 bg-[#141c38]'
                          : 'border-[rgba(148,163,214,0.12)] bg-[#0a0f20] hover:border-[rgba(148,163,214,0.28)]'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <button
                          type="button"
                          className="text-left min-w-0 flex-1 cursor-pointer"
                          onClick={() =>
                            void runAction(async () => {
                              await loadRunEvidence(run.id);
                            })
                          }
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <span
                              className={`rounded-md border px-2 py-0.5 text-[11px] font-semibold ${displayStatusStyle(display)}`}
                            >
                              {display}
                            </span>
                            <span className="text-xs text-[#8f9bc2]" style={{ fontFamily: 'var(--font-mono)' }}>
                              {run.id.slice(0, 8)} · {run.state}
                            </span>
                            {run.steps && (
                              <span className="text-xs text-[#a1abc7] tabular-nums">
                                · Steps {run.steps.succeeded}/{run.steps.total}
                                {run.steps.failed > 0 ? ` · Failed ${run.steps.failed}` : ''}
                                {run.steps.waitingApproval > 0 ? ` · Wait ${run.steps.waitingApproval}` : ''}
                              </span>
                            )}
                          </div>
                          <p className="mt-1 font-medium text-white truncate">
                            {run.goal || run.template || 'workflow run'}
                          </p>
                          {run.error && (
                            <p className="mt-0.5 text-xs text-red-300 truncate">{run.error}</p>
                          )}
                        </button>

                        <div className="flex items-center gap-2 shrink-0">
                          <button
                            type="button"
                            className={buttonClass}
                            disabled={busy || !canResume}
                            onClick={() =>
                              void runAction(async () => {
                                await resumeWorkflowRun(requireToken(), run.id);
                                await loadRunEvidence(run.id);
                                onNotify('ส่งคำสั่ง Resume / Recovery ไปยัง Orchestrator แล้ว');
                              })
                            }
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            <span>Resume</span>
                          </button>
                          <button
                            type="button"
                            className={buttonClass}
                            disabled={busy || !canCancel}
                            onClick={() =>
                              void runAction(async () => {
                                await cancelWorkflowRun(requireToken(), run.id);
                                await loadRunEvidence(run.id);
                                onNotify('ส่งคำสั่งยกเลิกงานแล้ว');
                              })
                            }
                          >
                            <Square className="w-3.5 h-3.5" />
                            <span>ยกเลิก</span>
                          </button>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            {/* Selected Run Detail + Step Evidence + History */}
            {selectedRun && (
              <div className="pt-4 border-t border-[rgba(148,163,214,0.14)] space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-semibold text-white">
                    รายละเอียดและหลักฐานของงาน{' '}
                    <span style={{ fontFamily: 'var(--font-mono)' }}>{selectedRun.id.slice(0, 8)}</span>
                  </h3>
                  <span className="text-xs text-[#8f9bc2]" style={{ fontFamily: 'var(--font-mono)' }}>
                    template: {selectedRun.template} · approved={String(selectedRun.approved)} · executionAllowed={String(selectedRun.executionAllowed)}
                  </span>
                </div>

                <div className="space-y-2">
                  {selectedRun.steps.map((step) => {
                    const unknownCrash = step.error === 'STEP_OUTCOME_UNKNOWN_AFTER_CRASH';
                    const canRetryStep =
                      step.state === 'failed' &&
                      !selectedRun.cancelRequested &&
                      selectedRun.state !== 'cancelled' &&
                      !unknownCrash;

                    return (
                      <div
                        key={step.key}
                        className="rounded-xl border border-[rgba(148,163,214,0.12)] bg-[#080c18] p-3 space-y-2 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="font-semibold text-white">
                              {step.title}{' '}
                              <span className="font-normal text-[#8f9bc2]" style={{ fontFamily: 'var(--font-mono)' }}>
                                ({step.key})
                              </span>
                            </p>
                            <p className="text-[#8f9bc2] mt-0.5" style={{ fontFamily: 'var(--font-mono)' }}>
                              {step.kind === 'approval' ? 'ApprovalGate' : step.toolName ?? 'tool'} · attempts: {step.attempts} · state: {step.state}
                            </p>
                          </div>

                          <div className="flex items-center gap-2">
                            {step.state === 'failed' && (
                              <button
                                type="button"
                                className={buttonClass}
                                disabled={busy || !canRetryStep}
                                title={
                                  unknownCrash
                                    ? 'ไม่สามารถ Retry อัตโนมัติได้เพราะไม่ทราบผลลัพธ์หลัง crash'
                                    : 'ลองรันขั้นตอนนี้ใหม่'
                                }
                                onClick={() =>
                                  void runAction(async () => {
                                    await retryWorkflowStep(requireToken(), selectedRun.id, step.key);
                                    await loadRunEvidence(selectedRun.id);
                                    onNotify(`ส่งคำสั่ง Retry ขั้นตอน ${step.key} แล้ว`);
                                  })
                                }
                              >
                                <RotateCcw className="w-3 h-3" />
                                <span>Retry</span>
                              </button>
                            )}
                          </div>
                        </div>

                        {step.approvedBy && (
                          <p className="text-emerald-300">
                            ผู้ตัดสินใจ: {step.approvedBy}
                            {step.decidedAt ? ` · ${step.decidedAt}` : ''}
                          </p>
                        )}
                        {step.error && (
                          <p className="text-red-300">
                            Error: {step.error}
                            {unknownCrash ? ' (ล็อกไม่ให้ replay อัตโนมัติ)' : ''}
                          </p>
                        )}
                        {step.output !== null && step.output !== undefined && (
                          <pre
                            className="max-h-40 overflow-auto rounded-lg bg-[#050812] p-2.5 text-[11px] text-[#cbd5e1]"
                            style={{ fontFamily: 'var(--font-mono)' }}
                          >
                            {formatJsonPreview(step.output)}
                          </pre>
                        )}
                      </div>
                    );
                  })}
                </div>

                {/* Event / Audit Evidence Log */}
                <div className="space-y-2">
                  <h4 className="flex items-center gap-1.5 text-xs font-semibold text-white">
                    <History className="w-3.5 h-3.5 text-[#a1abc7]" />
                    <span>Execution History &amp; Evidence ({events.length})</span>
                  </h4>
                  <ul className="max-h-60 overflow-y-auto space-y-1.5 text-xs">
                    {events.map((event, index) => (
                      <li
                        key={`${event.type}-${index}`}
                        className="rounded-lg border border-[rgba(148,163,214,0.1)] bg-[#080c18] px-3 py-2"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-[#cbd5e1]">
                          <span style={{ fontFamily: 'var(--font-mono)' }}>
                            {event.type}
                            {event.stepKey ? ` · ${event.stepKey}` : ''}
                          </span>
                          <span className="text-[11px] text-[#7f8cb0] tabular-nums">
                            {event.actor ? `${event.actor} · ` : ''}
                            {event.createdAt ?? ''}
                          </span>
                        </div>
                        {event.detail !== null && event.detail !== undefined && (
                          <pre
                            className="mt-1 text-[11px] text-[#8f9bc2] overflow-auto"
                            style={{ fontFamily: 'var(--font-mono)' }}
                          >
                            {formatJsonPreview(event.detail)}
                          </pre>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Workspace Context + ApprovalGate Queue + File Versions */}
        <div className="xl:col-span-4 space-y-5 min-w-0">
          {/* Workspace Context Card */}
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-3">
            <h2 className="text-[15px] font-semibold text-white">Workspace Context (จริง)</h2>
            {!projectStatus ? (
              <p className="text-xs text-[#8f9bc2]">
                เลือกโปรเจกต์จริงเพื่อดูจำนวนไฟล์ งานที่รออนุมัติ และ blockers จาก PostgreSQL
              </p>
            ) : (
              <div className="space-y-2 text-xs tabular-nums">
                <div className="flex items-center justify-between">
                  <span className="text-[#a1abc7]">โปรเจกต์</span>
                  <span className="text-white font-medium truncate max-w-[190px]">
                    {projectStatus.project.name ?? projectStatus.project.id}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#a1abc7]">ไฟล์ทั้งหมด</span>
                  <span className="text-white font-semibold">{projectStatus.fileCount}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#a1abc7]">งานที่กำลังดำเนินการ</span>
                  <span className="text-sky-300 font-semibold">{projectStatus.activeRuns}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#a1abc7]">รออนุมัติ (ApprovalGate)</span>
                  <span className={projectStatus.pendingApprovals > 0 ? 'text-amber-300 font-semibold' : 'text-emerald-300 font-semibold'}>
                    {projectStatus.pendingApprovals}
                  </span>
                </div>
                {projectStatus.blockers.length > 0 && (
                  <div className="pt-2 border-t border-[rgba(148,163,214,0.1)] space-y-1">
                    {projectStatus.blockers.map((blocker, idx) => (
                      <p key={idx} className="text-amber-200">
                        • {blocker.type}
                        {blocker.count !== undefined ? ` (${blocker.count})` : ''}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* ApprovalGate Queue */}
          <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-[15px] font-semibold text-white">
                <ShieldCheck className="w-4 h-4 text-amber-300" />
                <span>รอการอนุมัติ ({approvals.length})</span>
              </h2>
            </div>

            {approvals.length === 0 ? (
              <p className="text-xs text-[#8f9bc2]">ไม่มีงานรอการอนุมัติ</p>
            ) : (
              <ul className="space-y-3">
                {approvals.map((approval) => (
                  <li
                    key={approval.runId + ':' + approval.stepKey}
                    className="rounded-xl border border-amber-400/25 bg-[#0a0f20] p-3 space-y-2 text-xs"
                  >
                    <div>
                      <p className="font-semibold text-white">
                        {approval.title ?? approval.toolName ?? approval.stepKey}
                      </p>
                      <p className="text-[#8f9bc2] mt-0.5" style={{ fontFamily: 'var(--font-mono)' }}>
                        run {approval.runId.slice(0, 8)} · step {approval.stepKey}
                      </p>
                      {approval.goal && (
                        <p className="text-[#cbd5e1] mt-1">{approval.goal}</p>
                      )}
                    </div>

                    {authMe?.isAdmin ? (
                      <div className="flex items-center gap-2 pt-1">
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 rounded-lg border border-emerald-400/40 bg-emerald-950/45 px-2.5 py-1 text-xs font-medium text-emerald-200 hover:bg-emerald-900/50 cursor-pointer disabled:opacity-50"
                          disabled={busy}
                          onClick={() =>
                            void runAction(async () => {
                              await decideWorkflowApproval(
                                requireToken(),
                                approval.runId,
                                approval.stepKey,
                                'approved',
                              );
                              await loadRunEvidence(approval.runId);
                              onNotify('อนุมัติขั้นตอนและส่งต่อให้ Orchestrator แล้ว');
                            })
                          }
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>อนุมัติ</span>
                        </button>
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 rounded-lg border border-red-400/40 bg-red-950/45 px-2.5 py-1 text-xs font-medium text-red-200 hover:bg-red-900/50 cursor-pointer disabled:opacity-50"
                          disabled={busy}
                          onClick={() =>
                            void runAction(async () => {
                              await decideWorkflowApproval(
                                requireToken(),
                                approval.runId,
                                approval.stepKey,
                                'rejected',
                              );
                              await loadRunEvidence(approval.runId);
                              onNotify('ปฏิเสธขั้นตอนเรียบร้อยแล้ว');
                            })
                          }
                        >
                          <XCircle className="w-3.5 h-3.5" />
                          <span>ปฏิเสธ</span>
                        </button>
                      </div>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-md border border-amber-400/30 bg-amber-950/20 px-2.5 py-1 text-[11px] text-amber-200">
                        <Clock className="w-3 h-3" />
                        รอผู้ดูแลตัดสินใจ (Admin เท่านั้น)
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* File Version Evidence */}
          {fileId && (
            <div className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-3">
              <h2 className="flex items-center gap-2 text-[15px] font-semibold text-white">
                <FileCode2 className="w-4 h-4 text-[#60a5fa]" />
                <span>ประวัติเวอร์ชันไฟล์ (Evidence)</span>
              </h2>
              {fileVersions.length === 0 ? (
                <p className="text-xs text-[#8f9bc2]">ยังไม่มีเวอร์ชันที่บันทึกไว้สำหรับไฟล์นี้</p>
              ) : (
                <ul className="space-y-2 max-h-56 overflow-y-auto text-xs">
                  {fileVersions.map((ver) => (
                    <li
                      key={ver.id}
                      className="rounded-lg border border-[rgba(148,163,214,0.12)] bg-[#080c18] p-2.5 space-y-1"
                    >
                      <p className="text-[#dce4ff]" style={{ fontFamily: 'var(--font-mono)' }}>
                        {ver.sourceTool}
                      </p>
                      <p className="text-[11px] text-[#8f9bc2] truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                        sha256: {ver.contentSha256}
                      </p>
                      <p className="text-[11px] text-[#707c9e] tabular-nums">
                        {ver.createdAt ?? ''}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      </div>
          </div>
        )}
      </div>
    </section>
  );
}
