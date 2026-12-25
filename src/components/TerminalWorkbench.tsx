import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Clock,
  FolderOpen,
  History,
  Play,
  RefreshCw,
  ShieldCheck,
  TerminalSquare,
  Trash2,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import {
  TerminalMetricsBar,
  type ServerMemoryMetrics,
} from './TerminalMetricsBar';
import {
  formatStatusBadgeTone,
  TerminalOutputViewer,
  type ToolExecutionEntry,
} from './TerminalOutputViewer';

type TerminalAction = 'git' | 'analyze' | 'symbol_search' | 'contract' | 'dependencies' | 'dependency_compatibility' | 'tests' | 'config' | 'diff' | 'migration' | 'diagnosis' | 'a11y' | 'files' | 'read' | 'write' | 'patch' | 'scaffold' | 'refactor' | 'build';

type HistoryTab = 'session' | 'server';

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
    label: 'Git status',
    shortLabel: 'Git',
    description: 'ตรวจ Branch, working tree และ commit ล่าสุดแบบอ่านอย่างเดียว',
    capability: 'development.git_inspect',
    risk: 'READ ONLY',
  },
  {
    id: 'analyze',
    label: 'Inspect architecture',
    shortLabel: 'Analyze',
    description: 'วิเคราะห์โครงสร้าง Repository ผ่านตัวตรวจของ Tool Center',
    capability: 'development.code_analysis',
    risk: 'READ ONLY',
  },
  {
    id: 'symbol_search',
    label: 'Search source symbols',
    shortLabel: 'Search',
    description: 'ค้นหาชื่อฟังก์ชัน คลาส หรือข้อความใน Source โดยไม่รันโค้ด',
    capability: 'development.symbol_search',
    risk: 'READ ONLY',
  },
  {
    id: 'contract', label: 'Validate code contract', shortLabel: 'Contract', description: 'ตรวจรูปแบบ Code Task หรือ Output ตาม Contract โดยไม่รันโค้ด', capability: 'development.contract_validate', risk: 'READ ONLY',
  },
  {
    id: 'dependencies',
    label: 'Dependency inventory',
    shortLabel: 'Deps',
    description: 'อ่านไฟล์ประกาศ Dependencies โดยไม่ติดตั้งแพ็กเกจ',
    capability: 'development.dependency_inventory',
    risk: 'READ ONLY',
  },
  {
    id: 'dependency_compatibility', label: 'Dependency compatibility', shortLabel: 'Compat', description: 'ตรวจข้อขัดแย้งและความเข้ากันได้ของเวอร์ชันแพ็กเกจ', capability: 'development.dependency_compatibility', risk: 'READ ONLY',
  },
  {
    id: 'tests',
    label: 'Discover test files',
    shortLabel: 'Tests',
    description: 'ค้นหาไฟล์ทดสอบโดยไม่เรียกใช้ Test Runner',
    capability: 'development.test_discovery',
    risk: 'READ ONLY',
  },
  {
    id: 'config',
    label: 'Audit project config',
    shortLabel: 'Config',
    description: 'ตรวจไฟล์ตั้งค่า Build, Test และ Quality แบบอ่านอย่างเดียว',
    capability: 'development.config_audit',
    risk: 'READ ONLY',
  },
  {
    id: 'migration', label: 'Analyze migrations', shortLabel: 'Migrate', description: 'ตรวจสาย Database Migration แบบอ่านอย่างเดียว', capability: 'development.migration_analyzer', risk: 'READ ONLY',
  },
  {
    id: 'diagnosis', label: 'Diagnose error', shortLabel: 'Diagnose', description: 'วิเคราะห์ Error/Traceback เพื่อหาสาเหตุและแนวทางแก้', capability: 'development.error_diagnosis', risk: 'READ ONLY',
  },
  {
    id: 'a11y', label: 'Frontend accessibility audit', shortLabel: 'A11y', description: 'ตรวจ Accessibility ของ Frontend แบบ Static', capability: 'development.frontend_a11y_audit', risk: 'READ ONLY',
  },
  {
    id: 'diff',
    label: 'Inspect Git diff',
    shortLabel: 'Diff',
    description: 'อ่านความแตกต่างของไฟล์ใน Git โดยไม่แก้ไข Repository',
    capability: 'development.diff_inspect',
    risk: 'READ ONLY',
  },
  {
    id: 'files',
    label: 'List sandbox files',
    shortLabel: 'Files',
    description: 'แสดงไฟล์ในพื้นที่ Workspace Sandbox',
    capability: 'development.workspace_file',
    risk: 'READ ONLY',
  },
  {
    id: 'read',
    label: 'Read sandbox file',
    shortLabel: 'Read',
    description: 'อ่านไฟล์จาก Workspace Sandbox ที่กำหนด',
    capability: 'development.workspace_file',
    risk: 'READ ONLY',
  },
  {
    id: 'write',
    label: 'Write sandbox file',
    shortLabel: 'Write',
    description: 'เขียนไฟล์ภายใน Workspace Sandbox เท่านั้น',
    capability: 'development.workspace_file',
    risk: 'SANDBOX WRITE',
  },
  { id: 'patch', label: 'Preview code patch', shortLabel: 'Patch', description: 'สร้าง Unified Diff และตรวจ Syntax ก่อน Apply ลง Sandbox', capability: 'development.code_patch_apply', risk: 'SANDBOX WRITE', },
  { id: 'scaffold', label: 'Preview project scaffold', shortLabel: 'Scaffold', description: 'สร้าง Preview โครงสร้างไฟล์และ Unit Test ก่อนยืนยัน Apply', capability: 'development.project_scaffold', risk: 'SANDBOX WRITE', },
  { id: 'refactor', label: 'Preview Python refactor', shortLabel: 'Refactor', description: 'เปลี่ยนชื่อ Symbol ด้วย AST พร้อม Diff ก่อน Apply', capability: 'development.refactor_engine', risk: 'SANDBOX WRITE', },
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
  content: string,
  query: string,
  targetPath: string,
  contractPayload: string,
  diagnosticText: string,
  patchEdits: string,
  moduleName: string,
  scaffoldTemplate: string,
  overwriteExisting: boolean,
  oldName: string,
  newName: string,
  refactorTarget: string
): Record<string, unknown> {
  if (action === 'git') return { limit: 8 };
  if (action === 'analyze') return { repository: 'current_project', task: 'inspect_architecture' };
  if (action === 'symbol_search') return { query: query.trim(), target_path: targetPath.trim() || '.' };
  if (action === 'contract') return { kind: 'task', payload: JSON.parse(contractPayload) as Record<string, unknown> };
  if (action === 'diagnosis') return { stderr: diagnosticText.trim() };
  if (action === 'patch') return { workspace: workspace.trim(), edits: JSON.parse(patchEdits) as Record<string, string>, dry_run: true };
  if (action === 'scaffold') return { workspace: workspace.trim(), module_name: moduleName.trim(), template: scaffoldTemplate, overwrite: overwriteExisting, dry_run: true };
  if (action === 'refactor') return { workspace: workspace.trim(), target_file: refactorTarget.trim(), old_name: oldName.trim(), new_name: newName.trim(), dry_run: true };
  if (action === 'dependencies' || action === 'dependency_compatibility' || action === 'tests' || action === 'config' || action === 'diff' || action === 'a11y') {
    return { target_path: targetPath.trim() || '.' };
  }
  if (action === 'migration') return { migrations_path: !targetPath.trim() || targetPath.trim() === '.' ? 'apps/api/migrations/versions' : targetPath.trim() };
  if (action === 'files') return { action: 'list' };
  if (action === 'read') return { action: 'read', filename: filename.trim() };
  if (action === 'write') return { action: 'write', filename: filename.trim(), content };
  return { workspace: workspace.trim(), run_lint: true, run_tests: true, timeout_s: 180 };
}

