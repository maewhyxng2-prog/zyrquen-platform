import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  Eraser,
  Folder,
  FileText,
  History,
  PanelLeft,
  PanelRight,
  Play,
  ShieldAlert,
  Square,
  TerminalSquare,
  Trash2,
} from 'lucide-react';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import { ApprovalGateCard } from '../components/terminal/ApprovalGateCard';
import {
  ConsoleEntryCard,
  getExecutionStateTone,
} from '../components/terminal/ConsoleEntryCard';
import {
  fetchBackendTerminalStatus,
  type BackendTerminalStatus,
} from '../services/terminalRuntime';
import {
  buildTerminalRelativeCwd,
  createExecutionId,
  createTerminalSession,
  decideTerminalApproval,
  executeTerminalCommandStream,
  fetchTerminalEvidence,
  fetchTerminalHistory,
  preflightTerminalCommand,
  stopTerminalExecution,
  TerminalApiError,
} from '../services/terminalApi';
import { listWorkflowTools, planWorkflowGoal, WorkflowApiError } from '../services/workflowApi';
import type {
  CommandHistoryItem,
  FileFolder,
  PendingCommandApproval,
  PermissionMode,
  Project,
  TerminalEntry,
  TerminalExecutionState,
  WorkspaceFile,
} from '../types/zyrquen';
import {
  assessCommandRisk,
  DEFAULT_RESOURCE_LIMITS,
  getPermissionModeLabel,
  getRiskLabel,
  getRiskTone,
  redactSecrets,
  validateWorkspacePath,
} from '../utils/commandPolicy';
import { createId, getFolderLabel } from '../utils/formatters';

interface TerminalViewProps {
  projects: Project[];
  activeProjectId: string | null;
  activeFolder: FileFolder | null;
  selectedFileId: string | null;
  files: WorkspaceFile[];
  onSelectProject: (projectId: string) => void;
  onSelectWorkingDirectory: (folder: FileFolder | null, fileId?: string | null) => void;
  onOpenFileInWorkspace: (projectId: string, fileId: string) => void;
  onRecordActivity: (
    title: string,
    detail: string,
    category: 'tool',
    projectId?: string
  ) => void;
  onNotify: (message: string) => void;
  getAccessToken: () => string | null;
  compact?: boolean;
}

const FOLDERS: FileFolder[] = ['documents', 'datasets', 'templates', 'notes'];
const MAX_TERMINAL_ENTRIES = 300;
const MAX_COMMAND_HISTORY = 200;
const MAX_ENTRY_OUTPUT_CHARS = 262_144;
const OUTPUT_TRUNCATION_MARKER = '…[Output เกินขีดจำกัดหน้าจอ ตัดส่วนต้นเพื่อลดการใช้หน่วยความจำ]…\n';

function appendOutputBounded(current: string, chunk: string): string {
  const combined = current + chunk;
  if (combined.length <= MAX_ENTRY_OUTPUT_CHARS) return combined;
  const keep = MAX_ENTRY_OUTPUT_CHARS - OUTPUT_TRUNCATION_MARKER.length;
  return OUTPUT_TRUNCATION_MARKER + combined.slice(combined.length - keep);
}

