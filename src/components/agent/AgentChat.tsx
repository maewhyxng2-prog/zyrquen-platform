import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Command,
  Copy,
  FileText,
  Paperclip,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldCheck,
  Square,
  Terminal,
  Trash2,
  Upload,
  User,
  X,
  XCircle,
} from 'lucide-react';
import type { WorkspaceFile } from '../../types/zyrquen';
import {
  AGENT_PROMPT_SHORTCUTS,
  MAX_ATTACHMENTS,
  MAX_LOCAL_ATTACHMENT_BYTES,
  MAX_PREVIEW_CHARS,
  SHORTCUT_CATEGORIES,
  formatCompactBytes,
  formatDurationMs,
  inferFormatFromFileName,
  isAllowedLocalFileName,
  type AttachedArtifact,
  type PromptShortcut,
  type ShortcutCategory,
} from './agentShortcuts';
import { fetchBackendTerminalStatus, type BackendTerminalStatus } from '../../services/terminalRuntime';
import {
  fetchTerminalEvidence,
  fetchTerminalHistory,
  type TerminalHistoryRecord,
  type WorkspaceEvidence,
} from '../../services/terminalApi';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../../services/workspaceApi';
import {
  applyAppPlan,
  createAppPlan,
  isAppBuildIntent,
  type AppBuilderApplyResponse,
  type AppBuilderPlan,
  type AppSpec,
} from '../../services/appBuilderApi';
import { AppBuilderPlanCard, AppBuilderResultCard } from './AppBuilderResultCard';
import { AppSpecInlineEditor } from './AppSpecInlineEditor';
import {
  WorkflowApiError,
  cancelWorkflowRun,
  decideWorkflowApproval,
  fetchAuthMe,
  getWorkflowRun,
  listWorkflowApprovals,
  listWorkflowRuns,
  listWorkflowTools,
  mapRunStateToDisplay,
  planWorkflowGoal,
  resumeWorkflowRun,
  submitWorkflowGoal,
  type AuthMeResponse,
  type WorkflowApproval,
  type WorkflowDisplayStatus,
  type WorkflowRunDetail,
  type WorkflowRunSummary,
} from '../../services/workflowApi';

export interface AgentChatProject {
  id: string;
  name: string;
  isDemoData?: boolean;
}

export interface AgentChatProps {
  projects: AgentChatProject[];
  files?: WorkspaceFile[];
  activeProjectId?: string | null;
  dataMode: 'local' | 'remote';
  getAccessToken: () => string | null;
  onNotify: (message: string) => void;
  onOpenTerminal?: () => void;
  onOpenSettings?: () => void;
  onOpenInWorkspace?: (workspaceId: string, filePath?: string) => void;
}

type ChatMessageRole = 'user' | 'agent';

interface PlannedStep {
  key?: string;
  title?: string;
  kind?: string;
  toolName?: string | null;
  dependsOn?: string[];
}

interface PendingPlan {
  projectId: string;
  goal: string;
  routedTemplate: string;
  routeReason?: string;
  steps: PlannedStep[];
  raw: Record<string, unknown>;
  attachedFileIds?: string[];
  attachedFileNames?: string[];
}

interface ChatMessage {
  id: string;
  role: ChatMessageRole;
  text: string;
  status?: WorkflowDisplayStatus | 'PLAN' | 'POLICY';
  createdAt: string;
  durationMs?: number;
  attachments?: AttachedArtifact[];
  blockers?: string[];
  details?: string;
  plan?: PendingPlan;
  appPlan?: AppBuilderPlan;
  appResult?: AppBuilderApplyResponse;
  needsSpecEditor?: boolean;
  runId?: string;
  terminalHint?: boolean;
}

const SHELL_PREFIX_RE = /^(?:node|npm|npx|git|ls|pwd|echo|cat|mkdir|rm|cp|mv|curl|python3?|bash|sh)\b/i;
const APPROVAL_WORD_RE = /^(?:อนุมัติ|ตกลง|ยืนยัน|ok|okay|yes|approve|approved|lgtm|proceed|go)$/i;

const QUICK_CHIPS = AGENT_PROMPT_SHORTCUTS.slice(0, 6);

