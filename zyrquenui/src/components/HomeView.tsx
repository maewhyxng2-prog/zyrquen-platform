import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Folder,
  GitBranch,
  Globe,
  Mail,
  MessageSquare,
  Mic,
  MicOff,
  Paperclip,
  PenTool,
  Send,
  Sparkles,
  ShieldAlert,
  Search,
  TestTube2,
  Wrench,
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
  type ModelVariantId,
  type ReasoningMode,
  type User,
} from '../types';
import { CopyButton } from './CopyButton';
import { MobileBottomSheet } from './MobileBottomSheet';
import { ZyrquenInfinityMark } from './ZyrquenEmblem';

interface HomeViewProps {
  token?: string | null;
  user: User;
  homeSummary: HomeSummary | null;
  nativeReady: boolean;
  loading: boolean;
  error: string | null;
  uiPreferences?: Partial<UiPreferences>;
  defaultMode?: ReasoningMode;
  selectedModelVariant?: ModelVariantId;
  onChangeMode?: (mode: ReasoningMode) => void;
  onChangeModelVariant?: (variant: ModelVariantId) => void;
  onStartPrompt: (prompt: string, mode: ReasoningMode, attachment?: string) => void;
  onOpenConversation: (conversationId: string) => void;
  onOpenAccountSettings?: () => void;
  onNavigate: (screen: AppScreen, options?: { preset?: string }) => void;
  onRetry: () => void;
}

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

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);

  const heroTitle = uiPreferences?.heroTitle?.trim() || 'ZYRQUEN Ω∞';
  const heroSubtitle = uiPreferences?.heroSubtitle ?? 'Repository · Inspect · Repair · Evidence';
  const composerPlaceholder = uiPreferences?.composerPlaceholder?.trim() || 'Describe a repository repair task...';
  const showHeroEmblem = uiPreferences?.showHeroEmblem ?? true;
  const showQuickActions = uiPreferences?.showQuickActions ?? false;
  const ambientGlow = uiPreferences?.ambientGlow ?? true;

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

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = goal.trim();
    if (!trimmed && !attachment) {
      onNavigate('workspace');
      return;
    }
    const effectiveGoal = trimmed || `วิเคราะห์และสรุปไฟล์ ${attachment?.name || 'ที่แนบมา'}`;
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
      <div className="zyrq-orbital-shell relative flex min-h-0 flex-1 flex-col overflow-hidden pb-16 text-[var(--color-text)] md:pb-0">
      {/* Low-energy orbital field; visual only, with no fabricated operational state. */}
      {ambientGlow && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0 overflow-hidden"
        >
          <div
            className="absolute left-1/2 top-[22%] h-72 w-72 -translate-x-1/2 rounded-full blur-[110px]"
            style={{ background: 'radial-gradient(circle, color-mix(in srgb, var(--color-primary) 22%, transparent) 0%, color-mix(in srgb, var(--color-accent) 8%, transparent) 55%, transparent 100%)' }}
          />
          <svg
            viewBox="0 0 1440 220"
            preserveAspectRatio="none"
            className="absolute inset-x-0 bottom-0 h-40 w-full opacity-55"
          >
            <defs>
              <linearGradient id="zyrq-home-wave" x1="0%" y1="0%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.16" />
                <stop offset="50%" stopColor="var(--color-primary-hover)" stopOpacity="0.1" />
                <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0.2" />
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
              strokeOpacity="0.32"
              strokeWidth="1.5"
            />
          </svg>
        </div>
      )}

      {/* Main Scrollable Center Viewport */}
      <div
        className={`relative z-10 flex min-h-0 flex-1 flex-col items-center overflow-y-auto overflow-x-hidden px-4 sm:px-8 ${
          viewport.keyboardOpen ? 'py-2' : 'py-5 sm:py-6'
        }`}
      >
        <section aria-labelledby="engineering-console-title" className="mb-5 w-full max-w-6xl rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]/95 p-4 shadow-[0_12px_40px_rgb(0_0_0/14%)] sm:p-5">
          <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
            <div className="min-w-0">
              <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--color-accent)]">VERIFIED ENGINEERING CONSOLE</p>
              <h2 id="engineering-console-title" className="mt-1 text-xl font-bold tracking-tight text-[var(--color-text)] sm:text-2xl">Repository repair, with evidence</h2>
              <p className="mt-1 max-w-2xl text-sm leading-6 text-[var(--color-text-secondary)]">ภาพรวมนี้อ่านจาก ZYRQUEN API จริง หาก backend ยังไม่มีข้อมูล repository หรือผลทดสอบ ระบบจะแสดงสถานะ BLOCKED/NO EVIDENCE แทนการเติมข้อมูล</p>
            </div>
            <div className="flex flex-wrap gap-2 text-[11px]">
              <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-semibold ${nativeReady ? 'border-[var(--color-success)]/30 bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] text-[var(--color-danger)]'}`}>
                {nativeReady ? <CheckCircle2 className="h-3.5 w-3.5" /> : <ShieldAlert className="h-3.5 w-3.5" />}
                Core {nativeReady ? 'PASS' : 'BLOCKED'}
              </span>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] px-2.5 py-1 font-semibold text-[var(--color-warning)]"><GitBranch className="h-3.5 w-3.5" /> Repository UNVERIFIED</span>
            </div>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { label: 'Conversations', value: homeSummary ? String(homeSummary.recent_conversations.length) : '—', detail: 'recent API records', icon: Activity },
              { label: 'Checkpoints', value: homeSummary ? String(homeSummary.counts.checkpoints) : '—', detail: 'backend-reported', icon: GitBranch },
              { label: 'Datasets', value: homeSummary ? String(homeSummary.counts.datasets) : '—', detail: 'backend-reported', icon: Folder },
              { label: 'Pending approvals', value: homeSummary ? String(homeSummary.counts.pending_approvals) : '—', detail: 'backend-reported', icon: TestTube2 },
            ].map((metric) => {
              const MetricIcon = metric.icon;
              return (
                <div key={metric.label} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
                  <div className="flex items-center justify-between gap-2"><span className="text-[11px] font-medium text-[var(--color-text-secondary)]">{metric.label}</span><MetricIcon className="h-4 w-4 text-[var(--color-accent)]" /></div>
                  <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-[var(--color-text)]">{metric.value}</p>
                  <p className="mt-1 text-[10px] text-[var(--color-text-muted)]">{metric.detail}</p>
                </div>
              );
            })}
          </div>

          <div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--color-border)]/70 pt-4">
            <button type="button" onClick={() => onNavigate('projects')} className="inline-flex min-h-[42px] items-center gap-2 rounded-xl bg-[var(--color-primary)] px-3.5 text-xs font-semibold text-white hover:bg-[var(--color-primary-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"><GitBranch className="h-4 w-4" /> Repository Center</button>
            <button type="button" onClick={() => onNavigate('inspect')} className="inline-flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 text-xs font-semibold text-[var(--color-text)] hover:border-[var(--color-accent)]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"><Search className="h-4 w-4 text-[var(--color-accent)]" /> Inspect</button>
            <button type="button" onClick={() => onNavigate('workspace')} className="inline-flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 text-xs font-semibold text-[var(--color-text)] hover:border-[var(--color-accent)]/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"><Wrench className="h-4 w-4 text-[var(--color-accent)]" /> Repair Workspace</button>
          </div>
        </section>

        {/* Email Verification Notice (strictly functional, only rendered when unverified) */}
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

        {/* Clean Centered Focal Brand Canvas */}
        <div
          className={`my-auto flex w-full max-w-2xl flex-col items-center justify-center text-center ${
            viewport.keyboardOpen ? 'py-2' : 'py-5 sm:py-6'
          }`}
        >
          {showHeroEmblem && !(viewport.keyboardOpen && viewport.height < 520) && (
            <div className={viewport.keyboardOpen ? 'mb-2' : 'mb-4'}>
              <ZyrquenInfinityMark size={viewport.keyboardOpen ? 56 : 96} glow={ambientGlow} />
            </div>
          )}
          <h1
            className={`font-display font-bold tracking-[0.06em] text-[var(--color-text)] ${
              viewport.keyboardOpen ? 'text-2xl sm:text-4xl' : 'text-3xl sm:text-5xl'
            }`}
          >
            {heroTitle}
          </h1>
          {heroSubtitle && (
            <p className="mt-2 text-sm font-medium tracking-[0.12em] text-[var(--color-text-secondary)] sm:mt-2.5 sm:text-base">
              {heroSubtitle}
            </p>
          )}

          {/* Optional Quick Actions only when enabled via UI Customizer */}
          {showQuickActions && (
            <div className="mt-8 flex flex-wrap items-center justify-center gap-2.5">
              <button
                type="button"
                onClick={() => onNavigate('workspace')}
                className="flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
              >
                <MessageSquare className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                <span>เปิด Workspace</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigate('create')}
                className="flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
              >
                <PenTool className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                <span>สร้างงาน</span>
              </button>
              <button
                type="button"
                onClick={() => onNavigate('analysis')}
                className="flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)] whitespace-nowrap"
              >
                <Wrench className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                <span>วิเคราะห์</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Bottom-Pinned Command Input Bar (Android Mobile Keyboard & Desktop Safe) */}
      <div
        className={`sticky bottom-0 z-20 shrink-0 px-3 pt-2 sm:px-6 ${
          viewport.keyboardOpen ? 'pb-2' : 'pb-3 pb-safe sm:pb-6'
        }`}
      >
        <form onSubmit={handleSubmit} className="relative mx-auto w-full max-w-3xl">
          {/* Desktop Upward Popover: Recent Conversations / Projects */}
          {projectsMenuOpen && !viewport.isMobileViewport && (
            <div
              role="dialog"
              aria-label="โปรเจกต์และบทสนทนาล่าสุด"
              className="absolute bottom-full left-0 mb-2 w-full max-w-[calc(100vw-1.5rem)] overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] shadow-2xl sm:max-w-xs"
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

          {/* Desktop Upward Popover: Reasoning Mode & Model */}
          {modeMenuOpen && !viewport.isMobileViewport && (
            <div
              role="dialog"
              aria-label="โหมดการให้เหตุผล"
              className="absolute bottom-full left-10 mb-2 w-72 overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-1.5 shadow-2xl"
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

          <div className="zyrq-glow overflow-hidden rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]/95 backdrop-blur-md transition-colors focus-within:border-[var(--color-focus)]">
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

            <div className="flex items-start gap-2.5 px-3.5 pt-3 pb-1.5">
              <Sparkles
                className="mt-1.5 h-4 w-4 shrink-0 text-[var(--color-primary)]"
                aria-hidden="true"
              />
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
                className="max-h-40 min-h-[42px] w-full resize-none overflow-y-auto bg-transparent py-1 text-[15px] leading-relaxed text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none"
              />
            </div>

            {/* Clean Composer Bottom Action Row */}
            <div className="flex items-center justify-between gap-2 px-3 pb-2.5 pt-1">
              <div className="flex items-center gap-1.5">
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
                  title="แนบไฟล์งาน"
                  className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]"
                >
                  <Paperclip className="h-4 w-4" aria-hidden="true" />
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setModeMenuOpen(false);
                    setProjectsMenuOpen((prev) => !prev);
                  }}
                  aria-label="เลือกโปรเจกต์หรือประวัติล่าสุด"
                  aria-expanded={projectsMenuOpen}
                  title="บทสนทนาและโปรเจกต์"
                  className={`flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border transition-colors ${
                    projectsMenuOpen
                      ? 'border-[var(--color-accent)] bg-[var(--color-surface-hover)] text-[var(--color-accent)]'
                      : 'border-[var(--color-border)] bg-[var(--color-surface)]/80 text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]'
                  }`}
                >
                  <Folder className="h-4 w-4" aria-hidden="true" />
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
                  className={`flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center gap-1.5 rounded-xl border px-2 transition-colors ${
                    mode !== 'auto' || modeMenuOpen
                      ? 'border-[var(--color-accent)] bg-[var(--color-surface-hover)] text-[var(--color-accent)]'
                      : 'border-[var(--color-border)] bg-[var(--color-surface)]/80 text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]'
                  }`}
                >
                  <Globe className="h-4 w-4 shrink-0" aria-hidden="true" />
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
                    className={`flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border transition-colors ${
                      listening
                        ? 'border-[var(--color-accent)] bg-[var(--color-accent)]/15 text-[var(--color-accent)]'
                        : 'border-[var(--color-border)] bg-[var(--color-surface)]/80 text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]'
                    }`}
                  >
                    {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                  </button>
                )}
              </div>

              <button
                type="submit"
                aria-label="ส่งคำสั่งงาน"
                className="zyrq-nav-active flex min-h-[44px] sm:min-h-[38px] items-center justify-center gap-2 rounded-xl px-4 text-xs font-semibold text-white transition-opacity hover:opacity-95 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap"
              >
                <Send className="h-4 w-4" aria-hidden="true" />
                <span className="sr-only">เริ่มดำเนินงาน</span>
              </button>
            </div>
          </div>
        </form>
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