export function TerminalWorkbench({ token }: { token: string | null }) {
  const [action, setAction] = useState<TerminalAction>('git');
  const [workspace, setWorkspace] = useState('zyrquen-workspace');
  const [availableWorkspaces, setAvailableWorkspaces] = useState<string[]>([]);
  const [filename, setFilename] = useState('');
  const [content, setContent] = useState('');
  const [query, setQuery] = useState('');
  const [targetPath, setTargetPath] = useState('.');
  const [contractPayload, setContractPayload] = useState('{\n  "task_id": "task-1",\n  "objective": "Validate input strictly",\n  "language": "python",\n  "requirements": ["Validate input strictly"]\n}');
  const [diagnosticText, setDiagnosticText] = useState('');
  const [patchEdits, setPatchEdits] = useState('{\n  "example.py": "def answer():\\n    return 42\\n"\n}');
  const [moduleName, setModuleName] = useState('example_module');
  const [scaffoldTemplate, setScaffoldTemplate] = useState('python_module');
  const [overwriteExisting, setOverwriteExisting] = useState(false);
  const [oldName, setOldName] = useState('old_name');
  const [newName, setNewName] = useState('new_name');
  const [refactorTarget, setRefactorTarget] = useState('example.py');
  const [pendingApply, setPendingApply] = useState<{ actionId: TerminalAction; input: Record<string, unknown> } | null>(null);
  const [confirmBuild, setConfirmBuild] = useState(false);
  const [running, setRunning] = useState(false);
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

  const selected = useMemo(() => ACTIONS.find((item) => item.id === action)!, [action]);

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
    setPendingApply(null);
    setConfirmBuild(false);
  }

  function restoreFromHistory(entry: ToolExecutionEntry) {
    const matched = ACTIONS.find((item) => item.id === entry.actionId);
    if (matched) setAction(matched.id);
    setPendingApply(null);
    setConfirmBuild(false);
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

  async function execute(mode: 'run' | 'preview' | 'apply' = 'run') {
    if (running) return;
    if ((action === 'read' || action === 'write') && !filename.trim()) {
      setError('กรุณาระบุชื่อไฟล์ก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }
    if ((action === 'build' || action === 'patch' || action === 'scaffold' || action === 'refactor') && !workspace.trim()) {
      setError('กรุณาระบุชื่อ Sandbox workspace ก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }
    if (action === 'write' && !confirmWrite) {
      setConfirmWrite(true);
      return;
    }
    if (action === 'build' && !confirmBuild) {
      setConfirmBuild(true);
      return;
    }
    if (mode === 'apply' && (!pendingApply || pendingApply.actionId !== action)) {
      setError('Preview นี้ไม่พร้อมใช้แล้ว กรุณาสร้าง Preview ใหม่ก่อน Apply'); setErrorStatus(null); setPendingApply(null); return;
    }

    if (action === 'contract') {
      try { JSON.parse(contractPayload); } catch {
        setError('Code Contract payload ต้องเป็น JSON ที่ถูกต้อง'); setErrorStatus(null); return;
      }
    }
    if (action === 'diagnosis' && !diagnosticText.trim()) {
      setError('กรุณาวาง Error หรือ Traceback ก่อนดำเนินการ'); setErrorStatus(null); return;
    }
    if (action === 'patch') {
      try {
        const parsed = JSON.parse(patchEdits) as unknown;
        if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed) || !Object.values(parsed).every((value) => typeof value === 'string')) throw new Error('invalid edits');
      } catch { setError('Patch edits ต้องเป็น JSON object ที่ map ชื่อไฟล์กับเนื้อหา string'); setErrorStatus(null); return; }
    }
    if (action === 'scaffold' && !/^[A-Za-z_][A-Za-z0-9_]{0,48}$/.test(moduleName.trim())) { setError('ชื่อ Module ต้องเป็น Python identifier ที่ถูกต้อง'); setErrorStatus(null); return; }
    if (action === 'refactor' && (!refactorTarget.trim() || !/^[A-Za-z_][A-Za-z0-9_]{0,64}$/.test(oldName.trim()) || !/^[A-Za-z_][A-Za-z0-9_]{0,64}$/.test(newName.trim()))) { setError('กรุณาระบุไฟล์และชื่อ Symbol ที่เป็น Python identifier'); setErrorStatus(null); return; }
    if (action === 'symbol_search' && !query.trim()) {
      setError('กรุณาระบุคำค้นหาก่อนดำเนินการ');
      setErrorStatus(null);
      return;
    }
    const requestInput = mode === 'apply' && pendingApply
      ? { ...pendingApply.input, dry_run: false }
      : buildPayloadInput(action, workspace, filename, content, query, targetPath, contractPayload, diagnosticText, patchEdits, moduleName, scaffoldTemplate, overwriteExisting, oldName, newName, refactorTarget);
    if (mode === 'preview') requestInput.dry_run = true;
    const startedPerf = performance.now();
    startTimeRef.current = startedPerf;
    const atLabel = new Date().toLocaleTimeString();

    setElapsedMs(0);
    setRunning(true);
    setError(null);
    setErrorStatus(null);
    setActiveEntry(null);

    try {
      const response = await apiRequest<ToolResult>('/api/tool-center/execute', {
        method: 'POST',
        token,
        body: { capabilityId: selected.capability, input: requestInput },
      });
      const durationMs = Math.max(0, performance.now() - startedPerf);
      const roundedMs = Math.round(durationMs);
      const appliedOutput = response?.output && typeof response.output === 'object'
        ? response.output as Record<string, unknown>
        : {};
      const applyConfirmed = action === 'scaffold'
        ? appliedOutput.created === true
        : appliedOutput.applied === true;
      const applyUnverified = mode === 'apply' && Boolean(response?.ok) && !applyConfirmed;
      const applyVerificationMessage = 'Backend did not confirm that the requested Sandbox changes were applied. Check the workspace before retrying.';
      const status = applyUnverified
        ? 'APPLY_UNVERIFIED'
        : String(response?.status || (response?.ok ? 'COMPLETED' : 'UNKNOWN'));
      setLastDurationMs(durationMs);
      setLastOutcome(response?.ok && !applyUnverified ? 'ok' : 'failed');
      setElapsedMs(durationMs);
      const entry: ToolExecutionEntry = {
        id: response?.invocation_id || `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
        actionId: selected.id,
        label: selected.label,
        capability: selected.capability,
        risk: selected.risk,
        requestInput,
        status,
        ok: Boolean(response?.ok) && !applyUnverified,
        durationMs: roundedMs,
        backendLatencyMs: typeof response?.latency_ms === 'number' ? response.latency_ms : null,
        at: atLabel,
        result: response,
        error: applyUnverified ? applyVerificationMessage : null,
      };
      setActiveEntry(entry);
      setHistory((items) => [entry, ...items].slice(0, 12));
      if (applyUnverified) setError(applyVerificationMessage);
      setConfirmWrite(false);
      if (mode === 'preview' && response?.ok && response?.output && typeof response.output === 'object') {
        const previewOutput = response.output as Record<string, unknown>;
        if (previewOutput.dry_run === true && (previewOutput.applied === false || previewOutput.created === false)) {
          setPendingApply({ actionId: action, input: { ...requestInput } });
        } else {
          setPendingApply(null);
          setError('Backend did not confirm a non-mutating dry-run; Apply is disabled.');
        }
      } else if (mode === 'apply') {
        setPendingApply(null);
      }
      setConfirmBuild(false);
    } catch (err) {
      const durationMs = Math.max(0, performance.now() - startedPerf);
      const roundedMs = Math.round(durationMs);
      setLastDurationMs(durationMs);
      setLastOutcome('failed');
      setElapsedMs(durationMs);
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
      if (mode === 'preview' || mode === 'apply') setPendingApply(null);
      setHistory((items) => [entry, ...items].slice(0, 12));
    } finally {
      setRunning(false);
    }
  }

  function clearOutput() {
    setPendingApply(null);
    setActiveEntry(null);
    setError(null);
    setErrorStatus(null);
  }

  const contentLineCount = content ? content.split('\n').length : 0;
  const contentByteCount = content ? content.length : 0;
  const isSandboxPreviewAction = action === 'patch' || action === 'scaffold' || action === 'refactor';
  const runDisabled = running || ((action === 'build' || isSandboxPreviewAction) && !workspace.trim()) || (action === 'symbol_search' && !query.trim()) || (action === 'diagnosis' && !diagnosticText.trim()) || (action === 'contract' && !contractPayload.trim()) || (action === 'write' && confirmWrite);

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
              <span>Workspace</span>
              <span aria-hidden="true">/</span>
              <span>Tool Center</span>
            </div>
            <h1 className="mt-1 flex items-center gap-2 text-xl font-semibold tracking-tight text-[var(--color-text)]">
              <TerminalSquare className="h-5 w-5 shrink-0 text-[var(--color-accent)]" aria-hidden="true" />
              <span>Terminal</span>
            </h1>
            <p className="mt-1 max-w-2xl text-sm text-[var(--color-text-secondary)]">
              Advanced Tool Console สำหรับเรียก Capability ที่ลงทะเบียนทีละรายการผ่าน Backend, Permission Control และ Sandbox; หากต้องการสั่งงานหลายขั้นตอนด้วยภาษาธรรมชาติ ให้ใช้ Chat Agent
            </p>
          </div>

          <div className="flex items-center gap-2 text-xs font-mono text-[var(--color-text-secondary)]">
            <ShieldCheck className="h-4 w-4 shrink-0 text-[var(--color-success)]" aria-hidden="true" />
            <span className="whitespace-nowrap">Policy enforced</span>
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
      </header>

      {/* Main Split Layout */}
      <div className="grid min-h-0 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(280px,0.6fr)]">
        {/* Primary Terminal Column */}
        <div className="flex min-w-0 flex-col gap-4">
          <div className="zyrq-surface-card min-w-0 rounded-2xl border p-3.5 sm:p-4">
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
            {(action === 'symbol_search' || action === 'contract' || action === 'diagnosis' || action === 'dependencies' || action === 'dependency_compatibility' || action === 'tests' || action === 'config' || action === 'diff' || action === 'migration' || action === 'a11y') && (
              <div className="mt-4 space-y-3">
                {action === 'contract' && (
                  <div><label htmlFor="terminal-contract-payload" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Code Task JSON</label><textarea id="terminal-contract-payload" value={contractPayload} onChange={(event) => setContractPayload(event.target.value)} rows={6} className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs leading-5 text-[var(--color-text)]" /></div>
                )}
                {action === 'diagnosis' && (
                  <div><label htmlFor="terminal-diagnostic-text" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Error / Traceback</label><textarea id="terminal-diagnostic-text" value={diagnosticText} onChange={(event) => setDiagnosticText(event.target.value)} rows={5} className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs leading-5 text-[var(--color-text)]" placeholder="วาง stderr หรือ traceback ที่ต้องการวิเคราะห์" /></div>
                )}
                {action === 'symbol_search' && (
                  <div>
                    <label htmlFor="terminal-query" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">คำค้นหา</label>
                    <input
                      id="terminal-query"
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      onKeyDown={(event) => {
                        if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); void execute(); }
                      }}
                      maxLength={160}
                      className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                      placeholder="เช่น register_development_toolkit"
                    />
                  </div>
                )}
                <div>
                  <label htmlFor="terminal-target-path" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">{action === 'migration' ? 'Migrations path' : 'Repository path'}</label>
                  <input
                    id="terminal-target-path"
                    value={targetPath}
                    onChange={(event) => setTargetPath(event.target.value)}
                    onKeyDown={(event) => {
                      if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); void execute(); }
                    }}
                    className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
                    placeholder=". หรือ python_core/"
                  />
                </div>
                <p className="text-[11px] text-[var(--color-text-muted)]">การตรวจเหล่านี้อ่าน Source เท่านั้น ไม่แก้ไฟล์ ไม่ติดตั้งแพ็กเกจ และไม่รันโค้ด</p>
              </div>
            )}
            {(action === 'build' || isSandboxPreviewAction) && (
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
                    onChange={(event) => { setWorkspace(event.target.value); setPendingApply(null); setConfirmBuild(false); }}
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
                        onClick={() => { setWorkspace(ws); setPendingApply(null); setConfirmBuild(false); }}
                        className="rounded-md px-2 py-1 font-mono text-[11px] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                      >
                        {ws}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {isSandboxPreviewAction && (
              <div className="mt-4 space-y-3 rounded-xl border border-[var(--color-border)] p-3">
                {action === 'patch' && <div><label htmlFor="terminal-patch-edits" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Patch edits JSON (relative file path → complete file content)</label><textarea id="terminal-patch-edits" value={patchEdits} onChange={(event) => { setPatchEdits(event.target.value); setPendingApply(null); }} rows={7} className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs leading-5 text-[var(--color-text)]" /></div>}
                {action === 'scaffold' && <div className="space-y-3"><div><label htmlFor="terminal-module-name" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Module name</label><input id="terminal-module-name" value={moduleName} onChange={(event) => { setModuleName(event.target.value); setPendingApply(null); }} className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)]" /></div><div><label htmlFor="terminal-scaffold-template" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Template</label><select id="terminal-scaffold-template" value={scaffoldTemplate} onChange={(event) => { setScaffoldTemplate(event.target.value); setPendingApply(null); }} className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-sm text-[var(--color-text)]"><option value="python_module">Python module + unit test</option><option value="express_route">Express route</option><option value="python_cli_package">Python CLI package</option></select></div><label className="flex items-center gap-2 text-xs text-[var(--color-text-secondary)]"><input type="checkbox" checked={overwriteExisting} onChange={(event) => { setOverwriteExisting(event.target.checked); setPendingApply(null); }} />Allow overwriting existing files</label></div>}
                {action === 'refactor' && <div className="grid gap-3 sm:grid-cols-2"><div className="sm:col-span-2"><label htmlFor="terminal-refactor-target" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Python file in workspace</label><input id="terminal-refactor-target" value={refactorTarget} onChange={(event) => { setRefactorTarget(event.target.value); setPendingApply(null); }} className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)]" /></div><div><label htmlFor="terminal-old-name" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">Old symbol</label><input id="terminal-old-name" value={oldName} onChange={(event) => { setOldName(event.target.value); setPendingApply(null); }} className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)]" /></div><div><label htmlFor="terminal-new-name" className="mb-1.5 block text-xs font-medium text-[var(--color-text-secondary)]">New symbol</label><input id="terminal-new-name" value={newName} onChange={(event) => { setNewName(event.target.value); setPendingApply(null); }} className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-sm text-[var(--color-text)]" /></div></div>}
                <p className="text-[11px] text-[var(--color-text-muted)]">ขั้นแรกจะส่ง dry_run=true เท่านั้น ระบบต้องยืนยันว่า applied=false / created=false จึงจะแสดงปุ่ม Apply</p>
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

            {confirmBuild && action === 'build' && <div role="alert" className="mt-4 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] p-3.5 text-xs"><p className="font-semibold text-[var(--color-warning)]">ยืนยันการรัน Build / Lint / Tests</p><p className="mt-1 leading-5 text-[var(--color-text-secondary)]">คำสั่งนี้จะรันงานจริงใน Sandbox ไม่ใช่ Dry-run กรุณาตรวจชื่อ Workspace และยืนยันก่อนเริ่ม</p><button type="button" onClick={() => setConfirmBuild(false)} className="mt-3 min-h-[44px] rounded-xl border border-[var(--color-border)] px-4 font-medium">ยกเลิก</button><button type="button" onClick={() => void execute('run')} className="ml-2 mt-3 min-h-[44px] rounded-xl bg-[var(--color-warning)] px-4 font-semibold text-black">ยืนยันรัน Build</button></div>}
            {pendingApply?.actionId === action && <div role="alert" className="mt-4 rounded-xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] p-3.5 text-xs"><p className="font-semibold text-[var(--color-warning)]">Preview ผ่าน — ยังไม่มีไฟล์ถูกเปลี่ยน</p><p className="mt-1 leading-5 text-[var(--color-text-secondary)]">ตรวจ Diff / Preview ในผลลัพธ์ด้านล่างแล้ว หากต้องการบันทึกลง Sandbox ให้ยืนยัน Apply แยกต่างหาก</p><div className="mt-3 flex flex-wrap gap-2"><button type="button" onClick={() => setPendingApply(null)} className="min-h-[44px] rounded-xl border border-[var(--color-border)] px-4 font-medium">ยกเลิก Preview</button><button type="button" disabled={running} onClick={() => void execute('apply')} className="min-h-[44px] rounded-xl bg-[var(--color-warning)] px-4 font-semibold text-black disabled:opacity-50">ยืนยัน Apply ลง Sandbox</button></div></div>}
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
                onClick={() => void execute(isSandboxPreviewAction ? 'preview' : 'run')}
                disabled={runDisabled || (isSandboxPreviewAction && pendingApply?.actionId === action) || (action === 'build' && confirmBuild)}
                className="inline-flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-xl bg-[var(--color-primary)] px-4 text-sm font-medium text-white whitespace-nowrap transition-colors hover:bg-[var(--color-primary-hover)] disabled:cursor-not-allowed disabled:opacity-50 sm:flex-none"
              >
                {running ? (
                  <RefreshCw className="h-4 w-4 shrink-0 animate-spin" aria-hidden="true" />
                ) : (
                  <Play className="h-4 w-4 shrink-0" aria-hidden="true" />
                )}
                <span>{running ? 'กำลังเรียก Tool…' : isSandboxPreviewAction ? 'Preview changes (Dry-run)' : 'Run selected capability'}</span>
              </button>

              <button
                type="button"
                onClick={clearOutput}
                disabled={running || (!activeEntry && !error)}
                className="inline-flex min-h-[44px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] px-3.5 text-xs font-medium text-[var(--color-text-secondary)] whitespace-nowrap transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
              >
                <Trash2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>Clear output</span>
              </button>

              <span className="hidden font-mono text-[11px] text-[var(--color-text-muted)] xl:ml-auto xl:inline">
                Ctrl+Enter to run
              </span>
            </div>

            <p className="mt-3 text-[11px] text-[var(--color-text-muted)]">
              ใช้ Session ที่ลงชื่อเข้าใช้แล้วเพื่อยืนยันตัวตน API Token จะไม่ถูกขอหรือเก็บในหน้า Terminal
            </p>
          </div>

          {/* Upgraded Output Console */}
          <TerminalOutputViewer
            running={running}
            runningLabel={selected.label}
            elapsedMs={elapsedMs}
            activeEntry={activeEntry}
            error={error}
            errorStatus={errorStatus}
            onRetry={error && !confirmWrite && !confirmBuild && !isSandboxPreviewAction ? () => void execute() : undefined}
          />
        </div>

        {/* Right Support Column: History & Collapsible Execution Boundary */}
        <aside className="min-w-0 space-y-4">
          <div className="zyrq-surface-card rounded-2xl border p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--color-text)]">
                <History className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
                <h2>Command history</h2>
              </div>

              {historyTab === 'server' && (
                <button
                  type="button"
                  onClick={() => void loadServerHistory()}
                  disabled={serverHistoryLoading}
                  aria-label="Refresh server history"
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
              aria-label="History source"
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
                This session ({history.length})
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
                Server log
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
                  Loading persisted invocations from /api/tool-center…
                </p>
              ) : serverHistoryError ? (
                <div className="space-y-2 py-1 text-xs">
                  <p className="text-[var(--color-danger)]">{serverHistoryError}</p>
                  <button
                    type="button"
                    onClick={() => void loadServerHistory()}
                    className="min-h-[36px] rounded-lg border border-[var(--color-border)] px-3 text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]"
                  >
                    Retry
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
                  No persisted Tool Center invocations returned by the backend yet.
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
                <span>Execution boundary</span>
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