function makeId(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `msg-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function nowTime(): string {
  return new Date().toLocaleTimeString('th-TH', { hour: '2-digit', minute: '2-digit' });
}

function statusMeta(status: WorkflowDisplayStatus | 'PLAN' | 'POLICY'): {
  label: string;
  className: string;
} {
  switch (status) {
    case 'COMPLETED':
      return {
        label: 'COMPLETED',
        className: 'border-emerald-400/35 bg-emerald-950/35 text-emerald-300',
      };
    case 'RUNNING':
      return {
        label: 'RUNNING',
        className: 'border-sky-400/35 bg-sky-950/35 text-sky-300',
      };
    case 'QUEUED':
      return {
        label: 'QUEUED',
        className: 'border-indigo-400/35 bg-indigo-950/35 text-indigo-200',
      };
    case 'BLOCKED':
      return {
        label: 'BLOCKED',
        className: 'border-red-400/40 bg-red-950/40 text-red-200',
      };
    case 'FAILED':
      return {
        label: 'FAILED',
        className: 'border-red-400/40 bg-red-950/40 text-red-300',
      };
    case 'CANCELLED':
      return {
        label: 'CANCELLED',
        className: 'border-slate-400/30 bg-slate-900/50 text-slate-300',
      };
    case 'PLAN':
      return {
        label: 'PLAN',
        className: 'border-violet-400/35 bg-violet-950/35 text-violet-200',
      };
    case 'POLICY':
      return {
        label: 'ApprovalGate',
        className: 'border-amber-400/35 bg-amber-950/35 text-amber-200',
      };
    default:
      return {
        label: 'UNKNOWN',
        className: 'border-slate-400/25 bg-slate-900/40 text-slate-300',
      };
  }
}

function formatError(err: unknown): string {
  if (err instanceof WorkflowApiError) {
    const parts = [`${err.message}${err.status ? ` (HTTP ${err.status})` : ''}`];
    if (err.details.missingNames?.length) {
      parts.push(`ไม่พบไฟล์: ${err.details.missingNames.join(', ')}`);
    }
    if (err.details.invalidNames?.length) {
      parts.push(`ชื่อไฟล์ไม่ถูกต้อง: ${err.details.invalidNames.join(', ')}`);
    }
    if (err.details.missing?.length) {
      const fields = err.details.missing.flatMap((m) => m.fields ?? []).filter(Boolean);
      if (fields.length) parts.push(`ต้องระบุข้อมูลเพิ่ม: ${fields.join(', ')}`);
    }
    return parts.join(' · ');
  }
  return err instanceof Error ? err.message : 'AGENT_REQUEST_FAILED';
}

function extractPlanSteps(planPayload: Record<string, unknown>): PlannedStep[] {
  const agentPlan = planPayload.agentPlan;
  if (!agentPlan || typeof agentPlan !== 'object' || Array.isArray(agentPlan)) return [];
  const steps = (agentPlan as Record<string, unknown>).steps;
  if (!Array.isArray(steps)) return [];
  return steps
    .filter(
      (s): s is Record<string, unknown> => Boolean(s && typeof s === 'object' && !Array.isArray(s)),
    )
    .map((s) => ({
      key: typeof s.key === 'string' ? s.key : undefined,
      title: typeof s.title === 'string' ? s.title : undefined,
      kind: typeof s.kind === 'string' ? s.kind : undefined,
      toolName: typeof s.toolName === 'string' ? s.toolName : null,
      dependsOn: Array.isArray(s.dependsOn)
        ? s.dependsOn.filter((d): d is string => typeof d === 'string')
        : [],
    }));
}

function safePrettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

export function AgentChat({
  projects,
  files = [],
  activeProjectId,
  dataMode,
  getAccessToken,
  onNotify,
  onOpenTerminal,
  onOpenSettings,
  onOpenInWorkspace,
}: AgentChatProps) {
  const realProjects = useMemo(
    () => projects.filter((project) => !project.isDemoData),
    [projects],
  );
  const [projectId, setProjectId] = useState<string>('');
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [streamingPhase, setStreamingPhase] = useState<{ label: string; startedAt: number } | null>(null);
  const [streamElapsedMs, setStreamElapsedMs] = useState(0);
  const [statusLoading, setStatusLoading] = useState(false);
  const [wsStatus, setWsStatus] = useState<WorkspaceStatus | null>(null);
  const [terminalStatus, setTerminalStatus] = useState<BackendTerminalStatus | null>(null);
  const [authMe, setAuthMe] = useState<AuthMeResponse | null>(null);
  const [approvals, setApprovals] = useState<WorkflowApproval[]>([]);
  const [runs, setRuns] = useState<WorkflowRunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<WorkflowRunDetail | null>(null);
  const [expandedDetails, setExpandedDetails] = useState<Record<string, boolean>>({});
  const [expandedArtifacts, setExpandedArtifacts] = useState<Record<string, boolean>>({});
  const [blockersExpanded, setBlockersExpanded] = useState(false);
  const [appliedPlans, setAppliedPlans] = useState<Record<string, boolean>>({});
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [attachments, setAttachments] = useState<AttachedArtifact[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerTab, setPickerTab] = useState<'workspace' | 'local'>('workspace');
  const [artifactSearch, setArtifactSearch] = useState('');
  const [shortcutBarOpen, setShortcutBarOpen] = useState(false);
  const [shortcutCategory, setShortcutCategory] = useState<'all' | ShortcutCategory>('all');
  const [slashIndex, setSlashIndex] = useState(0);
  const [previewDraftId, setPreviewDraftId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const copyResetTimerRef = useRef<number | null>(null);
  const listEndRef = useRef<HTMLDivElement | null>(null);
  const composerInputRef = useRef<HTMLInputElement | null>(null);
  const localFileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    return () => {
      if (copyResetTimerRef.current !== null) {
        window.clearTimeout(copyResetTimerRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (projectId && realProjects.some((p) => p.id === projectId)) return;
    if (activeProjectId && realProjects.some((p) => p.id === activeProjectId)) {
      setProjectId(activeProjectId);
      return;
    }
    setProjectId(realProjects[0]?.id ?? '');
  }, [activeProjectId, projectId, realProjects]);

  useEffect(() => {
    if (messages.length > 0 || streamingPhase) {
      listEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }
  }, [messages.length, streamingPhase]);

  useEffect(() => {
    if (!streamingPhase) {
      setStreamElapsedMs(0);
      return;
    }
    const tick = () => setStreamElapsedMs(Math.max(0, Date.now() - streamingPhase.startedAt));
    tick();
    const timer = window.setInterval(tick, 100);
    return () => window.clearInterval(timer);
  }, [streamingPhase]);

  const startPhase = useCallback((label: string): number => {
    const startedAt = Date.now();
    setBusy(true);
    setStreamingPhase({ label, startedAt });
    return startedAt;
  }, []);

  const endPhase = useCallback(() => {
    setStreamingPhase(null);
    setBusy(false);
  }, []);

  const appendMessage = useCallback((msg: Omit<ChatMessage, 'id' | 'createdAt'>) => {
    setMessages((prev) => [...prev, { ...msg, id: makeId(), createdAt: nowTime() }]);
  }, []);

  const slashMatches = useMemo(() => {
    if (!input.startsWith('/')) return [];
    const query = input.trim().toLowerCase();
    return AGENT_PROMPT_SHORTCUTS.filter(
      (item) =>
        item.command.toLowerCase().includes(query) ||
        item.label.toLowerCase().includes(query) ||
        item.prompt.toLowerCase().includes(query),
    );
  }, [input]);

  const filteredShortcuts = useMemo(() => {
    if (shortcutCategory === 'all') return AGENT_PROMPT_SHORTCUTS;
    return AGENT_PROMPT_SHORTCUTS.filter((item) => item.category === shortcutCategory);
  }, [shortcutCategory]);

  const sortedWorkspaceFiles = useMemo(() => {
    const needle = artifactSearch.trim().toLowerCase();
    const effectiveProjectId = projectId || activeProjectId || '';
    return [...files]
      .filter((file) => {
        if (!needle) return true;
        return (
          file.name.toLowerCase().includes(needle) ||
          file.folder.toLowerCase().includes(needle) ||
          file.format.toLowerCase().includes(needle)
        );
      })
      .sort((a, b) => {
        const aCurrent = a.projectId === effectiveProjectId ? 0 : 1;
        const bCurrent = b.projectId === effectiveProjectId ? 0 : 1;
        if (aCurrent !== bCurrent) return aCurrent - bCurrent;
        return b.updatedAt.localeCompare(a.updatedAt);
      });
  }, [activeProjectId, artifactSearch, files, projectId]);

  const projectNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const p of projects) map.set(p.id, p.name);
    return map;
  }, [projects]);

  const toggleWorkspaceAttachment = useCallback(
    (file: WorkspaceFile) => {
      setAttachments((prev) => {
        const exists = prev.some((item) => item.source === 'workspace' && item.workspaceFileId === file.id);
        if (exists) {
          if (previewDraftId === `ws:${file.id}`) setPreviewDraftId(null);
          return prev.filter((item) => !(item.source === 'workspace' && item.workspaceFileId === file.id));
        }
        if (prev.length >= MAX_ATTACHMENTS) {
          onNotify(`แนบได้สูงสุด ${MAX_ATTACHMENTS} ไฟล์ต่อข้อความ`);
          return prev;
        }
        const rawContent =
          file.format === 'checklist' && file.checklist?.length
            ? file.checklist.map((c) => `- [${c.done ? 'x' : ' '}] ${c.text}`).join('\n')
            : file.content;
        const next: AttachedArtifact = {
          id: `ws:${file.id}`,
          source: 'workspace',
          workspaceFileId: file.id,
          projectId: file.projectId,
          name: file.name,
          folder: file.folder,
          format: file.format,
          sizeBytes: Math.max(file.sizeBytes, rawContent.length),
          contentPreview: rawContent.slice(0, MAX_PREVIEW_CHARS),
          isDemoData: file.isDemoData,
        };
        return [...prev, next];
      });
    },
    [onNotify, previewDraftId],
  );

  const handleLocalFileChange = useCallback(
    (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (!file) return;
      if (!isAllowedLocalFileName(file.name)) {
        onNotify('รองรับเฉพาะไฟล์ข้อความ/โค้ด เช่น .md, .txt, .json, .csv, .ts, .py');
        return;
      }
      if (file.size > MAX_LOCAL_ATTACHMENT_BYTES) {
        onNotify(`ไฟล์มีขนาดเกิน ${formatCompactBytes(MAX_LOCAL_ATTACHMENT_BYTES)}`);
        return;
      }
      if (attachments.length >= MAX_ATTACHMENTS) {
        onNotify(`แนบได้สูงสุด ${MAX_ATTACHMENTS} ไฟล์ต่อข้อความ`);
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        const text = typeof reader.result === 'string' ? reader.result : '';
        const artifact: AttachedArtifact = {
          id: `local:${makeId()}`,
          source: 'local',
          name: file.name,
          format: inferFormatFromFileName(file.name),
          sizeBytes: file.size,
          contentPreview: text.slice(0, MAX_PREVIEW_CHARS),
          isDemoData: false,
        };
        setAttachments((prev) => (prev.length >= MAX_ATTACHMENTS ? prev : [...prev, artifact]));
        setPickerOpen(false);
        onNotify(`แนบไฟล์ "${file.name}" แล้ว (อ่านในเบราว์เซอร์เท่านั้น)`);
      };
      reader.onerror = () => onNotify('ไม่สามารถอ่านไฟล์ที่เลือกได้');
      reader.readAsText(file, 'utf-8');
    },
    [attachments.length, onNotify],
  );

  const refreshDiagnostics = useCallback(async () => {
    setStatusLoading(true);
    try {
      const [ws, term] = await Promise.all([
        fetchWorkspaceStatus({ timeoutMs: 5000 }).catch(() => null),
        fetchBackendTerminalStatus().catch(() => null),
      ]);
      setWsStatus(ws);
      setTerminalStatus(term);

      const token = getAccessToken();
      if (dataMode === 'remote' && token) {
        const [me, nextRuns, nextApprovals] = await Promise.all([
          fetchAuthMe(token).catch(() => null),
          listWorkflowRuns(token, { limit: 10 }).catch(() => []),
          listWorkflowApprovals(token).catch(() => []),
        ]);
        if (me) setAuthMe(me);
        setRuns(nextRuns);
        setApprovals(nextApprovals);
      }
    } finally {
      setStatusLoading(false);
    }
  }, [dataMode, getAccessToken]);

  useEffect(() => {
    void refreshDiagnostics();
  }, [refreshDiagnostics]);

  const blockers = useMemo(() => {
    const items = [...(wsStatus?.blockers ?? []), ...(terminalStatus?.blockers ?? [])];
    return [...new Set(items)];
  }, [terminalStatus?.blockers, wsStatus?.blockers]);

  const isBackendReady = dataMode === 'remote' && Boolean(getAccessToken());

  const toggleDetails = useCallback((id: string) => {
    setExpandedDetails((prev) => ({ ...prev, [id]: !prev[id] }));
  }, []);

  const handleCopyText = useCallback(
    async (key: string, text: string, successLabel = 'คัดลอกข้อความแล้ว') => {
      let copied = false;
      try {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
          await navigator.clipboard.writeText(text);
          copied = true;
        }
      } catch {
        copied = false;
      }

      if (!copied) {
        try {
          const textarea = document.createElement('textarea');
          textarea.value = text;
          textarea.setAttribute('readonly', '');
          textarea.style.position = 'fixed';
          textarea.style.opacity = '0';
          textarea.style.pointerEvents = 'none';
          document.body.appendChild(textarea);
          textarea.select();
          copied = document.execCommand('copy');
          document.body.removeChild(textarea);
        } catch {
          copied = false;
        }
      }

      if (copied) {
        setCopiedKey(key);
        if (copyResetTimerRef.current !== null) {
          window.clearTimeout(copyResetTimerRef.current);
        }
        copyResetTimerRef.current = window.setTimeout(() => {
          setCopiedKey((current) => (current === key ? null : current));
        }, 2000);
        onNotify(successLabel);
      } else {
        onNotify('คัดลอกไม่สำเร็จ');
      }
    },
    [onNotify],
  );

  const handleLoadRun = useCallback(
    async (runId: string) => {
      const token = getAccessToken();
      if (!token) {
        appendMessage({
          role: 'agent',
          status: 'BLOCKED',
          text: 'AUTH_NOT_CONFIGURED: กรุณาเข้าสู่ระบบก่อนตรวจสอบรายละเอียดงาน',
        });
        return;
      }
      const startedAt = startPhase(`กำลังโหลดรายละเอียดงาน ${runId.slice(0, 8)}…`);
      try {
        const detail = await getWorkflowRun(token, runId);
        setActiveRun(detail);
        const mapped = mapRunStateToDisplay(detail.state);
        appendMessage({
          role: 'agent',
          status: mapped,
          runId: detail.id,
          durationMs: Date.now() - startedAt,
          text: `งาน ${detail.id.slice(0, 8)} (${detail.goal || detail.template}) · สถานะ: ${mapped} (${detail.state})${detail.error ? ` · ${detail.error}` : ''}`,
          details: safePrettyJson(detail),
        });
      } catch (err) {
        appendMessage({
          role: 'agent',
          status: 'FAILED',
          durationMs: Date.now() - startedAt,
          text: formatError(err),
        });
      } finally {
        endPhase();
      }
    },
    [appendMessage, endPhase, getAccessToken, startPhase],
  );

  const handleSubmitPlan = useCallback(
    async (plan: PendingPlan) => {
      const token = getAccessToken();
      if (!token || dataMode !== 'remote') {
        appendMessage({
          role: 'agent',
          status: 'BLOCKED',
          text: 'ไม่สามารถเริ่มรันจริงได้: ยังไม่ได้เชื่อมต่อ Remote Workspace หรือเข้าสู่ระบบ',
          blockers,
        });
        return;
      }
      const startedAt = startPhase(`กำลังส่งแผน "${plan.goal}" เข้า Orchestrator…`);
      try {
        const submitInput: Record<string, unknown> = {};
        if (plan.attachedFileIds && plan.attachedFileIds.length > 0) {
          submitInput.files = plan.attachedFileIds.map((fileId) => ({ fileId }));
        }
        const response = await submitWorkflowGoal(token, {
          projectId: plan.projectId,
          goal: plan.goal,
          input: submitInput,
          idempotencyKey: `chat-${makeId()}`,
        });
        const createdRun =
          response.run && typeof response.run === 'object' && !Array.isArray(response.run)
            ? (response.run as Record<string, unknown>)
            : null;
        if (createdRun && typeof createdRun.id === 'string') {
          const detail = await getWorkflowRun(token, createdRun.id).catch(() => null);
          if (detail) setActiveRun(detail);
          const stateStr = detail?.state ?? String(createdRun.state ?? 'queued');
          appendMessage({
            role: 'agent',
            status: mapRunStateToDisplay(stateStr),
            runId: createdRun.id,
            durationMs: Date.now() - startedAt,
            text: `ส่งแผน "${plan.goal}" เข้า Orchestrator แล้ว (Run ${createdRun.id.slice(0, 8)} · ${stateStr})`,
            details: safePrettyJson(detail ?? response),
          });
        } else {
          appendMessage({
            role: 'agent',
            status: 'QUEUED',
            durationMs: Date.now() - startedAt,
            text: `ส่งเป้าหมาย "${plan.goal}" เข้า Orchestrator แล้ว`,
            details: safePrettyJson(response),
          });
        }
        onNotify('ส่งแผนงานเข้า Orchestrator แล้ว');
        await refreshDiagnostics();
      } catch (err) {
        const message = formatError(err);
        appendMessage({
          role: 'agent',
          status: 'FAILED',
          durationMs: Date.now() - startedAt,
          text: `เริ่มรันไม่สำเร็จ: ${message}`,
        });
        onNotify(message);
      } finally {
        endPhase();
      }
    },
    [appendMessage, blockers, dataMode, endPhase, getAccessToken, onNotify, refreshDiagnostics, startPhase],
  );

  const handleApprovalDecision = useCallback(
    async (approval: WorkflowApproval, decision: 'approved' | 'rejected') => {
      const token = getAccessToken();
      if (!token) return;
      const startedAt = startPhase(
        decision === 'approved'
          ? `กำลังบันทึกการอนุมัติขั้นตอน ${approval.stepKey}…`
          : `กำลังบันทึกการปฏิเสธขั้นตอน ${approval.stepKey}…`,
      );
      try {
        await decideWorkflowApproval(token, approval.runId, approval.stepKey, decision);
        const detail = await getWorkflowRun(token, approval.runId).catch(() => null);
        if (detail) setActiveRun(detail);
        appendMessage({
          role: 'agent',
          status: detail
            ? mapRunStateToDisplay(detail.state)
            : decision === 'approved'
              ? 'RUNNING'
              : 'CANCELLED',
          runId: approval.runId,
          durationMs: Date.now() - startedAt,
          text:
            decision === 'approved'
              ? `Admin อนุมัติขั้นตอน ${approval.stepKey} ของงาน ${approval.runId.slice(0, 8)} แล้ว`
              : `Admin ปฏิเสธขั้นตอน ${approval.stepKey} ของงาน ${approval.runId.slice(0, 8)} แล้ว`,
        });
        onNotify(decision === 'approved' ? 'อนุมัติขั้นตอนแล้ว' : 'ปฏิเสธขั้นตอนแล้ว');
        await refreshDiagnostics();
      } catch (err) {
        const message = formatError(err);
        appendMessage({
          role: 'agent',
          status: 'FAILED',
          durationMs: Date.now() - startedAt,
          text: `บันทึกคำตัดสินไม่สำเร็จ: ${message}`,
        });
        onNotify(message);
      } finally {
        endPhase();
      }
    },
    [appendMessage, endPhase, getAccessToken, onNotify, refreshDiagnostics, startPhase],
  );

  const handleRunControl = useCallback(
    async (runId: string, action: 'cancel' | 'resume') => {
      const token = getAccessToken();
      if (!token) return;
      const startedAt = startPhase(
        action === 'cancel'
          ? `กำลังส่งคำสั่งยกเลิกงาน ${runId.slice(0, 8)}…`
          : `กำลังส่งคำสั่ง Resume งาน ${runId.slice(0, 8)}…`,
      );
      try {
        if (action === 'cancel') {
          await cancelWorkflowRun(token, runId);
          onNotify('ส่งคำสั่งยกเลิกงานแล้ว');
        } else {
          await resumeWorkflowRun(token, runId);
          onNotify('ส่งคำสั่ง Resume ไปยัง Orchestrator แล้ว');
        }
        await handleLoadRun(runId);
        await refreshDiagnostics();
      } catch (err) {
        const message = formatError(err);
        appendMessage({
          role: 'agent',
          status: 'FAILED',
          durationMs: Date.now() - startedAt,
          text: message,
        });
        onNotify(message);
      } finally {
        endPhase();
      }
    },
    [appendMessage, endPhase, getAccessToken, handleLoadRun, onNotify, refreshDiagnostics, startPhase],
  );

  const sendText = useCallback(
    async (raw: string, explicitAttachments?: AttachedArtifact[]) => {
      const trimmed = raw.trim();
      const outgoingAttachments = explicitAttachments ?? attachments;
      if (!trimmed || busy) return;

      setInput('');
      setPickerOpen(false);
      setShortcutBarOpen(false);
      setPreviewDraftId(null);
      if (!explicitAttachments && attachments.length > 0) {
        setAttachments([]);
      }

      appendMessage({
        role: 'user',
        text: trimmed,
        attachments: outgoingAttachments.length > 0 ? outgoingAttachments : undefined,
      });

      const realAttachedFileIds = outgoingAttachments
        .filter(
          (item) =>
            item.source === 'workspace' &&
            Boolean(item.workspaceFileId) &&
            !item.isDemoData &&
            (!item.projectId || !projectId || item.projectId === projectId),
        )
        .map((item) => item.workspaceFileId as string);
      const localOrDemoAttachments = outgoingAttachments.filter(
        (item) => item.source === 'local' || item.isDemoData,
      );

      // 1. Refuse chat-text approvals (ApprovalGate invariant)
      if (APPROVAL_WORD_RE.test(trimmed)) {
        appendMessage({
          role: 'agent',
          status: 'POLICY',
          text: 'ข้อความในแชทไม่สามารถใช้อนุมัติงานได้ ตามนโยบาย ApprovalGate ผู้ดูแลระบบ (Admin) ต้องกดปุ่มอนุมัติ/ปฏิเสธที่การ์ด ApprovalGate โดยตรงเท่านั้น',
        });
        return;
      }

      // 2. Real backend status query
      if (/^(?:status|สถานะ|ตรวจสถานะ)$/i.test(trimmed)) {
        const startedAt = startPhase('กำลังตรวจสอบสถานะ Workspace และ Terminal Backend…');
        try {
          const [ws, term] = await Promise.all([
            fetchWorkspaceStatus({ timeoutMs: 5000 }).catch(() => null),
            fetchBackendTerminalStatus().catch(() => null),
          ]);
          setWsStatus(ws);
          setTerminalStatus(term);
          const liveBlockers = [...new Set([...(ws?.blockers ?? []), ...(term?.blockers ?? [])])];
          appendMessage({
            role: 'agent',
            status: liveBlockers.length > 0 ? 'BLOCKED' : 'COMPLETED',
            durationMs: Date.now() - startedAt,
            text:
              liveBlockers.length > 0
                ? 'BLOCKED · ยังไม่มีสิทธิ์ติดต่อ Backend จริง หรือระบบยังไม่พร้อมทำงาน (Fail-closed)'
                : 'Backend พร้อมทำงานแล้ว',
            blockers: liveBlockers,
            details: safePrettyJson({ workspace: ws, terminal: term }),
          });
        } finally {
          endPhase();
        }
        return;
      }

      // 3. Shell command routing → real Terminal view (never fake output)
      if (SHELL_PREFIX_RE.test(trimmed)) {
        appendMessage({
          role: 'agent',
          status: 'POLICY',
          text: `คำสั่ง "${trimmed}" เป็นคำสั่ง Shell กรุณารันในส่วน Terminal ด้านล่างที่เชื่อมต่อ Worker และ ApprovalGate จริงเท่านั้น`,
          terminalHint: true,
        });
        return;
      }

      // 3b. Spec-driven deterministic App Builder Plan (asks clarification if ambiguous; never writes before ApprovalGate button!)
      if (isAppBuildIntent(trimmed)) {
        const startedAt = startPhase('กำลังสร้างแผน AppBuilder จาก Spec…');
        try {
          const planRes = await createAppPlan(trimmed);
          if (planRes.ambiguous) {
            appendMessage({
              role: 'agent',
              status: 'POLICY',
              durationMs: Date.now() - startedAt,
              text:
                'ข้อมูลยังไม่พอสำหรับสร้างแอป (ระบบไม่เดาและยังไม่สร้างไฟล์ใดๆ) พิมพ์รายละเอียดเพิ่ม หรือปรับ AppSpec ด้านล่างได้ทันที:\n' +
                planRes.clarificationQuestions.map((q, i) => `${i + 1}. ${q}`).join('\n'),
              needsSpecEditor: true,
            });
          } else {
            const plan = planRes.plan;
            appendMessage({
              role: 'agent',
              status: 'PLAN',
              durationMs: Date.now() - startedAt,
              text: `สร้างแผน ${plan.appName} จาก Spec ที่กำหนดไว้ชัดเจนแล้ว (${plan.files.length} ไฟล์) — approved=false · ยังไม่ได้สร้างไฟล์จริง กรุณาตรวจสอบและกดปุ่ม "อนุมัติสร้างไฟล์จริง (ApprovalGate)" ด้านล่าง`,
              appPlan: plan,
            });
          }
        } catch (err) {
          appendMessage({
            role: 'agent',
            status: 'FAILED',
            durationMs: Date.now() - startedAt,
            text: `สร้างแผนเทมเพลตไม่สำเร็จ: ${formatError(err)}`,
          });
        } finally {
          endPhase();
        }
        return;
      }

      // 4. Require Remote Auth for real planner/tools/history/evidence endpoints
      const token = getAccessToken();
      if (dataMode !== 'remote' || !token) {
        const liveBlockers = blockers.length > 0 ? blockers : ['AUTH_NOT_CONFIGURED'];
        const attachHint =
          outgoingAttachments.length > 0
            ? `\n(บันทึกไฟล์แนบ ${outgoingAttachments.length} รายการไว้ในข้อความแชทเพื่อพรีวิวแล้ว — ต้องเชื่อม Remote Backend ก่อนส่งให้ Planner)`
            : '';
        appendMessage({
          role: 'agent',
          status: 'BLOCKED',
          text:
            'BLOCKED · ยังไม่มีสิทธิ์ติดต่อ Backend จริง กรุณาตั้งค่า OIDC และ PostgreSQL (DATABASE_URL, ZYRQUEN_AUTH_*) แล้วเข้าสู่ระบบในหน้าตั้งค่า' +
            attachHint,
          blockers: liveBlockers,
        });
        return;
      }

      // 5. Tools listing
      if (/^(?:tools|เครื่องมือ|list tools)$/i.test(trimmed)) {
        const startedAt = startPhase('กำลังดึงรายการ Registered Tools…');
        try {
          const res = await listWorkflowTools(token);
          appendMessage({
            role: 'agent',
            status: 'COMPLETED',
            durationMs: Date.now() - startedAt,
            text: `Registered Tools จาก Backend Registry ทั้งหมด ${res.summary.total} รายการ (Read-only ${res.summary.readOnly} · Write ต้องอนุมัติ ${res.summary.writeApprovalRequired})`,
            details: safePrettyJson(res),
          });
        } catch (err) {
          appendMessage({
            role: 'agent',
            status: 'FAILED',
            durationMs: Date.now() - startedAt,
            text: formatError(err),
          });
        } finally {
          endPhase();
        }
        return;
      }

      // 6. Execution history
      if (/^(?:history|runs|ประวัติ|ประวัติงาน)$/i.test(trimmed)) {
        const startedAt = startPhase('กำลังดึงประวัติ Workflow Runs และ Terminal Audit…');
        try {
          const [wfRuns, termHistory] = await Promise.all([
            listWorkflowRuns(token, { limit: 15 }),
            fetchTerminalHistory(token, { projectId: projectId || undefined, limit: 10 }).catch(
              () => [] as TerminalHistoryRecord[],
            ),
          ]);
          setRuns(wfRuns);
          appendMessage({
            role: 'agent',
            status: 'COMPLETED',
            durationMs: Date.now() - startedAt,
            text: `พบประวัติ Workflow ${wfRuns.length} รายการ และประวัติ Terminal Audit ${termHistory.length} รายการ`,
            details: safePrettyJson({ workflowRuns: wfRuns, terminalHistory: termHistory }),
          });
        } catch (err) {
          appendMessage({
            role: 'agent',
            status: 'FAILED',
            durationMs: Date.now() - startedAt,
            text: formatError(err),
          });
        } finally {
          endPhase();
        }
        return;
      }

      // 7. Workspace diff / evidence
      if (/^(?:diff|evidence|หลักฐาน|ตรวจสอบไฟล์)$/i.test(trimmed)) {
        if (!projectId) {
          appendMessage({
            role: 'agent',
            status: 'BLOCKED',
            text: 'กรุณาเลือกโปรเจกต์จริงก่อนตรวจสอบหลักฐาน (Evidence)',
          });
          return;
        }
        const startedAt = startPhase(`กำลังตรวจหลักฐาน Workspace โปรเจกต์ ${projectId.slice(0, 8)}…`);
        try {
          const evidence: WorkspaceEvidence = await fetchTerminalEvidence(token, projectId);
          appendMessage({
            role: 'agent',
            status: 'COMPLETED',
            durationMs: Date.now() - startedAt,
            text: `หลักฐาน Workspace โปรเจกต์ ${projectId}: ${evidence.files.length} ไฟล์ · Git ${evidence.git.available ? `${evidence.git.statusShort.length} รายการเปลี่ยนแปลง` : 'ไม่พร้อมใช้งาน'}`,
            details: safePrettyJson(evidence),
          });
        } catch (err) {
          appendMessage({
            role: 'agent',
            status: 'FAILED',
            durationMs: Date.now() - startedAt,
            text: formatError(err),
          });
        } finally {
          endPhase();
        }
        return;
      }

      // 8. Natural-language goal → Real Backend Planner (never auto-executes)
      if (!projectId) {
        appendMessage({
          role: 'agent',
          status: 'BLOCKED',
          text: 'ไม่พบโปรเจกต์จริงสำหรับวางแผนงาน กรุณาสร้างหรือเลือกโปรเจกต์จริงก่อนส่งเป้าหมาย',
        });
        return;
      }

      const startedAt = startPhase(
        realAttachedFileIds.length > 0
          ? `กำลังสร้างแผนงานพร้อมไฟล์แนบ ${realAttachedFileIds.length} ไฟล์…`
          : 'กำลังสร้างแผนงานจาก Backend Planner…',
      );
      try {
        const planInput: Record<string, unknown> = {};
        if (realAttachedFileIds.length > 0) {
          planInput.files = realAttachedFileIds.map((fileId) => ({ fileId }));
        }
        const planPayload = await planWorkflowGoal(token, {
          projectId,
          goal: trimmed,
          input: planInput,
        });
        const steps = extractPlanSteps(planPayload);
        const pendingPlan: PendingPlan = {
          projectId,
          goal: trimmed,
          routedTemplate: String(planPayload.routedTemplate ?? 'unknown'),
          routeReason:
            typeof planPayload.routeReason === 'string' ? planPayload.routeReason : undefined,
          steps,
          raw: planPayload,
          attachedFileIds: realAttachedFileIds,
          attachedFileNames: outgoingAttachments
            .filter((item) => item.source === 'workspace' && !item.isDemoData)
            .map((item) => item.name),
        };
        const skippedNote =
          localOrDemoAttachments.length > 0
            ? ` (ไฟล์เครื่อง/Demo ${localOrDemoAttachments.length} ไฟล์เก็บไว้เพื่อพรีวิวเท่านั้น ไม่ได้ส่งเข้า Backend จริง)`
            : '';
        appendMessage({
          role: 'agent',
          status: 'PLAN',
          durationMs: Date.now() - startedAt,
          text: `สร้างแผนงานจาก Backend Planner แล้ว (${steps.length} ขั้นตอน · template: ${pendingPlan.routedTemplate}${realAttachedFileIds.length > 0 ? ` · แนบไฟล์ ${realAttachedFileIds.length} รายการ` : ''})${skippedNote} — ยังไม่ได้เริ่ม Execute กด "เริ่มรันตามแผน" เพื่อส่งเข้า Orchestrator`,
          plan: pendingPlan,
          details: safePrettyJson(planPayload),
        });
      } catch (err) {
        appendMessage({
          role: 'agent',
          status: 'FAILED',
          durationMs: Date.now() - startedAt,
          text: `Planner ไม่สามารถวางแผนเป้าหมายนี้ได้: ${formatError(err)}`,
        });
      } finally {
        endPhase();
      }
    },
    [appendMessage, attachments, blockers, busy, dataMode, endPhase, getAccessToken, projectId, startPhase],
  );

  const applyShortcut = useCallback(
    (shortcut: PromptShortcut) => {
      if (shortcut.autoSend) {
        void sendText(shortcut.prompt);
      } else {
        setInput(shortcut.prompt);
        setShortcutBarOpen(false);
        composerInputRef.current?.focus();
      }
    },
    [sendText],
  );

  return (
    <div className="rounded-2xl border border-[rgba(148,163,214,0.18)] bg-[#0b0f1f] overflow-hidden flex flex-col h-[calc(100dvh-10.25rem)] min-h-[420px]">
      {/* Compact Single-Line Agent Header */}
      <div className="flex items-center justify-between gap-2 px-3 py-2 border-b border-[rgba(148,163,214,0.14)] bg-[#0f1428] shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <div className="w-6 h-6 rounded-md bg-[#6d4aff]/20 border border-[#7c5cff]/40 flex items-center justify-center shrink-0">
            <Bot className="w-3.5 h-3.5 text-[#a78bfa]" />
          </div>
          <span className="text-xs sm:text-sm font-semibold text-white truncate">ZYRQUEN Agent</span>
          <span
            className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[9.5px] font-semibold tracking-wide shrink-0 ${
              isBackendReady
                ? 'border-emerald-400/35 bg-emerald-950/40 text-emerald-300'
                : 'border-red-400/40 bg-red-950/45 text-red-300'
            }`}
          >
            {isBackendReady ? 'READY' : 'BLOCKED'}
          </span>
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            disabled={busy || messages.length === 0}
            onClick={() => {
              setMessages([]);
              setExpandedDetails({});
              onNotify('ล้างประวัติข้อความแชทแล้ว');
            }}
            aria-label="ล้างประวัติข้อความแชท"
            title="ล้างประวัติข้อความแชท"
            className="inline-flex items-center gap-1 rounded-md border border-[rgba(148,163,214,0.2)] bg-[#13192f] px-2 py-1 text-[10.5px] font-medium text-[#cbd5e1] hover:bg-[#1c2544] hover:text-white disabled:opacity-40 cursor-pointer whitespace-nowrap"
          >
            <Trash2 className="w-3 h-3" />
            <span>ล้างแชท</span>
          </button>
          {onOpenSettings && (
            <button
              type="button"
              onClick={onOpenSettings}
              className="hidden sm:inline-flex rounded-md border border-[rgba(148,163,214,0.2)] bg-[#13192f] px-2 py-1 text-[10.5px] font-medium text-[#cbd5e1] hover:bg-[#1c2544] cursor-pointer whitespace-nowrap"
            >
              ตั้งค่า
            </button>
          )}
          {onOpenTerminal && (
            <button
              type="button"
              onClick={onOpenTerminal}
              className="inline-flex items-center gap-1 rounded-md border border-[rgba(148,163,214,0.2)] bg-[#13192f] px-2 py-1 text-[10.5px] font-medium text-[#e2e8ff] hover:bg-[#1c2544] cursor-pointer whitespace-nowrap"
            >
              <Terminal className="w-3 h-3" />
              <span>Terminal</span>
            </button>
          )}
          <button
            type="button"
            onClick={() => void refreshDiagnostics()}
            disabled={statusLoading}
            aria-label="รีเฟรชสถานะ"
            className="inline-flex items-center justify-center rounded-md border border-[rgba(148,163,214,0.2)] bg-[#13192f] p-1 text-[#cbd5e1] hover:bg-[#1c2544] disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`w-3 h-3 ${statusLoading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Compositor-only live request hairline while streaming/waiting on real backend */}
      {streamingPhase && (
        <div
          className="stream-progress-track shrink-0"
          role="progressbar"
          aria-label={streamingPhase.label}
        >
          <div className="stream-progress-bar" />
        </div>
      )}

      {/* Collapsible Single-Line Fail-closed Blocker Banner */}
      {!isBackendReady && (
        <div className="border-b border-red-400/20 bg-[#1a1019] shrink-0">
          <button
            type="button"
            onClick={() => setBlockersExpanded((prev) => !prev)}
            className="w-full px-3 py-1.5 flex items-center justify-between gap-2 text-left cursor-pointer hover:bg-[#231421] transition-colors"
            aria-expanded={blockersExpanded}
          >
            <span className="flex items-center gap-1.5 text-[11px] font-medium text-red-200 truncate">
              <AlertTriangle className="w-3 h-3 shrink-0 text-red-300" />
              <span className="truncate">
                BLOCKED · เงื่อนไขค้าง {blockers.length > 0 ? blockers.length : 1} รายการ
              </span>
            </span>
            {blockersExpanded ? (
              <ChevronUp className="w-3.5 h-3.5 text-red-300 shrink-0" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-red-300 shrink-0" />
            )}
          </button>
          {blockersExpanded && (
            <div className="px-3 pb-2.5 pt-0.5 space-y-1.5">
              <p
                className="text-[10px] leading-relaxed text-red-200/85 break-words"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                {blockers.length > 0 ? blockers.join(', ') : 'AUTH_NOT_CONFIGURED'}
              </p>
              {onOpenSettings && (
                <button
                  type="button"
                  onClick={onOpenSettings}
                  className="text-[10.5px] font-medium text-[#c4b5fd] hover:text-white underline cursor-pointer"
                >
                  ไปหน้าตั้งค่าเพื่อเชื่อมต่อ
                </button>
              )}
            </div>
          )}
        </div>
      )}

      {/* Pending Approvals (explicit Admin buttons only) */}
      {approvals.length > 0 && (
        <div className="px-4 py-3 border-b border-amber-400/25 bg-[#171525] space-y-2">
          <p className="flex items-center gap-1.5 text-xs font-semibold text-amber-200">
            <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
            <span>รอการอนุมัติ ApprovalGate ({approvals.length})</span>
          </p>
          <div className="space-y-2">
            {approvals.map((approval) => (
              <div
                key={`${approval.runId}:${approval.stepKey}`}
                className="rounded-xl border border-amber-400/25 bg-[#0a0f20] p-2.5 text-xs flex flex-wrap items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <p className="font-medium text-white truncate">
                    {approval.title ?? approval.toolName ?? approval.stepKey}
                  </p>
                  <p
                    className="text-[10px] text-[#8f9bc2]"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  >
                    run {approval.runId.slice(0, 8)} · step {approval.stepKey}
                  </p>
                </div>
                {authMe?.isAdmin ? (
                  <div className="flex gap-1.5">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleApprovalDecision(approval, 'approved')}
                      className="inline-flex items-center gap-1 rounded-lg border border-emerald-400/40 bg-emerald-950/45 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-900/50 disabled:opacity-50 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3 h-3" />
                      <span>อนุมัติ</span>
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void handleApprovalDecision(approval, 'rejected')}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-400/40 bg-red-950/45 px-2.5 py-1 text-[11px] font-medium text-red-200 hover:bg-red-900/50 disabled:opacity-50 cursor-pointer"
                    >
                      <XCircle className="w-3 h-3" />
                      <span>ปฏิเสธ</span>
                    </button>
                  </div>
                ) : (
                  <span className="inline-flex items-center gap-1 text-[10px] text-amber-200">
                    <Clock className="w-3 h-3" />
                    Admin เท่านั้น
                  </span>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Main Chat Body (fills remaining viewport height) */}
      <div className="flex-1 min-h-0 overflow-y-auto px-3.5 py-3 flex flex-col">
        {messages.length === 0 ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center py-3 px-2 space-y-2">
            <div className="w-9 h-9 rounded-xl bg-[#1a1638] border border-[#7c5cff]/40 flex items-center justify-center">
              <Bot className="w-4 h-4 text-[#a78bfa]" />
            </div>
            <h2 className="text-sm sm:text-base font-semibold text-white">
              สั่งงาน ZYRQUEN Agent ได้ทันที
            </h2>
            <p className="max-w-md text-[11px] sm:text-xs text-[#9aa7cc] leading-snug">
              เชื่อม Planner, Orchestrator, Tools และ ApprovalGate จริง
            </p>
            <div className="flex flex-wrap items-center justify-center gap-1.5 pt-1">
              {QUICK_CHIPS.map((chip) => (
                <button
                  key={chip.id}
                  type="button"
                  disabled={busy}
                  onClick={() => applyShortcut(chip)}
                  title={chip.description}
                  className="rounded-lg border border-[rgba(148,163,214,0.24)] bg-[#13192f] px-3 py-1.5 text-[11px] font-medium text-[#dce4ff] hover:border-[#7c5cff]/70 hover:bg-[#1a2240] disabled:opacity-45 transition-colors cursor-pointer whitespace-nowrap"
                >
                  {chip.label}
                </button>
              ))}
            </div>
            <p className="text-[10.5px] text-[#707c9e]">
              พิมพ์ <span className="text-[#a78bfa]" style={{ fontFamily: 'var(--font-mono)' }}>/</span> เพื่อเปิดเมนูลัด หรือกดไอคอนคลิปหนีบกระดาษเพื่อแนบไฟล์จาก Workspace
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {messages.map((msg) => {
              const isUser = msg.role === 'user';
              const meta = msg.status ? statusMeta(msg.status) : null;
              const isExpanded = Boolean(expandedDetails[msg.id]);

              return (
                <div
                  key={msg.id}
                  className={`flex gap-2.5 ${isUser ? 'justify-end' : 'justify-start'}`}
                >
                  {!isUser && (
                    <div className="w-7 h-7 rounded-lg bg-[#19213d] border border-[rgba(148,163,214,0.18)] flex items-center justify-center shrink-0 mt-0.5">
                      <Bot className="w-3.5 h-3.5 text-[#a78bfa]" />
                    </div>
                  )}

                  <div
                    className={`max-w-[88%] sm:max-w-[82%] rounded-2xl px-3.5 py-2.5 text-xs sm:text-sm space-y-2 ${
                      isUser
                        ? 'bg-[#5b4ce8] text-white'
                        : 'bg-[#121830] border border-[rgba(148,163,214,0.18)] text-[#e2e8ff]'
                    }`}
                  >
                    {meta && (
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex items-center rounded-md border px-1.5 py-0.5 text-[10px] font-semibold tracking-wide ${meta.className}`}
                        >
                          {meta.label}
                        </span>
                      </div>
                    )}

                    <p className="leading-relaxed whitespace-pre-wrap break-words">{msg.text}</p>

                    {msg.attachments && msg.attachments.length > 0 && (
                      <div className="space-y-1.5 pt-0.5">
                        {msg.attachments.map((artifact) => {
                          const previewKey = `${msg.id}:${artifact.id}`;
                          const isArtifactOpen = Boolean(expandedArtifacts[previewKey]);
                          return (
                            <div
                              key={artifact.id}
                              className={`rounded-lg border px-2.5 py-1.5 text-[11px] ${
                                isUser
                                  ? 'border-white/25 bg-black/20 text-white'
                                  : 'border-[rgba(148,163,214,0.18)] bg-[#090d1a] text-[#dce4ff]'
                              }`}
                            >
                              <button
                                type="button"
                                onClick={() =>
                                  setExpandedArtifacts((prev) => ({
                                    ...prev,
                                    [previewKey]: !prev[previewKey],
                                  }))
                                }
                                className="w-full flex items-center justify-between gap-2 text-left cursor-pointer"
                              >
                                <span className="flex items-center gap-1.5 min-w-0">
                                  <FileText className="w-3.5 h-3.5 shrink-0 opacity-85" />
                                  <span className="truncate font-medium">{artifact.name}</span>
                                </span>
                                <span className="text-[10px] opacity-80 shrink-0 tabular-nums">
                                  {artifact.format} · {formatCompactBytes(artifact.sizeBytes)}
                                  {artifact.source === 'local' ? ' · Local' : artifact.isDemoData ? ' · Demo' : ''}
                                </span>
                              </button>
                              {isArtifactOpen && (
                                <pre
                                  className="mt-1.5 max-h-40 overflow-auto rounded bg-black/35 p-2 text-[10px] text-[#e2e8ff] whitespace-pre-wrap break-words"
                                  style={{ fontFamily: 'var(--font-mono)' }}
                                >
                                  {artifact.contentPreview || '(ไฟล์ว่าง)'}
                                </pre>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {msg.blockers && msg.blockers.length > 0 && (
                      <p
                        className="text-[10px] leading-relaxed text-amber-200/90 break-words bg-[#090d1a] rounded-lg border border-amber-400/20 px-2.5 py-1.5"
                        style={{ fontFamily: 'var(--font-mono)' }}
                      >
                        {msg.blockers.join(', ')}
                      </p>
                    )}

                    {msg.terminalHint && onOpenTerminal && (
                      <button
                        type="button"
                        onClick={onOpenTerminal}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-sky-400/35 bg-sky-950/35 px-3 py-1 text-xs font-medium text-sky-200 hover:bg-sky-900/45 cursor-pointer"
                      >
                        <Terminal className="w-3.5 h-3.5" />
                        <span>เปิดหน้า Terminal เต็ม</span>
                      </button>
                    )}

                    {msg.needsSpecEditor && (
                      <AppSpecInlineEditor
                        busy={busy}
                        submitLabel="สร้างแผนจาก Spec นี้ (PLAN)"
                        onSubmitSpec={(spec: AppSpec) => {
                          setBusy(true);
                          void createAppPlan(spec.appName, spec.workspaceId, spec)
                            .then((res) => {
                              if (!res.ambiguous) {
                                appendMessage({
                                  role: 'agent',
                                  status: 'PLAN',
                                  text: `สร้างแผน ${res.plan.appName} จาก AppSpec แล้ว (${res.plan.files.length} ไฟล์) — approved=false · กดปุ่ม ApprovalGate ด้านล่างเพื่อสร้างไฟล์จริง`,
                                  appPlan: res.plan,
                                });
                              }
                            })
                            .catch((err) => {
                              appendMessage({
                                role: 'agent',
                                status: 'FAILED',
                                text: `สร้างแผนจาก Spec ไม่สำเร็จ: ${formatError(err)}`,
                              });
                            })
                            .finally(() => setBusy(false));
                        }}
                      />
                    )}

                    {msg.appPlan && (
                      <AppBuilderPlanCard
                        plan={msg.appPlan}
                        busy={busy}
                        applied={Boolean(appliedPlans[msg.appPlan.planId])}
                        onReviseSpec={(nextSpec) => {
                          setBusy(true);
                          void createAppPlan(nextSpec.appName, nextSpec.workspaceId, nextSpec)
                            .then((res) => {
                              if (!res.ambiguous) {
                                appendMessage({
                                  role: 'agent',
                                  status: 'PLAN',
                                  text: `อัปเดตแผน ${res.plan.appName} ตาม AppSpec ใหม่แล้ว (${res.plan.files.length} ไฟล์) — approved=false`,
                                  appPlan: res.plan,
                                });
                              }
                            })
                            .catch((err) => {
                              appendMessage({
                                role: 'agent',
                                status: 'FAILED',
                                text: `อัปเดตแผนไม่สำเร็จ: ${formatError(err)}`,
                              });
                            })
                            .finally(() => setBusy(false));
                        }}
                        onApproveApply={(plan) => {
                          setBusy(true);
                          void applyAppPlan({
                            workspaceId: plan.workspaceId,
                            planId: plan.planId,
                            planSha256: plan.planSha256,
                            confirmedByButton: true,
                          })
                            .then((result) => {
                              setAppliedPlans((prev) => ({ ...prev, [plan.planId]: true }));
                              appendMessage({
                                role: 'agent',
                                status: result.buildGate.ready ? 'COMPLETED' : 'BLOCKED',
                                text: result.buildGate.ready
                                  ? `สร้างไฟล์แอปจริงครบ ${result.files.length} ไฟล์แล้ว พร้อม Snapshot และ Diff`
                                  : `สร้างไฟล์แอปจริงครบ ${result.files.length} ไฟล์แล้ว พร้อม Snapshot, Diff และ SHA-256 — กด "Live Preview" ดูตัวอย่างใน iframe ที่แยก Sandbox ได้เลย (Worker Build ยัง BLOCKED)`,
                                appResult: result,
                              });
                              onNotify(`สร้างไฟล์จริง ${result.files.length} ไฟล์ใน ${plan.workspaceId} แล้ว`);
                            })
                            .catch((err) => {
                              const message = formatError(err);
                              appendMessage({
                                role: 'agent',
                                status: 'FAILED',
                                text: `ApprovalGate / Apply ไม่สำเร็จ: ${message}`,
                              });
                              onNotify(message);
                            })
                            .finally(() => setBusy(false));
                        }}
                      />
                    )}

                    {msg.appResult && (
                      <AppBuilderResultCard
                        workspaceId={msg.appResult.snapshot.workspaceId}
                        initialResult={msg.appResult}
                        onNotify={onNotify}
                        onOpenInWorkspace={onOpenInWorkspace}
                      />
                    )}

                    {msg.plan && (
                      <div className="rounded-xl border border-[rgba(124,92,255,0.3)] bg-[#090e1c] p-3 space-y-2.5 text-xs">
                        <ol className="space-y-1.5">
                          {msg.plan.steps.map((step, idx) => (
                            <li
                              key={step.key ?? String(idx)}
                              className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-[#10162b] px-2.5 py-1.5"
                            >
                              <span className="min-w-0 break-words text-[#e2e8ff]">
                                {idx + 1}. {step.title ?? step.key ?? 'step'}
                              </span>
                              <span
                                className="text-[10px] text-[#9aa7cc] shrink-0"
                                style={{ fontFamily: 'var(--font-mono)' }}
                              >
                                {step.kind === 'approval' ? 'ApprovalGate' : step.toolName ?? 'tool'}
                              </span>
                            </li>
                          ))}
                        </ol>
                        <button
                          type="button"
                          disabled={busy || !isBackendReady}
                          onClick={() => void handleSubmitPlan(msg.plan!)}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] px-3 py-1.5 text-xs font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
                        >
                          <Play className="w-3.5 h-3.5" />
                          <span>เริ่มรันตามแผน</span>
                        </button>
                      </div>
                    )}

                    {msg.runId && (
                      <div className="flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleLoadRun(msg.runId!)}
                          className="inline-flex items-center gap-1 rounded-lg border border-[rgba(148,163,214,0.22)] bg-[#0a0f20] px-2 py-1 text-[11px] text-[#cbd5e1] hover:bg-[#19213d] cursor-pointer"
                        >
                          <RefreshCw className="w-3 h-3" />
                          <span>เช็คสถานะ</span>
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRunControl(msg.runId!, 'resume')}
                          className="inline-flex items-center gap-1 rounded-lg border border-[rgba(148,163,214,0.22)] bg-[#0a0f20] px-2 py-1 text-[11px] text-[#cbd5e1] hover:bg-[#19213d] cursor-pointer"
                        >
                          <RotateCcw className="w-3 h-3" />
                          <span>Resume</span>
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleRunControl(msg.runId!, 'cancel')}
                          className="inline-flex items-center gap-1 rounded-lg border border-[rgba(148,163,214,0.22)] bg-[#0a0f20] px-2 py-1 text-[11px] text-[#cbd5e1] hover:bg-[#19213d] cursor-pointer"
                        >
                          <Square className="w-3 h-3" />
                          <span>ยกเลิก</span>
                        </button>
                      </div>
                    )}

                    {msg.details && (
                      <div>
                        <button
                          type="button"
                          onClick={() => toggleDetails(msg.id)}
                          className="inline-flex items-center gap-1 text-[11px] text-[#a78bfa] hover:text-white cursor-pointer"
                        >
                          {isExpanded ? (
                            <>
                              <ChevronUp className="w-3 h-3" />
                              <span>ซ่อนรายละเอียดทางเทคนิค</span>
                            </>
                          ) : (
                            <>
                              <ChevronDown className="w-3 h-3" />
                              <span>ดูรายละเอียดทางเทคนิค</span>
                            </>
                          )}
                        </button>
                        {isExpanded && (
                          <div className="relative mt-1.5">
                            <button
                              type="button"
                              onClick={() =>
                                void handleCopyText(
                                  `${msg.id}:details`,
                                  msg.details!,
                                  'คัดลอกรายละเอียด JSON แล้ว',
                                )
                              }
                              aria-label="คัดลอกรายละเอียดทางเทคนิค"
                              title="คัดลอกรายละเอียดทางเทคนิค"
                              className={`absolute top-1.5 right-1.5 inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[10px] font-medium transition-colors cursor-pointer ${
                                copiedKey === `${msg.id}:details`
                                  ? 'border-emerald-400/40 bg-emerald-950/70 text-emerald-300'
                                  : 'border-[rgba(148,163,214,0.22)] bg-[#0f1428]/90 text-[#cbd5e1] hover:border-[#7c5cff]/50 hover:text-white'
                              }`}
                            >
                              {copiedKey === `${msg.id}:details` ? (
                                <>
                                  <Check className="w-2.5 h-2.5" />
                                  <span>คัดลอกแล้ว</span>
                                </>
                              ) : (
                                <>
                                  <Copy className="w-2.5 h-2.5" />
                                  <span>คัดลอก JSON</span>
                                </>
                              )}
                            </button>
                            <pre
                              className="max-h-48 overflow-auto rounded-lg bg-[#050812] p-2.5 pr-24 text-[10px] text-[#cbd5e1]"
                              style={{ fontFamily: 'var(--font-mono)' }}
                            >
                              {msg.details}
                            </pre>
                          </div>
                        )}
                      </div>
                    )}

                    <div className={`flex items-center gap-2 ${isUser ? 'justify-end' : 'justify-between'}`}>
                      <p
                        className={`text-[10px] tabular-nums ${
                          isUser ? 'text-white/75 text-right' : 'text-[#7f8cb0]'
                        }`}
                      >
                        {msg.createdAt}
                        {!isUser && typeof msg.durationMs === 'number'
                          ? ` · ${formatDurationMs(msg.durationMs)}`
                          : ''}
                      </p>
                      {!isUser && (
                        <button
                          type="button"
                          onClick={() => void handleCopyText(msg.id, msg.text, 'คัดลอกคำตอบแล้ว')}
                          aria-label={copiedKey === msg.id ? 'คัดลอกคำตอบแล้ว' : 'คัดลอกคำตอบ'}
                          title={copiedKey === msg.id ? 'คัดลอกแล้ว' : 'คัดลอกคำตอบ'}
                          className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10.5px] font-medium transition-colors cursor-pointer shrink-0 ${
                            copiedKey === msg.id
                              ? 'border-emerald-400/40 bg-emerald-950/45 text-emerald-300'
                              : 'border-[rgba(148,163,214,0.2)] bg-[#0b1022] text-[#a1abc7] hover:border-[#7c5cff]/55 hover:text-[#eef2ff]'
                          }`}
                        >
                          {copiedKey === msg.id ? (
                            <>
                              <Check className="w-3 h-3" />
                              <span>คัดลอกแล้ว</span>
                            </>
                          ) : (
                            <>
                              <Copy className="w-3 h-3" />
                              <span>คัดลอก</span>
                            </>
                          )}
                        </button>
                      )}
                    </div>
                  </div>

                  {isUser && (
                    <div className="w-7 h-7 rounded-lg bg-[#6d4aff]/25 border border-[#7c5cff]/40 flex items-center justify-center shrink-0 mt-0.5">
                      <User className="w-3.5 h-3.5 text-[#c7d2fe]" />
                    </div>
                  )}
                </div>
              );
            })}

            {streamingPhase && (
              <div
                className="flex gap-2.5 justify-start"
                role="status"
                aria-live="polite"
                aria-label={streamingPhase.label}
              >
                <div className="w-7 h-7 rounded-lg bg-[#19213d] border border-[#7c5cff]/35 flex items-center justify-center shrink-0 mt-0.5">
                  <Bot className="w-3.5 h-3.5 text-[#a78bfa]" />
                </div>
                <div className="max-w-[85%] rounded-2xl px-3.5 py-2.5 bg-[#121830] border border-[#7c5cff]/30 text-xs text-[#dce4ff] space-y-1.5">
                  <div className="flex items-center gap-2.5">
                    <span className="inline-flex items-center gap-1" aria-hidden="true">
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#a78bfa]" />
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#818cf8]" />
                      <span className="stream-dot w-1.5 h-1.5 rounded-full bg-[#60a5fa]" />
                    </span>
                    <span className="font-medium text-[#eef2ff]">{streamingPhase.label}</span>
                  </div>
                  <p className="text-[10px] text-[#8f9bc2] tabular-nums">
                    กำลังรอผลลัพธ์จริงจาก Backend · {formatDurationMs(streamElapsedMs)}
                  </p>
                </div>
              </div>
            )}

            <div ref={listEndRef} />
          </div>
        )}
      </div>

      {/* Interactive Popovers + Attached Artifacts Strip above Composer */}
      <div className="relative shrink-0 border-t border-[rgba(148,163,214,0.14)] bg-[#0f1428]">
        {/* Slash Command Menu */}
        {slashMatches.length > 0 && (
          <div
            role="listbox"
            aria-label="คำสั่งลัด Slash"
            className="absolute bottom-full left-2.5 right-2.5 mb-1.5 z-30 rounded-xl border border-[rgba(148,163,214,0.26)] bg-[#0d1224] shadow-xl overflow-hidden max-h-60 overflow-y-auto"
          >
            {slashMatches.map((item, idx) => (
              <button
                key={item.id}
                type="button"
                role="option"
                aria-selected={idx === slashIndex}
                onMouseEnter={() => setSlashIndex(idx)}
                onClick={() => applyShortcut(item)}
                className={`w-full px-3 py-2 text-left flex items-center justify-between gap-3 cursor-pointer transition-colors ${
                  idx === slashIndex ? 'bg-[#1b2444] text-white' : 'text-[#cbd5e1] hover:bg-[#141b35]'
                }`}
              >
                <div className="min-w-0">
                  <p className="text-xs font-medium truncate">
                    <span className="text-[#a78bfa] mr-2" style={{ fontFamily: 'var(--font-mono)' }}>
                      {item.command}
                    </span>
                    {item.label}
                  </p>
                  <p className="text-[10.5px] text-[#8f9bc2] truncate">{item.description}</p>
                </div>
                <span className="text-[10px] text-[#7f8cb0] shrink-0 whitespace-nowrap">
                  {item.autoSend ? 'ส่งทันที' : 'แทรกข้อความ'}
                </span>
              </button>
            ))}
          </div>
        )}

        {/* Workspace & Local Artifact Picker */}
        {pickerOpen && (
          <div className="absolute bottom-full left-2.5 right-2.5 sm:right-auto sm:w-[440px] mb-1.5 z-30 rounded-xl border border-[rgba(148,163,214,0.26)] bg-[#0d1224] shadow-xl p-3 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <div className="inline-flex rounded-lg bg-[#080c18] p-0.5 border border-[rgba(148,163,214,0.16)] gap-0.5">
                <button
                  type="button"
                  onClick={() => setPickerTab('workspace')}
                  className={`px-2.5 py-1 text-[11px] font-medium rounded-md cursor-pointer whitespace-nowrap ${
                    pickerTab === 'workspace' ? 'bg-[#6d4aff] text-white' : 'text-[#a1abc7] hover:text-white'
                  }`}
                >
                  ไฟล์ Workspace ({files.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab('local')}
                  className={`px-2.5 py-1 text-[11px] font-medium rounded-md cursor-pointer whitespace-nowrap ${
                    pickerTab === 'local' ? 'bg-[#6d4aff] text-white' : 'text-[#a1abc7] hover:text-white'
                  }`}
                >
                  ไฟล์จากเครื่อง
                </button>
              </div>
              <button
                type="button"
                onClick={() => setPickerOpen(false)}
                aria-label="ปิดหน้าต่างแนบไฟล์"
                className="p-1 text-[#8f9bc2] hover:text-white cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>

            {pickerTab === 'workspace' ? (
              <div className="space-y-2">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[#707c9e] absolute left-2.5 top-1/2 -translate-y-1/2" />
                  <input
                    type="search"
                    value={artifactSearch}
                    onChange={(e) => setArtifactSearch(e.target.value)}
                    placeholder="ค้นหาชื่อไฟล์ โฟลเดอร์ หรือรูปแบบ..."
                    className="w-full rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#080c18] pl-8 pr-2.5 py-1.5 text-xs text-[#eef2ff] focus:border-[#7c5cff] focus:outline-none"
                  />
                </div>
                <div className="max-h-52 overflow-y-auto divide-y divide-[rgba(148,163,214,0.08)]">
                  {sortedWorkspaceFiles.length === 0 ? (
                    <p className="py-5 text-center text-xs text-[#7f8cb0]">
                      {files.length === 0 ? 'ยังไม่มีไฟล์ใน Workspace' : 'ไม่พบไฟล์ที่ค้นหา'}
                    </p>
                  ) : (
                    sortedWorkspaceFiles.map((file) => {
                      const selected = attachments.some(
                        (a) => a.source === 'workspace' && a.workspaceFileId === file.id,
                      );
                      const projName = projectNameById.get(file.projectId) ?? 'โปรเจกต์';
                      return (
                        <button
                          key={file.id}
                          type="button"
                          onClick={() => toggleWorkspaceAttachment(file)}
                          className={`w-full px-2 py-2 text-left flex items-center justify-between gap-2 cursor-pointer transition-colors ${
                            selected ? 'bg-[#1b2144]' : 'hover:bg-[#131932]'
                          }`}
                        >
                          <div className="min-w-0 flex items-center gap-2">
                            <FileText className="w-3.5 h-3.5 text-[#9b8aff] shrink-0" />
                            <div className="min-w-0">
                              <p className="text-xs font-medium text-[#eef2ff] truncate">{file.name}</p>
                              <p className="text-[10px] text-[#8f9bc2] truncate tabular-nums">
                                {projName} · {file.folder} · {file.format} · {formatCompactBytes(file.sizeBytes)}
                                {file.isDemoData ? ' · Demo' : ''}
                              </p>
                            </div>
                          </div>
                          <span className={`text-[10px] font-medium shrink-0 ${selected ? 'text-emerald-300' : 'text-[#7f8cb0]'}`}>
                            {selected ? 'แนบแล้ว' : 'แนบ'}
                          </span>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-dashed border-[rgba(148,163,214,0.28)] bg-[#080c18] p-4 text-center space-y-2">
                <Upload className="w-5 h-5 text-[#9b8aff] mx-auto" />
                <p className="text-xs text-[#dce4ff]">
                  เลือกไฟล์ข้อความหรือโค้ดเพื่อแนบพรีวิวในแชท
                </p>
                <p className="text-[10px] text-[#8f9bc2]">
                  รองรับ .md, .txt, .json, .csv, .ts, .js, .py · สูงสุด 256 KB (ไม่อัปโหลดอัตโนมัติ)
                </p>
                <button
                  type="button"
                  onClick={() => localFileInputRef.current?.click()}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#1b2444] border border-[rgba(148,163,214,0.26)] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#232f58] cursor-pointer"
                >
                  เลือกไฟล์
                </button>
                <input
                  ref={localFileInputRef}
                  type="file"
                  accept=".md,.txt,.json,.csv,.ts,.tsx,.js,.jsx,.py,.sql,.yaml,.yml"
                  onChange={handleLocalFileChange}
                  className="hidden"
                />
              </div>
            )}
          </div>
        )}

        {/* Quick Prompt Shortcuts Bar */}
        {shortcutBarOpen && (
          <div className="px-2.5 pt-2 pb-1.5 border-b border-[rgba(148,163,214,0.1)] space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1">
                {SHORTCUT_CATEGORIES.map((cat) => (
                  <button
                    key={cat.id}
                    type="button"
                    onClick={() => setShortcutCategory(cat.id)}
                    className={`rounded-md px-2 py-0.5 text-[10.5px] font-medium cursor-pointer whitespace-nowrap ${
                      shortcutCategory === cat.id
                        ? 'bg-[#6d4aff] text-white'
                        : 'text-[#9aa7cc] hover:text-white'
                    }`}
                  >
                    {cat.label}
                  </button>
                ))}
              </div>
              <button
                type="button"
                onClick={() => setShortcutBarOpen(false)}
                className="text-[10.5px] text-[#8f9bc2] hover:text-white cursor-pointer"
              >
                ซ่อน
              </button>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {filteredShortcuts.map((shortcut) => (
                <button
                  key={shortcut.id}
                  type="button"
                  disabled={busy}
                  onClick={() => applyShortcut(shortcut)}
                  title={shortcut.description}
                  className="rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] px-2.5 py-1 text-[11px] text-[#dce4ff] hover:border-[#7c5cff]/65 hover:bg-[#1a2240] disabled:opacity-45 cursor-pointer whitespace-nowrap"
                >
                  <span className="text-[#a78bfa] mr-1.5" style={{ fontFamily: 'var(--font-mono)' }}>
                    {shortcut.command}
                  </span>
                  {shortcut.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Attached Artifact Chips */}
        {attachments.length > 0 && (
          <div className="px-2.5 pt-2 pb-0.5 space-y-1.5">
            <div className="flex flex-wrap gap-1.5">
              {attachments.map((artifact) => (
                <div
                  key={artifact.id}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-[#7c5cff]/35 bg-[#151b35] px-2 py-1 text-[11px] text-[#eef2ff] max-w-full"
                >
                  <button
                    type="button"
                    onClick={() =>
                      setPreviewDraftId((prev) => (prev === artifact.id ? null : artifact.id))
                    }
                    className="inline-flex items-center gap-1.5 min-w-0 cursor-pointer"
                    title="คลิกเพื่อพรีวิวเนื้อหา"
                  >
                    <FileText className="w-3 h-3 text-[#a78bfa] shrink-0" />
                    <span className="truncate max-w-[160px] font-medium">{artifact.name}</span>
                    <span className="text-[10px] text-[#8f9bc2] tabular-nums shrink-0">
                      {formatCompactBytes(artifact.sizeBytes)}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAttachments((prev) => prev.filter((item) => item.id !== artifact.id));
                      if (previewDraftId === artifact.id) setPreviewDraftId(null);
                    }}
                    aria-label={`เอาไฟล์ ${artifact.name} ออก`}
                    className="text-[#8f9bc2] hover:text-white cursor-pointer shrink-0"
                  >
                    <X className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
            {previewDraftId && (() => {
              const target = attachments.find((item) => item.id === previewDraftId);
              if (!target) return null;
              return (
                <pre
                  className="max-h-28 overflow-auto rounded-lg border border-[rgba(148,163,214,0.16)] bg-[#080c18] p-2 text-[10px] text-[#cbd5e1] whitespace-pre-wrap break-words"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  {target.contentPreview || '(ไฟล์ว่าง)'}
                </pre>
              );
            })()}
          </div>
        )}

        {/* Pinned Chat Composer */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (slashMatches.length > 0 && input.startsWith('/')) {
              const chosen = slashMatches[Math.min(slashIndex, slashMatches.length - 1)];
              if (chosen) {
                applyShortcut(chosen);
                return;
              }
            }
            void sendText(input);
          }}
          className="p-2.5 flex items-center gap-1.5 sm:gap-2"
        >
          <button
            type="button"
            onClick={() => {
              setPickerOpen((prev) => !prev);
              setShortcutBarOpen(false);
            }}
            aria-label="แนบไฟล์จาก Workspace"
            title="แนบไฟล์จาก Workspace หรือเครื่อง"
            className={`inline-flex items-center justify-center rounded-xl border p-2 transition-colors cursor-pointer shrink-0 ${
              pickerOpen || attachments.length > 0
                ? 'border-[#7c5cff]/60 bg-[#1a2042] text-[#c4b5fd]'
                : 'border-[rgba(148,163,214,0.22)] bg-[#13192f] text-[#a1abc7] hover:text-white'
            }`}
          >
            <Paperclip className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              setShortcutBarOpen((prev) => !prev);
              setPickerOpen(false);
            }}
            aria-label="คำสั่งลัด"
            title="เปิดคำสั่งลัด Prompt Shortcuts"
            className={`inline-flex items-center justify-center rounded-xl border p-2 transition-colors cursor-pointer shrink-0 ${
              shortcutBarOpen
                ? 'border-[#7c5cff]/60 bg-[#1a2042] text-[#c4b5fd]'
                : 'border-[rgba(148,163,214,0.22)] bg-[#13192f] text-[#a1abc7] hover:text-white'
            }`}
          >
            <Command className="w-4 h-4" />
          </button>
          <input
            ref={composerInputRef}
            type="text"
            value={input}
            onChange={(e) => {
              setInput(e.target.value);
              setSlashIndex(0);
            }}
            onKeyDown={(e) => {
              if (slashMatches.length > 0) {
                if (e.key === 'ArrowDown') {
                  e.preventDefault();
                  setSlashIndex((prev) => (prev + 1) % slashMatches.length);
                  return;
                }
                if (e.key === 'ArrowUp') {
                  e.preventDefault();
                  setSlashIndex((prev) => (prev - 1 + slashMatches.length) % slashMatches.length);
                  return;
                }
                if (e.key === 'Escape') {
                  e.preventDefault();
                  setInput('');
                  return;
                }
              }
              if (e.key === 'Escape') {
                if (pickerOpen) setPickerOpen(false);
                else if (shortcutBarOpen) setShortcutBarOpen(false);
                else if (input) setInput('');
              }
            }}
            placeholder="พิมพ์เป้าหมาย หรือ / สำหรับคำสั่งลัด... (Enter ส่ง · Esc ล้าง)"
            aria-label="ข้อความสั่งงาน Agent"
            className="flex-1 min-w-0 rounded-xl border border-[rgba(148,163,214,0.22)] bg-[#080c18] px-3 py-2 text-xs sm:text-sm text-[#eef2ff] placeholder:text-[#6f7c9f] focus:border-[#7c5cff] focus:outline-none"
          />
          {input && (
            <button
              type="button"
              onClick={() => setInput('')}
              className="rounded-lg px-2 py-2 text-xs text-[#8f9bc2] hover:text-white cursor-pointer shrink-0"
              aria-label="ล้างข้อความ"
            >
              ล้าง
            </button>
          )}
          <button
            type="submit"
            disabled={busy || !input.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] px-3.5 py-2 text-xs sm:text-sm font-semibold text-white hover:brightness-110 disabled:opacity-45 shrink-0 cursor-pointer whitespace-nowrap"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{busy ? formatDurationMs(streamElapsedMs) : 'ส่ง'}</span>
          </button>
        </form>
      </div>

      {/* Compact Recent Runs Strip when connected */}
      {isBackendReady && (runs.length > 0 || activeRun) && (
        <div className="border-t border-[rgba(148,163,214,0.14)] bg-[#0d1224] px-4 py-3 space-y-2">
          <p className="text-[11px] font-semibold text-[#cbd5e1]">
            งานล่าสุดจาก Orchestrator ({runs.length})
          </p>
          <div className="space-y-1.5 max-h-40 overflow-y-auto">
            {runs.slice(0, 5).map((run) => {
              const meta = statusMeta(mapRunStateToDisplay(run.state));
              return (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => void handleLoadRun(run.id)}
                  className="w-full text-left rounded-lg border border-[rgba(148,163,214,0.12)] bg-[#090d1b] px-2.5 py-1.5 flex items-center justify-between gap-2 hover:border-[#7c5cff]/50 cursor-pointer"
                >
                  <span className="text-xs text-[#e2e8ff] truncate">
                    {run.goal || run.template || run.id.slice(0, 8)}
                  </span>
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold shrink-0 ${meta.className}`}
                  >
                    {meta.label}
                  </span>
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
