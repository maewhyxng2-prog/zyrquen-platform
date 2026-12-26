import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  Bot,
  ChevronDown,
  ChevronRight,
  Clock,
  FolderOpen,
  History,
  Play,
  RefreshCw,
  ShieldCheck,
  Square,
  TerminalSquare,
  Trash2,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type { AppScreen, MinerSummaryResponse, SettingsTab } from '../types';
import { SandboxStatusBadge } from './EvidenceTierBadge';
import {
  TerminalMetricsBar,
  type ServerMemoryMetrics,
} from './TerminalMetricsBar';
import {
  formatStatusBadgeTone,
  TerminalOutputViewer,
  type ToolExecutionEntry,
} from './TerminalOutputViewer';

type TerminalAction = 'git' | 'analyze' | 'files' | 'read' | 'write' | 'build';
type TerminalMode = 'tool' | 'agent';

type HistoryTab = 'session' | 'server';

interface AgentOverviewSnapshot {
  ok?: boolean;
  latest_run?: {
    id?: string;
    command?: string;
    status?: string;
    active_stage?: string;
    target_path?: string;
  } | null;
  native_model_status?: {
    active_checkpoint?: string | { name?: string; version?: string; id?: string } | null;
  } | null;
}

type ToolResult = {
  ok?: boolean;
  status?: string;
  error?: string;
  output?: unknown;
  latency_ms?: number;
  invocation_id?: string;
  [key: string]: unknown;
};

interface PersistedInvocation {
  id?: string;
  capability_id?: string;
  status?: string;
  created_at?: string;
  latency_ms?: number;
  error_message?: string | null;
}

interface ToolCenterOverviewResponse {
  ok?: boolean;
  invocations?: PersistedInvocation[];
  resource_snapshot?: {
    system?: {
      mem_total_mb?: number;
      mem_available_mb?: number;
    };
  };
}

interface AppBuilderWorkspacesResponse {
  ok?: boolean;
  output?: {
    workspaces?: Array<{ name?: string; workspace?: string } | string>;
  };
}

const ACTIONS: Array<{
  id: TerminalAction;
  label: string;
  shortLabel: string;
  description: string;
  capability: string;
  risk: 'READ ONLY' | 'SANDBOX WRITE' | 'SANDBOX EXECUTION';
}> = [
  {
    id: 'git',
    label: 'ตรวจสถานะ Git (Git status)',
    shortLabel: 'Git',
    description: 'ตรวจ Branch, working tree และ commit ล่าสุดแบบอ่านอย่างเดียว',
    capability: 'development.git_inspect',
    risk: 'READ ONLY',
  },
  {
    id: 'analyze',
    label: 'วิเคราะห์สถาปัตยกรรม (Analyze)',
    shortLabel: 'วิเคราะห์',
    description: 'วิเคราะห์โครงสร้าง Repository ผ่านตัวตรวจของ Tool Center',
    capability: 'development.code_analysis',
    risk: 'READ ONLY',
  },
  {
    id: 'files',
    label: 'รายการไฟล์ Sandbox (Files)',
    shortLabel: 'ไฟล์',
    description: 'แสดงไฟล์ในพื้นที่ Workspace Sandbox',
    capability: 'development.workspace_file',
    risk: 'READ ONLY',
  },
  {
    id: 'read',
    label: 'อ่านไฟล์ Sandbox (Read)',
    shortLabel: 'อ่าน',
    description: 'อ่านไฟล์จาก Workspace Sandbox ที่กำหนด',
    capability: 'development.workspace_file',
    risk: 'READ ONLY',
  },
  {
    id: 'write',
    label: 'เขียนไฟล์ Sandbox (Write)',
    shortLabel: 'เขียน',
    description: 'เขียนไฟล์ภายใน Workspace Sandbox เท่านั้น',
    capability: 'development.workspace_file',
    risk: 'SANDBOX WRITE',
  },
  {
    id: 'build',
    label: 'Build · Lint · Tests',
    shortLabel: 'Build',
    description: 'เรียก Real Build Runner ใน Sandbox ของ Workspace',
    capability: 'development.real_build_runner',
    risk: 'SANDBOX EXECUTION',
  },
];

function buildPayloadInput(
  action: TerminalAction,
  workspace: string,
  filename: string,
  content: string
): Record<string, unknown> {
  if (action === 'git') return { limit: 8 };
  if (action === 'analyze') return { repository: 'current_project', task: 'inspect_architecture' };
  if (action === 'files') return { action: 'list' };
  if (action === 'read') return { action: 'read', filename: filename.trim() };
  if (action === 'write') return { action: 'write', filename: filename.trim(), content };
  return { workspace: workspace.trim(), run_lint: true, run_tests: true, timeout_s: 180 };
}

