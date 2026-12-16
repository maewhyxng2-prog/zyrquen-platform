import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';
import {
  ArrowUp,
  Database,
  Folder,
  FolderGit2,
  Globe,
  Mail,
  Mic,
  MicOff,
  Paperclip,
  Plus,
  X,
} from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';
import type { UiPreferences } from '../lib/uiPreferences';
import { useVisualViewport } from '../lib/useVisualViewport';
import {
  MODEL_VARIANTS,
  type AppScreen,
  type ConversationSummary,
  type HomeSummary,
  type IntelligenceWorkflowOverview,
  type IntelligenceWorkflowRun,
  type ModelVariantId,
  type ReasoningMode,
  type User,
} from '../types';
import { CopyButton } from './CopyButton';
import { EngineeringExecutionCard } from './EngineeringExecutionCard';
import { MobileBottomSheet } from './MobileBottomSheet';
import { ZyrquenInfinityMark } from './ZyrquenEmblem';

const IntelligenceCommandCenter = lazy(() =>
  import('./IntelligenceCommandCenter').then((m) => ({ default: m.IntelligenceCommandCenter }))
);

const SelfRepairPipelinePanel = lazy(() =>
  import('./SelfRepairPipelinePanel').then((m) => ({ default: m.SelfRepairPipelinePanel }))
);

export interface HomeEngineeringExecuteParams {
  command: string;
  targetPath: string;
  permissionPolicy: 'approval_required' | 'read_only';
  mode: ReasoningMode;
  useRepoRepair: boolean;
}

interface HomeViewProps {
  token?: string | null;
  user: User;
  homeSummary: HomeSummary | null;
  nativeReady: boolean;
  loading: boolean;
  error: string | null;
  selectedRunId?: string | null;
  activeWorkflowRun?: IntelligenceWorkflowRun | null;
  onSelectRunId?: (runId: string | null) => void;
  onWorkflowRunUpdated?: (run: IntelligenceWorkflowRun) => void;
  onRunEngineeringCommand?: (
    params: HomeEngineeringExecuteParams
  ) => Promise<IntelligenceWorkflowRun | null>;
  uiPreferences?: Partial<UiPreferences>;
  defaultMode?: ReasoningMode;
  selectedModelVariant?: ModelVariantId;
  onChangeMode?: (mode: ReasoningMode) => void;
  onChangeModelVariant?: (variant: ModelVariantId) => void;
  onStartPrompt: (prompt: string, mode: ReasoningMode, attachment?: string) => void;
  onOpenConversation: (conversationId: string) => void;
  onOpenAccountSettings?: () => void;
  onOpenDeveloperSettings?: () => void;
  onOpenCustomizer?: () => void;
  onLogout?: () => void;
  onNavigate: (screen: AppScreen, options?: { preset?: string }) => void;
  onRetry: () => void;
}

type ContextualPanelId = 'training' | 'monitoring' | 'security' | 'environment';

interface SpeechRecognitionResultItemLike {
  isFinal?: boolean;
  0?: { transcript?: string };
}

interface SpeechRecognitionEventLike {
  resultIndex?: number;
  results: ArrayLike<SpeechRecognitionResultItemLike>;
}

interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: { error?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type SpeechRecognitionCtor = new () => SpeechRecognitionLike;

function getSpeechRecognitionCtor(): SpeechRecognitionCtor | null {
  if (typeof window === 'undefined') return null;
  const win = window as unknown as {
    SpeechRecognition?: SpeechRecognitionCtor;
    webkitSpeechRecognition?: SpeechRecognitionCtor;
  };
  return win.SpeechRecognition || win.webkitSpeechRecognition || null;
}

function detectContextualCommand(text: string): ContextualPanelId | null {
  const norm = text.trim().toLowerCase();
  if (norm === '/training' || norm === 'show training' || norm === 'แสดง training') {
    return 'training';
  }
  if (norm === '/monitor' || norm === 'show monitor' || norm === 'แสดง monitor') {
    return 'monitoring';
  }
  if (norm === '/security' || norm === 'show security' || norm === 'แสดง security') {
    return 'security';
  }
  if (norm === '/env' || norm === '/environment' || norm === 'show environment' || norm === 'แสดง environment') {
    return 'environment';
  }
  return null;
}

const MODE_OPTIONS: Array<{ id: ReasoningMode; label: string }> = [
  { id: 'auto', label: 'อัตโนมัติ (Auto)' },
  { id: 'plan', label: 'วางแผนและลงมือทำ (Plan)' },
  { id: 'math', label: 'คำนวณเชิงสัญลักษณ์ (Math/AST)' },
  { id: 'knowledge', label: 'กราฟความรู้ (Knowledge)' },
  { id: 'model', label: 'โมเดลภายใน (Native Model)' },
];

export function HomeView({
  token = null,
  user,
  homeSummary,
  nativeReady,
  loading: _loading,
  error,
  selectedRunId = null,
  activeWorkflowRun = null,
  onSelectRunId,
  onWorkflowRunUpdated,
  onRunEngineeringCommand,
  uiPreferences,
  defaultMode = 'auto',
  selectedModelVariant = 'zyrquen-omega-v1',
  onChangeMode,
  onChangeModelVariant,
  onStartPrompt,
  onOpenConversation,
  onOpenAccountSettings,
  onNavigate,
  onRetry,
}: HomeViewProps) {
  const viewport = useVisualViewport();
  const [localMode, setLocalMode] = useState<ReasoningMode>(defaultMode);
  const [localVariant, setLocalVariant] = useState<ModelVariantId>(selectedModelVariant);
  const mode = onChangeMode ? defaultMode : localMode;
  const activeVariant = onChangeModelVariant ? selectedModelVariant : localVariant;
  const [goal, setGoal] = useState('');
  const [attachment, setAttachment] = useState<{ name: string; content: string } | null>(null);
  const [resendingVerify, setResendingVerify] = useState(false);
  const [verifyNotice, setVerifyNotice] = useState<string | null>(null);
  const [projectsMenuOpen, setProjectsMenuOpen] = useState(false);
  const [modeMenuOpen, setModeMenuOpen] = useState(false);
  const [listening, setListening] = useState(false);

  // Contextual visibility state (collapsed by default; revealed on command or user click)
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const [contextualPanel, setContextualPanel] = useState<ContextualPanelId | null>(null);
  const [fetchedRun, setFetchedRun] = useState<IntelligenceWorkflowRun | null>(null);
  const [dismissedRunId, setDismissedRunId] = useState<string | null>(null);

  // Repository / Execution target inside the main command input
  const [engineeringAction, setEngineeringAction] = useState<'chat' | 'inspect' | 'repair'>('chat');
  const [engineeringTarget, setEngineeringTarget] = useState('python_core');
  const [engineeringBusy, setEngineeringBusy] = useState(false);
  const [engineeringError, setEngineeringError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const heroTitle = uiPreferences?.heroTitle?.trim() || 'ZYRQUEN Ω∞';
  const heroSubtitle = uiPreferences?.heroSubtitle ?? 'Think · Reason · Act';
  const composerPlaceholder =
    uiPreferences?.composerPlaceholder?.trim() || 'พิมพ์คำสั่งให้ ZYRQUEN...';
  const showHeroEmblem = uiPreferences?.showHeroEmblem ?? true;
  const ambientGlow = uiPreferences?.ambientGlow ?? true;

  const candidateRun = activeWorkflowRun ?? fetchedRun;
  const displayedRun =
    candidateRun && candidateRun.id !== dismissedRunId ? candidateRun : null;

  useEffect(() => {
    if (!token || activeWorkflowRun) return undefined;
    let active = true;
    apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', { token })
      .then((res) => {
        if (!active || !res || !res.ok) return;
        const chosen =
          (selectedRunId && res.runs.find((r) => r.id === selectedRunId)) ||
          res.latest_run ||
          null;
        if (
          chosen &&
          (chosen.id === selectedRunId ||
            chosen.status === 'RUNNING' ||
            chosen.status === 'PENDING_APPROVAL')
        ) {
          setFetchedRun((prev) => prev ?? chosen);
        }
      })
      .catch(() => {
        // Fail closed when offline or endpoint absent in isolated test harnesses
      });
    return () => {
      active = false;
    };
  }, [activeWorkflowRun, selectedRunId, token]);

  function selectMode(nextMode: ReasoningMode) {
    setLocalMode(nextMode);
    onChangeMode?.(nextMode);
  }

  function selectVariant(nextVariant: ModelVariantId) {
    setLocalVariant(nextVariant);
    onChangeModelVariant?.(nextVariant);
  }

  useEffect(() => {
    if (!projectsMenuOpen && !modeMenuOpen) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setProjectsMenuOpen(false);
        setModeMenuOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [projectsMenuOpen, modeMenuOpen]);

  useEffect(() => {
    return () => {
      recognitionRef.current?.stop();
      recognitionRef.current = null;
    };
  }, []);

  async function handleResendVerification() {
    setResendingVerify(true);
    setVerifyNotice(null);
    try {
      const res = await apiRequest<{
        ok: boolean;
        alreadyVerified?: boolean;
        verification?: { emailSent: boolean; deliveryReason: string | null };
      }>('/api/auth/verification/resend', {
        method: 'POST',
        token,
      });
      if (res.alreadyVerified) {
        setVerifyNotice('อีเมลของคุณได้รับการยืนยันแล้ว');
      } else if (res.verification?.emailSent) {
        setVerifyNotice(`ส่งลิงก์ยืนยันอีเมลไปยัง ${user.email} เรียบร้อยแล้ว`);
      } else {
        setVerifyNotice(
          `สร้างโทเคนยืนยันอีเมลแล้ว แต่ยังไม่ได้ส่งอีเมลจริง (${res.verification?.deliveryReason || 'EMAIL_PROVIDER_NOT_CONFIGURED'})`
        );
      }
    } catch (err) {
      setVerifyNotice(err instanceof ApiError ? err.message : 'ไม่สามารถส่งคำขอยืนยันอีเมลได้');
    } finally {
      setResendingVerify(false);
    }
  }

  async function executeEngineeringFromHome(
    commandText: string,
    target: string,
    action: 'inspect' | 'repair'
  ) {
    if (!token) return;
    setEngineeringBusy(true);
    setEngineeringError(null);
    setContextualPanel(null);
    const trimmedTarget = target.trim() || 'python_core';
    const isGitRepoPath =
      action === 'repair' &&
      (trimmedTarget.startsWith('/') ||
        trimmedTarget.startsWith('./') ||
        trimmedTarget === '.' ||
        trimmedTarget.includes('\\'));
    const permissionPolicy = action === 'inspect' ? 'read_only' : 'approval_required';

    try {
      let runResult: IntelligenceWorkflowRun | null = null;
      if (onRunEngineeringCommand) {
        runResult = await onRunEngineeringCommand({
          command: commandText,
          targetPath: trimmedTarget,
          permissionPolicy,
          mode,
          useRepoRepair: isGitRepoPath,
        });
      } else if (isGitRepoPath) {
        const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
          '/api/intelligence-workflow/repo-repair',
          {
            method: 'POST',
            token,
            body: {
              repoPath: trimmedTarget,
              command: commandText,
              mode: 'auto',
              permissionPolicy,
            },
          }
        );
        runResult = res.run || null;
      } else {
        const res = await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
          '/api/intelligence-workflow/commands',
          {
            method: 'POST',
            token,
            body: {
              command: commandText,
              targetPath: trimmedTarget,
              permissionPolicy,
              mode,
            },
          }
        );
        runResult = res.run || null;
      }

      if (runResult) {
        setDismissedRunId(null);
        setFetchedRun(runResult);
        onWorkflowRunUpdated?.(runResult);
        onSelectRunId?.(runResult.id);
      }
      setGoal('');
      setAttachment(null);
      if (textareaRef.current) {
        textareaRef.current.style.height = 'auto';
      }
    } catch (err) {
      setEngineeringError(
        err instanceof ApiError ? err.message : 'ไม่สามารถรัน Engineering Workflow ได้'
      );
    } finally {
      setEngineeringBusy(false);
    }
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (engineeringBusy) return;
    const trimmed = goal.trim();
    if (!trimmed && !attachment) {
      onNavigate('workspace');
      return;
    }

    const contextualTarget = trimmed ? detectContextualCommand(trimmed) : null;
    if (contextualTarget) {
      setContextualPanel(contextualTarget);
      setGoal('');
      if (textareaRef.current) {
        textareaRef.current.style.height = 'auto';
      }
      return;
    }

    const effectiveGoal = trimmed || `วิเคราะห์และสรุปไฟล์ ${attachment?.name || 'ที่แนบมา'}`;

    if (engineeringAction !== 'chat' && token) {
      void executeEngineeringFromHome(effectiveGoal, engineeringTarget, engineeringAction);
      return;
    }

    onStartPrompt(effectiveGoal, mode, attachment?.content);
    setGoal('');
    setAttachment(null);
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : '';
      setAttachment({ name: file.name, content: text.slice(0, 8000) });
    };
    reader.readAsText(file);
    e.target.value = '';
  }

  function handleToggleSpeech() {
    if (listening && recognitionRef.current) {
      recognitionRef.current.stop();
      setListening(false);
      return;
    }
    const SpeechCtor = getSpeechRecognitionCtor();
    if (!SpeechCtor) return;
    try {
      const recognition = new SpeechCtor();
      recognition.lang = 'th-TH';
      recognition.interimResults = true;
      recognition.continuous = true;
      recognition.onresult = (event) => {
        const startIdx = event.resultIndex ?? 0;
        let transcript = '';
        for (let i = startIdx; i < event.results.length; i += 1) {
          const text = event.results[i]?.[0]?.transcript?.trim();
          if (text) transcript = transcript ? `${transcript} ${text}` : text;
        }
        if (transcript) {
          setGoal(transcript);
        }
      };
      recognition.onerror = () => setListening(false);
      recognition.onend = () => {
        setListening(false);
        recognitionRef.current = null;
      };
      recognitionRef.current = recognition;
      setListening(true);
      recognition.start();
    } catch {
      setListening(false);
    }
  }

  const recentConversations: ConversationSummary[] = (homeSummary?.recent_conversations || []).slice(0, 6);
  const speechAvailable = Boolean(getSpeechRecognitionCtor());

  return (
    <div className="zyrq-orbital-shell relative flex min-h-0 flex-1 flex-col overflow-hidden text-[var(--color-text)]">
      {/* Subtle static orbital rings & horizon glow matching reference */}
      {ambientGlow && (
        <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
          <div
            className="absolute left-1/2 top-[12%] h-80 w-80 -translate-x-1/2 rounded-full blur-[120px]"
            style={{
              background:
                'radial-gradient(circle, color-mix(in srgb, var(--color-primary) 22%, transparent) 0%, color-mix(in srgb, var(--color-accent) 10%, transparent) 55%, transparent 100%)',
            }}
          />
          <svg
            viewBox="0 0 1200 720"
            preserveAspectRatio="xMidYMid slice"
            className="absolute inset-0 h-full w-full opacity-25"
          >
            <ellipse
              cx="600"
              cy="280"
              rx="420"
              ry="145"
              transform="rotate(-14 600 280)"
              fill="none"
              stroke="var(--color-accent)"
              strokeOpacity="0.28"
              strokeWidth="1.1"
            />
            <ellipse
              cx="600"
              cy="300"
              rx="340"
              ry="110"
              transform="rotate(10 600 300)"
              fill="none"
              stroke="var(--color-primary)"
              strokeOpacity="0.22"
              strokeWidth="1"
            />
          </svg>
          <svg
            viewBox="0 0 1440 220"
            preserveAspectRatio="none"
            className="absolute inset-x-0 bottom-0 h-32 w-full opacity-35"
          >
            <defs>
              <linearGradient id="zyrq-home-wave" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.14" />
                <stop offset="50%" stopColor="var(--color-primary-hover)" stopOpacity="0.08" />
                <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0.18" />
              </linearGradient>
            </defs>
            <path
              d="M0,150 C320,85 680,195 1060,125 C1240,92 1360,96 1440,114 L1440,220 L0,220 Z"
              fill="url(#zyrq-home-wave)"
            />
            <path
              d="M0,164 C360,105 720,210 1440,120"
              fill="none"
              stroke="var(--color-accent)"
              strokeOpacity="0.28"
              strokeWidth="1.4"
            />
          </svg>
        </div>
      )}

      {/* Main Clean Command Viewport */}
      <div
        className={`relative z-10 flex min-h-0 flex-1 flex-col items-center overflow-y-auto overflow-x-hidden px-3 sm:px-8 ${
          viewport.keyboardOpen ? 'py-2' : 'py-5 sm:py-10'
        }`}
      >
        {/* Email Verification Notice (strictly functional, only when unverified) */}
        {user.email_verified === false && (
          <section
            role="status"
            aria-label="Verify Email status notice"
            className="mb-4 flex w-full max-w-3xl flex-col gap-3 rounded-2xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] px-4 py-3 text-xs sm:flex-row sm:items-center sm:justify-between"
          >
            <div className="flex min-w-0 items-start gap-2.5">
              <Mail className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-warning)]" />
              <div className="min-w-0">
                <p className="font-semibold text-[var(--color-text)]">
                  บัญชียังไม่ได้ยืนยันอีเมล ({user.email})
                </p>
                {verifyNotice && (
                  <p className="mt-0.5 text-[var(--color-text-secondary)]">{verifyNotice}</p>
                )}
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <button
                type="button"
                disabled={resendingVerify}
                onClick={() => void handleResendVerification()}
                className="min-h-[38px] rounded-xl bg-[var(--color-primary)] px-3 text-xs font-semibold text-white hover:bg-[var(--color-primary-hover)] disabled:opacity-60 whitespace-nowrap"
              >
                {resendingVerify ? 'กำลังส่ง...' : 'ส่งลิงก์ยืนยันอีเมล'}
              </button>
              <button
                type="button"
                onClick={() =>
                  onOpenAccountSettings ? onOpenAccountSettings() : onNavigate('settings')
                }
                className="min-h-[38px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
              >
                ตั้งค่าบัญชี
              </button>
            </div>
          </section>
        )}

        {/* Contextual Error Details (only shown when a real error occurs) */}
        {error && (
          <div
            role="alert"
            className="mb-4 flex w-full max-w-3xl flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-4 py-3 text-xs text-[var(--color-danger)]"
          >
            <span className="min-w-0 flex-1 break-words">{error}</span>
            <div className="flex items-center gap-2">
              <CopyButton getText={() => error} ariaLabel="คัดลอกข้อความข้อผิดพลาด" size="xs" />
              <button
                type="button"
                onClick={onRetry}
                className="min-h-[38px] rounded-lg border border-[var(--color-danger)]/35 bg-[var(--color-surface-raised)] px-3 font-medium text-[var(--color-danger)] hover:bg-[var(--color-surface-hover)]"
              >
                ลองใหม่
              </button>
            </div>
          </div>
        )}

        {/* Minimal Default Command Workspace */}
        <div
          className={`my-auto flex w-full max-w-3xl flex-col items-center justify-center ${
            viewport.keyboardOpen ? 'gap-3 py-1' : 'gap-6 py-4'
          }`}
        >
          {/* 1. ZYRQUEN Ω∞ Identity */}
          <div className="flex flex-col items-center text-center">
            {showHeroEmblem && !(viewport.keyboardOpen && viewport.height < 520) && (
              <div className={viewport.keyboardOpen ? 'mb-1.5' : 'mb-3'}>
                <ZyrquenInfinityMark size={viewport.keyboardOpen ? 48 : 76} glow={ambientGlow} />
              </div>
            )}
            <h1
              className={`font-display font-bold tracking-[0.06em] text-[var(--color-text)] ${
                viewport.keyboardOpen ? 'text-xl sm:text-3xl' : 'text-3xl sm:text-5xl'
              }`}
            >
              {heroTitle}
            </h1>
            {heroSubtitle && (
              <p className="mt-1.5 text-xs font-medium tracking-[0.14em] text-[var(--color-text-secondary)] sm:text-sm">
                {heroSubtitle}
              </p>
            )}
            <p className="mt-1 text-xs text-[var(--color-text-muted)] sm:text-sm">
              สั่งงาน วิเคราะห์ แก้ไข และตรวจสอบ Repository
            </p>
          </div>

          {/* 3. Single Sleek Command Bar + 4. Submit Button */}
          <form onSubmit={handleSubmit} className="relative w-full">
            {/* Desktop Upward Popover: Recent Conversations / Projects */}
            {projectsMenuOpen && !viewport.isMobileViewport && (
              <div
                role="dialog"
                aria-label="โปรเจกต์และบทสนทนาล่าสุด"
                className="absolute bottom-full left-0 z-30 mb-2 w-full max-w-[calc(100vw-1.5rem)] overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] shadow-2xl sm:max-w-xs"
              >
                <div className="flex items-center justify-between border-b border-[var(--color-border)] px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-[var(--color-text)]">
                    บทสนทนาล่าสุด
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      setProjectsMenuOpen(false);
                      onNavigate('projects');
                    }}
                    className="text-[11px] font-medium text-[var(--color-accent)] hover:underline"
                  >
                    โปรเจกต์ทั้งหมด
                  </button>
                </div>
                <div className="max-h-56 divide-y divide-[var(--color-border)]/60 overflow-y-auto">
                  {recentConversations.length === 0 ? (
                    <p className="px-3.5 py-3 text-xs text-[var(--color-text-secondary)]">
                      ยังไม่มีบทสนทนาก่อนหน้า
                    </p>
                  ) : (
                    recentConversations.map((conv) => (
                      <button
                        key={conv.id}
                        type="button"
                        onClick={() => {
                          setProjectsMenuOpen(false);
                          onOpenConversation(conv.id);
                        }}
                        className="flex min-h-[42px] w-full items-center justify-between gap-2 px-3.5 py-2 text-left text-xs text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]"
                      >
                        <span className="truncate font-medium">{conv.title}</span>
                        <span className="shrink-0 font-mono text-[10px] text-[var(--color-text-muted)] tabular-nums">
                          {conv.message_count}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              </div>
            )}

            {/* Desktop Upward Popover: Reasoning Mode */}
            {modeMenuOpen && !viewport.isMobileViewport && (
              <div
                role="dialog"
                aria-label="โหมดการให้เหตุผล"
                className="absolute bottom-full left-10 z-30 mb-2 w-72 overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-1.5 shadow-2xl"
              >
                {MODE_OPTIONS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => {
                      selectMode(opt.id);
                      setModeMenuOpen(false);
                    }}
                    className={`flex min-h-[38px] w-full items-center justify-between rounded-xl px-3 text-left text-xs font-medium transition-colors ${
                      mode === opt.id
                        ? 'bg-[var(--color-primary)]/20 text-[var(--color-accent)]'
                        : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <span>{opt.label}</span>
                    {mode === opt.id && <span className="font-mono text-[10px]">เลือก</span>}
                  </button>
                ))}
              </div>
            )}

            {engineeringError && (
              <div
                role="alert"
                className="mb-2 flex items-center justify-between gap-2 rounded-xl border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] px-3 py-2 text-xs text-[var(--color-danger)]"
              >
                <span className="min-w-0 flex-1 truncate">{engineeringError}</span>
                <button
                  type="button"
                  onClick={() => setEngineeringError(null)}
                  aria-label="ปิดข้อผิดพลาด"
                  className="shrink-0 p-1 hover:opacity-80"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}

            <div className="zyrq-composer-glow overflow-hidden rounded-2xl transition-colors">
              {attachment && (
                <div className="flex items-center justify-between gap-2 border-b border-[var(--color-border)]/70 px-3.5 py-2">
                  <div className="flex min-w-0 items-center gap-2 text-xs text-[var(--color-accent)]">
                    <Paperclip className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    <span className="truncate">{attachment.name}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setAttachment(null)}
                    aria-label="ลบไฟล์แนบ"
                    className="flex min-h-[30px] min-w-[30px] items-center justify-center rounded-lg text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}

              {engineeringAction !== 'chat' && (
                <div className="flex flex-wrap items-center gap-2 border-b border-[var(--color-border)]/70 bg-[var(--color-surface)]/70 px-3.5 py-2 text-xs">
                  <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" aria-hidden="true" />
                  <input
                    type="text"
                    aria-label="Target path หรือ Repo path"
                    value={engineeringTarget}
                    onChange={(e) => setEngineeringTarget(e.target.value)}
                    placeholder="python_core หรือ /path/to/repo"
                    className="min-h-[32px] min-w-[140px] flex-1 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 font-mono text-[11px] text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
                  />
                </div>
              )}

              <div className="flex items-center gap-2 px-3 py-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".txt,.md,.json,.csv,.py,.ts,.tsx,.js"
                  onChange={handleFileChange}
                  className="hidden"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  aria-label="แนบไฟล์งาน"
                  title="แนบ Repository / ไฟล์งาน"
                  className="flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-xl text-[var(--color-accent)] transition-colors hover:bg-[var(--color-surface-hover)]"
                >
                  <Plus className="h-4 w-4" aria-hidden="true" />
                </button>

                <textarea
                  ref={textareaRef}
                  id="home-ai-input"
                  rows={1}
                  value={goal}
                  onChange={(e) => {
                    setGoal(e.target.value);
                    e.target.style.height = 'auto';
                    e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault();
                      handleSubmit(e);
                    }
                  }}
                  placeholder={composerPlaceholder}
                  aria-label="ช่องป้อนคำสั่งหลัก"
                  className="max-h-40 min-h-[40px] w-full resize-none overflow-y-auto bg-transparent py-2 text-[15px] leading-relaxed text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none"
                />

                {token && (
                  <div className="hidden shrink-0 items-center gap-1.5 sm:flex">
                    <Database className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                    <select
                      aria-label="รูปแบบคำสั่งวิศวกรรม"
                      value={engineeringAction}
                      onChange={(e) =>
                        setEngineeringAction(e.target.value as 'chat' | 'inspect' | 'repair')
                      }
                      className="min-h-[36px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-xs font-medium text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
                    >
                      <option value="chat">Repository: Chat</option>
                      <option value="inspect">Repository: Inspect</option>
                      <option value="repair">Repository: Repair</option>
                    </select>
                  </div>
                )}

                <button
                  type="submit"
                  disabled={engineeringBusy}
                  aria-label="ส่งคำสั่งงาน"
                  className="zyrq-nav-active flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-full text-white transition-opacity hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] disabled:opacity-50"
                >
                  <ArrowUp className="h-4 w-4" aria-hidden="true" />
                  <span className="sr-only">เริ่มดำเนินงาน</span>
                </button>
              </div>

              {/* Quiet Utility Row (only Mode / Projects / Mobile Repo select) */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border)]/45 px-3 py-1.5">
                <div className="flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => {
                      setModeMenuOpen(false);
                      setProjectsMenuOpen((prev) => !prev);
                    }}
                    aria-label="เลือกโปรเจกต์หรือประวัติล่าสุด"
                    aria-expanded={projectsMenuOpen}
                    title="บทสนทนาและโปรเจกต์"
                    className={`flex min-h-[36px] min-w-[36px] items-center justify-center rounded-lg border transition-colors ${
                      projectsMenuOpen
                        ? 'border-[var(--color-accent)] bg-[var(--color-surface-hover)] text-[var(--color-accent)]'
                        : 'border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <Folder className="h-3.5 w-3.5" aria-hidden="true" />
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setProjectsMenuOpen(false);
                      setModeMenuOpen((prev) => !prev);
                    }}
                    aria-label="เลือกโหมดการทำงาน"
                    aria-expanded={modeMenuOpen}
                    title={`โหมดปัจจุบัน: ${mode}`}
                    className={`flex min-h-[36px] min-w-[36px] items-center justify-center gap-1 rounded-lg border px-2 transition-colors ${
                      mode !== 'auto' || modeMenuOpen
                        ? 'border-[var(--color-accent)] bg-[var(--color-surface-hover)] text-[var(--color-accent)]'
                        : 'border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <Globe className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                    {mode !== 'auto' && (
                      <span className="font-mono text-[10px] uppercase">{mode}</span>
                    )}
                  </button>

                  {speechAvailable && (
                    <button
                      type="button"
                      onClick={handleToggleSpeech}
                      aria-label={listening ? 'หยุดรับเสียง' : 'พิมพ์ด้วยเสียง'}
                      aria-pressed={listening}
                      className={`flex min-h-[36px] min-w-[36px] items-center justify-center rounded-lg border transition-colors ${
                        listening
                          ? 'border-[var(--color-accent)] bg-[var(--color-accent)]/15 text-[var(--color-accent)]'
                          : 'border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:text-[var(--color-text)]'
                      }`}
                    >
                      {listening ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
                    </button>
                  )}
                </div>

                <div className="flex items-center gap-2">
                  {engineeringBusy && (
                    <span className="font-mono text-[11px] text-[var(--color-accent)]">
                      กำลังดำเนินงาน...
                    </span>
                  )}

                  {token && (
                    <select
                      aria-label="รูปแบบคำสั่งวิศวกรรม (มือถือ)"
                      value={engineeringAction}
                      onChange={(e) =>
                        setEngineeringAction(e.target.value as 'chat' | 'inspect' | 'repair')
                      }
                      className="min-h-[34px] rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2 text-xs font-medium text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none sm:hidden"
                    >
                      <option value="chat">Chat</option>
                      <option value="inspect">Inspect</option>
                      <option value="repair">Repair</option>
                    </select>
                  )}
                </div>
              </div>
            </div>
          </form>

          {/* Subtle On-Demand "ดูรายละเอียดเพิ่มเติม" Toggle (collapsed by default) */}
          {!displayedRun && !contextualPanel && (
            <button
              type="button"
              aria-expanded={detailsExpanded}
              onClick={() => setDetailsExpanded((prev) => !prev)}
              className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg px-3 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-raised)]/50 hover:text-[var(--color-accent)]"
            >
              <span>{detailsExpanded ? 'ซ่อนรายละเอียดเพิ่มเติม' : 'ดูรายละเอียดเพิ่มเติม'}</span>
            </button>
          )}

          {detailsExpanded && !contextualPanel && !displayedRun && (
            <div className="flex flex-wrap items-center justify-center gap-2">
              {(
                [
                  { label: 'Repository Repair', action: () => onNavigate('inspect') },
                  { label: 'Training', action: () => setContextualPanel('training') },
                  { label: 'Monitoring', action: () => setContextualPanel('monitoring') },
                  { label: 'Security', action: () => setContextualPanel('security') },
                  { label: 'Environment', action: () => setContextualPanel('environment') },
                ] as const
              ).map((entry) => (
                <button
                  key={entry.label}
                  type="button"
                  onClick={() => {
                    setDetailsExpanded(false);
                    entry.action();
                  }}
                  className="min-h-[40px] rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/85 px-3 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-accent)]"
                >
                  {entry.label}
                </button>
              ))}
            </div>
          )}

          {/* Contextual Workflow Output: Rendered ONLY when an active job/run exists */}
          {displayedRun && (
            <div className="w-full space-y-2">
              <div className="flex items-center justify-end">
                <button
                  type="button"
                  onClick={() => setDismissedRunId(displayedRun.id)}
                  className="inline-flex min-h-[32px] items-center gap-1 rounded-lg px-2.5 text-xs text-[var(--color-text-muted)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                >
                  <X className="h-3.5 w-3.5" />
                  <span>ซ่อนงานนี้</span>
                </button>
              </div>
              <EngineeringExecutionCard
                token={token}
                userRole={user.role}
                run={displayedRun}
                onRunUpdated={(updated) => {
                  setDismissedRunId(null);
                  setFetchedRun(updated);
                  onWorkflowRunUpdated?.(updated);
                }}
                onNavigate={(next) => onNavigate(next)}
              />
            </div>
          )}

          {/* Contextual Module Surface: Rendered ONLY when explicitly requested via command */}
          {contextualPanel && (
            <section
              aria-label={`บริบทงาน: ${contextualPanel}`}
              className="w-full rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)]/90 p-4"
            >
              <div className="mb-3 flex items-center justify-between gap-2 border-b border-[var(--color-border)] pb-2.5">
                <h2 className="text-sm font-semibold text-[var(--color-text)]">
                  {contextualPanel === 'training' && 'Training Monitor'}
                  {contextualPanel === 'monitoring' && 'Monitoring & Telemetry'}
                  {contextualPanel === 'security' && 'Security & Governance'}
                  {contextualPanel === 'environment' && 'Environment & CUDA Probe'}
                </h2>
                <button
                  type="button"
                  onClick={() => setContextualPanel(null)}
                  aria-label="ปิดรายละเอียดบริบท"
                  className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--color-border)] px-2.5 text-xs text-[var(--color-text-secondary)] hover:text-[var(--color-text)]"
                >
                  <X className="h-3.5 w-3.5" />
                  <span>ปิด</span>
                </button>
              </div>

              <Suspense
                fallback={
                  <p className="py-4 text-center text-xs text-[var(--color-text-muted)]">
                    กำลังโหลด...
                  </p>
                }
              >
                {contextualPanel === 'monitoring' ? (
                  <IntelligenceCommandCenter
                    token={token}
                    userRole={user.role}
                    nativeReady={nativeReady}
                    selectedRunId={selectedRunId}
                    onSelectRunId={onSelectRunId}
                    onNavigate={(next) => onNavigate(next)}
                  />
                ) : (
                  <SelfRepairPipelinePanel
                    token={token}
                    userRole={user.role}
                    initialSection={contextualPanel}
                    compact
                  />
                )}
              </Suspense>
            </section>
          )}
        </div>
      </div>

      {/* Mobile Bottom Sheet: Recent Conversations / Projects */}
      {viewport.isMobileViewport && (
        <MobileBottomSheet
          open={projectsMenuOpen}
          title="บทสนทนาล่าสุด"
          subtitle="เลือกงานเดิมเพื่อเปิดต่อ หรือดูโปรเจกต์ทั้งหมด"
          ariaLabel="โปรเจกต์และบทสนทนาล่าสุด"
          closeLabel="ปิดรายการบทสนทนา"
          onClose={() => setProjectsMenuOpen(false)}
        >
          <div className="space-y-2">
            <button
              type="button"
              onClick={() => {
                setProjectsMenuOpen(false);
                onNavigate('projects');
              }}
              className="flex min-h-[44px] w-full items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-semibold text-[var(--color-accent)]"
            >
              โปรเจกต์ทั้งหมด
            </button>
            {recentConversations.length === 0 ? (
              <p className="py-4 text-center text-xs text-[var(--color-text-secondary)]">
                ยังไม่มีบทสนทนาก่อนหน้า
              </p>
            ) : (
              <div className="divide-y divide-[var(--color-border)]/60 rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface)]">
                {recentConversations.map((conv) => (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => {
                      setProjectsMenuOpen(false);
                      onOpenConversation(conv.id);
                    }}
                    className="flex min-h-[46px] w-full items-center justify-between gap-2 px-3.5 py-2 text-left text-xs text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]"
                  >
                    <span className="truncate font-medium">{conv.title}</span>
                    <span className="shrink-0 font-mono text-[10px] text-[var(--color-text-muted)] tabular-nums">
                      {conv.message_count}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </MobileBottomSheet>
      )}

      {/* Mobile Bottom Sheet: Reasoning Mode & Model Variant */}
      {viewport.isMobileViewport && (
        <MobileBottomSheet
          open={modeMenuOpen}
          title="โหมดการทำงานและรุ่นโมเดล"
          subtitle="เลือกวิธีให้เหตุผลและรุ่นโมเดลหลักของ ZYRQUEN"
          ariaLabel="โหมดการให้เหตุผล"
          closeLabel="ปิดตัวเลือกโหมดและโมเดล"
          onClose={() => setModeMenuOpen(false)}
        >
          <div className="space-y-4">
            <div className="space-y-1.5">
              <p className="px-1 text-[11px] font-semibold text-[var(--color-text-muted)]">
                โหมดการให้เหตุผล
              </p>
              {MODE_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => {
                    selectMode(opt.id);
                    setModeMenuOpen(false);
                  }}
                  className={`flex min-h-[46px] w-full items-center justify-between rounded-xl border px-3.5 text-left text-xs font-medium transition-colors ${
                    mode === opt.id
                      ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15 text-[var(--color-accent)]'
                      : 'border-[var(--color-border)]/70 bg-[var(--color-surface)] text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]'
                  }`}
                >
                  <span>{opt.label}</span>
                  {mode === opt.id && <span className="font-mono text-[10px]">เลือก</span>}
                </button>
              ))}
            </div>

            {onChangeModelVariant && (
              <div className="space-y-1.5 border-t border-[var(--color-border)]/70 pt-3">
                <p className="px-1 text-[11px] font-semibold text-[var(--color-text-muted)]">
                  รุ่นโมเดล (Model Variant)
                </p>
                {MODEL_VARIANTS.map((variant) => (
                  <button
                    key={variant.id}
                    type="button"
                    onClick={() => {
                      selectVariant(variant.id);
                      setModeMenuOpen(false);
                    }}
                    className={`flex min-h-[48px] w-full flex-col items-start justify-center rounded-xl border px-3.5 py-2 text-left transition-colors ${
                      activeVariant === variant.id
                        ? 'border-[var(--color-accent)] bg-[var(--color-primary)]/15'
                        : 'border-[var(--color-border)]/70 bg-[var(--color-surface)] hover:bg-[var(--color-surface-hover)]'
                    }`}
                  >
                    <div className="flex w-full items-center justify-between gap-2">
                      <span
                        className={`text-xs font-semibold ${
                          activeVariant === variant.id
                            ? 'text-[var(--color-accent)]'
                            : 'text-[var(--color-text)]'
                        }`}
                      >
                        {variant.label}
                      </span>
                      {activeVariant === variant.id && (
                        <span className="font-mono text-[10px] text-[var(--color-accent)]">
                          ใช้งานอยู่
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-[11px] text-[var(--color-text-secondary)]">
                      {variant.description}
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        </MobileBottomSheet>
      )}
    </div>
  );
}
