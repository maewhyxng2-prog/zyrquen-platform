import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  Eraser,
  FileText,
  Folder,
  History,
  PanelLeft,
  PanelRight,
  Play,
  Search,
  ShieldCheck,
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
  TERMINAL_RUNTIMES,
  fetchBackendTerminalStatus,
  type BackendTerminalStatus,
} from '../services/terminalRuntime';
import {
  buildTerminalRelativeCwd,
  createExecutionId,
  createTerminalSession,
  decideTerminalApproval,
  executeTerminalCommand,
  preflightTerminalCommand,
  TerminalApiError,
} from '../services/terminalApi';
import type {
  CommandHistoryItem,
  FileFolder,
  PendingCommandApproval,
  PermissionMode,
  Project,
  RuntimeTarget,
  TerminalEntry,
  TerminalExecutionState,
  TerminalUIState,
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
}

const FOLDERS: FileFolder[] = ['documents', 'datasets', 'templates', 'notes'];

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
}: TerminalViewProps) {
  const activeProject = projects.find((p) => p.id === activeProjectId) ?? null;
  const fallbackProject = projects[0] ?? null;
  const isCwdMissing = Boolean(activeProjectId && !activeProject);

  const validProject = activeProject ?? fallbackProject;
  const validFolder =
    activeFolder && FOLDERS.includes(activeFolder) ? activeFolder : null;
  const isFolderInvalid = Boolean(activeFolder && !FOLDERS.includes(activeFolder));

  const projectFiles = useMemo(
    () => (validProject ? files.filter((f) => f.projectId === validProject.id) : []),
    [files, validProject]
  );

  const cwd = useMemo(() => {
    if (!validProject) return '(ไม่มีโปรเจกต์ที่เข้าถึงได้)';
    const base = `/projects/${validProject.id}`;
    return validFolder ? `${base}/${validFolder}` : base;
  }, [validProject, validFolder]);

  const [runtimeTarget, setRuntimeTarget] = useState<RuntimeTarget>('backend');
  const [sessionId, setSessionId] = useState<string>(() => createId('sess-backend'));
  const backendSessionRef = useRef<{ id: string; projectId: string } | null>(null);
  const [submitBusy, setSubmitBusy] = useState(false);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [permissionMode, setPermissionMode] = useState<PermissionMode>('ask-risky');

  // Strict 3-way status separation
  const [inputFocused, setInputFocused] = useState(false);
  const [entries, setEntries] = useState<TerminalEntry[]>([]);
  const [commandInput, setCommandInput] = useState('');
  const [commandHistory, setCommandHistory] = useState<CommandHistoryItem[]>([]);
  const [historyCursor, setHistoryCursor] = useState<number>(-1);
  const [historySearch, setHistorySearch] = useState('');
  const [confirmClearHistory, setConfirmClearHistory] = useState(false);

  // Directory navigation input (strictly workspace cwd sync, not fake shell)
  const [cwdError, setCwdError] = useState('');

  const [pendingApproval, setPendingApproval] =
    useState<PendingCommandApproval | null>(null);
  const [executionState, setExecutionState] =
    useState<TerminalExecutionState>('NOT CONNECTED');
  const abortControllerRef = useRef<AbortController | null>(null);
  const consoleEndRef = useRef<HTMLDivElement | null>(null);
  const historySearchRef = useRef<HTMLInputElement | null>(null);
  const commandInputRef = useRef<HTMLInputElement | null>(null);

  const [explorerOpen, setExplorerOpen] = useState(true);
  const [historyOpen, setHistoryOpen] = useState(true);
  const [mobilePane, setMobilePane] = useState<'console' | 'files' | 'history'>('console');

  // Resizable Output Console / Input split height on Desktop
  const [inputAreaHeight, setInputAreaHeight] = useState(118);
  const resizingRef = useRef(false);
  const resizeStartYRef = useRef(0);
  const resizeStartHeightRef = useRef(118);

  const activeRuntime = TERMINAL_RUNTIMES[runtimeTarget];
  const runtimeState = activeRuntime.getConnectionState();
  const runtimeHostInfo = activeRuntime.getHostInfo();
  const [backendStatus, setBackendStatus] = useState<BackendTerminalStatus | null>(null);
  const [backendStatusError, setBackendStatusError] = useState<string | null>(null);
  const backendReady =
    backendStatus?.executionAllowed === true &&
    backendStatus.worker === 'READY' &&
    backendStatus.resourceLimitsEnforced === true &&
    backendStatus.persistence.connected === true &&
    backendStatus.capabilities.processIsolation === true;
  const isExecuteEnabled =
    runtimeTarget === 'backend'
      ? backendReady
      : runtimeState === 'CONNECTED' && backendReady;
  const runtimeDisplayState =
    runtimeTarget === 'backend'
      ? backendReady
        ? 'CONNECTED'
        : 'NOT_CONNECTED'
      : runtimeState;

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    let controller: AbortController | null = null;

    const refresh = () => {
      if (inFlight || document.hidden) return;
      inFlight = true;
      const current = new AbortController();
      controller = current;
      let timedOut = false;
      const timeout = window.setTimeout(() => {
        timedOut = true;
        current.abort();
      }, 5000);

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
              timedOut
                ? 'BACKEND_STATUS_TIMEOUT'
                : error instanceof Error
                  ? error.message
                  : 'BACKEND_STATUS_UNAVAILABLE'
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
    const timer = window.setInterval(refresh, 10000);
    const onVisibilityChange = () => {
      if (!document.hidden) refresh();
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('focus', onVisibilityChange);
    window.addEventListener('online', onVisibilityChange);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('focus', onVisibilityChange);
      window.removeEventListener('online', onVisibilityChange);
      controller?.abort();
    };
  }, []);

  const uiState: TerminalUIState = pendingApproval
    ? 'AWAITING_DECISION'
    : inputFocused
      ? 'INPUT_FOCUSED'
      : mobilePane === 'history'
        ? 'REVIEWING_HISTORY'
        : 'READY';

  const latestExitCode = useMemo(() => {
    const last = entries[entries.length - 1];
    return last ? last.exitCode : null;
  }, [entries]);

  const canStop =
    pendingApproval !== null ||
    executionState === 'QUEUED' ||
    executionState === 'RUNNING';

  useEffect(() => {
    consoleEndRef.current?.scrollIntoView({ behavior: 'auto' });
  }, [entries.length, pendingApproval]);

  // Reset session ID cleanly when changing Runtime Target
  const handleSwitchRuntime = (target: RuntimeTarget) => {
    if (target === runtimeTarget) return;
    setRuntimeTarget(target);
    setSessionId(
      target === 'backend' && backendSessionRef.current
        ? backendSessionRef.current.id
        : createId(
            target === 'backend'
              ? 'sess-backend'
              : target === 'local'
                ? 'sess-local'
                : 'sess-cloud'
          )
    );
    setPendingApproval(null);
    setExecutionState('NOT CONNECTED');
    onNotify(
      target === 'backend'
        ? `สลับเป็น Backend Worker (${backendReady ? 'READY' : 'NOT READY'})`
        : `สลับเป็น ${TERMINAL_RUNTIMES[target].displayName} (NOT CONNECTED)`
    );
  };

  // Keyboard shortcuts (Ctrl+L clear console, Ctrl+K search history, Ctrl+B toggle explorer)
  useEffect(() => {
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey)) return;
      const key = event.key.toLowerCase();
      if (key === 'l') {
        event.preventDefault();
        setEntries([]);
        onNotify('ล้างมุมมอง Output Console แล้ว (ประวัติคำสั่งยังคงอยู่)');
      } else if (key === 'k') {
        event.preventDefault();
        setHistoryOpen(true);
        setMobilePane('history');
        window.setTimeout(() => historySearchRef.current?.focus(), 0);
      } else if (key === 'b') {
        event.preventDefault();
        setExplorerOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [onNotify]);

  // Resizable Output Console drag handlers
  const handleResizePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    resizingRef.current = true;
    resizeStartYRef.current = event.clientY;
    resizeStartHeightRef.current = inputAreaHeight;
    event.currentTarget.setPointerCapture(event.pointerId);
  };

  const handleResizePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!resizingRef.current) return;
    const delta = resizeStartYRef.current - event.clientY;
    const nextHeight = Math.min(260, Math.max(96, resizeStartHeightRef.current + delta));
    setInputAreaHeight(nextHeight);
  };

  const handleResizePointerUp = () => {
    resizingRef.current = false;
  };

  const filteredHistory = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    const reversed = [...commandHistory].reverse();
    if (!q) return reversed;
    return reversed.filter(
      (item) =>
        item.command.toLowerCase().includes(q) ||
        item.cwd.toLowerCase().includes(q)
    );
  }, [commandHistory, historySearch]);

  const selectedFile = useMemo(
    () => projectFiles.find((f) => f.id === selectedFileId) ?? null,
    [projectFiles, selectedFileId]
  );

  const pushEntryAndHistory = (entry: TerminalEntry) => {
    setEntries((prev) => [...prev, entry]);
    setCommandHistory((prev) => [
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
    ]);
  };

  const handleCdCommandIfMatched = (raw: string): boolean => {
    const match = raw.match(/^cd(?:\s+(.*))?$/);
    if (!match || !validProject) return false;
    const targetArg = (match[1] ?? '').trim().replace(/^["']|["']$/g, '');
    const result = validateWorkspacePath(targetArg, validProject.id, validFolder);
    if (!result.allowed) {
      setCwdError(result.error ?? 'เส้นทางไม่ได้รับอนุญาต');
      setExecutionState('BLOCKED');
      pushEntryAndHistory({
        id: createId('log'),
        executionId: createId('exec'),
        sessionId,
        command: raw,
        wasRedacted: false,
        cwd,
        runtime: runtimeTarget,
        riskLevel: 'high',
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stdout: '',
        stderr: result.error ?? 'ปฏิเสธการเข้าถึงนอก Workspace',
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
        timestamp: new Date().toISOString(),
      });
      return true;
    }

    setCwdError('');
    onSelectWorkingDirectory(result.folder, null);
    onNotify(`อัปเดต Working Directory และ File Explorer เป็น ${result.normalizedPath}`);
    return true;
  };

  const pushBackendEntry = (entry: Omit<TerminalEntry, 'id' | 'timestamp'>) =>
    pushEntryAndHistory({
      id: createId('log'),
      timestamp: new Date().toISOString(),
      ...entry,
    });

  const ensureBackendSession = async (token: string, projectId: string): Promise<string> => {
    const cached = backendSessionRef.current;
    if (cached && cached.projectId === projectId) return cached.id;
    const session = await createTerminalSession(token, projectId);
    backendSessionRef.current = { id: session.id, projectId };
    setSessionId(session.id);
    return session.id;
  };

  const handleBackendSubmit = async (
    rawCmd: string,
    sanitized: string,
    redacted: boolean,
    assessment: ReturnType<typeof assessCommandRisk>
  ) => {
    const base = {
      command: sanitized,
      wasRedacted: redacted,
      cwd,
      runtime: 'backend' as const,
      riskLevel: assessment.level,
      stdout: '',
      exitCode: null,
      startedAt: null,
      endedAt: null,
      durationMs: null,
    };
    if (!validProject) {
      setExecutionState('BLOCKED');
      pushBackendEntry({
        ...base,
        executionId: createId('exec'),
        sessionId,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stderr: 'ไม่มีโปรเจกต์ที่เข้าถึงได้ จึงสร้าง Backend Session ไม่ได้',
      });
      return;
    }
    if (!backendReady) {
      setExecutionState('NOT CONNECTED');
      pushBackendEntry({
        ...base,
        executionId: createId('exec'),
        sessionId,
        approvalDecision: 'NOT_REQUIRED',
        executionState: 'NOT CONNECTED',
        stderr: `NOT CONNECTED: Backend gate ยังไม่ผ่านครบ${
          backendStatus && backendStatus.blockers.length > 0
            ? ` (${backendStatus.blockers.join(' · ')})`
            : ''
        } จึงไม่ส่งคำสั่งไป Execute`,
      });
      return;
    }
    const token = getAccessToken();
    if (!token) {
      setExecutionState('BLOCKED');
      pushBackendEntry({
        ...base,
        executionId: createId('exec'),
        sessionId,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stderr: 'ต้องเข้าสู่ระบบก่อนใช้ Backend Terminal',
      });
      return;
    }
    const relativeCwd = buildTerminalRelativeCwd(validProject.id, validFolder);
    if (!relativeCwd) {
      setExecutionState('BLOCKED');
      pushBackendEntry({
        ...base,
        executionId: createId('exec'),
        sessionId,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stderr: `Project ID ${validProject.id} ใช้เป็น working directory ใต้ workspace root ไม่ได้`,
      });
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
        pushBackendEntry({
          ...base,
          executionId,
          sessionId: backendSessionId,
          approvalDecision: 'REJECTED',
          executionState: 'BLOCKED',
          stderr: `Preflight ตรวจรูปแบบแล้วแต่ Backend ยังไม่อนุญาต Execute: ${
            preflight.blockers.join(' · ') || 'ไม่ทราบ blocker'
          }`,
        });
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
      onNotify('Preflight ผ่านแล้ว รอ Admin Approval รายคำสั่งก่อน Execute');
    } catch (error) {
      const code = error instanceof TerminalApiError ? error.code : 'TERMINAL_REQUEST_FAILED';
      const message = error instanceof Error ? error.message : code;
      setExecutionState('BLOCKED');
      pushBackendEntry({
        ...base,
        executionId: createId('exec'),
        sessionId: backendSessionRef.current?.id ?? sessionId,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stderr: `ส่งคำขอไป Backend ไม่สำเร็จ (${code}): ${message}`,
      });
    } finally {
      setSubmitBusy(false);
    }
  };

  const handleInspectOrSubmit = async (event?: FormEvent) => {
    event?.preventDefault();
    const rawCmd = commandInput.trim();
    if (!rawCmd) return;
    if (pendingApproval || submitBusy || approvalBusy) {
      onNotify('มีคำสั่งกำลังรอ Approval หรือกำลังดำเนินการอยู่ จัดการรายการนั้นก่อน');
      return;
    }

    setHistoryCursor(-1);
    setCommandInput('');

    // Workspace-scoped directory navigation (syncs bidirectionally with File Explorer, never runs eval/shell)
    if (handleCdCommandIfMatched(rawCmd)) {
      return;
    }

    const { sanitized, redacted } = redactSecrets(rawCmd);
    const assessment = assessCommandRisk(rawCmd, permissionMode);
    const execId = createId('exec');
    const now = new Date().toISOString();

    if (redacted) {
      onNotify('ตรวจพบ Secret/Token ในคำสั่ง — ปิดบังค่าเป็น [REDACTED] ก่อนบันทึกลงประวัติ');
    }

    if (assessment.blockedInReadOnly) {
      setExecutionState('BLOCKED');
      pushEntryAndHistory({
        id: createId('log'),
        executionId: execId,
        sessionId,
        command: sanitized,
        wasRedacted: redacted,
        cwd,
        runtime: runtimeTarget,
        riskLevel: assessment.level,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stdout: '',
        stderr: `ถูกบล็อกโดยนโยบายสิทธิ์ (${getPermissionModeLabel(permissionMode)}): ${assessment.reasons.join(' · ')}`,
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
        timestamp: now,
      });
      onRecordActivity(
        'บล็อกคำสั่งตามนโยบายอ่านอย่างเดียว',
        `${sanitized} (${cwd})`,
        'tool',
        validProject?.id
      );
      return;
    }

    if (runtimeTarget === 'backend') {
      await handleBackendSubmit(rawCmd, sanitized, redacted, assessment);
      return;
    }

    if (assessment.requiresApproval) {
      setPendingApproval({
        id: createId('appr'),
        executionId: execId,
        sessionId,
        command: rawCmd,
        sanitizedCommand: sanitized,
        containsSecret: redacted,
        cwd,
        runtime: runtimeTarget,
        risk: assessment,
        decision: 'PENDING',
        requestedAt: now,
      });
      setExecutionState('BLOCKED');
      return;
    }

    // Never execute or fake output when runtime is NOT_CONNECTED
    if (!isExecuteEnabled) {
      setExecutionState('NOT CONNECTED');
      pushEntryAndHistory({
        id: createId('log'),
        executionId: execId,
        sessionId,
        command: sanitized,
        wasRedacted: redacted,
        cwd,
        runtime: runtimeTarget,
        riskLevel: assessment.level,
        approvalDecision: 'NOT_REQUIRED',
        executionState: 'NOT CONNECTED',
        stdout: '',
        stderr:
          'NOT CONNECTED: ตรวจสอบสิทธิ์เบื้องต้นเสร็จแล้ว แต่ปิดการ Execute เนื่องจากยังไม่มี Shell Backend ที่เชื่อมต่อจริง',
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
        timestamp: now,
      });
      return;
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setExecutionState('QUEUED');
    const result = await activeRuntime.execute({
      executionId: execId,
      sessionId,
      command: rawCmd,
      cwd,
      workspaceProjectId: validProject?.id ?? '',
      limits: DEFAULT_RESOURCE_LIMITS,
      signal: controller.signal,
    });
    abortControllerRef.current = null;
    setExecutionState(result.executionState);
    pushEntryAndHistory({
      id: createId('log'),
      executionId: execId,
      sessionId,
      command: sanitized,
      wasRedacted: redacted,
      cwd,
      runtime: runtimeTarget,
      riskLevel: assessment.level,
      approvalDecision: 'NOT_REQUIRED',
      executionState: result.executionState,
      stdout: result.stdout,
      stderr: result.stderr,
      exitCode: result.exitCode,
      startedAt: result.startedAt,
      endedAt: result.endedAt,
      durationMs: result.durationMs,
      timestamp: new Date().toISOString(),
    });
  };

  const handleApprovePending = async () => {
    if (!pendingApproval || approvalBusy) return;
    const item = pendingApproval;
    if (item.commandSha256 && item.workspaceProjectId && item.relativeCwd) {
      const token = getAccessToken();
      if (!token) {
        onNotify('ต้องเข้าสู่ระบบใหม่ก่อนอนุมัติ รายการยังรออยู่');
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
          pushBackendEntry({
            executionId: item.executionId,
            sessionId: item.sessionId,
            command: item.sanitizedCommand,
            wasRedacted: item.containsSecret,
            cwd: item.cwd,
            runtime: item.runtime,
            riskLevel: item.risk.level,
            approvalDecision: 'REJECTED',
            executionState: 'BLOCKED',
            stdout: '',
            stderr: `บันทึก Approval ไม่สำเร็จ (${code}): ${message} ต้องส่งคำสั่งใหม่เพื่อขอ Approval ใหม่`,
            exitCode: null,
            startedAt: null,
            endedAt: null,
            durationMs: null,
          });
        } else {
          onNotify(`บันทึก Approval ไม่สำเร็จ (${code}): ${message} รายการยังรออยู่`);
        }
        setApprovalBusy(false);
        return;
      }
      setPendingApproval(null);
      const controller = new AbortController();
      abortControllerRef.current = controller;
      setExecutionState('RUNNING');
      const startedAt = new Date().toISOString();
      try {
        const result = await executeTerminalCommand(
          token,
          {
            sessionId: item.sessionId,
            executionId: item.executionId,
            workspaceProjectId: item.workspaceProjectId,
            command: item.command,
            cwd: item.relativeCwd,
          },
          { signal: controller.signal }
        );
        const notes = [
          result.status !== 'COMPLETED' ? `Worker status: ${result.status}` : null,
          result.reason ? `Reason: ${result.reason}` : null,
          result.signal ? `Signal: ${result.signal}` : null,
          result.truncated ? 'Output ถูกตัดตามเพดานขนาด' : null,
        ]
          .filter(Boolean)
          .join(' · ');
        const finalState = result.status === 'COMPLETED' ? 'COMPLETED' : 'FAILED';
        setExecutionState(finalState);
        pushBackendEntry({
          executionId: item.executionId,
          sessionId: item.sessionId,
          command: item.sanitizedCommand,
          wasRedacted: item.containsSecret,
          cwd: item.cwd,
          runtime: item.runtime,
          riskLevel: item.risk.level,
          approvalDecision: 'APPROVED',
          executionState: finalState,
          stdout: result.stdout,
          stderr: [result.stderr, notes].filter(Boolean).join('\n'),
          exitCode: result.exitCode,
          startedAt,
          endedAt: new Date().toISOString(),
          durationMs: result.durationMs,
        });
        onRecordActivity(
          'Execute คำสั่งผ่าน Backend Worker',
          `${item.sanitizedCommand} (${item.cwd}) · ${result.status}`,
          'tool',
          item.workspaceProjectId
        );
      } catch (error) {
        const aborted = error instanceof Error && error.name === 'AbortError';
        const timedOut =
          error instanceof Error &&
          (error.name === 'HttpJsonTimeoutError' || error.message === 'HTTP_JSON_TIMEOUT');
        const code =
          error instanceof TerminalApiError
            ? error.code
            : aborted
              ? 'CLIENT_ABORTED'
              : timedOut
                ? 'CLIENT_TIMEOUT'
                : 'EXECUTION_REQUEST_FAILED';
        const message = error instanceof Error ? error.message : code;
        const finalState = aborted
          ? 'STOPPED'
          : code === 'APPROVAL_NOT_GRANTED'
            ? 'BLOCKED'
            : 'FAILED';
        setExecutionState(finalState);
        pushBackendEntry({
          executionId: item.executionId,
          sessionId: item.sessionId,
          command: item.sanitizedCommand,
          wasRedacted: item.containsSecret,
          cwd: item.cwd,
          runtime: item.runtime,
          riskLevel: item.risk.level,
          approvalDecision: 'APPROVED',
          executionState: finalState,
          stdout: '',
          stderr: aborted
            ? 'ยกเลิกการรอผลฝั่ง UI แล้ว งานฝั่ง Backend อาจยังดำเนินต่อจน timeout และ Approval ถูกใช้แล้ว'
            : timedOut
              ? 'รอผลเกินเวลาฝั่ง UI ไม่ทราบผลสุดท้ายของงานฝั่ง Backend และ Approval อาจถูกใช้แล้ว'
              : `Execute ไม่สำเร็จ (${code}): ${message}`,
          exitCode: null,
          startedAt,
          endedAt: new Date().toISOString(),
          durationMs: null,
        });
      } finally {
        abortControllerRef.current = null;
        setApprovalBusy(false);
      }
      return;
    }
    setPendingApproval(null);
    setExecutionState(isExecuteEnabled ? 'QUEUED' : 'NOT CONNECTED');
    pushEntryAndHistory({
      id: createId('log'),
      executionId: item.executionId,
      sessionId: item.sessionId,
      command: item.sanitizedCommand,
      wasRedacted: item.containsSecret,
      cwd: item.cwd,
      runtime: item.runtime,
      riskLevel: item.risk.level,
      approvalDecision: 'APPROVED_PENDING_BACKEND_AUTH',
      executionState: 'NOT CONNECTED',
      stdout: '',
      stderr:
        'บันทึกการตัดสินใจฝั่ง UI แล้ว แต่ยังไม่ Execute เนื่องจากไม่มี Shell Backend ที่เชื่อมต่อจริง และต้องผ่านการตรวจสอบสิทธิ์ฝั่ง Backend ทุกครั้ง',
      exitCode: null,
      startedAt: null,
      endedAt: null,
      durationMs: null,
      timestamp: new Date().toISOString(),
    });
    onRecordActivity(
      'บันทึกการอนุมัติคำสั่งฝั่ง UI (NOT CONNECTED)',
      `${item.sanitizedCommand} · ${item.runtime.toUpperCase()}`,
      'tool',
      validProject?.id
    );
  };

  const handleRejectPending = async () => {
    if (!pendingApproval || approvalBusy) return;
    const item = pendingApproval;
    if (item.commandSha256 && item.workspaceProjectId && item.relativeCwd) {
      const token = getAccessToken();
      setApprovalBusy(true);
      let recorded = false;
      let detail = '';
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
          recorded = true;
        } catch (error) {
          const code = error instanceof TerminalApiError ? error.code : 'APPROVAL_REQUEST_FAILED';
          const message = error instanceof Error ? error.message : code;
          detail = ` (${code}: ${message})`;
        }
      } else {
        detail = ' (ไม่มี access token)';
      }
      setPendingApproval(null);
      setExecutionState('BLOCKED');
      pushBackendEntry({
        executionId: item.executionId,
        sessionId: item.sessionId,
        command: item.sanitizedCommand,
        wasRedacted: item.containsSecret,
        cwd: item.cwd,
        runtime: item.runtime,
        riskLevel: item.risk.level,
        approvalDecision: 'REJECTED',
        executionState: 'BLOCKED',
        stdout: '',
        stderr: recorded
          ? 'ปฏิเสธคำสั่งและบันทึกคำตัดสินลง Backend แล้ว ไม่มีการ Execute'
          : `ปฏิเสธคำสั่งฝั่ง UI แล้ว ไม่มีการ Execute แต่บันทึกคำตัดสินลง Backend ไม่สำเร็จ${detail}`,
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
      });
      setApprovalBusy(false);
      return;
    }
    setPendingApproval(null);
    setExecutionState('BLOCKED');
    pushEntryAndHistory({
      id: createId('log'),
      executionId: item.executionId,
      sessionId: item.sessionId,
      command: item.sanitizedCommand,
      wasRedacted: item.containsSecret,
      cwd: item.cwd,
      runtime: item.runtime,
      riskLevel: item.risk.level,
      approvalDecision: 'REJECTED',
      executionState: 'BLOCKED',
      stdout: '',
      stderr: 'คำสั่งถูกปฏิเสธที่ Approval Gate และไม่ถูกส่งไปยัง Runtime',
      exitCode: null,
      startedAt: null,
      endedAt: null,
      durationMs: null,
      timestamp: new Date().toISOString(),
    });
  };

  const handleStop = async () => {
    if (approvalBusy && executionState !== 'RUNNING') {
      onNotify('กำลังบันทึก Approval อยู่ รอให้เสร็จก่อน');
      return;
    }
    if (pendingApproval?.commandSha256) {
      await handleRejectPending();
      return;
    }
    if (pendingApproval) {
      const item = pendingApproval;
      setPendingApproval(null);
      setExecutionState('STOPPED');
      pushEntryAndHistory({
        id: createId('log'),
        executionId: item.executionId,
        sessionId: item.sessionId,
        command: item.sanitizedCommand,
        wasRedacted: item.containsSecret,
        cwd: item.cwd,
        runtime: item.runtime,
        riskLevel: item.risk.level,
        approvalDecision: 'REJECTED',
        executionState: 'STOPPED',
        stdout: '',
        stderr: 'ยกเลิกรายการคำสั่งด้วยปุ่ม Stop ก่อนการดำเนินการ',
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
        timestamp: new Date().toISOString(),
      });
      onNotify('หยุดรายการคำสั่งที่รอตรวจสอบแล้ว');
      return;
    }

    if (abortControllerRef.current) {
      setExecutionState('STOPPING');
      abortControllerRef.current.abort();
      if (runtimeTarget === 'backend') {
        onNotify('ยกเลิกการรอผลฝั่ง UI แล้ว Backend ยังไม่มี endpoint หยุดงานที่กำลังรัน');
        return;
      }
      await activeRuntime.stop(sessionId, 'active');
      setExecutionState('STOPPED');
      onNotify('ส่งสัญญาณหยุดคำสั่งไปยัง Runtime แล้ว');
    }
  };

  const handleInputKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowUp') {
      if (commandHistory.length === 0) return;
      event.preventDefault();
      const nextCursor =
        historyCursor === -1
          ? commandHistory.length - 1
          : Math.max(0, historyCursor - 1);
      setHistoryCursor(nextCursor);
      setCommandInput(commandHistory[nextCursor]?.command ?? '');
    } else if (event.key === 'ArrowDown') {
      if (historyCursor === -1) return;
      event.preventDefault();
      const nextCursor = historyCursor + 1;
      if (nextCursor >= commandHistory.length) {
        setHistoryCursor(-1);
        setCommandInput('');
      } else {
        setHistoryCursor(nextCursor);
        setCommandInput(commandHistory[nextCursor]?.command ?? '');
      }
    }
  };

  const renderExplorerPane = () => (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-[rgba(148,163,184,0.12)] space-y-2.5">
        <span className="text-xs font-semibold text-[#cbd5e1] block">
          File Explorer ↔ Working Dir
        </span>

        {validProject && (
          <select
            value={validProject.id}
            onChange={(e) => {
              setCwdError('');
              onSelectProject(e.target.value);
            }}
            aria-label="เลือกโปรเจกต์สำหรับ Working Directory"
            className="w-full h-9 px-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        )}

        <div className="p-2 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.12)] space-y-1">
          <p className="text-[11px] text-[#6f7f94]">Working Directory (cwd)</p>
          <p
            className="text-xs text-[#7aa7d9] break-all leading-snug"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {cwd}
          </p>
          {cwdError && (
            <p className="text-[11px] text-[#d97373] leading-snug pt-0.5">{cwdError}</p>
          )}
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-2.5">
        {validProject && (
          <button
            type="button"
            onClick={() => {
              setCwdError('');
              onSelectWorkingDirectory(null, null);
              onNotify(`เปลี่ยน cwd เป็น /projects/${validProject.id}`);
            }}
            className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-md text-xs text-left transition-colors cursor-pointer ${
              validFolder === null
                ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                : 'text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c]'
            }`}
          >
            <Folder
              className={`w-3.5 h-3.5 shrink-0 ${
                validFolder === null ? 'text-[#7aa7d9]' : 'text-[#6f7f94]'
              }`}
            />
            <span className="truncate font-medium">/ (Root ของโปรเจกต์)</span>
          </button>
        )}

        {FOLDERS.map((folder) => {
          const folderFiles = projectFiles.filter((f) => f.folder === folder);
          const isFolderActive = validFolder === folder;
          return (
            <div key={folder} className="space-y-1">
              <button
                type="button"
                onClick={() => {
                  setCwdError('');
                  onSelectWorkingDirectory(folder, null);
                  setMobilePane('console');
                }}
                className={`w-full flex items-center gap-2 px-2.5 py-2 rounded-md text-xs text-left transition-colors cursor-pointer ${
                  isFolderActive && !selectedFileId
                    ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                    : isFolderActive
                      ? 'text-[#edf2f7] bg-[#131c2c]/60'
                      : 'text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c]'
                }`}
              >
                <Folder
                  className={`w-3.5 h-3.5 shrink-0 ${
                    isFolderActive ? 'text-[#7aa7d9]' : 'text-[#6f7f94]'
                  }`}
                />
                <span className="truncate">{getFolderLabel(folder)}</span>
                <span className="text-[11px] text-[#6f7f94] ml-auto tabular-nums">
                  {folderFiles.length}
                </span>
              </button>

              {folderFiles.length > 0 && (
                <div className="pl-4 space-y-0.5">
                  {folderFiles.map((file) => {
                    const isFileSelected = selectedFileId === file.id;
                    return (
                      <button
                        key={file.id}
                        type="button"
                        onClick={() => {
                          setCwdError('');
                          onSelectWorkingDirectory(folder, file.id);
                        }}
                        className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-xs text-left transition-colors cursor-pointer ${
                          isFileSelected
                            ? 'bg-[#7aa7d9]/12 text-[#edf2f7]'
                            : 'text-[#8796a9] hover:text-[#edf2f7] hover:bg-[#131c2c]'
                        }`}
                      >
                        <FileText className="w-3.5 h-3.5 shrink-0 text-[#6f7f94]" />
                        <span className="truncate">{file.name}</span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>

      {validProject && selectedFile && (
        <div className="p-3 border-t border-[rgba(148,163,184,0.12)] bg-[#080d16]/60">
          <button
            type="button"
            onClick={() => onOpenFileInWorkspace(validProject.id, selectedFile.id)}
            className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-[#131c2c] hover:bg-[#1a2538] text-xs font-medium text-[#edf2f7] transition-colors cursor-pointer"
          >
            <span className="truncate">เปิด {selectedFile.name}</span>
            <ArrowUpRight className="w-3.5 h-3.5 text-[#7aa7d9] shrink-0" />
          </button>
        </div>
      )}
    </div>
  );

  const renderHistoryPane = () => (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-[rgba(148,163,184,0.12)] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[#cbd5e1]">
            <History className="w-3.5 h-3.5 text-[#7aa7d9]" />
            <span>Command History</span>
          </div>
          {commandHistory.length > 0 && (
            <button
              type="button"
              disabled={permissionMode === 'read-only'}
              onClick={() => setConfirmClearHistory(true)}
              title={
                permissionMode === 'read-only'
                  ? 'ไม่สามารถล้างประวัติได้ในโหมดอ่านอย่างเดียว'
                  : 'ล้างประวัติคำสั่ง'
              }
              className="text-[11px] text-[#8796a9] hover:text-[#d97373] disabled:opacity-40 disabled:cursor-not-allowed transition-colors cursor-pointer inline-flex items-center gap-1"
            >
              <Trash2 className="w-3 h-3" />
              <span>ล้าง</span>
            </button>
          )}
        </div>

        <div className="relative">
          <Search
            className="w-3.5 h-3.5 text-[#6f7f94] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            ref={historySearchRef}
            type="search"
            value={historySearch}
            onChange={(e) => setHistorySearch(e.target.value)}
            placeholder="ค้นหาคำสั่ง (Ctrl+K)"
            aria-label="ค้นหาประวัติคำสั่ง"
            className="w-full h-8 pl-8 pr-2.5 rounded-md bg-[#080d16] border border-[rgba(148,163,184,0.14)] text-xs text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {filteredHistory.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-[#6f7f94]">
            ยังไม่มีประวัติคำสั่งในรอบนี้
          </p>
        ) : (
          filteredHistory.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => {
                setCommandInput(item.command);
                setMobilePane('console');
                window.setTimeout(() => commandInputRef.current?.focus(), 0);
              }}
              className="w-full text-left p-2.5 rounded-lg hover:bg-[#131c2c] transition-colors space-y-1 cursor-pointer border border-transparent hover:border-[rgba(148,163,184,0.12)]"
            >
              <p
                className="text-xs text-[#edf2f7] break-all"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                {item.command}
              </p>
              <p className="text-[11px] text-[#6f7f94]">
                <span className={getRiskTone(item.riskLevel)}>
                  {getRiskLabel(item.riskLevel)}
                </span>
                <span aria-hidden="true"> · </span>
                <span>{item.executionState}</span>
                {item.wasRedacted && (
                  <>
                    <span aria-hidden="true"> · </span>
                    <span className="text-[#d4a35d]">Redacted</span>
                  </>
                )}
              </p>
            </button>
          ))
        )}
      </div>

      {/* Runtime Contract & Resource Guardrail Summary */}
      <div className="p-3 border-t border-[rgba(148,163,184,0.12)] bg-[#080d16]/70 space-y-2 text-[11px]">
        <p className="font-medium text-[#cbd5e1]">
          {activeRuntime.displayName} ·{' '}
          <span
            className={runtimeDisplayState === 'CONNECTED' ? 'text-[#64b891]' : 'text-[#d97373]'}
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {runtimeDisplayState}
          </span>
        </p>
        <p className="text-[#6f7f94] leading-relaxed">
          {activeRuntime.requiredBridgeNote}
        </p>
        {backendStatusError ? (
          <p className="text-[#d97373] leading-relaxed">
            ดึงสถานะ Backend ไม่สำเร็จ: {backendStatusError}
          </p>
        ) : backendStatus ? (
          <div className="space-y-1">
            <p className="text-[#9aa7b8]" style={{ fontFamily: 'var(--font-mono)' }}>
              Control plane: {backendStatus.controlPlane} · Auth:{' '}
              {backendStatus.authentication} · Worker: {backendStatus.worker} · Execution:{' '}
              {backendStatus.execution}
            </p>
            <p className="text-[#9aa7b8]" style={{ fontFamily: 'var(--font-mono)' }}>
              Persistence: configured={String(backendStatus.persistence.configured)} connected=
              {String(backendStatus.persistence.connected)} · Approved:{' '}
              {String(backendStatus.approved)} · Execution allowed:{' '}
              {String(backendStatus.executionAllowed)} · Resource limits enforced:{' '}
              {String(backendStatus.resourceLimitsEnforced)}
            </p>
            {backendStatus.blockers.length > 0 && (
              <ul className="space-y-0.5">
                {backendStatus.blockers.map((blocker) => (
                  <li
                    key={blocker}
                    className="text-[#d97373] break-words"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  >
                    {blocker}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ) : (
          <p className="text-[#6f7f94]">กำลังดึงสถานะจาก Backend…</p>
        )}
        <div className="pt-1 border-t border-[rgba(148,163,184,0.10)] text-[#6f7f94] tabular-nums space-y-0.5">
          <p>
            Session: <span className="text-[#9aa7b8]" style={{ fontFamily: 'var(--font-mono)' }}>{runtimeTarget === 'backend' && !backendSessionRef.current ? 'ยังไม่สร้าง (สร้างเมื่อส่งคำสั่งแรก)' : sessionId}</span>
          </p>
          <p>
            Limits: CPU {DEFAULT_RESOURCE_LIMITS.maxCpuPercent}% · RAM {DEFAULT_RESOURCE_LIMITS.maxMemoryMb} MB · Timeout {DEFAULT_RESOURCE_LIMITS.timeoutMs / 1000}s · Disk {DEFAULT_RESOURCE_LIMITS.maxDiskMb} MB
          </p>
          {runtimeHostInfo && (
            <p>
              Host: {runtimeHostInfo.hostname ?? '—'} · {runtimeHostInfo.shell ?? '—'}
            </p>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex flex-col h-[calc(100dvh-3.5rem)] min-h-0 lg:min-h-[600px] pb-[150px] lg:pb-0">
      {/* Separated 3-Status Header: UI / Runtime / Execution */}
      <div className="px-3 sm:px-6 py-2 sm:py-3 bg-[#0b111d] border-b border-[rgba(148,163,184,0.12)] space-y-2 sm:space-y-3 shrink-0">
        <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 flex-1 max-w-3xl">
            <div className="px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.12)]">
              <p className="text-[11px] text-[#6f7f94]">UI Status</p>
              <p
                className={`text-xs font-semibold mt-0.5 tabular-nums ${
                  uiState === 'AWAITING_DECISION' ? 'text-[#d4a35d]' : 'text-[#edf2f7]'
                }`}
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                {uiState}
              </p>
            </div>

            <div className="px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.16)]">
              <p className="text-[11px] text-[#6f7f94]">
                Runtime Status ({activeRuntime.displayName})
              </p>
              <p
                className={`text-xs font-semibold mt-0.5 tabular-nums ${
                  runtimeDisplayState === 'CONNECTED' ? 'text-[#64b891]' : 'text-[#d97373]'
                }`}
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                {runtimeDisplayState}
              </p>
              {!backendStatus && !backendStatusError && (
                <p
                  className="text-[11px] text-[#6f7f94] mt-0.5 break-words"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  Backend: กำลังดึงสถานะ…
                </p>
              )}
              {backendStatus && (
                <p
                  className="text-[11px] text-[#6f7f94] mt-0.5 break-words"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  Backend: {backendStatus.controlPlane} · Auth: {backendStatus.authentication} ·
                  Worker: {backendStatus.worker} · Execution: {backendStatus.execution}
                  <br />
                  Persistence: configured={String(backendStatus.persistence.configured)} connected=
                  {String(backendStatus.persistence.connected)} · Approved:{' '}
                  {String(backendStatus.approved)} · Execution allowed:{' '}
                  {String(backendStatus.executionAllowed)} · Resource limits enforced:{' '}
                  {String(backendStatus.resourceLimitsEnforced)}
                  <br />
                  Blockers: {backendStatus.blockers.join(' · ')}
                </p>
              )}
              {backendStatusError && (
                <p className="text-[11px] text-[#d97373] mt-0.5 break-words">
                  {backendStatus ? 'Refresh ล่าสุดไม่สำเร็จ กำลังแสดงสถานะล่าสุด: ' : 'Backend status: '}{backendStatusError}
                </p>
              )}
            </div>

            <div className="px-3 py-2 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.12)]">
              <p className="text-[11px] text-[#6f7f94]">Execution Status · Exit Code</p>
              <p
                className="text-xs font-semibold mt-0.5 tabular-nums truncate"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                <span className={getExecutionStateTone(executionState)}>
                  {executionState}
                </span>
                <span className="text-[#6f7f94]">
                  {' '}
                  · {latestExitCode === null ? '—' : latestExitCode}
                </span>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <div
              className="flex items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)]"
              role="group"
              aria-label="เลือก Runtime เป้าหมาย"
            >
              {(['backend', 'local', 'cloud'] as const).map((target) => (
                <button
                  key={target}
                  type="button"
                  onClick={() => handleSwitchRuntime(target)}
                  className={`px-2.5 py-1.5 rounded-md text-xs font-medium whitespace-nowrap cursor-pointer transition-colors ${
                    runtimeTarget === target
                      ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                      : 'text-[#8796a9] hover:text-[#edf2f7]'
                  }`}
                >
                  {target === 'backend' ? 'Backend Worker' : target === 'local' ? 'Local Runtime' : 'Cloud Runtime'}
                </button>
              ))}
            </div>

            <select
              value={permissionMode}
              onChange={(e) => setPermissionMode(e.target.value as PermissionMode)}
              aria-label="โหมดสิทธิ์และการอนุมัติคำสั่ง"
              className="h-9 px-2.5 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.16)] text-xs text-[#cbd5e1] focus:border-[#7aa7d9] focus:outline-none"
            >
              <option value="ask-risky">ขออนุมัติคำสั่งที่มีความเสี่ยง</option>
              <option value="ask-all">ขออนุมัติทุกคำสั่ง</option>
              <option value="read-only">อ่านอย่างเดียว (บล็อกการแก้ไข)</option>
            </select>

            <div className="hidden lg:flex items-center gap-1.5">
              <button
                type="button"
                onClick={() => setExplorerOpen((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 h-9 px-2.5 rounded-md text-xs font-medium border cursor-pointer whitespace-nowrap ${
                  explorerOpen
                    ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border-[#7aa7d9]/26'
                    : 'bg-[#080d16] text-[#9aa7b8] border-[rgba(148,163,184,0.14)] hover:text-[#edf2f7]'
                }`}
                title="เปิด/ปิด File Explorer (Ctrl+B)"
              >
                <PanelLeft className="w-3.5 h-3.5" />
                <span>Files</span>
              </button>
              <button
                type="button"
                onClick={() => setHistoryOpen((prev) => !prev)}
                className={`inline-flex items-center gap-1.5 h-9 px-2.5 rounded-md text-xs font-medium border cursor-pointer whitespace-nowrap ${
                  historyOpen
                    ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border-[#7aa7d9]/26'
                    : 'bg-[#080d16] text-[#9aa7b8] border-[rgba(148,163,184,0.14)] hover:text-[#edf2f7]'
                }`}
              >
                <PanelRight className="w-3.5 h-3.5" />
                <span>History</span>
              </button>
            </div>
          </div>
        </div>

        {/* Mobile / Tablet Tabs: Console, History, Files */}
        <div className="flex lg:hidden items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.14)]">
          {(
            [
              { key: 'console', label: 'Console' },
              { key: 'history', label: 'History' },
              { key: 'files', label: 'Files' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setMobilePane(tab.key)}
              className={`flex-1 py-2 rounded-md text-xs font-medium whitespace-nowrap cursor-pointer ${
                mobilePane === tab.key
                  ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                  : 'text-[#8796a9]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {/* Main 3-Pane Responsive Body */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Pane: File Explorer synced with Working Directory */}
        <div
          className={`bg-[#0b111d] border-r border-[rgba(148,163,184,0.12)] shrink-0 overflow-hidden ${
            mobilePane === 'files' ? 'block w-full' : 'hidden'
          } ${explorerOpen ? 'lg:block lg:w-[260px]' : 'lg:hidden'}`}
        >
          {renderExplorerPane()}
        </div>

        {/* Center Pane: Output Console + Resize Handle + Approval Gate + Command Input */}
        <main
          className={`flex-1 min-w-0 bg-[#080d16] flex-col overflow-hidden ${
            mobilePane === 'console' ? 'flex' : 'hidden lg:flex'
          }`}
        >
          {/* Console Toolbar */}
          <div className="px-4 sm:px-5 py-2.5 border-b border-[rgba(148,163,184,0.10)] flex flex-wrap items-center justify-between gap-2 shrink-0">
            <div className="flex items-center gap-2 min-w-0">
              <TerminalSquare className="w-4 h-4 text-[#7aa7d9] shrink-0" />
              <span className="text-xs font-medium text-[#cbd5e1] truncate">
                Output Console
              </span>
              <span className="text-xs text-[#6f7f94] hidden sm:inline">·</span>
              <span
                className="text-xs text-[#d97373] font-medium whitespace-nowrap"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                NOT CONNECTED
              </span>
            </div>

            <button
              type="button"
              onClick={() => {
                setEntries([]);
                if (!pendingApproval) setExecutionState('NOT CONNECTED');
              }}
              disabled={entries.length === 0}
              title="ล้างหน้าจอ Output Console (Ctrl+L)"
              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs text-[#8796a9] hover:text-[#edf2f7] hover:bg-[#131c2c] disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer whitespace-nowrap"
            >
              <Eraser className="w-3.5 h-3.5" />
              <span>ล้างหน้าจอ</span>
            </button>
          </div>

          {/* Scrollable Output Stream */}
          <div className="flex-1 min-h-0 overflow-y-auto p-3 pb-44 sm:p-5 sm:pb-44 lg:pb-5 space-y-3.5">
            {(isCwdMissing || isFolderInvalid) && (
              <div className="rounded-lg bg-[#231515] border border-[#d97373]/40 p-3.5 flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-start gap-2.5 text-xs text-[#edf2f7]">
                  <AlertTriangle className="w-4 h-4 text-[#d97373] shrink-0 mt-0.5" />
                  <span>
                    Working Directory เดิมถูกลบหรือไม่พบสิทธิ์เข้าถึง ระบบจึงย้อนกลับมาที่พื้นที่ที่เข้าถึงได้
                  </span>
                </div>
                {validProject && (
                  <button
                    type="button"
                    onClick={() => onSelectWorkingDirectory(null, null)}
                    className="px-3 py-1.5 rounded-md bg-[#080d16] border border-[#d97373]/40 text-xs text-[#edf2f7] cursor-pointer"
                  >
                    กลับไป Root โปรเจกต์
                  </button>
                )}
              </div>
            )}

            <div className="rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] p-3 sm:p-4 space-y-1.5">
              <p className="text-xs font-semibold text-[#edf2f7]">
                {isExecuteEnabled
                  ? 'Backend Worker พร้อม Execute หลัง Admin Approval รายคำสั่ง'
                  : `ปิดความสามารถ Execute — ${activeRuntime.displayName}: ${runtimeDisplayState}`}
              </p>
              <p className="text-xs text-[#9aa7b8] leading-relaxed">
                {runtimeTarget === 'backend' && backendReady ? (
                  <>
                    พิมพ์คำสั่งแล้วกด <strong>ตรวจสิทธิ์ / cd</strong> ระบบจะสร้าง session, preflight
                    เพื่อผูก command hash แล้วรอ Admin Approval ก่อน Execute ผ่าน Isolated Worker ทุกครั้ง
                    ใช้ <code className="text-[#cbd5e1]">cd &lt;folder&gt;</code> เพื่อเปลี่ยน Working Directory
                  </>
                ) : (
                  <>
                    ขณะนี้ยังไม่มี Shell Backend จริงเชื่อมต่ออยู่ ระบบไม่ใช้ <code className="text-[#cbd5e1]">eval</code>{' '}
                    และไม่จำลองผลลัพธ์คำสั่ง คุณสามารถใช้ <code className="text-[#cbd5e1]">cd &lt;folder&gt;</code> เพื่อนำทาง
                    Working Directory ร่วมกับ File Explorer และกด <strong>ตรวจสิทธิ์คำสั่ง</strong> เพื่อทดสอบระบบประเมินความเสี่ยง,
                    Secret Redaction และ Approval Gate ได้จริง
                  </>
                )}
              </p>
              {backendStatus && backendStatus.blockers.length > 0 && (
                <p
                  className="text-xs text-[#d97373] break-words"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  Blockers: {backendStatus.blockers.join(' · ')}
                </p>
              )}
              {backendStatusError && (
                <p className="text-xs text-[#d97373] break-words">
                  Backend status error: {backendStatusError}
                </p>
              )}
            </div>

            {entries.length === 0 ? (
              <div className="py-8 text-center space-y-2">
                <p className="text-sm text-[#9aa7b8]">ยังไม่มีรายการใน Output Console</p>
                <p className="text-xs text-[#6f7f94]">
                  ตัวอย่างทดสอบ:{' '}
                  <span style={{ fontFamily: 'var(--font-mono)' }} className="text-[#cbd5e1]">cd datasets</span>
                  {' · '}
                  <span style={{ fontFamily: 'var(--font-mono)' }} className="text-[#cbd5e1]">cd /etc</span>
                  {' · '}
                  <span style={{ fontFamily: 'var(--font-mono)' }} className="text-[#cbd5e1]">rm -rf dist</span>
                </p>
              </div>
            ) : (
              entries.map((entry) => <ConsoleEntryCard key={entry.id} entry={entry} />)
            )}
            <div ref={consoleEndRef} />
          </div>

          {/* Pending Approval Gate */}
          {pendingApproval && (
            <ApprovalGateCard
              approval={pendingApproval}
              busy={approvalBusy || submitBusy}
              onApprove={handleApprovePending}
              onReject={handleRejectPending}
            />
          )}

          {/* Desktop Resize Handle for Output Console */}
          <div
            role="separator"
            aria-orientation="horizontal"
            aria-label="ปรับขนาดพื้นที่ Output Console"
            onPointerDown={handleResizePointerDown}
            onPointerMove={handleResizePointerMove}
            onPointerUp={handleResizePointerUp}
            className="hidden lg:flex h-2 items-center justify-center bg-[#0b111d] border-t border-[rgba(148,163,184,0.12)] cursor-row-resize hover:bg-[#131c2c] transition-colors shrink-0"
          >
            <span className="w-10 h-0.5 rounded-full bg-[rgba(148,163,184,0.3)]" />
          </div>

          {/* Command Input Area */}
          <form
            onSubmit={handleInspectOrSubmit}
            style={{ minHeight: `${inputAreaHeight}px`, paddingBottom: 'calc(env(safe-area-inset-bottom) + 0.5rem)' }}
            className="fixed inset-x-0 bottom-0 z-30 lg:sticky p-2 sm:p-4 border-t border-[rgba(148,163,184,0.10)] lg:border-t-0 bg-[#0b111d] flex flex-col justify-between gap-2 shrink-0"
          >
            <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#6f7f94]">
              <span className="truncate" style={{ fontFamily: 'var(--font-mono)' }}>
                {cwd}
              </span>
              <span className="hidden sm:inline whitespace-nowrap">
                ↑↓ ประวัติ · Ctrl+L ล้างหน้าจอ · Ctrl+K ค้นหา · Ctrl+B เปิด/ปิดไฟล์
              </span>
            </div>

            <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
              <div className="relative flex-1 min-w-0">
                <span
                  aria-hidden="true"
                  className="absolute left-3 top-1/2 -translate-y-1/2 text-[11px] sm:text-xs text-[#7aa7d9] select-none"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  $
                </span>
                <input
                  ref={commandInputRef}
                  type="text"
                  value={commandInput}
                  onFocus={() => setInputFocused(true)}
                  onBlur={() => setInputFocused(false)}
                  onChange={(e) => setCommandInput(e.target.value)}
                  onKeyDown={handleInputKeyDown}
                  placeholder="พิมพ์คำสั่ง (เช่น cd datasets หรือตรวจสอบความเสี่ยง)..."
                  aria-label="ช่องป้อนคำสั่ง Terminal"
                  className="w-full h-9 sm:h-11 pl-7 pr-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-[11px] sm:text-xs sm:text-sm text-[#edf2f7] placeholder:text-[#5c6b7e] focus:border-[#7aa7d9] focus:outline-none"
                  style={{ fontFamily: 'var(--font-mono)' }}
                />
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {/* Pre-flight policy / cd navigation action */}
                <button
                  type="submit"
                  disabled={!commandInput.trim() || submitBusy || approvalBusy || pendingApproval !== null}
                  className="flex-1 sm:flex-none h-9 sm:h-11 px-2.5 sm:px-3.5 rounded-lg bg-[#131c2c] border border-[rgba(148,163,184,0.22)] hover:border-[#7aa7d9]/50 disabled:opacity-40 disabled:cursor-not-allowed text-[#edf2f7] text-[11px] sm:text-xs font-medium inline-flex items-center justify-center gap-1.5 cursor-pointer whitespace-nowrap"
                >
                  <ShieldCheck className="w-4 h-4 text-[#7aa7d9] shrink-0" />
                  <span>ตรวจสิทธิ์ / cd</span>
                </button>

                {/* Real Execute button — strictly disabled when NOT CONNECTED */}
                <button
                  type="submit"
                  disabled={
                    !isExecuteEnabled ||
                    !commandInput.trim() ||
                    submitBusy ||
                    approvalBusy ||
                    pendingApproval !== null
                  }
                  title={
                    isExecuteEnabled
                      ? 'ส่งคำสั่งไป preflight และขอ Admin Approval ก่อน Execute'
                      : 'NOT CONNECTED: ปิดการ Execute จนกว่า Backend gate จะผ่านครบจริง'
                  }
                  className={`h-9 sm:h-11 px-2.5 sm:px-3.5 rounded-lg disabled:cursor-not-allowed text-[11px] sm:text-xs font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap ${isExecuteEnabled ? 'bg-[#7aa7d9] text-[#07101c]' : 'bg-[#1a2638] text-[#7f8da3]'}`}
                >
                  <Play className="w-3.5 h-3.5 shrink-0" />
                  <span>{isExecuteEnabled ? 'Execute' : 'Execute ปิดอยู่'}</span>
                </button>

                {/* Accessible Stop Button */}
                <button
                  type="button"
                  onClick={handleStop}
                  disabled={!canStop}
                  aria-label="Stop"
                  title={
                    canStop
                      ? 'ยกเลิกคำสั่งที่รออนุมัติหรือกำลังดำเนินการ'
                      : 'ไม่มี Process ที่กำลังดำเนินการ'
                  }
                  className={`h-9 sm:h-11 px-2.5 sm:px-3.5 rounded-lg border text-[11px] sm:text-xs font-medium inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors ${
                    canStop
                      ? 'bg-[#d97373]/18 border-[#d97373]/55 text-[#edf2f7] hover:bg-[#d97373]/30 cursor-pointer'
                      : 'bg-[#080d16] border-[rgba(148,163,184,0.14)] text-[#5c6b7e] cursor-not-allowed'
                  }`}
                >
                  <Square className="w-3.5 h-3.5 shrink-0" />
                  <span>Stop</span>
                </button>
              </div>
            </div>
          </form>
        </main>

        {/* Right Pane: Command History & Runtime Spec */}
        <aside
          className={`bg-[#0b111d] border-l border-[rgba(148,163,184,0.12)] shrink-0 overflow-hidden ${
            mobilePane === 'history' ? 'block w-full' : 'hidden'
          } ${historyOpen ? 'lg:block lg:w-[280px]' : 'lg:hidden'}`}
        >
          {renderHistoryPane()}
        </aside>
      </div>

      <ConfirmDialog
        open={confirmClearHistory}
        title="ล้างประวัติคำสั่งหรือไม่?"
        description="รายการประวัติคำสั่งในรอบการใช้งานปัจจุบันจะถูกล้างออกจากหน้าจอนี้"
        confirmLabel="ล้างประวัติ"
        destructive
        onConfirm={() => {
          setCommandHistory([]);
          setHistoryCursor(-1);
          setConfirmClearHistory(false);
          onNotify('ล้างประวัติคำสั่งแล้ว');
        }}
        onCancel={() => setConfirmClearHistory(false)}
      />
    </div>
  );
}