export function TerminalWorkbench({
  token,
  onNavigate,
}: {
  token: string | null;
  onNavigate?: (screen: AppScreen, settingsTab?: SettingsTab) => void;
}) {
  const [mode, setMode] = useState<TerminalMode>('tool');
  const [action, setAction] = useState<TerminalAction>('git');
  const [agentGoal, setAgentGoal] = useState('');
  const [agentOverview, setAgentOverview] = useState<AgentOverviewSnapshot | null>(null);
  const [agentOverviewLoading, setAgentOverviewLoading] = useState(false);
  const [agentOverviewError, setAgentOverviewError] = useState<string | null>(null);
  const [minerSummary, setMinerSummary] = useState<MinerSummaryResponse | null>(null);

  useEffect(() => {
    if (!token) {
      return undefined;
    }
    let active = true;
    apiRequest<MinerSummaryResponse>('/api/miner/summary', { token })
      .then((res) => {
        if (active) setMinerSummary(res);
      })
      .catch(() => {
        if (active) setMinerSummary(null);
      });
    return () => {
      active = false;
    };
  }, [token]);
  const effectiveMinerSummary = token ? minerSummary : null;
  const [workspace, setWorkspace] = useState('zyrquen-workspace');
  const [availableWorkspaces, setAvailableWorkspaces] = useState<string[]>([]);
  const [filename, setFilename] = useState('');
  const [content, setContent] = useState('');
  const [running, setRunning] = useState(false);
  const [runningLabel, setRunningLabel] = useState<string | undefined>(undefined);
  const [lastEndpoint, setLastEndpoint] = useState<string>('POST /api/tool-center/execute');
  const [elapsedMs, setElapsedMs] = useState(0);
  const [activeEntry, setActiveEntry] = useState<ToolExecutionEntry | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [history, setHistory] = useState<ToolExecutionEntry[]>([]);
  const [historyTab, setHistoryTab] = useState<HistoryTab>('session');
  const [persistedHistory, setPersistedHistory] = useState<PersistedInvocation[]>([]);
  const [serverHistoryLoading, setServerHistoryLoading] = useState(false);
  const [serverHistoryError, setServerHistoryError] = useState<string | null>(null);
  const [serverHistoryLoaded, setServerHistoryLoaded] = useState(false);
  const [serverMemory, setServerMemory] = useState<ServerMemoryMetrics | null>(null);
  const [lastDurationMs, setLastDurationMs] = useState<number | null>(null);
  const [lastOutcome, setLastOutcome] = useState<'ok' | 'failed' | null>(null);
  const [confirmWrite, setConfirmWrite] = useState(false);
  const [showBoundary, setShowBoundary] = useState(false);
  const startTimeRef = useRef<number>(0);
  const activeAbortRef = useRef<AbortController | null>(null);

  const selected = useMemo(() => ACTIONS.find((item) => item.id === action)!, [action]);

  async function refreshAgentOverview() {
    if (!token || agentOverviewLoading) return;
    setAgentOverviewLoading(true);
    setAgentOverviewError(null);
    try {
      const res = await apiRequest<AgentOverviewSnapshot>('/api/intelligence-workflow/overview', {
        token,
      });
      setAgentOverview(res);
    } catch (err) {
      setAgentOverview(null);
      setAgentOverviewError(
        err instanceof ApiError ? err.message : 'ไม่สามารถอ่านสถานะ Agent จากเซิร์ฟเวอร์ได้'
      );
    } finally {
      setAgentOverviewLoading(false);
    }
  }

  useEffect(() => {
    return () => {
      activeAbortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (!running) return undefined;
    const id = window.setInterval(() => {
      setElapsedMs(Math.max(0, performance.now() - startTimeRef.current));
    }, 100);
    return () => window.clearInterval(id);
  }, [running]);

  useEffect(() => {
    if (action !== 'build' || !token) return undefined;
    let active = true;
    void apiRequest<AppBuilderWorkspacesResponse>('/api/app-builder/workspaces', { token })
      .then((res) => {
        if (!active || !res?.output?.workspaces || !Array.isArray(res.output.workspaces)) return;
        const names = res.output.workspaces
          .map((item) => (typeof item === 'string' ? item : item?.name || item?.workspace || ''))
          .filter((name): name is string => Boolean(name && name.trim()));
        setAvailableWorkspaces(names);
      })
      .catch(() => {
        // Best-effort workspace list; keep manual text input working without noise
      });
    return () => {
      active = false;
    };
  }, [action, token]);

  async function loadServerHistory() {
    if (serverHistoryLoading) return;
    setServerHistoryLoading(true);
    setServerHistoryError(null);
    try {
      const res = await apiRequest<ToolCenterOverviewResponse>('/api/tool-center', { token });
      if (res && Array.isArray(res.invocations)) {
        setPersistedHistory(res.invocations);
      } else {
        setPersistedHistory([]);
      }
      const sys = res?.resource_snapshot?.system;
      if (
        sys &&
        typeof sys.mem_total_mb === 'number' &&
        typeof sys.mem_available_mb === 'number' &&
        Number.isFinite(sys.mem_total_mb) &&
        Number.isFinite(sys.mem_available_mb) &&
        sys.mem_total_mb > 0 &&
        sys.mem_available_mb >= 0 &&
        sys.mem_available_mb <= sys.mem_total_mb
      ) {
        setServerMemory({
          usedMb: sys.mem_total_mb - sys.mem_available_mb,
          totalMb: sys.mem_total_mb,
          availableMb: sys.mem_available_mb,
          source: 'GET /api/tool-center (not browser)',
        });
      } else {
        setServerMemory(null);
      }
      setServerHistoryLoaded(true);
    } catch (err) {
      const message =
        err instanceof ApiError
          ? `${err.status ? `HTTP ${err.status}: ` : ''}${err.message}`
          : err instanceof Error
            ? err.message
            : 'Unable to load server invocation log';
      setServerHistoryError(message);
    } finally {
      setServerHistoryLoading(false);
    }
  }

  function handleSelectAction(next: TerminalAction) {
    setAction(next);
    setActiveEntry(null);
    setError(null);
    setErrorStatus(null);
    setConfirmWrite(false);
  }

  function restoreFromHistory(entry: ToolExecutionEntry) {
    const matched = ACTIONS.find((item) => item.id === entry.actionId);
    if (matched) setAction(matched.id);
    if (typeof entry.requestInput.filename === 'string') {
      setFilename(entry.requestInput.filename);
    }
    if (typeof entry.requestInput.workspace === 'string') {
      setWorkspace(entry.requestInput.workspace);
    }
    if (typeof entry.requestInput.content === 'string') {
      setContent(entry.requestInput.content);
    }
    setConfirmWrite(false);
    setActiveEntry(entry);
    setError(entry.error || null);
    setErrorStatus(entry.httpStatus ?? null);
  }

  async function execute() {
    if (running) return;
    if ((action === 'read' || action === 'write') && !filename.trim()) {
      setError('กรุณาระบุชื่อไฟล์ก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }
    if (action === 'build' && !workspace.trim()) {
      setError('กรุณาระบุชื่อ Sandbox workspace ก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }
    if (action === 'write' && !confirmWrite) {
      setConfirmWrite(true);
      return;
    }

    const requestInput = buildPayloadInput(action, workspace, filename, content);
    const startedPerf = performance.now();
    startTimeRef.current = startedPerf;
    const atLabel = new Date().toLocaleTimeString();

    const controller = new AbortController();
    activeAbortRef.current = controller;

    setElapsedMs(0);
    setRunning(true);
    setRunningLabel(selected.label);
    setLastEndpoint('POST /api/tool-center/execute');
    setError(null);
    setErrorStatus(null);
    setActiveEntry(null);

    try {
      const response = await apiRequest<ToolResult>('/api/tool-center/execute', {
        method: 'POST',
        token,
        signal: controller.signal,
        body: { capabilityId: selected.capability, input: requestInput },
      });
      const durationMs = Math.max(0, performance.now() - startedPerf);
      const roundedMs = Math.round(durationMs);
      const status = String(response?.status || (response?.ok ? 'COMPLETED' : 'UNKNOWN'));
      setLastDurationMs(durationMs);
      setLastOutcome(response?.ok ? 'ok' : 'failed');
      setElapsedMs(durationMs);
      const entry: ToolExecutionEntry = {
        id: response?.invocation_id || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        actionId: selected.id,
        label: selected.label,
        capability: selected.capability,
        risk: selected.risk,
        requestInput,
        status,
        ok: Boolean(response?.ok),
        durationMs: roundedMs,
        backendLatencyMs: typeof response?.latency_ms === 'number' ? response.latency_ms : null,
        at: atLabel,
        result: response,
        error: null,
      };
      setActiveEntry(entry);
      setHistory((items) => [entry, ...items].slice(0, 12));
      setConfirmWrite(false);
    } catch (err) {
      const durationMs = Math.max(0, performance.now() - startedPerf);
      const roundedMs = Math.round(durationMs);
      setLastDurationMs(durationMs);
      setLastOutcome('failed');
      setElapsedMs(durationMs);
      if (err instanceof Error && err.name === 'AbortError') {
        setError('ยกเลิกการรอผลลัพธ์จากฝั่ง Client แล้ว (หาก Backend เริ่มทำงานแล้วจะหยุดตาม Timeout ของระบบ)');
        setErrorStatus(null);
        return;
      }
      const statusCode = err instanceof ApiError ? err.status : null;
      const message =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'Tool execution failed';
      const statusLabel = statusCode === 403 ? 'BLOCKED' : 'FAILED';
      const entry: ToolExecutionEntry = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        actionId: selected.id,
        label: selected.label,
        capability: selected.capability,
        risk: selected.risk,
        requestInput,
        status: statusLabel,
        httpStatus: statusCode,
        ok: false,
        durationMs: roundedMs,
        at: atLabel,
        result: null,
        error: message,
      };
      setError(message);
      setErrorStatus(statusCode);
      setHistory((items) => [entry, ...items].slice(0, 12));
    } finally {
      if (activeAbortRef.current === controller) {
        activeAbortRef.current = null;
      }
      setRunning(false);
      setRunningLabel(undefined);
    }
  }

  async function executeAgentCommand() {
    if (running) return;
    const goal = agentGoal.trim();
    if (!goal) {
      setError('กรุณาพิมพ์คำสั่งหรือเป้าหมายสำหรับ Agent ก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }

    const startedPerf = performance.now();
    startTimeRef.current = startedPerf;
    const atLabel = new Date().toLocaleTimeString();
    const controller = new AbortController();
    activeAbortRef.current = controller;

    setElapsedMs(0);
    setRunning(true);
    setRunningLabel('คำสั่ง Agent (Tool Center Command)');
    setLastEndpoint('POST /api/tool-center/command');
    setError(null);
    setErrorStatus(null);
    setActiveEntry(null);

    try {
      const response = await apiRequest<ToolResult>('/api/tool-center/command', {
        method: 'POST',
        token,
        signal: controller.signal,
        body: { goal, approved: false },
      });
      const durationMs = Math.max(0, performance.now() - startedPerf);
      const roundedMs = Math.round(durationMs);
      const status = String(response?.status || (response?.ok ? 'COMPLETED' : 'UNKNOWN'));
      setLastDurationMs(durationMs);
      setLastOutcome(response?.ok || status === 'NEEDS_APPROVAL' ? 'ok' : 'failed');
      setElapsedMs(durationMs);
      const entry: ToolExecutionEntry = {
        id: response?.invocation_id || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        actionId: 'agent',
        label: `Agent: ${goal.slice(0, 42)}${goal.length > 42 ? '…' : ''}`,
        capability: 'tool_center.command',
        risk: 'APPROVAL GATED',
        requestInput: { goal, approved: false },
        status,
        ok: Boolean(response?.ok),
        durationMs: roundedMs,
        backendLatencyMs: typeof response?.latency_ms === 'number' ? response.latency_ms : null,
        at: atLabel,
        result: response,
        error: null,
      };
      setActiveEntry(entry);
      setHistory((items) => [entry, ...items].slice(0, 12));
    } catch (err) {
      const durationMs = Math.max(0, performance.now() - startedPerf);
      setLastDurationMs(durationMs);
      setLastOutcome('failed');
      setElapsedMs(durationMs);
      if (err instanceof Error && err.name === 'AbortError') {
        setError('ยกเลิกการรอผลลัพธ์จาก Agent ฝั่ง Client แล้ว');
        setErrorStatus(null);
        return;
      }
      const statusCode = err instanceof ApiError ? err.status : null;
      const message =
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : 'ส่งคำสั่งให้ Agent ไม่สำเร็จ';
      setError(message);
      setErrorStatus(statusCode);
    } finally {
      if (activeAbortRef.current === controller) {
        activeAbortRef.current = null;
      }
      setRunning(false);
      setRunningLabel(undefined);
    }
  }

  function cancelExecution() {
    activeAbortRef.current?.abort();
  }

  function clearOutput() {
    setActiveEntry(null);
    setError(null);
    setErrorStatus(null);
  }

  const contentLineCount = content ? content.split('\n').length : 0;
  const contentByteCount = content ? content.length : 0;
  const runDisabled = running || (action === 'build' && !workspace.trim()) || (action === 'write' && confirmWrite);
  const agentRunDisabled = running || !agentGoal.trim();

  return (
    <section
      className="flex min-h-0 flex-1 flex-col gap-4 p-3 pb-4 sm:p-5 sm:pb-6"
      aria-label="Terminal Workbench"
    >
      {/* Clean Page Header with Compact Real-Time Metrics Bar */}
      <header>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-xs text-[var(--color-text-muted)]">
              <span>พื้นที่ทำงาน</span>
              <span aria-hidden="true">/</span>
              <span>Tool Center</span>
            </div>
            <h1 className="mt-1 flex items-center gap-2 text-xl font-semibold tracking-tight text-[var(--color-text)]">
              <TerminalSquare className="h-5 w-5 shrink-0 text-[var(--color-accent)]" aria-hidden="true" />
              <span>Terminal</span>
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-[var(--color-text-secondary)]">
              เรียกใช้เครื่องมือพัฒนาที่ลงทะเบียนไว้ผ่าน Backend, Permission Control และ Sandbox โดยไม่จำลองผลลัพธ์
            </p>
          </div>

          <div className="flex items-center gap-2 text-xs font-mono text-[var(--color-text-secondary)]">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[var(--color-success)]" aria-hidden="true" />
            <span className="whitespace-nowrap">บังคับใช้นโยบายความปลอดภัย</span>
          </div>
        </div>

        <TerminalMetricsBar
          running={running}
          elapsedMs={elapsedMs}
          lastDurationMs={lastDurationMs}
          lastOutcome={lastOutcome}
          serverMemory={serverMemory}
          serverMemoryLoading={serverHistoryLoading}
          onRefreshServerMemory={token ? () => void loadServerHistory() : undefined}
        />

        {token && (
          <div
            data-testid="terminal-miner-status-strip"
            className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-[11px]"
          >
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <span className="font-medium text-[var(--color-text-muted)]">Miner v8 Sandbox:</span>
              <SandboxStatusBadge status={effectiveMinerSummary?.sandbox?.status || 'BLOCKED'} />
              <span className="truncate font-mono text-[10px] text-[var(--color-text-secondary)]">
                {effectiveMinerSummary?.sandbox && effectiveMinerSummary?.evidence_tiers
                  ? `${effectiveMinerSummary.sandbox.reason} · Docker ${effectiveMinerSummary.evidence_tiers.docker_verified} · Host ${effectiveMinerSummary.evidence_tiers.host_executed} · Unverified ${effectiveMinerSummary.evidence_tiers.unverified}${
                      effectiveMinerSummary.integrity_summary
                        ? ` · MATCH ${effectiveMinerSummary.integrity_summary.match} / MISMATCH ${effectiveMinerSummary.integrity_summary.mismatch} / MISSING ${effectiveMinerSummary.integrity_summary.missing}`
                        : ''
                    }${
                      effectiveMinerSummary.connectors_summary
                        ? ` · GH ${effectiveMinerSummary.connectors_summary.github_status} · Drive ${effectiveMinerSummary.connectors_summary.drive_status}`
                        : ''
                    }`
                  : 'Status unavailable (fail-closed)'}
              </span>
            </div>
            {onNavigate && (
              <div className="flex shrink-0 items-center gap-3">
                <button
                  type="button"
                  onClick={() => onNavigate('evidence')}
                  className="inline-flex items-center gap-1 font-medium text-[var(--color-accent)] hover:underline whitespace-nowrap"
                >
                  Evidence Viewer
                  <ArrowRight className="h-3 w-3" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('settings', 'admin')}
                  className="inline-flex items-center gap-1 font-medium text-[var(--color-text-secondary)] hover:text-[var(--color-text)] whitespace-nowrap"
                >
                  Admin Preflight
                  <ArrowRight className="h-3 w-3" aria-hidden="true" />
                </button>
              </div>
            )}
          </div>
        )}
      </header>

      {/* Main Split Layout */}
      <div className="grid min-h-0 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(280px,0.6fr)]">
        {/* Primary Terminal Column */}
        <div className="flex min-w-0 flex-col gap-4">
          <div className="zyrq-surface-card min-w-0 rounded-2xl border p-3.5 sm:p-4">
            {/* Terminal Execution Mode Switcher */}
            <div
              role="tablist"
              aria-label="โหมดการทำงานของ Terminal"
              className="mb-3 inline-flex w-full max-w-sm rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-1 text-xs"
            >
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'tool'}
                onClick={() => setMode('tool')}
                className={`flex min-h-[36px] flex-1 items-center justify-center gap-1.5 rounded-lg px-3 font-medium whitespace-nowrap transition-colors ${
                  mode === 'tool'
                    ? 'bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                }`}
              >
                <TerminalSquare className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>Tool Center</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === 'agent'}
                onClick={() => setMode('agent')}
                className={`flex min-h-[36px] flex-1 items-center justify-center gap-1.5 rounded-lg px-3 font-medium whitespace-nowrap transition-colors ${
                  mode === 'agent'
                    ? 'bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                }`}
              >
                <Bot className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>คำสั่ง Agent</span>
              </button>
            </div>

            {mode === 'agent' ? (
              <div className="space-y-3">
                <div>
                  <label
                    htmlFor="terminal-agent-goal"
                    className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]"
                  >
                    คำสั่งหรือเป้าหมายสำหรับ ZYRQUEN Agent (รองรับหลายบรรทัด)
                  </label>
                  <textarea
                    id="terminal-agent-goal"
                    rows={4}
                    value={agentGoal}
                    onChange={(event) => setAgentGoal(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                        event.preventDefault();
                        void executeAgentCommand();
                      }
                    }}
                    placeholder="เช่น ตรวจสอบสถานะ Git และวิเคราะห์โครงสร้าง Repository โดยไม่แก้ไขไฟล์"
                    className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs leading-5 text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                  />
                  <p className="mt-1.5 text-[11px] text-[var(--color-text-muted)]">
                    ส่งผ่าน <code className="font-mono">POST /api/tool-center/command</code> (ตั้งค่า <code className="font-mono">approved: false</code> เสมอเพื่อไม่ข้าม Approval Gate)
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void executeAgentCommand()}
                    disabled={agentRunDisabled}
                    className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-xl bg-[var(--color-primary)] px-4 text-sm font-medium text-white whitespace-nowrap transition-colors hover:bg-[var(--color-primary-hover)] disabled:cursor-not-allowed disabled:opacity-50 sm:flex-none"
                  >
                    {running ? (
                      <RefreshCw className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                    ) : (
                      <Bot className="h-4 w-4 shrink-0" aria-hidden="true" />
                    )}
                    <span>{running ? 'กำลังส่งคำสั่ง…' : 'ส่งคำสั่งให้ Agent'}</span>
                  </button>

                  {running && (
                    <button
                      type="button"
                      onClick={cancelExecution}
                      className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3.5 text-xs font-medium text-[var(--color-danger)] whitespace-nowrap"
                    >
                      <Square className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>หยุดรอผล</span>
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={clearOutput}
                    disabled={running || (!activeEntry && !error)}
                    className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] px-3.5 text-xs font-medium text-[var(--color-text-secondary)] whitespace-nowrap transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
                  >
                    <Trash2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span>ล้างผลลัพธ์</span>
                  </button>

                  {onNavigate && (
                    <button
                      type="button"
                      onClick={() => onNavigate('approval')}
                      className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] px-3.5 text-xs font-medium text-[var(--color-text-secondary)] whitespace-nowrap transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                      <span>เปิดคิวอนุมัติ</span>
                    </button>
                  )}
                </div>
              </div>
            ) : (
            <>
            {/* Quick Action Switcher (Touch-Friendly Scrollable Strip) */}
            <div
              role="group"
              aria-label="Quick command actions"
              className="mb-3 flex items-center gap-1 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
            >
              {ACTIONS.map((item) => {
                const isSelected = item.id === action;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelectAction(item.id)}
                    className={`min-h-[38px] shrink-0 rounded-lg px-3 text-xs font-medium whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                      isSelected
                        ? 'bg-[var(--color-surface-hover)] text-[var(--color-text)] ring-1 ring-[var(--color-border-strong)]'
                        : 'text-[var(--color-text-muted)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text-secondary)]'
                    }`}
                  >
                    {item.shortLabel}
                  </button>
                );
              })}
            </div>

            {/* Accessible Capability Selector */}
            <label
              className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]"
              htmlFor="terminal-action"
            >
              เลือกคำสั่ง
            </label>
            <div className="relative">
              <select
                id="terminal-action"
                value={action}
                onChange={(event) => handleSelectAction(event.target.value as TerminalAction)}
                className="min-h-[44px] w-full appearance-none rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 pr-9 text-sm text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
              >
                {ACTIONS.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
              <ChevronDown
                className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
                aria-hidden="true"
              />
            </div>

            <div className="mt-2.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-[var(--color-text-muted)]">
              <span className="text-[var(--color-text-secondary)]">{selected.description}</span>
            </div>

            <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 font-mono text-[11px] text-[var(--color-text-muted)]">
              <span>{selected.capability}</span>
              <span aria-hidden="true">·</span>
              <span
                className={
                  selected.risk === 'READ ONLY'
                    ? 'text-[var(--color-success)]'
                    : 'text-[var(--color-warning)]'
                }
              >
                {selected.risk}
              </span>
            </div>

            {/* Conditional Action Parameters */}
            {action === 'build' && (
              <div className="mt-4 space-y-2">
                <label
                  htmlFor="terminal-workspace"
                  className="block text-xs font-medium text-[var(--color-text-secondary)]"
                >
                  Sandbox workspace
                </label>
                <div className="relative">
                  <FolderOpen
                    className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-[var(--color-text-muted)]"
                    aria-hidden="true"
                  />
                  <input
                    id="terminal-workspace"
                    value={workspace}
                    onChange={(event) => setWorkspace(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                        event.preventDefault();
                        void execute();
                      }
                    }}
                    className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] pl-9 pr-3 font-mono text-sm text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                    placeholder="workspace name"
                  />
                </div>
                {availableWorkspaces.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                    <span className="text-[11px] text-[var(--color-text-muted)]">Detected:</span>
                    {availableWorkspaces.map((ws) => (
                      <button
                        key={ws}
                        type="button"
                        onClick={() => setWorkspace(ws)}
                        className="rounded-md px-2 py-1 font-mono text-[11px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                      >
                        {ws}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {(action === 'read' || action === 'write') && (
              <div className="mt-4 space-y-3">
                <div>
                  <label
                    htmlFor="terminal-filename"
                    className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]"
                  >
                    ชื่อไฟล์ใน Sandbox
                  </label>
                  <input
                    id="terminal-filename"
                    value={filename}
                    onChange={(event) => setFilename(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                        event.preventDefault();
                        void execute();
                      }
                    }}
                    className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                    placeholder="src/example.py"
                  />
                </div>
                {action === 'write' && (
                  <div>
                    <div className="mb-1.5 flex items-center justify-between gap-2">
                      <label
                        htmlFor="terminal-content"
                        className="block text-xs font-medium text-[var(--color-text-secondary)]"
                      >
                        เนื้อหาไฟล์
                      </label>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                        {contentLineCount} line{contentLineCount === 1 ? '' : 's'} · {contentByteCount} chars
                      </span>
                    </div>
                    <textarea
                      id="terminal-content"
                      value={content}
                      onChange={(event) => setContent(event.target.value)}
                      onKeyDown={(event) => {
                        if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                          event.preventDefault();
                          void execute();
                        }
                      }}
                      rows={6}
                      className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs leading-5 text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                      placeholder="วางเนื้อหาที่ต้องการเขียนลง Sandbox"
                    />
                  </div>
                )}
              </div>
            )}

            {/* Two-Step Confirmation Gate for Sandbox Write */}
            {confirmWrite && action === 'write' && (
              <div
                role="alert"
                className="mt-4 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] p-3.5 text-xs"
              >
                <p className="font-semibold text-[var(--color-warning)]">
                  ยืนยันการเขียนไฟล์ใน Sandbox
                </p>
                <p className="mt-1 leading-5 text-[var(--color-text-secondary)]">
                  จะส่งไฟล์{' '}
                  <span className="font-mono text-[var(--color-text)]">{filename.trim()}</span>{' '}
                  ({contentLineCount} lines, {contentByteCount} chars) ไปยัง Tool Center เท่านั้น และยังอยู่ภายใต้ Permission/Path checks ของ Backend
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => setConfirmWrite(false)}
                    className="min-h-[44px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 font-medium text-[var(--color-text)] transition-colors hover:bg-[var(--color-surface-hover)]"
                  >
                    ยกเลิก
                  </button>
                  <button
                    type="button"
                    onClick={() => void execute()}
                    className="min-h-[44px] rounded-xl bg-[var(--color-warning)] px-4 font-semibold text-black transition-opacity hover:opacity-90"
                  >
                    ยืนยันเขียนไฟล์
                  </button>
                </div>
              </div>
            )}

            {/* Primary Execution Bar */}
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void execute()}
                disabled={runDisabled}
                className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-xl bg-[var(--color-primary)] px-4 text-sm font-medium text-white whitespace-nowrap transition-colors hover:bg-[var(--color-primary-hover)] disabled:cursor-not-allowed disabled:opacity-50 sm:flex-none"
              >
                {running ? (
                  <RefreshCw className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-4 w-4 shrink-0" aria-hidden="true" />
                )}
                <span>{running ? 'กำลังเรียก Tool…' : 'รันผ่าน Tool Center'}</span>
              </button>

              <button
                type="button"
                onClick={clearOutput}
                disabled={running || (!activeEntry && !error)}
                className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] px-3.5 text-xs font-medium text-[var(--color-text-secondary)] whitespace-nowrap transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
              >
                <Trash2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>ล้างผลลัพธ์</span>
              </button>

              <span className="hidden font-mono text-[11px] text-[var(--color-text-muted)] xl:ml-auto xl:inline">
                กด Ctrl+Enter เพื่อรัน
              </span>
            </div>

            <p className="mt-3 text-[11px] text-[var(--color-text-muted)]">
              ใช้ Session ที่ลงชื่อเข้าใช้แล้วเพื่อยืนยันตัวตน API Token จะไม่ถูกขอหรือเก็บในหน้า Terminal
            </p>
            </>
            )}
          </div>

          {/* Upgraded Output Console */}
          <TerminalOutputViewer
            running={running}
            runningLabel={runningLabel || selected.label}
            elapsedMs={elapsedMs}
            activeEntry={activeEntry}
            error={error}
            errorStatus={errorStatus}
            endpointLabel={lastEndpoint}
            onRetry={
              error && !confirmWrite
                ? () => void (mode === 'agent' ? executeAgentCommand() : execute())
                : undefined
            }
            onCancel={running ? cancelExecution : undefined}
          />
        </div>

        {/* Right Support Column: Agent Status, History & Collapsible Execution Boundary */}
        <aside className="min-w-0 space-y-4">
          <div className="zyrq-surface-card rounded-2xl border p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--color-text)]">
                <Bot className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
                <h2>สถานะ Agent จริง</h2>
              </div>
              {token && (
                <button
                  type="button"
                  onClick={() => void refreshAgentOverview()}
                  disabled={agentOverviewLoading}
                  aria-label="ตรวจสอบสถานะ Agent ล่าสุด"
                  className="flex min-h-[34px] min-w-[34px] items-center justify-center rounded-lg text-[var(--color-text-muted)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${agentOverviewLoading ? 'animate-spin' : ''}`}
                    aria-hidden="true"
                  />
                </button>
              )}
            </div>

            <div className="mt-3 space-y-2 text-xs">
              {agentOverviewError ? (
                <p className="rounded-lg border border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)] px-2.5 py-2 text-[var(--color-danger)]">
                  {agentOverviewError}
                </p>
              ) : agentOverview?.latest_run ? (
                <div className="rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2.5 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold text-[var(--color-text)]">
                      {String(agentOverview.latest_run.status || 'UNKNOWN')}
                    </span>
                    <span className="font-mono text-[10px] text-[var(--color-text-muted)]">
                      {agentOverview.latest_run.active_stage || '—'}
                    </span>
                  </div>
                  <p className="truncate text-[11px] text-[var(--color-text-secondary)]">
                    {agentOverview.latest_run.command || 'ไม่มีคำสั่งล่าสุด'}
                  </p>
                </div>
              ) : (
                <p className="text-[11px] leading-5 text-[var(--color-text-muted)]">
                  {agentOverviewLoading
                    ? 'กำลังอ่านข้อมูลจาก /api/intelligence-workflow/overview…'
                    : agentOverview
                      ? 'ยังไม่มี Workflow Run จาก Agent ในระบบ'
                      : 'กดรีเฟรชเพื่ออ่านสถานะ Agent ล่าสุดจากเซิร์ฟเวอร์'}
                </p>
              )}

              {onNavigate && (
                <div className="grid grid-cols-2 gap-1.5 pt-1">
                  {(
                    [
                      ['workspace', 'แชต Agent'],
                      ['inspect', 'ตรวจสอบโค้ด'],
                      ['diff', 'เปรียบเทียบ Diff'],
                      ['test', 'ชุดทดสอบ'],
                    ] as Array<[AppScreen, string]>
                  ).map(([target, label]) => (
                    <button
                      key={target}
                      type="button"
                      onClick={() => onNavigate(target)}
                      className="flex min-h-[34px] items-center justify-between rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-2.5 text-[11px] font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                    >
                      <span className="truncate">{label}</span>
                      <ArrowRight className="h-3 w-3 shrink-0 opacity-70" aria-hidden="true" />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="zyrq-surface-card rounded-2xl border p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--color-text)]">
                <History className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
                <h2>ประวัติคำสั่ง</h2>
              </div>

              {historyTab === 'server' && (
                <button
                  type="button"
                  onClick={() => void loadServerHistory()}
                  disabled={serverHistoryLoading}
                  aria-label="รีเฟรชประวัติเซิร์ฟเวอร์"
                  className="flex min-h-[34px] min-w-[34px] items-center justify-center rounded-lg text-[var(--color-text-muted)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
                >
                  <RefreshCw
                    className={`h-3.5 w-3.5 ${serverHistoryLoading ? 'animate-spin' : ''}`}
                    aria-hidden="true"
                  />
                </button>
              )}
            </div>

            {/* Segmented History Switch: Session vs Server Log */}
            <div
              role="tablist"
              aria-label="แหล่งประวัติคำสั่ง"
              className="mt-3 grid grid-cols-2 gap-1 rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={historyTab === 'session'}
                onClick={() => setHistoryTab('session')}
                className={`min-h-[36px] rounded-lg px-2 text-xs font-medium whitespace-nowrap transition-colors ${
                  historyTab === 'session'
                    ? 'bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                }`}
              >
                เซสชันนี้ ({history.length})
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={historyTab === 'server'}
                onClick={() => {
                  setHistoryTab('server');
                  if (!serverHistoryLoaded && !serverHistoryLoading) {
                    void loadServerHistory();
                  }
                }}
                className={`min-h-[36px] rounded-lg px-2 text-xs font-medium whitespace-nowrap transition-colors ${
                  historyTab === 'server'
                    ? 'bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                }`}
              >
                บันทึกเซิร์ฟเวอร์
              </button>
            </div>

            <div className="mt-3">
              {historyTab === 'session' ? (
                history.length > 0 ? (
                  <ul className="space-y-1.5">
                    {history.map((item) => {
                      const isActive = activeEntry?.id === item.id;
                      return (
                        <li key={item.id}>
                          <button
                            type="button"
                            onClick={() => restoreFromHistory(item)}
                            className={`flex min-h-[44px] w-full items-center justify-between gap-2 rounded-xl border px-3 py-2 text-left text-xs transition-colors ${
                              isActive
                                ? 'border-[var(--color-border-strong)] bg-[var(--color-surface-raised)]'
                                : 'border-transparent hover:bg-[var(--color-surface-raised)]'
                            }`}
                          >
                            <span className="min-w-0">
                              <span className="block truncate font-medium text-[var(--color-text)]">
                                {item.label}
                              </span>
                              <span className="mt-0.5 flex items-center gap-1.5 font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                                <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
                                <span>{item.at}</span>
                                <span aria-hidden="true">·</span>
                                <span>{item.durationMs} ms</span>
                              </span>
                            </span>
                            <span
                              className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[10px] ${formatStatusBadgeTone(
                                item.status,
                                item.ok
                              )}`}
                            >
                              {item.status}
                            </span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="py-2 text-xs leading-5 text-[var(--color-text-muted)]">
                    ยังไม่มีการเรียก Tool ใน Session นี้ — กดเลือกคำสั่งแล้วกด Run เพื่อเริ่มทำงาน
                  </p>
                )
              ) : serverHistoryLoading ? (
                <p className="py-2 text-xs text-[var(--color-text-muted)]">
                  กำลังโหลดประวัติการเรียกใช้จาก /api/tool-center…
                </p>
              ) : serverHistoryError ? (
                <div className="space-y-2 py-1 text-xs">
                  <p className="text-[var(--color-danger)]">{serverHistoryError}</p>
                  <button
                    type="button"
                    onClick={() => void loadServerHistory()}
                    className="min-h-[36px] rounded-lg border border-[var(--color-border)] px-3 text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]"
                  >
                    ลองใหม่
                  </button>
                </div>
              ) : persistedHistory.length > 0 ? (
                <ul className="max-h-[300px] space-y-2 overflow-y-auto pr-1">
                  {persistedHistory.map((inv, idx) => (
                    <li
                      key={inv.id || idx}
                      className="flex items-start justify-between gap-2 border-b border-[var(--color-border)] pb-2 text-xs last:border-b-0 last:pb-0"
                    >
                      <span className="min-w-0">
                        <span className="block truncate font-mono text-[11px] text-[var(--color-text)]">
                          {inv.capability_id || 'unknown'}
                        </span>
                        <span className="mt-0.5 block font-mono text-[11px] tabular-nums text-[var(--color-text-muted)]">
                          {inv.created_at ? new Date(inv.created_at).toLocaleString() : '—'}
                          {typeof inv.latency_ms === 'number' ? ` · ${inv.latency_ms.toFixed(0)} ms` : ''}
                        </span>
                        {inv.error_message && (
                          <span className="mt-0.5 block truncate text-[11px] text-[var(--color-danger)]">
                            {inv.error_message}
                          </span>
                        )}
                      </span>
                      <span
                        className={`shrink-0 rounded-md border px-2 py-0.5 font-mono text-[10px] ${formatStatusBadgeTone(
                          String(inv.status || 'UNKNOWN')
                        )}`}
                      >
                        {inv.status || 'UNKNOWN'}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="py-2 text-xs leading-5 text-[var(--color-text-muted)]">
                  ยังไม่มีประวัติการเรียก Tool Center ที่บันทึกไว้จากเซิร์ฟเวอร์
                </p>
              )}
            </div>
          </div>

          {/* Collapsible Execution Boundary (Keeps Mobile Viewport Clean) */}
          <div className="zyrq-surface-card overflow-hidden rounded-2xl border">
            <button
              type="button"
              onClick={() => setShowBoundary((open) => !open)}
              aria-expanded={showBoundary}
              className="flex min-h-[48px] w-full items-center justify-between gap-2 px-4 text-left text-sm font-semibold text-[var(--color-text)] transition-colors hover:bg-[var(--color-surface-hover)]"
            >
              <span className="flex items-center gap-2">
                <ShieldCheck className="h-4 w-4 text-[var(--color-success)]" aria-hidden="true" />
                <span>ขอบเขตการทำงาน (Boundary)</span>
              </span>
              {showBoundary ? (
                <ChevronDown className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
              ) : (
                <ChevronRight className="h-4 w-4 text-[var(--color-text-muted)]" aria-hidden="true" />
              )}
            </button>

            {showBoundary && (
              <div className="border-t border-[var(--color-border)] px-4 py-3">
                <ul className="space-y-2 text-xs leading-5 text-[var(--color-text-secondary)]">
                  <li>• ทุกคำขอผ่าน <code className="font-mono text-[11px]">/api/tool-center/execute</code></li>
                  <li>• Backend ตรวจ Authentication, Role, Tool Permission และ Approval</li>
                  <li>• File operations จำกัดอยู่ใน Sandbox Workspace</li>
                  <li>• ไม่มี arbitrary shell หรือคำสั่ง host OS</li>
                  <li>• ผลลัพธ์ BLOCKED / PENDING_APPROVAL / 503 จะแสดงตามที่ Backend ส่งกลับ</li>
                </ul>
              </div>
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}