export function TerminalView({
  projects,
  activeProjectId,
  activeFolder,
  selectedFileId,
  files,
  onSelectProject,
  onSelectWorkingDirectory,
  onOpenFileInWorkspace,
  onRecordActivity,
  onNotify,
  getAccessToken,
  compact = false,
}: TerminalViewProps) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null;
  const fallbackProject = projects[0] ?? null;
  const validProject = activeProject ?? fallbackProject;
  const validFolder = activeFolder && FOLDERS.includes(activeFolder) ? activeFolder : null;
  const isCwdMissing = Boolean(activeProjectId && !activeProject);

  const projectFiles = useMemo(
    () => (validProject ? files.filter((f) => f.projectId === validProject.id) : []),
    [files, validProject]
  );

  const cwd = useMemo(() => {
    if (!validProject) return '(ไม่มีโปรเจกต์ที่เข้าถึงได้)';
    const base = `/projects/${validProject.id}`;
    return validFolder ? `${base}/${validFolder}` : base;
  }, [validProject, validFolder]);

  const [sessionId, setSessionId] = useState<string>(() => createId('sess-backend'));
  const backendSessionRef = useRef<{ id: string; projectId: string } | null>(null);
  const activeExecutionIdRef = useRef<string | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);

  const [submitBusy, setSubmitBusy] = useState(false);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [permissionMode, setPermissionMode] = useState<PermissionMode>('ask-risky');

  const [entries, setEntries] = useState<TerminalEntry[]>([]);
  const [commandInput, setCommandInput] = useState('');
  const [commandHistory, setCommandHistory] = useState<CommandHistoryItem[]>([]);
  const [historyCursor, setHistoryCursor] = useState(-1);
  const [confirmClearHistory, setConfirmClearHistory] = useState(false);

  const [pendingApproval, setPendingApproval] = useState<PendingCommandApproval | null>(null);
  const [executionState, setExecutionState] = useState<TerminalExecutionState>('NOT CONNECTED');

  const [explorerOpen, setExplorerOpen] = useState(!compact);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [techDetailsOpen, setTechDetailsOpen] = useState(false);
  const [mobilePane, setMobilePane] = useState<'console' | 'files' | 'history'>('console');

  const consoleEndRef = useRef<HTMLDivElement | null>(null);
  const commandInputRef = useRef<HTMLInputElement | null>(null);

  const [backendStatus, setBackendStatus] = useState<BackendTerminalStatus | null>(null);
  const [backendStatusError, setBackendStatusError] = useState<string | null>(null);

  const backendReady =
    backendStatus?.executionAllowed === true &&
    backendStatus.worker === 'READY' &&
    backendStatus.resourceLimitsEnforced === true &&
    backendStatus.persistence.connected === true &&
    backendStatus.capabilities.processIsolation === true;

  const runtimeDisplayState = backendStatusError
    ? 'ERROR'
    : backendReady
      ? 'CONNECTED'
      : 'BLOCKED';

  const canStop =
    pendingApproval !== null ||
    executionState === 'QUEUED' ||
    executionState === 'RUNNING';

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    let controller: AbortController | null = null;

    const refresh = () => {
      if (inFlight || document.hidden || activeExecutionIdRef.current) return;
      inFlight = true;
      const current = new AbortController();
      controller = current;
      const timeout = window.setTimeout(() => current.abort(), 5000);

      fetchBackendTerminalStatus(current.signal)
        .then((status) => {
          if (!cancelled) {
            setBackendStatus(status);
            setBackendStatusError(null);
          }
        })
        .catch((error) => {
          if (!cancelled) {
            setBackendStatusError(
              error instanceof Error ? error.message : 'BACKEND_STATUS_UNAVAILABLE'
            );
          }
        })
        .finally(() => {
          window.clearTimeout(timeout);
          inFlight = false;
          if (controller === current) controller = null;
        });
    };

    refresh();
    const timer = window.setInterval(refresh, 15_000);
    const onVisibilityChange = () => {
      if (!document.hidden) refresh();
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('focus', onVisibilityChange);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('focus', onVisibilityChange);
      controller?.abort();
    };
  }, []);

  useEffect(() => {
    consoleEndRef.current?.scrollIntoView({ behavior: 'auto' });
  }, [entries, pendingApproval]);

  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey)) return;
      const key = event.key.toLowerCase();
      if (key === 'l') {
        event.preventDefault();
        setEntries([]);
        onNotify('ล้างหน้าจอ Output แล้ว (ประวัติคำสั่งยังคงอยู่)');
      } else if (key === 'b' && !compact) {
        event.preventDefault();
        setExplorerOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onNotify, compact]);

  const pushEntryAndHistory = (entry: TerminalEntry) => {
    setEntries((prev) => {
      const next = [...prev, entry];
      return next.length > MAX_TERMINAL_ENTRIES ? next.slice(next.length - MAX_TERMINAL_ENTRIES) : next;
    });
    setCommandHistory((prev) => {
      const next = [
        ...prev,
        {
          id: createId('hist'),
          command: entry.command,
          wasRedacted: entry.wasRedacted,
          cwd: entry.cwd,
          runtime: entry.runtime,
          riskLevel: entry.riskLevel,
          executionState: entry.executionState,
          timestamp: entry.timestamp,
        },
      ];
      return next.length > MAX_COMMAND_HISTORY ? next.slice(next.length - MAX_COMMAND_HISTORY) : next;
    });
  };

  const pushSystemEntry = (
    command: string,
    executionStateValue: TerminalExecutionState,
    stdout: string,
    stderr = '',
    exitCode: number | null = null,
    riskLevel: TerminalEntry['riskLevel'] = 'low',
    wasRedacted = false,
    executionId = createId('exec'),
  ) => {
    pushEntryAndHistory({
      id: createId('log'),
      executionId,
      sessionId,
      command,
      wasRedacted,
      cwd,
      runtime: 'backend',
      riskLevel,
      approvalDecision: 'NOT_REQUIRED',
      executionState: executionStateValue,
      stdout,
      stderr,
      exitCode,
      startedAt: new Date().toISOString(),
      endedAt: new Date().toISOString(),
      durationMs: null,
      timestamp: new Date().toISOString(),
    });
  };

  const ensureBackendSession = async (token: string, projectId: string): Promise<string> => {
    const cached = backendSessionRef.current;
    if (cached && cached.projectId === projectId) return cached.id;
    const session = await createTerminalSession(token, projectId);
    backendSessionRef.current = { id: session.id, projectId };
    setSessionId(session.id);
    return session.id;
  };

  const runBuiltinCommand = async (rawCmd: string): Promise<boolean> => {
    const lower = rawCmd.toLowerCase();

    if (lower === 'clear' || lower === 'cls') {
      setEntries([]);
      return true;
    }

    if (lower === 'help') {
      pushSystemEntry(
        rawCmd,
        'COMPLETED',
        [
          'คำสั่งระบบจริงที่รองรับ:',
          '  status            ตรวจสถานะ Backend, Auth, Database, Worker และ Sandbox',
          '  cd <folder>       เปลี่ยน Working Directory ภายในโปรเจกต์ (ป้องกัน path traversal)',
          '  history           ดึงประวัติคำสั่งจาก Backend Audit Store',
          '  diff | evidence   ตรวจไฟล์ที่เปลี่ยน, unified diff และ SHA-256 ของไฟล์จริง',
          '  tools             แสดงรายการ Registered Tools จาก Backend Registry',
          '  agent <เป้าหมาย>  ส่งเป้าหมายไปยัง Backend Agent Planner เพื่อสร้างแผนที่ตรวจสอบได้',
          '  clear             ล้างหน้าจอ Output',
          '',
          'คำสั่ง Worker (ผ่าน Allowlist + Preflight + Admin Approval): node, npm, git, ls, pwd, echo',
        ].join('\n'),
        '',
        0,
      );
      return true;
    }

    if (lower === 'status') {
      try {
        const status = await fetchBackendTerminalStatus();
        setBackendStatus(status);
        setBackendStatusError(null);
        const lines = [
          `Control Plane: ${status.controlPlane}`,
          `Auth: ${status.authentication} | Persistence: ${status.persistence.connected ? 'CONNECTED' : status.persistence.configured ? 'NOT_CONNECTED' : 'NOT_CONFIGURED'}`,
          `Worker: ${status.worker} | Isolation: ${status.capabilities.processIsolation ? 'PROVEN' : 'BLOCKED'} | Resource Limits: ${status.resourceLimitsEnforced ? 'ENFORCED' : 'NOT_ENFORCED'}`,
          `Streaming: ${status.capabilities.stdoutStreaming ? 'ENABLED' : 'OFF'} | Cancellation: ${status.capabilities.cancellation ? 'ENABLED' : 'OFF'}`,
          `Execute Allowed: ${status.executionAllowed ? 'YES (requires per-command Admin Approval)' : 'NO (fail-closed)'}`,
          ...(status.blockers.length > 0 ? [`Blockers: ${status.blockers.join(', ')}`] : []),
        ];
        pushSystemEntry(rawCmd, status.executionAllowed ? 'COMPLETED' : 'BLOCKED', lines.join('\n'), '', status.executionAllowed ? 0 : null);
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'BACKEND_STATUS_UNAVAILABLE';
        setBackendStatusError(msg);
        pushSystemEntry(rawCmd, 'FAILED', '', `ติดต่อ Backend ไม่ได้: ${msg}`);
      }
      return true;
    }

    if (lower === 'tools') {
      const token = getAccessToken();
      if (!token) {
        pushSystemEntry(rawCmd, 'BLOCKED', '', 'ต้องเข้าสู่ระบบก่อนอ่านรายการเครื่องมือจาก Backend');
        return true;
      }
      try {
        const res = await listWorkflowTools(token);
        const lines = [
          `Registered Tools: ${res.summary.total} (Read-only: ${res.summary.readOnly} · Write+Approval: ${res.summary.writeApprovalRequired})`,
          ...res.tools.slice(0, 18).map((t) => `  • ${t.name} [${t.permission}${t.approvalRequired ? ' · Approval' : ''}]`),
          ...(res.tools.length > 18 ? [`  … และอีก ${res.tools.length - 18} รายการ (เปิดดูได้ในหน้า Agent)`] : []),
        ];
        pushSystemEntry(rawCmd, 'COMPLETED', lines.join('\n'), '', 0);
      } catch (err) {
        const msg = err instanceof WorkflowApiError ? err.message : err instanceof Error ? err.message : 'TOOLS_UNAVAILABLE';
        pushSystemEntry(rawCmd, 'BLOCKED', '', `ดึงรายการเครื่องมือไม่สำเร็จ (${msg}) — ต้องยืนยันตัวตนกับ Backend`);
      }
      return true;
    }

    if (lower === 'history') {
      const token = getAccessToken();
      try {
        const items = await fetchTerminalHistory(token, { projectId: validProject?.id, limit: 25 });
        if (items.length === 0) {
          pushSystemEntry(rawCmd, 'COMPLETED', 'ยังไม่มีประวัติคำสั่งใน Backend Audit Store สำหรับโปรเจกต์นี้', '', 0);
        } else {
          const lines = items.map((item) => {
            const cmd = typeof item.details?.command === 'string' ? item.details.command : '';
            const exit = item.details?.exitCode !== undefined && item.details?.exitCode !== null ? ` exit=${String(item.details.exitCode)}` : '';
            return `${item.createdAt} · ${item.eventType}${exit} · ${cmd || item.targetId}`;
          });
          pushSystemEntry(rawCmd, 'COMPLETED', lines.join('\n'), '', 0);
        }
      } catch (err) {
        const msg = err instanceof TerminalApiError ? `${err.code}: ${err.message}` : err instanceof Error ? err.message : 'HISTORY_UNAVAILABLE';
        pushSystemEntry(rawCmd, 'BLOCKED', '', `อ่านประวัติจาก Backend ไม่ได้ (${msg})`);
      }
      return true;
    }

    if (lower === 'diff' || lower === 'evidence') {
      if (!validProject) {
        pushSystemEntry(rawCmd, 'BLOCKED', '', 'ไม่มีโปรเจกต์ที่เลือกอยู่');
        return true;
      }
      const token = getAccessToken();
      try {
        const ev = await fetchTerminalEvidence(token, validProject.id, validFolder);
        const fileLines = ev.files.slice(0, 20).map((f) => `  ${f.sha256 ? f.sha256.slice(0, 12) + '…' : f.skippedReason ?? '—'}  ${f.path} (${f.sizeBytes} B)`);
        const out = [
          `Workspace: ${ev.cwd} · ไฟล์ที่ตรวจ: ${ev.files.length}${ev.truncated ? ' (ตัดตามเพดาน)' : ''}`,
          ...(fileLines.length > 0 ? ['SHA-256:', ...fileLines] : ['(ไม่พบไฟล์ในโฟลเดอร์นี้)']),
          '',
          ev.git.available
            ? `Git status: ${ev.git.statusShort.length} รายการเปลี่ยน${ev.git.diffRedacted ? ' (redacted secrets)' : ''}`
            : 'Git: ไม่พบ repository ภายใน Workspace นี้',
          ...(ev.git.statusShort.length > 0 ? ev.git.statusShort.slice(0, 20) : []),
          ...(ev.git.diff ? ['\n--- Unified Diff ---', ev.git.diff] : []),
        ];
        pushSystemEntry(rawCmd, 'COMPLETED', out.join('\n'), '', 0);
      } catch (err) {
        const msg = err instanceof TerminalApiError ? `${err.code}: ${err.message}` : err instanceof Error ? err.message : 'EVIDENCE_UNAVAILABLE';
        pushSystemEntry(rawCmd, 'BLOCKED', '', `ดึงหลักฐานไฟล์/Diff ไม่สำเร็จ (${msg})`);
      }
      return true;
    }

    if (lower.startsWith('agent ')) {
      const goal = rawCmd.slice(6).trim();
      if (!goal) {
        pushSystemEntry(rawCmd, 'BLOCKED', '', 'กรุณาระบุเป้าหมายหลังคำสั่ง agent เช่น agent สรุปไฟล์ในโปรเจกต์');
        return true;
      }
      if (!validProject) {
        pushSystemEntry(rawCmd, 'BLOCKED', '', 'ต้องเลือกโปรเจกต์ก่อนเรียก Agent Planner');
        return true;
      }
      const token = getAccessToken();
      if (!token) {
        pushSystemEntry(rawCmd, 'BLOCKED', '', 'ต้องเข้าสู่ระบบก่อนเรียก Backend Agent Planner');
        return true;
      }
      try {
        const plan = await planWorkflowGoal(token, { projectId: validProject.id, goal, input: {} });
        const planObj = typeof plan.plan === 'object' && plan.plan !== null ? (plan.plan as Record<string, unknown>) : plan;
        const rawSteps = Array.isArray(planObj.steps) ? planObj.steps : [];
        const steps = rawSteps.map((rawStep, idx) => {
          const s = typeof rawStep === 'object' && rawStep !== null ? (rawStep as Record<string, unknown>) : {};
          const title = typeof s.title === 'string' ? s.title : `Step ${idx + 1}`;
          const toolName = typeof s.toolName === 'string' ? s.toolName : '';
          const approvalRequired = s.approvalRequired === true || s.kind === 'approval';
          return `  ${idx + 1}. ${title}${toolName ? ` → ${toolName}` : ''}${approvalRequired ? ' [ต้อง Admin Approval]' : ''}`;
        });
        const tpl = typeof planObj.template === 'string' ? planObj.template : typeof plan.template === 'string' ? plan.template : 'custom';
        pushSystemEntry(
          rawCmd,
          'COMPLETED',
          [
            `Agent Plan (${tpl}) · approved=false · executionAllowed=false`,
            ...(steps.length > 0 ? steps : ['  (แผนงานสร้างแล้ว — เปิดหน้า Chat Agent เพื่อดูรายละเอียดและสั่งรัน)']),
          ].join('\n'),
          '',
          0,
        );
      } catch (err) {
        const msg = err instanceof WorkflowApiError ? err.message : err instanceof Error ? err.message : 'PLAN_FAILED';
        pushSystemEntry(rawCmd, 'BLOCKED', '', `Agent Planner ยังไม่พร้อมใช้งาน (${msg})`);
      }
      return true;
    }

    return false;
  };

  const handleCdCommandIfMatched = (raw: string): boolean => {
    const match = raw.match(/^cd(?:\s+(.*))?$/);
    if (!match || !validProject) return false;
    const targetArg = (match[1] ?? '').trim().replace(/^["']|["']$/g, '');
    const result = validateWorkspacePath(targetArg, validProject.id, validFolder);
    if (!result.allowed) {
      setExecutionState('BLOCKED');
      pushSystemEntry(raw, 'BLOCKED', '', result.error ?? 'ปฏิเสธการเข้าถึงนอก Workspace', null, 'high');
      return true;
    }
    onSelectWorkingDirectory(result.folder, null);
    pushSystemEntry(raw, 'COMPLETED', `Working Directory: ${result.normalizedPath}`, '', 0);
    return true;
  };

  const handleBackendSubmit = async (
    rawCmd: string,
    sanitized: string,
    redacted: boolean,
    assessment: ReturnType<typeof assessCommandRisk>
  ) => {
    if (!validProject) {
      setExecutionState('BLOCKED');
      pushSystemEntry(sanitized, 'BLOCKED', '', 'ไม่มีโปรเจกต์ที่เข้าถึงได้ จึงสร้าง Backend Session ไม่ได้', null, assessment.level, redacted);
      return;
    }
    if (!backendReady) {
      setExecutionState('BLOCKED');
      pushSystemEntry(
        sanitized,
        'BLOCKED',
        '',
        `BLOCKED: Backend gate ยังไม่พร้อม Execute${
          backendStatus && backendStatus.blockers.length > 0
            ? ` (${backendStatus.blockers.join(' · ')})`
            : ''
        }`,
        null,
        assessment.level,
        redacted,
      );
      return;
    }
    const token = getAccessToken();
    if (!token) {
      setExecutionState('BLOCKED');
      pushSystemEntry(sanitized, 'BLOCKED', '', 'ต้องเข้าสู่ระบบก่อนส่งคำสั่งไปยัง Backend Worker', null, assessment.level, redacted);
      return;
    }
    const relativeCwd = buildTerminalRelativeCwd(validProject.id, validFolder);
    if (!relativeCwd) {
      setExecutionState('BLOCKED');
      pushSystemEntry(sanitized, 'BLOCKED', '', `Project ID ${validProject.id} ใช้เป็น working directory ใต้ workspace root ไม่ได้`, null, assessment.level, redacted);
      return;
    }
    setSubmitBusy(true);
    try {
      const backendSessionId = await ensureBackendSession(token, validProject.id);
      const executionId = createExecutionId();
      const preflight = await preflightTerminalCommand(token, {
        sessionId: backendSessionId,
        executionId,
        workspaceProjectId: validProject.id,
        command: rawCmd,
        cwd: relativeCwd,
      });
      if (!preflight.executionAllowed) {
        setExecutionState('BLOCKED');
        pushSystemEntry(
          sanitized,
          'BLOCKED',
          '',
          `Preflight ตรวจรูปแบบแล้วแต่ยังไม่อนุญาต Execute: ${preflight.blockers.join(' · ') || 'ไม่ทราบสาเหตุ'}`,
          null,
          assessment.level,
          redacted,
          executionId,
        );
        return;
      }
      setPendingApproval({
        id: createId('appr'),
        executionId,
        sessionId: backendSessionId,
        command: rawCmd,
        sanitizedCommand: sanitized,
        containsSecret: redacted,
        cwd,
        runtime: 'backend',
        risk: assessment,
        decision: 'PENDING',
        requestedAt: new Date().toISOString(),
        workspaceProjectId: validProject.id,
        relativeCwd,
        commandSha256: preflight.commandSha256,
      });
      setExecutionState('BLOCKED');
      onNotify('Preflight ผ่านแล้ว รอ Admin Approval ก่อน Execute');
    } catch (error) {
      const code = error instanceof TerminalApiError ? error.code : 'TERMINAL_REQUEST_FAILED';
      const message = error instanceof Error ? error.message : code;
      setExecutionState('BLOCKED');
      pushSystemEntry(sanitized, 'BLOCKED', '', `ส่งคำขอไป Backend ไม่สำเร็จ (${code}): ${message}`, null, assessment.level, redacted);
    } finally {
      setSubmitBusy(false);
    }
  };

  const handleSubmit = async (event?: FormEvent) => {
    event?.preventDefault();
    const rawCmd = commandInput.trim();
    if (!rawCmd) return;
    if (pendingApproval || submitBusy || approvalBusy) {
      onNotify('มีคำสั่งกำลังรอ Approval หรือกำลังดำเนินการอยู่');
      return;
    }
    setHistoryCursor(-1);
    setCommandInput('');

    if (handleCdCommandIfMatched(rawCmd)) return;
    if (await runBuiltinCommand(rawCmd)) return;

    const { sanitized, redacted } = redactSecrets(rawCmd);
    const assessment = assessCommandRisk(rawCmd, permissionMode);
    if (redacted) {
      onNotify('ตรวจพบ Secret/Token ในคำสั่ง — ปิดบังค่าเป็น [REDACTED]');
    }
    if (assessment.blockedInReadOnly) {
      setExecutionState('BLOCKED');
      pushSystemEntry(
        sanitized,
        'BLOCKED',
        '',
        `ถูกบล็อกโดยนโยบาย ${getPermissionModeLabel(permissionMode)}: ${assessment.reasons.join(' · ')}`,
        null,
        assessment.level,
        redacted,
      );
      return;
    }
    await handleBackendSubmit(rawCmd, sanitized, redacted, assessment);
  };

  const handleApprovePending = async () => {
    if (!pendingApproval || approvalBusy) return;
    const item = pendingApproval;
    if (!item.commandSha256 || !item.workspaceProjectId || !item.relativeCwd) {
      setPendingApproval(null);
      return;
    }
    const token = getAccessToken();
    if (!token) {
      onNotify('ต้องเข้าสู่ระบบก่อนอนุมัติ');
      return;
    }
    setApprovalBusy(true);
    try {
      await decideTerminalApproval(token, {
        sessionId: item.sessionId,
        executionId: item.executionId,
        workspaceProjectId: item.workspaceProjectId,
        commandSha256: item.commandSha256,
        decision: 'APPROVED',
        reason: 'อนุมัติจาก Terminal UI หลังตรวจคำสั่งและ cwd',
      });
    } catch (error) {
      const code = error instanceof TerminalApiError ? error.code : 'APPROVAL_REQUEST_FAILED';
      const message = error instanceof Error ? error.message : code;
      if (code === 'SESSION_NOT_FOUND_OR_INACTIVE' || code === 'EXECUTION_ID_ALREADY_DECIDED') {
        if (code === 'SESSION_NOT_FOUND_OR_INACTIVE') backendSessionRef.current = null;
        setPendingApproval(null);
        setExecutionState('BLOCKED');
        pushSystemEntry(item.sanitizedCommand, 'BLOCKED', '', `บันทึก Approval ไม่สำเร็จ (${code}): ${message}`, null, item.risk.level, item.containsSecret, item.executionId);
      } else {
        onNotify(`อนุมัติไม่สำเร็จ (${code}): ${message}`);
      }
      setApprovalBusy(false);
      return;
    }

    setPendingApproval(null);
    const entryId = createId('log');
    const startedAt = new Date().toISOString();
    activeExecutionIdRef.current = item.executionId;
    const controller = new AbortController();
    abortControllerRef.current = controller;
    setExecutionState('QUEUED');

    pushEntryAndHistory({
      id: entryId,
      executionId: item.executionId,
      sessionId: item.sessionId,
      command: item.sanitizedCommand,
      wasRedacted: item.containsSecret,
      cwd: item.cwd,
      runtime: 'backend',
      riskLevel: item.risk.level,
      approvalDecision: 'APPROVED',
      executionState: 'QUEUED',
      stdout: '',
      stderr: '',
      exitCode: null,
      startedAt,
      endedAt: null,
      durationMs: null,
      timestamp: startedAt,
    });

    const patchEntry = (updater: (entry: TerminalEntry) => TerminalEntry) => {
      setEntries((prev) => prev.map((e) => (e.id === entryId ? updater(e) : e)));
    };

    let pendingStdout = '';
    let pendingStderr = '';
    let rafHandle: number | null = null;
    const flushPendingChunks = () => {
      if (rafHandle !== null) {
        window.cancelAnimationFrame(rafHandle);
        rafHandle = null;
      }
      if (!pendingStdout && !pendingStderr) return;
      const outChunk = pendingStdout;
      const errChunk = pendingStderr;
      pendingStdout = '';
      pendingStderr = '';
      patchEntry((e) => ({
        ...e,
        stdout: outChunk ? appendOutputBounded(e.stdout, outChunk) : e.stdout,
        stderr: errChunk ? appendOutputBounded(e.stderr, errChunk) : e.stderr,
      }));
    };
    const scheduleChunkFlush = () => {
      if (rafHandle !== null) return;
      rafHandle = window.requestAnimationFrame(() => {
        rafHandle = null;
        flushPendingChunks();
      });
    };

    try {
      const result = await executeTerminalCommandStream(
        token,
        {
          sessionId: item.sessionId,
          executionId: item.executionId,
          workspaceProjectId: item.workspaceProjectId,
          command: item.command,
          cwd: item.relativeCwd,
        },
        {
          onQueued: () => {
            setExecutionState('QUEUED');
            patchEntry((e) => ({ ...e, executionState: 'QUEUED' }));
          },
          onStarted: (info) => {
            setExecutionState('RUNNING');
            patchEntry((e) => ({ ...e, executionState: 'RUNNING', startedAt: info.startedAt }));
          },
          onChunk: (chunk) => {
            if (chunk.stream === 'stdout') pendingStdout += chunk.text;
            else pendingStderr += chunk.text;
            scheduleChunkFlush();
          },
        },
        { signal: controller.signal },
      );

      flushPendingChunks();
      const finalState: TerminalExecutionState =
        result.status === 'COMPLETED'
          ? 'COMPLETED'
          : result.status === 'STOPPED' || result.status === 'CANCELLED'
            ? 'STOPPED'
            : 'FAILED';
      const notes = [
        result.status !== 'COMPLETED' ? `Worker status: ${result.status}` : null,
        result.reason ? `Reason: ${result.reason}` : null,
        result.signal ? `Signal: ${result.signal}` : null,
        result.truncated ? 'Output ถูกตัดตามเพดานขนาด' : null,
      ]
        .filter(Boolean)
        .join(' · ');

      setExecutionState(finalState);
      patchEntry((e) => ({
        ...e,
        executionState: finalState,
        stdout: appendOutputBounded('', result.stdout),
        stderr: appendOutputBounded('', [result.stderr, notes].filter(Boolean).join('\n')),
        exitCode: result.exitCode,
        endedAt: new Date().toISOString(),
        durationMs: result.durationMs,
      }));
      setCommandHistory((prev) =>
        prev.map((h) => (h.timestamp === startedAt ? { ...h, executionState: finalState } : h))
      );
      onRecordActivity(
        'Execute คำสั่งผ่าน Backend Worker',
        `${item.sanitizedCommand} (${item.cwd}) · ${result.status}`,
        'tool',
        item.workspaceProjectId,
      );
    } catch (error) {
      flushPendingChunks();
      const code = error instanceof TerminalApiError ? error.code : 'EXECUTION_STREAM_FAILED';
      const message = error instanceof Error ? error.message : code;
      const finalState: TerminalExecutionState =
        code === 'APPROVAL_NOT_GRANTED' ? 'BLOCKED' : 'FAILED';
      setExecutionState(finalState);
      patchEntry((e) => ({
        ...e,
        executionState: finalState,
        stderr: appendOutputBounded(e.stderr, `${e.stderr ? '\n' : ''}การดำเนินการไม่สมบูรณ์ (${code}): ${message}`),
        endedAt: new Date().toISOString(),
      }));
      setCommandHistory((prev) =>
        prev.map((h) => (h.timestamp === startedAt ? { ...h, executionState: finalState } : h))
      );
    } finally {
      flushPendingChunks();
      activeExecutionIdRef.current = null;
      abortControllerRef.current = null;
      setStopping(false);
      setApprovalBusy(false);
    }
  };

  const handleRejectPending = async () => {
    if (!pendingApproval || approvalBusy) return;
    const item = pendingApproval;
    if (item.commandSha256 && item.workspaceProjectId) {
      const token = getAccessToken();
      setApprovalBusy(true);
      let note = 'ปฏิเสธคำสั่งฝั่ง UI แล้ว ไม่มีการ Execute';
      if (token) {
        try {
          await decideTerminalApproval(token, {
            sessionId: item.sessionId,
            executionId: item.executionId,
            workspaceProjectId: item.workspaceProjectId,
            commandSha256: item.commandSha256,
            decision: 'REJECTED',
            reason: 'ปฏิเสธจาก Terminal UI',
          });
          note = 'ปฏิเสธคำสั่งและบันทึกคำตัดสินลง Backend แล้ว ไม่มีการ Execute';
        } catch (error) {
          const code = error instanceof TerminalApiError ? error.code : 'APPROVAL_REQUEST_FAILED';
          note = `ปฏิเสธคำสั่งแล้ว แต่บันทึกคำตัดสินลง Backend ไม่สำเร็จ (${code})`;
        }
      }
      setPendingApproval(null);
      setExecutionState('BLOCKED');
      pushSystemEntry(item.sanitizedCommand, 'BLOCKED', '', note, null, item.risk.level, item.containsSecret, item.executionId);
      setApprovalBusy(false);
      return;
    }
    setPendingApproval(null);
    setExecutionState('BLOCKED');
  };

  const handleStop = async () => {
    if (pendingApproval) {
      await handleRejectPending();
      return;
    }
    const execId = activeExecutionIdRef.current;
    const token = getAccessToken();
    if (!execId || !token || stopping) return;
    setStopping(true);
    setExecutionState('STOPPING');
    try {
      const res = await stopTerminalExecution(token, execId);
      if (res.confirmed) {
        setExecutionState('STOPPED');
        onNotify(res.message);
      } else {
        setExecutionState('STOPPING');
        onNotify(res.message);
      }
    } catch (error) {
      const msg = error instanceof Error ? error.message : 'STOP_FAILED';
      onNotify(`ส่งสัญญาณหยุดไม่สำเร็จ: ${msg}`);
      abortControllerRef.current?.abort();
    } finally {
      setStopping(false);
    }
  };

  const handleInputKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowUp' && commandHistory.length > 0) {
      event.preventDefault();
      const next = historyCursor === -1 ? commandHistory.length - 1 : Math.max(0, historyCursor - 1);
      setHistoryCursor(next);
      setCommandInput(commandHistory[next]?.command ?? '');
    } else if (event.key === 'ArrowDown' && historyCursor !== -1) {
      event.preventDefault();
      const next = historyCursor + 1;
      setHistoryCursor(next >= commandHistory.length ? -1 : next);
      setCommandInput(next >= commandHistory.length ? '' : commandHistory[next]?.command ?? '');
    }
  };

  const renderExplorerPane = () => (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-[rgba(148,163,214,0.12)] space-y-2">
        <span className="text-xs font-semibold text-[#cbd5e1] block">Workspace</span>
        {validProject && (
          <select
            value={validProject.id}
            onChange={(e) => onSelectProject(e.target.value)}
            aria-label="เลือกโปรเจกต์"
            className="w-full h-9 px-2.5 rounded-lg bg-[#070b16] border border-[rgba(148,163,214,0.18)] text-xs text-[#eef2ff] focus:border-[#7c5cff] focus:outline-none"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        )}
        <p className="text-[11px] text-[#818cf8] break-all" style={{ fontFamily: 'var(--font-mono)' }}>
          {cwd}
        </p>
      </div>
      <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
        {validProject && (
          <button
            type="button"
            onClick={() => onSelectWorkingDirectory(null, null)}
            className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-left cursor-pointer ${
              validFolder === null ? 'bg-[#7c5cff]/18 text-white' : 'text-[#9aa7b8] hover:bg-[#131a33]'
            }`}
          >
            <Folder className="w-3.5 h-3.5 shrink-0 text-[#818cf8]" />
            <span>/ (Root)</span>
          </button>
        )}
        {FOLDERS.map((folder) => {
          const folderFiles = projectFiles.filter((f) => f.folder === folder);
          return (
            <div key={folder} className="space-y-0.5">
              <button
                type="button"
                onClick={() => {
                  onSelectWorkingDirectory(folder, null);
                  setMobilePane('console');
                }}
                className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-lg text-xs text-left cursor-pointer ${
                  validFolder === folder ? 'bg-[#7c5cff]/18 text-white' : 'text-[#9aa7b8] hover:bg-[#131a33]'
                }`}
              >
                <Folder className="w-3.5 h-3.5 shrink-0 text-[#818cf8]" />
                <span className="truncate">{getFolderLabel(folder)}</span>
                <span className="ml-auto text-[11px] text-[#6f7c9e] tabular-nums">{folderFiles.length}</span>
              </button>
              {folderFiles.map((file) => (
                <button
                  key={file.id}
                  type="button"
                  onClick={() => onSelectWorkingDirectory(folder, file.id)}
                  className={`w-full flex items-center gap-2 pl-6 pr-2 py-1.5 rounded text-xs text-left cursor-pointer ${
                    selectedFileId === file.id ? 'bg-[#7c5cff]/12 text-white' : 'text-[#8796a9] hover:bg-[#131a33]'
                  }`}
                >
                  <FileText className="w-3 h-3 shrink-0 text-[#6f7c9e]" />
                  <span className="truncate">{file.name}</span>
                </button>
              ))}
            </div>
          );
        })}
      </div>
      {validProject && selectedFileId && (
        <div className="p-2.5 border-t border-[rgba(148,163,214,0.12)]">
          <button
            type="button"
            onClick={() => onOpenFileInWorkspace(validProject.id, selectedFileId)}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-[#161e38] hover:bg-[#1e2747] text-xs font-medium text-white cursor-pointer"
          >
            <span>เปิดไฟล์ใน Workspace</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-[#a78bfa]" />
          </button>
        </div>
      )}
    </div>
  );

  const renderHistoryPane = () => (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-[rgba(148,163,214,0.12)] flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#cbd5e1]">
          <History className="w-3.5 h-3.5 text-[#818cf8]" />
          ประวัติคำสั่ง
        </span>
        {commandHistory.length > 0 && (
          <button
            type="button"
            onClick={() => setConfirmClearHistory(true)}
            className="text-[11px] text-[#8f9bc2] hover:text-[#f87171] inline-flex items-center gap-1 cursor-pointer"
          >
            <Trash2 className="w-3 h-3" />
            <span>ล้าง</span>
          </button>
        )}
      </div>
      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {commandHistory.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-[#6f7c9e]">ยังไม่มีประวัติคำสั่ง</p>
        ) : (
          [...commandHistory].reverse().map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setCommandInput(item.command);
                setMobilePane('console');
                window.setTimeout(() => commandInputRef.current?.focus(), 0);
              }}
              className="w-full text-left p-2.5 rounded-lg hover:bg-[#131a33] space-y-1 cursor-pointer"
            >
              <p className="text-xs text-[#eef2ff] break-all" style={{ fontFamily: 'var(--font-mono)' }}>
                {item.command}
              </p>
              <p className="text-[11px] text-[#6f7c9e]">
                <span className={getRiskTone(item.riskLevel)}>{getRiskLabel(item.riskLevel)}</span>
                {' · '}
                {item.executionState}
              </p>
            </button>
          ))
        )}
      </div>
    </div>
  );

  return (
    <div className={`flex flex-col ${compact ? 'h-full min-h-[420px]' : 'h-[calc(100dvh-3.5rem)] min-h-0'}`}>
      {/* Minimal Status Bar */}
      <div className="px-3 sm:px-5 py-2.5 bg-[#0b1021] border-b border-[rgba(148,163,214,0.12)] flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2.5 min-w-0">
          <TerminalSquare className="w-4 h-4 text-[#a78bfa] shrink-0" />
          <span className="text-xs font-semibold text-white">Terminal</span>
          <span
            className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${
              runtimeDisplayState === 'CONNECTED'
                ? 'bg-[#22c55e]/15 border-[#22c55e]/35 text-[#4ade80]'
                : 'bg-[#f87171]/12 border-[#f87171]/35 text-[#fca5a5]'
            }`}
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {runtimeDisplayState}
          </span>
          <span
            className={`hidden sm:inline text-[11px] ${getExecutionStateTone(executionState)}`}
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            · {executionState}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <select
            value={permissionMode}
            onChange={(e) => setPermissionMode(e.target.value as PermissionMode)}
            aria-label="โหมดสิทธิ์"
            className="h-8 px-2 rounded-lg bg-[#070b16] border border-[rgba(148,163,214,0.18)] text-[11px] text-[#cbd5e1] focus:border-[#7c5cff] focus:outline-none"
          >
            <option value="ask-risky">ขออนุมัติคำสั่งเสี่ยง</option>
            <option value="ask-all">ขออนุมัติทุกคำสั่ง</option>
            <option value="read-only">อ่านอย่างเดียว</option>
          </select>

          <button
            type="button"
            onClick={() => setTechDetailsOpen((prev) => !prev)}
            className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg bg-[#070b16] border border-[rgba(148,163,214,0.18)] text-[11px] text-[#cbd5e1] hover:text-white cursor-pointer"
          >
            <span>รายละเอียด</span>
            {techDetailsOpen ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
          </button>

          {!compact && (
            <div className="hidden lg:flex items-center gap-1">
              <button
                type="button"
                onClick={() => setExplorerOpen((prev) => !prev)}
                className={`h-8 px-2 rounded-lg border text-[11px] inline-flex items-center gap-1 cursor-pointer ${
                  explorerOpen ? 'bg-[#7c5cff]/18 border-[#7c5cff]/40 text-white' : 'bg-[#070b16] border-[rgba(148,163,214,0.16)] text-[#8f9bc2]'
                }`}
                title="File Explorer (Ctrl+B)"
              >
                <PanelLeft className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setHistoryOpen((prev) => !prev)}
                className={`h-8 px-2 rounded-lg border text-[11px] inline-flex items-center gap-1 cursor-pointer ${
                  historyOpen ? 'bg-[#7c5cff]/18 border-[#7c5cff]/40 text-white' : 'bg-[#070b16] border-[rgba(148,163,214,0.16)] text-[#8f9bc2]'
                }`}
                title="History"
              >
                <PanelRight className="w-3.5 h-3.5" />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Expandable Technical Details Drawer */}
      {techDetailsOpen && (
        <div className="px-4 py-2.5 bg-[#080c19] border-b border-[rgba(148,163,214,0.12)] text-[11px] text-[#9aa7b8] space-y-1 shrink-0" style={{ fontFamily: 'var(--font-mono)' }}>
          {backendStatus ? (
            <>
              <p>
                Auth: {backendStatus.authentication} · Persistence: {String(backendStatus.persistence.connected)} · Worker: {backendStatus.worker} · Isolation: {String(backendStatus.capabilities.processIsolation)} · Limits: {String(backendStatus.resourceLimitsEnforced)}
              </p>
              <p>
                Stream: {String(backendStatus.capabilities.stdoutStreaming)} · Stop/Cancel: {String(backendStatus.capabilities.cancellation)} · Approved: {String(backendStatus.approved)} · Allowed: {String(backendStatus.executionAllowed)}
              </p>
              {backendStatus.blockers.length > 0 && (
                <p className="text-[#fca5a5] break-words">Blockers: {backendStatus.blockers.join(' · ')}</p>
              )}
              <p className="text-[#6f7c9e]">
                Default Limits: Timeout {DEFAULT_RESOURCE_LIMITS.timeoutMs / 1000}s · RAM {DEFAULT_RESOURCE_LIMITS.maxMemoryMb} MB · Disk {DEFAULT_RESOURCE_LIMITS.maxDiskMb} MB · Session {backendSessionRef.current ? sessionId : 'สร้างเมื่อส่งคำสั่งแรก'}
              </p>
            </>
          ) : (
            <p className="text-[#fca5a5]">{backendStatusError ?? 'กำลังตรวจสถานะ Backend…'}</p>
          )}
        </div>
      )}

      {/* Mobile Tabs */}
      {!compact && (
        <div className="flex lg:hidden items-center gap-1 p-1.5 bg-[#0b1021] border-b border-[rgba(148,163,214,0.12)] shrink-0">
          {(['console', 'files', 'history'] as const).map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setMobilePane(tab)}
              className={`flex-1 py-1.5 rounded-lg text-xs font-medium cursor-pointer ${
                mobilePane === tab ? 'bg-[#7c5cff]/25 text-white' : 'text-[#8f9bc2]'
              }`}
            >
              {tab === 'console' ? 'Console' : tab === 'files' ? 'Files' : 'History'}
            </button>
          ))}
        </div>
      )}

      <div className="flex-1 flex min-h-0 overflow-hidden">
        {!compact && (
          <div
            className={`bg-[#0b1021] border-r border-[rgba(148,163,214,0.12)] shrink-0 overflow-hidden ${
              mobilePane === 'files' ? 'block w-full' : 'hidden'
            } ${explorerOpen ? 'lg:block lg:w-[230px]' : 'lg:hidden'}`}
          >
            {renderExplorerPane()}
          </div>
        )}

        <main
          className={`flex-1 min-w-0 bg-[#070a14] flex-col overflow-hidden ${
            mobilePane === 'console' || compact ? 'flex' : 'hidden lg:flex'
          }`}
        >
          {/* Console Output */}
          <div className="flex-1 min-h-0 overflow-y-auto p-3 sm:p-4 space-y-3">
            {isCwdMissing && (
              <div className="rounded-xl bg-[#231515] border border-[#f87171]/35 p-3 flex items-center justify-between gap-2 text-xs text-[#fca5a5]">
                <span className="inline-flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  Working Directory เดิมไม่พบแล้ว
                </span>
                {validProject && (
                  <button
                    type="button"
                    onClick={() => onSelectWorkingDirectory(null, null)}
                    className="px-2.5 py-1 rounded bg-[#070b16] border border-[#f87171]/35 text-white cursor-pointer"
                  >
                    กลับ Root
                  </button>
                )}
              </div>
            )}

            {/* Honest BLOCKED notice — never hidden */}
            {!backendReady && (
              <div className="rounded-xl bg-[#16121f] border border-[#f87171]/35 px-3.5 py-2.5 flex items-start gap-2.5 text-xs">
                <ShieldAlert className="w-4 h-4 text-[#f87171] shrink-0 mt-0.5" />
                <div className="min-w-0 flex-1 space-y-1">
                  <p className="font-semibold text-[#fca5a5]">
                    BLOCKED — ปิดการ Execute คำสั่ง Worker (Fail-closed)
                  </p>
                  <p className="text-[#a1abc7] leading-relaxed">
                    {backendStatus && backendStatus.blockers.length > 0
                      ? `สาเหตุจริง: ${backendStatus.blockers.join(' · ')}`
                      : backendStatusError ?? 'กำลังตรวจสถานะ Backend…'}
                  </p>
                </div>
              </div>
            )}

            {entries.length === 0 ? (
              <div className="py-10 text-center space-y-2">
                <p className="text-sm text-[#cbd5e1]">พร้อมรับคำสั่ง</p>
                <p className="text-xs text-[#7884a8]">
                  ลองพิมพ์{' '}
                  <code className="text-[#a78bfa]">status</code> ·{' '}
                  <code className="text-[#a78bfa]">help</code> ·{' '}
                  <code className="text-[#a78bfa]">tools</code> ·{' '}
                  <code className="text-[#a78bfa]">diff</code> ·{' '}
                  <code className="text-[#a78bfa]">cd documents</code>
                </p>
              </div>
            ) : (
              entries.map((entry) => <ConsoleEntryCard key={entry.id} entry={entry} />)
            )}
            <div ref={consoleEndRef} />
          </div>

          {pendingApproval && (
            <ApprovalGateCard
              approval={pendingApproval}
              busy={approvalBusy || submitBusy}
              onApprove={handleApprovePending}
              onReject={handleRejectPending}
            />
          )}

          {/* Minimal Command Input */}
          <form
            onSubmit={handleSubmit}
            className="p-2.5 sm:p-3.5 border-t border-[rgba(148,163,214,0.12)] bg-[#0b1021] shrink-0 space-y-1.5"
          >
            <div className="flex items-center justify-between text-[11px] text-[#7884a8]">
              <span className="truncate" style={{ fontFamily: 'var(--font-mono)' }}>{cwd}</span>
              {entries.length > 0 && (
                <button
                  type="button"
                  onClick={() => setEntries([])}
                  className="inline-flex items-center gap-1 hover:text-white cursor-pointer"
                >
                  <Eraser className="w-3 h-3" />
                  <span>ล้าง</span>
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <div className="relative flex-1 min-w-0">
                <span
                  aria-hidden="true"
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-xs text-[#818cf8]"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  $
                </span>
                <input
                  ref={commandInputRef}
                  type="text"
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  onKeyDown={handleInputKeyDown}
                  placeholder="พิมพ์คำสั่ง, status, diff, tools หรือ agent <เป้าหมาย>..."
                  aria-label="ช่องป้อนคำสั่ง Terminal"
                  className="w-full h-10 pl-7 pr-3 rounded-xl bg-[#070b16] border border-[rgba(148,163,214,0.2)] text-xs sm:text-sm text-white placeholder:text-[#5d6a8c] focus:border-[#7c5cff] focus:outline-none"
                  style={{ fontFamily: 'var(--font-mono)' }}
                />
              </div>
              <button
                type="submit"
                disabled={!commandInput.trim() || submitBusy || approvalBusy || pendingApproval !== null}
                className="h-10 px-3.5 rounded-xl bg-[#7c5cff] hover:bg-[#6d4aff] disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer shrink-0"
              >
                <Play className="w-3.5 h-3.5" />
                <span>ส่ง</span>
              </button>
              {canStop && (
                <button
                  type="button"
                  onClick={handleStop}
                  disabled={stopping}
                  className="h-10 px-3 rounded-xl bg-[#ef4444]/18 border border-[#f87171]/50 text-[#fca5a5] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer shrink-0"
                >
                  <Square className="w-3.5 h-3.5" />
                  <span>{stopping ? 'กำลังหยุด' : 'หยุด'}</span>
                </button>
              )}
            </div>
          </form>
        </main>

        {!compact && (
          <aside
            className={`bg-[#0b1021] border-l border-[rgba(148,163,214,0.12)] shrink-0 overflow-hidden ${
              mobilePane === 'history' ? 'block w-full' : 'hidden'
            } ${historyOpen ? 'lg:block lg:w-[250px]' : 'lg:hidden'}`}
          >
            {renderHistoryPane()}
          </aside>
        )}
      </div>

      <ConfirmDialog
        open={confirmClearHistory}
        title="ล้างประวัติคำสั่งในหน้าจอนี้?"
        description="ประวัติใน Backend Audit Store จะยังคงถูกเก็บไว้ตามเดิม"
        confirmLabel="ล้าง"
        destructive
        onConfirm={() => {
          setCommandHistory([]);
          setHistoryCursor(-1);
          setConfirmClearHistory(false);
        }}
        onCancel={() => setConfirmClearHistory(false)}
      />
    </div>
  );
}
