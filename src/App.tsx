import { Component, Suspense, lazy, useCallback, useEffect, useRef, useState, type ComponentType, type ErrorInfo, type ReactNode } from 'react';
import { WifiOff } from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { AgentHubBar } from './components/AgentHubBar';
import { AppShell } from './components/AppShell';
import { AuthGate } from './components/AuthGate';
import { HomeView, type HomeEngineeringExecuteParams } from './components/HomeView';
import { PersistentComposer } from './components/PersistentComposer';
import { PublicWebsite } from './components/PublicWebsite';
import { RepositoryRepairView } from './components/RepositoryRepairViews';
import { UiCustomizerDrawer } from './components/UiCustomizerDrawer';
import type { ResearchSubTab } from './components/WorkbenchViews';

function lazyWithRetry<T extends ComponentType<any>>(
  importer: () => Promise<{ default: T }>
) {
  return lazy(async () => {
    try {
      return await importer();
    } catch (firstErr) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      try {
        return await importer();
      } catch {
        throw firstErr;
      }
    }
  });
}

class LazyRouteErrorBoundary extends Component<
  { children: ReactNode; resetKey?: string },
  { hasError: boolean }
> {
  state = { hasError: false };

  static getDerivedStateFromError(): { hasError: boolean } {
    return { hasError: true };
  }

  componentDidUpdate(prevProps: { resetKey?: string }) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false });
    }
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    // Caught by boundary so dynamic import errors render a recoverable retry UI.
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="mx-auto my-12 max-w-md rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-6 text-center">
          <p className="text-sm font-medium text-[var(--color-text)]">
            ไม่สามารถโหลดหน้านี้ได้ชั่วคราว
          </p>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            กรุณาลองโหลดใหม่อีกครั้ง
          </p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-4 inline-flex h-10 items-center justify-center rounded-xl bg-[var(--color-primary)] px-4 text-xs font-medium text-white hover:bg-[var(--color-primary-hover)]"
          >
            โหลดหน้าใหม่
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const CommandPalette = lazyWithRetry(() =>
  import('./components/CommandPalette').then((m) => ({ default: m.CommandPalette }))
);
const MemoryWorkflowsView = lazyWithRetry(() =>
  import('./components/MemoryWorkflowsView').then((m) => ({ default: m.MemoryWorkflowsView }))
);
const SettingsView = lazyWithRetry(() =>
  import('./components/SettingsView').then((m) => ({ default: m.SettingsView }))
);
const WorkspaceView = lazyWithRetry(() =>
  import('./components/WorkspaceView').then((m) => ({ default: m.WorkspaceView }))
);
const TerminalWorkbench = lazyWithRetry(() =>
  import('./components/TerminalWorkbench').then((m) => ({ default: m.TerminalWorkbench }))
);
const ProjectsView = lazyWithRetry(() =>
  import('./components/IntelligenceWorkspaceViews').then((m) => ({ default: m.ProjectsView }))
);
const MyTasksView = lazyWithRetry(() =>
  import('./components/IntelligenceWorkspaceViews').then((m) => ({ default: m.MyTasksView }))
);
const CreateArtifactView = lazyWithRetry(() =>
  import('./components/IntelligenceWorkspaceViews').then((m) => ({ default: m.CreateArtifactView }))
);
const AnalysisView = lazyWithRetry(() =>
  import('./components/IntelligenceWorkspaceViews').then((m) => ({ default: m.AnalysisView }))
);
const ArtifactsView = lazyWithRetry(() =>
  import('./components/IntelligenceWorkspaceViews').then((m) => ({ default: m.ArtifactsView }))
);
const GoogleDriveView = lazyWithRetry(() =>
  import('./components/GoogleDriveView').then((m) => ({ default: m.GoogleDriveView }))
);
const ResearchHubView = lazyWithRetry(() =>
  import('./components/WorkbenchViews').then((m) => ({ default: m.ResearchHubView }))
);
const ModelsWorkbenchView = lazyWithRetry(() =>
  import('./components/WorkbenchViews').then((m) => ({ default: m.ModelsWorkbenchView }))
);
const DatasetsWorkbenchView = lazyWithRetry(() =>
  import('./components/WorkbenchViews').then((m) => ({ default: m.DatasetsWorkbenchView }))
);
const TrainingWorkbenchView = lazyWithRetry(() =>
  import('./components/WorkbenchViews').then((m) => ({ default: m.TrainingWorkbenchView }))
);
const EvaluationWorkbenchView = lazyWithRetry(() =>
  import('./components/WorkbenchViews').then((m) => ({ default: m.EvaluationWorkbenchView }))
);
import type { CreatePresetKind } from './components/IntelligenceWorkspaceViews';
import { apiRequest, ApiError, streamConversationMessage } from './lib/api';
import { decideToolCenterInvocation, formatCommandReport, getApprovalDecision, isCommandIntent, readPendingToolCenterApprovals, runChatCommand, writePendingToolCenterApprovals } from './lib/chatCommand';
import { useZyrquenTheme } from './lib/theme';
import { useUiPreferences } from './lib/uiPreferences';
import type {
  AppScreen,
  AuthStatus,
  ClientLatencySample,
  ConversationSummary,
  HomeSummary,
  IntelligenceWorkflowOverview,
  IntelligenceWorkflowRun,
  MemorySnapshot,
  MessageItem,
  ModelVariantId,
  ReasoningMode,
  SettingsTab,
  ThreadCleanupVerification,
  User,
} from './types';
export type { MemorySnapshot, ThreadCleanupVerification } from './types';

type AuthMeResponse = { user: User };
type ConversationsListResponse = { conversations: ConversationSummary[] };
type ConversationThreadResponse = {
  conversation: ConversationSummary;
  messages: MessageItem[];
};
type PerfMonitorWindow = {
  __ZYRQUEN_PERF_MONITOR__?: { cleanupVerification?: ThreadCleanupVerification | null };
};

function readRouteFromUrl(): {
  screen: AppScreen;
  conversationId: string | null;
  runId: string | null;
  settingsTab: SettingsTab;
  verifyToken: string | null;
  resetToken: string | null;
} {
  const params = new URLSearchParams(window.location.search);
  const view = params.get('view');
  const cid = params.get('cid');
  const runId = params.get('run');
  const tab = params.get('tab');
  const verifyToken = params.get('verify_token');
  const resetToken = params.get('reset_token');

  const screen: AppScreen =
    view === 'research' ||
    view === 'projects' ||
    view === 'tasks' ||
    view === 'activity' ||
    view === 'create' ||
    view === 'analysis' ||
    view === 'artifacts' ||
    view === 'workspace' ||
    view === 'terminal' ||
    view === 'inspect' ||
    view === 'diff' ||
    view === 'test' ||
    view === 'evidence' ||
    view === 'models' ||
    view === 'datasets' ||
    view === 'training' ||
    view === 'evaluation' ||
    view === 'approval' ||
    view === 'memory' ||
    view === 'drive' ||
    view === 'settings'
      ? view
      : 'overview';
  const settingsTab: SettingsTab =
    tab === 'developer' || tab === 'admin' ? tab : 'account';

  return {
    screen,
    conversationId: cid || null,
    runId: runId || null,
    settingsTab,
    verifyToken: verifyToken || null,
    resetToken: resetToken || null,
  };
}

function buildUrl(
  screen: AppScreen,
  conversationId: string | null,
  settingsTab: SettingsTab,
  runId: string | null = null
): string {
  const params = new URLSearchParams();
  if (screen !== 'overview') {
    params.set('view', screen);
  }
  if (screen === 'workspace' && conversationId) {
    params.set('cid', conversationId);
  }
  if (
    runId &&
    (screen === 'overview' ||
      screen === 'inspect' ||
      screen === 'diff' ||
      screen === 'test' ||
      screen === 'evidence' ||
      screen === 'approval')
  ) {
    params.set('run', runId);
  }
  if (screen === 'settings' && settingsTab !== 'account') {
    params.set('tab', settingsTab);
  }
  const qs = params.toString();
  const basePath = window.location.pathname === '/login' ? '/' : window.location.pathname;
  return qs ? `${basePath}?${qs}` : basePath;
}

export interface ThreadLoadEntry {
  requestId: number;
  conversationId: string;
  controller: AbortController;
  cleanedUp: boolean;
  settled: boolean;
}

interface BrowserPerformanceMemory {
  usedJSHeapSize: number;
  totalJSHeapSize: number;
  jsHeapSizeLimit: number;
}

const PERF_SAMPLE_LIMIT = 60;
const HEAP_LEAK_THRESHOLD_MB = 48;
const textByteEncoder = typeof TextEncoder !== 'undefined' ? new TextEncoder() : null;

export function verifyThreadEffectCleanup(
  entries: Iterable<ThreadLoadEntry>
): ThreadCleanupVerification {
  const leakedRequestIds: number[] = [];
  let activeCount = 0;
  let abortedCount = 0;

  for (const entry of entries) {
    if (entry.controller.signal.aborted) {
      abortedCount += 1;
    }
    if (!entry.settled && !entry.cleanedUp) {
      activeCount += 1;
    }
    if (entry.cleanedUp && !entry.controller.signal.aborted && !entry.settled) {
      leakedRequestIds.push(entry.requestId);
    }
  }

  return {
    clean: leakedRequestIds.length === 0,
    activeCount,
    abortedCount,
    leakedRequestIds,
    checkedAt: Date.now(),
  };
}

export function readRuntimeMemorySnapshot(params: {
  streamingContent: string | null;
  messageCount: number;
  activeStreamCount: number;
  pendingThreadLoads: number;
  baselineHeapMB: number | null;
}): MemorySnapshot {
  const perf =
    typeof performance !== 'undefined'
      ? (performance as unknown as { memory?: BrowserPerformanceMemory })
      : undefined;
  const mem = perf?.memory;
  const heapSupported = Boolean(
    mem &&
      typeof mem.usedJSHeapSize === 'number' &&
      typeof mem.totalJSHeapSize === 'number' &&
      typeof mem.jsHeapSizeLimit === 'number'
  );

  const toMB = (bytes: number) => Math.round((bytes / (1024 * 1024)) * 100) / 100;
  const usedJSHeapMB = heapSupported && mem ? toMB(mem.usedJSHeapSize) : null;
  const totalJSHeapMB = heapSupported && mem ? toMB(mem.totalJSHeapSize) : null;
  const jsHeapLimitMB = heapSupported && mem ? toMB(mem.jsHeapSizeLimit) : null;
  const heapDeltaMB =
    usedJSHeapMB !== null && params.baselineHeapMB !== null
      ? Math.round((usedJSHeapMB - params.baselineHeapMB) * 100) / 100
      : null;

  const content = params.streamingContent || '';
  const streamBufferBytes = textByteEncoder
    ? textByteEncoder.encode(content).byteLength
    : content.length * 2;

  return {
    timestamp: Date.now(),
    heapSupported,
    usedJSHeapMB,
    totalJSHeapMB,
    jsHeapLimitMB,
    streamBufferBytes,
    messageCount: params.messageCount,
    activeStreamCount: params.activeStreamCount,
    pendingThreadLoads: params.pendingThreadLoads,
    heapDeltaMB,
    leakWarning:
      (heapDeltaMB !== null && heapDeltaMB >= HEAP_LEAK_THRESHOLD_MB) ||
      params.pendingThreadLoads > 1,
  };
}

export interface PerformanceMonitorProps {
  active: boolean;
  streaming: boolean;
  streamingContent: string | null;
  messageCount: number;
  getActiveStreamCount: () => number;
  getPendingThreadLoads: () => number;
  getCleanupVerification?: () => ThreadCleanupVerification | null;
  sampleIntervalMs?: number;
  onSample?: (snapshot: MemorySnapshot) => void;
}

export function PerformanceMonitor({
  active,
  streaming,
  streamingContent,
  messageCount,
  getActiveStreamCount,
  getPendingThreadLoads,
  getCleanupVerification,
  sampleIntervalMs = 1000,
  onSample,
}: PerformanceMonitorProps) {
  const samplesRef = useRef<MemorySnapshot[]>([]);
  const baselineHeapRef = useRef<number | null>(null);
  const latestMetricsRef = useRef({
    streamingContent,
    messageCount,
    getActiveStreamCount,
    getPendingThreadLoads,
    getCleanupVerification,
  });
  const onSampleRef = useRef(onSample);

  useEffect(() => {
    latestMetricsRef.current = {
      streamingContent,
      messageCount,
      getActiveStreamCount,
      getPendingThreadLoads,
      getCleanupVerification,
    };
  }, [
    streamingContent,
    messageCount,
    getActiveStreamCount,
    getPendingThreadLoads,
    getCleanupVerification,
  ]);

  useEffect(() => {
    onSampleRef.current = onSample;
  }, [onSample]);

  const recordSample = useCallback(() => {
    const cur = latestMetricsRef.current;
    const snap = readRuntimeMemorySnapshot({
      streamingContent: cur.streamingContent,
      messageCount: cur.messageCount,
      activeStreamCount: cur.getActiveStreamCount(),
      pendingThreadLoads: cur.getPendingThreadLoads(),
      baselineHeapMB: baselineHeapRef.current,
    });
    if (baselineHeapRef.current === null && snap.usedJSHeapMB !== null) {
      baselineHeapRef.current = snap.usedJSHeapMB;
      snap.heapDeltaMB = 0;
    }

    const nextSamples = [...samplesRef.current, snap];
    if (nextSamples.length > PERF_SAMPLE_LIMIT) {
      nextSamples.splice(0, nextSamples.length - PERF_SAMPLE_LIMIT);
    }
    samplesRef.current = nextSamples;

    if (typeof window !== 'undefined') {
      (
        window as unknown as {
          __ZYRQUEN_PERF_MONITOR__?: {
            active: boolean;
            streaming: boolean;
            latest: MemorySnapshot;
            samplesCount: number;
            cleanupVerification: ThreadCleanupVerification | null;
          };
        }
      ).__ZYRQUEN_PERF_MONITOR__ = {
        active,
        streaming,
        latest: snap,
        samplesCount: nextSamples.length,
        cleanupVerification: cur.getCleanupVerification?.() ?? null,
      };
    }

    onSampleRef.current?.(snap);
  }, [active, streaming]);

  useEffect(() => {
    if (!active) {
      baselineHeapRef.current = null;
      samplesRef.current = [];
      return;
    }

    recordSample();
    if (!streaming) return;

    const timer = window.setInterval(recordSample, Math.max(200, sampleIntervalMs));
    return () => {
      window.clearInterval(timer);
      baselineHeapRef.current = null;
    };
  }, [active, streaming, sampleIntervalMs, recordSample]);

  useEffect(() => {
    if (!active || !streaming) return;
    recordSample();
  }, [active, streaming, streamingContent, recordSample]);

  return null;
}

export default function App() {
  const { theme } = useZyrquenTheme();
  const {
    preferences: uiPreferences,
    updatePreferences: updateUiPreferences,
    resetPreferences: resetUiPreferences,
  } = useUiPreferences(theme);
  const initialRoute = readRouteFromUrl();

  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [connectionError, setConnectionError] = useState<string | null>(null);
  const [nativeReady, setNativeReady] = useState(false);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);

  const [screen, setScreen] = useState<AppScreen>(initialRoute.screen);
  const [settingsTab, setSettingsTab] = useState<SettingsTab>(initialRoute.settingsTab);
  const [verifyToken, setVerifyToken] = useState<string | null>(initialRoute.verifyToken);
  const [resetToken, setResetToken] = useState<string | null>(initialRoute.resetToken);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    initialRoute.conversationId
  );
  const [selectedRunId, setSelectedRunId] = useState<string | null>(initialRoute.runId);
  const [activeWorkflowRun, setActiveWorkflowRun] = useState<IntelligenceWorkflowRun | null>(null);
  const selectedRunIdRef = useRef<string | null>(initialRoute.runId);

  const [homeSummary, setHomeSummary] = useState<HomeSummary | null>(null);
  const [homeLoading, setHomeLoading] = useState(false);
  const [homeError, setHomeError] = useState<string | null>(null);

  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeTitle, setActiveTitle] = useState('เซสชันใหม่');
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [loadingThread, setLoadingThread] = useState(false);
  const [sending, setSending] = useState(false);
  const [streamingContent, setStreamingContent] = useState<string | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [lastFailedPrompt, setLastFailedPrompt] = useState<{
    content: string;
    mode: ReasoningMode;
    attachment?: string;
    modelVariant?: ModelVariantId;
  } | null>(null);

  const [defaultMode, setDefaultMode] = useState<ReasoningMode>('auto');
  const [selectedModelVariant, setSelectedModelVariant] =
    useState<ModelVariantId>('zyrquen-omega-v1');
  const [createPreset, setCreatePreset] = useState<CreatePresetKind>('software');
  const [autoExpandTrace, setAutoExpandTrace] = useState(false);
  const [researchSubTab, setResearchSubTab] = useState<ResearchSubTab>('projects');
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [customizerOpen, setCustomizerOpen] = useState(false);
  const [isOnline, setIsOnline] = useState<boolean>(() =>
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
  const [perfSamples, setPerfSamples] = useState<MemorySnapshot[]>([]);
  const [clientLatencies, setClientLatencies] = useState<ClientLatencySample[]>([]);
  const [cleanupVerification, setCleanupVerification] = useState<ThreadCleanupVerification | null>(null);
  const skipNextLoadCidRef = useRef<string | null>(null);
  const activeThreadRequestsRef = useRef<Map<number, ThreadLoadEntry>>(new Map());
  const threadRequestSeqRef = useRef(0);
  const activeStreamControllerRef = useRef<AbortController | null>(null);
  const lastCleanupVerificationRef = useRef<ThreadCleanupVerification | null>(null);
  const baselineHeapRef = useRef<number | null>(null);
  const isPublicWebsite = window.location.pathname === '/site';

  const handlePerfSample = useCallback((snapshot: MemorySnapshot) => {
    setPerfSamples((prev) => {
      const next = [...prev, snapshot];
      return next.length > PERF_SAMPLE_LIMIT ? next.slice(next.length - PERF_SAMPLE_LIMIT) : next;
    });
    if (lastCleanupVerificationRef.current) {
      setCleanupVerification(lastCleanupVerificationRef.current);
    }
  }, []);

  const handleCapturePerfSampleNow = useCallback(() => {
    const snap = readRuntimeMemorySnapshot({
      streamingContent,
      messageCount: messages.length,
      activeStreamCount: activeStreamControllerRef.current ? 1 : 0,
      pendingThreadLoads: activeThreadRequestsRef.current.size,
      baselineHeapMB: baselineHeapRef.current,
    });
    if (baselineHeapRef.current === null && snap.usedJSHeapMB !== null) {
      baselineHeapRef.current = snap.usedJSHeapMB;
      snap.heapDeltaMB = 0;
    }
    handlePerfSample(snap);
  }, [handlePerfSample, messages.length, streamingContent]);

  const pushRoute = useCallback(
    (
      nextScreen: AppScreen,
      nextCid: string | null = null,
      nextTab: SettingsTab = 'account',
      nextRunId: string | null = selectedRunId
    ) => {
      const targetUrl = buildUrl(nextScreen, nextCid, nextTab, nextRunId);
      if (window.location.pathname + window.location.search !== targetUrl) {
        window.history.pushState(
          { screen: nextScreen, conversationId: nextCid, settingsTab: nextTab, runId: nextRunId },
          '',
          targetUrl
        );
      }
      setScreen(nextScreen);
      setActiveConversationId(nextCid);
      setSettingsTab(nextTab);
      if (nextRunId !== selectedRunId) {
        setSelectedRunId(nextRunId);
      }
    },
    [selectedRunId]
  );

  const handleSelectRunId = useCallback(
    (runId: string | null) => {
      selectedRunIdRef.current = runId;
      setSelectedRunId(runId);
      const targetUrl = buildUrl(screen, activeConversationId, settingsTab, runId);
      if (window.location.pathname + window.location.search !== targetUrl) {
        window.history.replaceState(
          { screen, conversationId: activeConversationId, settingsTab, runId },
          '',
          targetUrl
        );
      }
    },
    [activeConversationId, screen, settingsTab]
  );

  useEffect(() => {
    const onPopState = () => {
      const parsed = readRouteFromUrl();
      setScreen(parsed.screen);
      setActiveConversationId(parsed.conversationId);
      setSelectedRunId(parsed.runId);
      setSettingsTab(parsed.settingsTab);
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const bootstrapAuthAndHealth = useCallback(async () => {
    setConnectionError(null);
    try {
      const [status, health, meRes] = await Promise.all([
        apiRequest<AuthStatus>('/api/auth/status'),
        apiRequest<{ ok: boolean; nativeCore: string }>('/api/health').catch(() => ({
          ok: false,
          nativeCore: 'offline',
        })),
        apiRequest<AuthMeResponse>('/api/auth/me').catch(() => null),
      ]);
      setAuthStatus(status);
      setNativeReady(health.ok && health.nativeCore === 'ready');
      if (meRes?.user) {
        setUser(meRes.user);
        setToken((prev) => prev || '__cookie__');
      }
    } catch (err) {
      setNativeReady(false);
      setConnectionError(
        err instanceof ApiError
          ? err.message
          : 'ไม่สามารถเชื่อมต่อกับ ZYRQUEN Cloud Core ได้ กรุณาตรวจสอบการเชื่อมต่ออินเทอร์เน็ต'
      );
    }
  }, []);

  useEffect(() => {
    const onOnline = () => {
      setIsOnline(true);
      void bootstrapAuthAndHealth();
    };
    const onOffline = () => {
      setIsOnline(false);
      setNativeReady(false);
    };
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, [bootstrapAuthAndHealth]);

  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active && isOnline) void bootstrapAuthAndHealth();
    });
    return () => {
      active = false;
    };
  }, [bootstrapAuthAndHealth, isOnline]);

  const loadHomeAndConversations = useCallback(async () => {
    if (!token) return;
    await Promise.resolve();
    setHomeLoading(true);
    setHomeError(null);
    try {
      const [summary, convList, wfOverview] = await Promise.all([
        apiRequest<HomeSummary>('/api/home', { token }),
        apiRequest<ConversationsListResponse>('/api/conversations', { token }),
        apiRequest<IntelligenceWorkflowOverview>('/api/intelligence-workflow/overview', {
          token,
        }).catch(() => null),
      ]);
      setHomeSummary(summary);
      setConversations(convList.conversations);
      if (wfOverview?.ok) {
        const currentRunId = selectedRunIdRef.current;
        const chosen =
          (currentRunId && wfOverview.runs.find((r) => r.id === currentRunId)) ||
          wfOverview.latest_run ||
          null;
        setActiveWorkflowRun(chosen);
      }
    } catch (err) {
      setHomeError(err instanceof ApiError ? err.message : 'Unable to load workspace summary');
    } finally {
      setHomeLoading(false);
    }
  }, [token]);

  const handleRunEngineeringCommand = useCallback(
    async (params: HomeEngineeringExecuteParams): Promise<IntelligenceWorkflowRun | null> => {
      if (!token) return null;
      const res = params.useRepoRepair
        ? await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
            '/api/intelligence-workflow/repo-repair',
            {
              method: 'POST',
              token,
              body: {
                repoPath: params.targetPath,
                command: params.command,
                mode: params.permissionPolicy === 'read_only' ? 'inspect' : 'auto',
                permissionPolicy: params.permissionPolicy,
              },
            }
          )
        : await apiRequest<{ ok: boolean; run?: IntelligenceWorkflowRun }>(
            '/api/intelligence-workflow/commands',
            {
              method: 'POST',
              token,
              body: {
                command: params.command,
                targetPath: params.targetPath,
                permissionPolicy: params.permissionPolicy,
                mode: params.mode,
              },
            }
          );

      const runResult = res.run || null;
      if (runResult) {
        setActiveWorkflowRun(runResult);
        handleSelectRunId(runResult.id);
        setNativeReady(true);
        void loadHomeAndConversations();
      }
      return runResult;
    },
    [handleSelectRunId, loadHomeAndConversations, token]
  );

  useEffect(() => {
    if (!token || !user) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) void loadHomeAndConversations();
    });
    return () => {
      active = false;
    };
  }, [loadHomeAndConversations, token, user]);

  useEffect(() => {
    if (!token || !user || !verifyToken) return;
    let active = true;
    apiRequest<{ ok: boolean; user?: User }>('/api/auth/verify-email', {
      method: 'POST',
      token,
      body: { token: verifyToken },
    })
      .then((res) => {
        if (!active) return;
        if (res.ok && res.user) {
          setUser(res.user);
        }
        setVerifyToken(null);
        const cleanUrl = buildUrl(screen, activeConversationId, settingsTab);
        window.history.replaceState(
          { screen, conversationId: activeConversationId, settingsTab },
          '',
          cleanUrl
        );
      })
      .catch(() => {
        if (active) setVerifyToken(null);
      });
    return () => {
      active = false;
    };
  }, [activeConversationId, screen, settingsTab, token, user, verifyToken]);

  useEffect(() => {
    if (!token || !user) return;
    if (window.location.pathname === '/login') {
      const targetUrl = buildUrl(screen, activeConversationId, settingsTab);
      window.history.replaceState(
        { screen, conversationId: activeConversationId, settingsTab },
        '',
        targetUrl
      );
    }
  }, [activeConversationId, screen, settingsTab, token, user]);

  const loadConversationThread = useCallback(
    async (
      cid: string,
      options?: {
        signal?: AbortSignal;
        isActive?: () => boolean;
      }
    ) => {
      if (!token) return;
      const controller = new AbortController();
      const requestId = ++threadRequestSeqRef.current;
      const entry: ThreadLoadEntry = {
        requestId,
        conversationId: cid,
        controller,
        cleanedUp: false,
        settled: false,
      };
      activeThreadRequestsRef.current.set(requestId, entry);

      const onExternalAbort = () => {
        entry.cleanedUp = true;
        controller.abort();
      };
      if (options?.signal) {
        if (options.signal.aborted) {
          onExternalAbort();
        } else {
          options.signal.addEventListener('abort', onExternalAbort, { once: true });
        }
      }

      const canCommit = () =>
        !controller.signal.aborted && (!options?.isActive || options.isActive());

      await Promise.resolve();
      if (!canCommit()) {
        entry.settled = true;
        activeThreadRequestsRef.current.delete(requestId);
        options?.signal?.removeEventListener('abort', onExternalAbort);
        return;
      }

      setLoadingThread(true);
      setWorkspaceError(null);
      try {
        const res = await apiRequest<ConversationThreadResponse>(`/api/conversations/${cid}`, {
          token,
          signal: controller.signal,
        });
        if (!canCommit()) return;
        setActiveTitle(res.conversation.title);
        setMessages(res.messages);
      } catch (err) {
        if (controller.signal.aborted || (err instanceof Error && err.name === 'AbortError')) {
          return;
        }
        if (canCommit()) {
          if (err instanceof ApiError && err.status === 404) {
            // Stale or deleted conversation ID: cleanly reset to a fresh session without surfacing "Conversation not found"
            setActiveConversationId(null);
            setActiveTitle('เซสชันใหม่');
            setMessages([]);
            setWorkspaceError(null);
            const cleanUrl = buildUrl('workspace', null, settingsTab);
            if (window.location.pathname + window.location.search !== cleanUrl) {
              window.history.replaceState(
                { screen: 'workspace', conversationId: null, settingsTab },
                '',
                cleanUrl
              );
            }
            void loadHomeAndConversations();
          } else {
            setWorkspaceError(err instanceof ApiError ? err.message : 'Failed to load conversation');
          }
        }
      } finally {
        entry.settled = true;
        activeThreadRequestsRef.current.delete(requestId);
        options?.signal?.removeEventListener('abort', onExternalAbort);
        if (canCommit()) {
          setLoadingThread(false);
        }
      }
    },
    [loadHomeAndConversations, settingsTab, token]
  );

  useEffect(() => {
    if (!token || screen !== 'workspace' || !activeConversationId) return;
    if (skipNextLoadCidRef.current === activeConversationId) {
      skipNextLoadCidRef.current = null;
      return;
    }

    let active = true;
    const cid = activeConversationId;
    const controller = new AbortController();
    const threadRequests = activeThreadRequestsRef.current;

    Promise.resolve().then(() => {
      if (active && !controller.signal.aborted) {
        void loadConversationThread(cid, {
          signal: controller.signal,
          isActive: () => active,
        });
      }
    });

    return () => {
      active = false;
      controller.abort();
      for (const entry of threadRequests.values()) {
        if (entry.conversationId === cid && !entry.settled) {
          entry.cleanedUp = true;
          entry.controller.abort();
        }
      }
      const verification = verifyThreadEffectCleanup(threadRequests.values());
      lastCleanupVerificationRef.current = verification;
      if (typeof window !== 'undefined') {
        const win = window as unknown as PerfMonitorWindow;
        if (win.__ZYRQUEN_PERF_MONITOR__) {
          win.__ZYRQUEN_PERF_MONITOR__.cleanupVerification = verification;
        }
      }
      for (const [reqId, entry] of threadRequests.entries()) {
        if (entry.settled || entry.controller.signal.aborted) {
          threadRequests.delete(reqId);
        }
      }
    };
  }, [activeConversationId, loadConversationThread, screen, token]);

  async function handleStartPrompt(prompt: string, mode: ReasoningMode, attachment?: string) {
    if (!token) return;
    setWorkspaceError(null);
    const titleSeed = prompt.trim() || (attachment ? 'วิเคราะห์เอกสารที่แนบ' : 'งานใหม่');
    try {
      const created = await apiRequest<{ conversation: ConversationSummary }>('/api/conversations', {
        method: 'POST',
        token,
        body: { title: titleSeed.slice(0, 48), mode },
      });
      const cid = created.conversation.id;
      skipNextLoadCidRef.current = cid;
      setConversations((prev) => [
        { ...created.conversation, message_count: 0 },
        ...prev,
      ]);
      setActiveTitle(created.conversation.title);
      setMessages([]);
      pushRoute('workspace', cid, settingsTab);
      await sendMessageToConversation(cid, prompt, mode, attachment, selectedModelVariant);
    } catch (err) {
      setWorkspaceError(err instanceof ApiError ? err.message : 'Failed to start task');
    }
  }

  async function handleCreateProject(title: string, initialPrompt?: string) {
    if (!token) return;
    setWorkspaceError(null);
    const created = await apiRequest<{ conversation: ConversationSummary }>('/api/conversations', {
      method: 'POST',
      token,
      body: { title: title.slice(0, 80), mode: defaultMode },
    });
    const cid = created.conversation.id;
    skipNextLoadCidRef.current = cid;
    setConversations((prev) => [
      { ...created.conversation, message_count: 0 },
      ...prev,
    ]);
    setActiveTitle(created.conversation.title);
    setMessages([]);
    pushRoute('workspace', cid, settingsTab);
    if (initialPrompt && initialPrompt.trim()) {
      await sendMessageToConversation(cid, initialPrompt.trim(), defaultMode, undefined, selectedModelVariant);
    } else {
      void loadHomeAndConversations();
    }
  }

  async function sendMessageToConversation(
    cid: string | null,
    content: string,
    mode: ReasoningMode,
    attachment?: string,
    modelVariant: ModelVariantId = selectedModelVariant
  ) {
    if (!token) return;
    activeStreamControllerRef.current?.abort();
    const streamController = new AbortController();
    activeStreamControllerRef.current = streamController;

    setSending(true);
    setStreamingContent(null);
    setWorkspaceError(null);
    setLastFailedPrompt(null);

    try {
      const createFreshConversation = async () => {
        const created = await apiRequest<{ conversation: ConversationSummary }>('/api/conversations', {
          method: 'POST',
          token,
          signal: streamController.signal,
          body: { title: content ? content.slice(0, 48) : 'Attached Context', mode },
        });
        const newCid = created.conversation.id;
        skipNextLoadCidRef.current = newCid;
        setConversations((prev) => [
          { ...created.conversation, message_count: 0 },
          ...prev.filter((c) => c.id !== newCid),
        ]);
        setActiveTitle(created.conversation.title);
        pushRoute('workspace', newCid, settingsTab);
        return newCid;
      };

      let targetCid = cid;
      if (!targetCid) {
        targetCid = await createFreshConversation();
      }

      // Pending approval references are scoped to this conversation and survive same-tab reloads.
      const approvalDecision = getApprovalDecision(content);
      let pendingStorage: Storage | null = null;
      try { pendingStorage = window.sessionStorage; } catch { pendingStorage = null; }
      const pendingInvocations = readPendingToolCenterApprovals(pendingStorage, targetCid);
      if (!attachment && approvalDecision) {
        let remaining = pendingInvocations;
        let report = '';
        if (!pendingInvocations.length) {
          report = 'ไม่พบ Invocation ที่รออนุมัติซึ่งเชื่อมโยงกับบทสนทนานี้ในแท็บปัจจุบัน จึงไม่มีการส่งคำสั่งอนุมัติ';
        } else if (user?.role !== 'admin') {
          report = 'คำขอนี้ยังรออนุมัติอยู่ การอนุมัติหรือปฏิเสธต้องใช้บัญชี Admin เท่านั้น';
        } else {
          const outcomes: string[] = [];
          remaining = [];
          for (const item of pendingInvocations) {
            try {
              const decided = await decideToolCenterInvocation(token, item.invocation_id, approvalDecision, streamController.signal);
              if (decided.ok && decided.status !== 'PENDING_APPROVAL') outcomes.push(`${item.capability_id}: ${decided.status || 'DECIDED'}`);
              else { remaining.push(item); outcomes.push(`${item.capability_id}: ${decided.error || 'ยังดำเนินการไม่สำเร็จ'}`); }
            } catch (error) {
              remaining.push(item);
              outcomes.push(`${item.capability_id}: ${error instanceof Error ? error.message : 'เกิดข้อผิดพลาด'}`);
            }
          }
          writePendingToolCenterApprovals(pendingStorage, targetCid, remaining);
          report = outcomes.join('\n');
          if (remaining.length) report += '\nยังมี Invocation ที่รอการจัดการ';
        }
        const approvalCompleted = pendingInvocations.length > 0 && user?.role === 'admin' && remaining.length === 0;
        const now = new Date().toISOString();
        setNativeReady(true);
        setMessages((prev) => [...prev,
          { id: `cmd-${Date.now()}-user`, conversation_id: targetCid ?? '', role: 'user', content, mode, trace_json: null, status: 'completed', created_at: now },
          { id: `cmd-${Date.now()}-assistant`, conversation_id: targetCid ?? '', role: 'assistant', content: report, mode, trace_json: JSON.stringify({ approval_decision: approvalDecision, pending_invocations: pendingInvocations.map((item) => item.invocation_id), remaining_invocations: remaining.map((item) => item.invocation_id) }), status: approvalCompleted ? 'completed' : 'blocked', created_at: now },
        ]);
        return;
      }

      if (!attachment && isCommandIntent(content)) {
        const result = await runChatCommand(token, content, streamController.signal);
        const newPending = (result.plan?.pending_approval ?? []).filter((item) => Boolean(item.invocation_id));
        const combinedPending = [...pendingInvocations, ...newPending].filter((item, index, all) =>
          all.findIndex((candidate) => candidate.invocation_id === item.invocation_id) === index
        );
        writePendingToolCenterApprovals(pendingStorage, targetCid, combinedPending);
        const now = new Date().toISOString();
        setNativeReady(true);
        setMessages((prev) => [...prev,
          { id: `cmd-${Date.now()}-user`, conversation_id: targetCid ?? '', role: 'user', content, mode, trace_json: null, status: 'completed', created_at: now },
          { id: `cmd-${Date.now()}-assistant`, conversation_id: targetCid ?? '', role: 'assistant', content: formatCommandReport(result, user?.role === 'admin'), mode, trace_json: JSON.stringify({ command: result.status, steps: result.steps ?? [], pending_invocations: combinedPending.map((item) => item.invocation_id) }), status: result.ok ? 'completed' : 'blocked', created_at: now },
        ]);
        return;
      }

      const requestStart = typeof performance !== 'undefined' ? performance.now() : Date.now();
      let res: {
        title: string;
        user_message: MessageItem;
        assistant_message: MessageItem;
      };
      try {
        res = await streamConversationMessage<{
          title: string;
          user_message: MessageItem;
          assistant_message: MessageItem;
        }>(targetCid, {
          token,
          content,
          mode,
          attachment,
          modelVariant,
          signal: streamController.signal,
          onDelta: (partial) => {
            if (!streamController.signal.aborted) {
              setStreamingContent(partial);
            }
          },
        });
      } catch (streamErr) {
        if (streamErr instanceof ApiError && streamErr.status === 404 && !streamController.signal.aborted) {
          // Recover automatically if targetCid no longer exists in database
          targetCid = await createFreshConversation();
          res = await streamConversationMessage<{
            title: string;
            user_message: MessageItem;
            assistant_message: MessageItem;
          }>(targetCid, {
            token,
            content,
            mode,
            attachment,
            modelVariant,
            signal: streamController.signal,
            onDelta: (partial) => {
              if (!streamController.signal.aborted) {
                setStreamingContent(partial);
              }
            },
          });
        } else {
          throw streamErr;
        }
      }

      if (streamController.signal.aborted) return;
      const elapsedMs =
        Math.round(
          ((typeof performance !== 'undefined' ? performance.now() : Date.now()) - requestStart) *
            100
        ) / 100;
      setClientLatencies((prev) => {
        const next: ClientLatencySample[] = [
          ...prev,
          {
            timestamp: Date.now(),
            label: (content || 'attachment').slice(0, 28),
            endpoint: `/api/conversations/${targetCid}/stream`,
            latencyMs: elapsedMs,
            status: res.assistant_message.status,
          },
        ];
        return next.length > 40 ? next.slice(next.length - 40) : next;
      });
      setActiveTitle(res.title);
      setNativeReady(true);
      setMessages((prev) => [...prev, res.user_message, res.assistant_message]);
      void loadHomeAndConversations();
    } catch (err) {
      if (streamController.signal.aborted || (err instanceof Error && err.name === 'AbortError')) {
        return;
      }
      if (err instanceof ApiError && err.status === 0) {
        setNativeReady(false);
      }
      setLastFailedPrompt({ content, mode, attachment, modelVariant });
      setWorkspaceError(err instanceof ApiError ? err.message : 'Native inference failed');
    } finally {
      if (activeStreamControllerRef.current === streamController) {
        activeStreamControllerRef.current = null;
        setSending(false);
        setStreamingContent(null);
      }
    }
  }

  useEffect(() => {
    const threadRequests = activeThreadRequestsRef.current;
    return () => {
      activeStreamControllerRef.current?.abort();
      activeStreamControllerRef.current = null;
      for (const entry of threadRequests.values()) {
        entry.cleanedUp = true;
        entry.controller.abort();
      }
      threadRequests.clear();
    };
  }, []);

  const handleCancelSending = useCallback(() => {
    activeStreamControllerRef.current?.abort();
    activeStreamControllerRef.current = null;
    setSending(false);
    setStreamingContent(null);
  }, []);

  const handleNewConversation = useCallback(() => {
    activeStreamControllerRef.current?.abort();
    activeStreamControllerRef.current = null;
    setActiveTitle('เซสชันใหม่');
    setMessages([]);
    setWorkspaceError(null);
    pushRoute('workspace', null, settingsTab);
  }, [pushRoute, settingsTab]);

  useEffect(() => {
    if (!token || !user) return;
    const onGlobalKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
        return;
      }
      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        if (e.key === '1') {
          e.preventDefault();
          pushRoute('overview', null, settingsTab);
        } else if (e.key === '2') {
          e.preventDefault();
          pushRoute('projects', null, settingsTab);
        } else if (e.key === '3') {
          e.preventDefault();
          pushRoute('tasks', null, settingsTab);
        } else if (e.key === '4') {
          e.preventDefault();
          pushRoute('create', null, settingsTab);
        } else if (e.key === '5') {
          e.preventDefault();
          pushRoute('analysis', null, settingsTab);
        } else if (e.key === '6') {
          e.preventDefault();
          pushRoute('artifacts', null, settingsTab);
        } else if (e.key.toLowerCase() === 'n') {
          e.preventDefault();
          handleNewConversation();
        }
      }
    };
    window.addEventListener('keydown', onGlobalKeyDown);
    return () => window.removeEventListener('keydown', onGlobalKeyDown);
  }, [handleNewConversation, pushRoute, settingsTab, token, user]);

  async function handleDeleteConversation(cid: string) {
    if (!token) return;
    try {
      await apiRequest(`/api/conversations/${cid}`, { method: 'DELETE', token });
      setConversations((prev) => prev.filter((c) => c.id !== cid));
      if (activeConversationId === cid) {
        setActiveTitle('เซสชันใหม่');
        setMessages([]);
        pushRoute('workspace', null, settingsTab);
      }
      void loadHomeAndConversations();
    } catch (err) {
      setWorkspaceError(err instanceof ApiError ? err.message : 'ลบโปรเจกต์ไม่สำเร็จ');
    }
  }

  async function handleLogout() {
    activeStreamControllerRef.current?.abort();
    activeStreamControllerRef.current = null;
    for (const entry of activeThreadRequestsRef.current.values()) {
      entry.cleanedUp = true;
      entry.controller.abort();
    }
    activeThreadRequestsRef.current.clear();
    if (token) {
      await apiRequest('/api/auth/logout', { method: 'POST', token }).catch(() => {});
    }
    setToken(null);
    setUser(null);
    setHomeSummary(null);
    setConversations([]);
    setMessages([]);
    setActiveWorkflowRun(null);
    selectedRunIdRef.current = null;
    setSelectedRunId(null);
    pushRoute('overview', null, 'account');
    void bootstrapAuthAndHealth();
  }

  const isCoreProcessing = Boolean(sending || streamingContent !== null || loadingThread || homeLoading);

  useEffect(() => {
    if (typeof document === 'undefined') return;
    document.documentElement.dataset.zyrquenProcessing = isCoreProcessing ? 'true' : 'false';
    const logos = document.querySelectorAll<SVGElement>('svg.zyrq-emblem-root');
    logos.forEach((logo) => {
      logo.dataset.processing = isCoreProcessing ? 'true' : 'false';
      logo.classList.toggle('zyrq-emblem-active', isCoreProcessing);
    });
    return () => {
      document.documentElement.dataset.zyrquenProcessing = 'false';
    };
  }, [isCoreProcessing, screen]);

  if (!isOnline) {
    return (
      <div
        role="alert"
        className="flex min-h-[100dvh] flex-col items-center justify-center bg-[var(--color-bg)] px-6 text-center text-[var(--color-text)]"
      >
        <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-[var(--color-danger)]/40 bg-[var(--color-danger-bg)] text-[var(--color-danger)]">
          <WifiOff className="h-6 w-6" />
        </div>
        <h2 className="mt-4 text-xl font-bold tracking-tight text-[var(--color-text)]">
          ต้องเชื่อมต่ออินเทอร์เน็ตเท่านั้น
        </h2>
        <p className="mt-2 max-w-sm text-sm text-[var(--color-text-secondary)]">
          ZYRQUEN Ω∞ ไม่รองรับการทำงานแบบออฟไลน์ กรุณาเชื่อมต่ออินเทอร์เน็ตเพื่อเข้าถึงแกนสมองและฐานข้อมูลบนเซิร์ฟเวอร์
        </p>
        <button
          type="button"
          onClick={() => {
            const nowOnline = typeof navigator !== 'undefined' ? navigator.onLine : true;
            setIsOnline(nowOnline);
            if (nowOnline) void bootstrapAuthAndHealth();
          }}
          className="mt-6 flex h-11 items-center justify-center rounded-xl bg-[var(--color-primary)] px-5 text-sm font-medium text-white hover:bg-[var(--color-primary-hover)]"
        >
          ตรวจสอบการเชื่อมต่ออีกครั้ง
        </button>
      </div>
    );
  }

  if (isPublicWebsite) {
    return <PublicWebsite theme={theme} />;
  }

  if (!authStatus) {
    if (connectionError) {
      return (
        <div
          role="alert"
          className="flex min-h-[100dvh] flex-col items-center justify-center bg-[var(--color-bg)] px-6 text-center text-[var(--color-text)]"
        >
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl border border-[var(--color-warning)]/40 bg-[var(--color-warning-bg)] text-[var(--color-warning)]">
            <WifiOff className="h-6 w-6" />
          </div>
          <h2 className="mt-4 text-xl font-bold tracking-tight text-[var(--color-text)]">
            ไม่สามารถเชื่อมต่อกับระบบออนไลน์ได้
          </h2>
          <p className="mt-2 max-w-sm text-sm text-[var(--color-text-secondary)]">{connectionError}</p>
          <button
            type="button"
            onClick={() => void bootstrapAuthAndHealth()}
            className="mt-6 flex h-11 items-center justify-center rounded-xl bg-[var(--color-primary)] px-5 text-sm font-medium text-white hover:bg-[var(--color-primary-hover)]"
          >
            เชื่อมต่อใหม่อีกครั้ง
          </button>
        </div>
      );
    }
    return (
      <div className="flex min-h-[100dvh] items-center justify-center bg-[var(--color-bg)] text-sm text-[var(--color-text-secondary)]">
        กำลังเริ่มต้นแกนสมอง ZYRQUEN Ω∞...
      </div>
    );
  }

  if (!token || !user) {
    return (
      <AuthGate
        authStatus={authStatus}
        initialVerifyToken={verifyToken}
        initialResetToken={resetToken}
        onClearActionTokens={() => {
          setVerifyToken(null);
          setResetToken(null);
          const cleanUrl = buildUrl(screen, activeConversationId, settingsTab);
          window.history.replaceState(
            { screen, conversationId: activeConversationId, settingsTab },
            '',
            cleanUrl
          );
        }}
        onAuthenticated={(newToken, authedUser) => {
          setToken(newToken);
          setUser(authedUser);
          setAuthStatus((prev) => (prev ? { ...prev, initialized: true } : prev));
          if (window.location.pathname === '/login') {
            const targetUrl = buildUrl(screen, activeConversationId, settingsTab);
            window.history.replaceState(
              { screen, conversationId: activeConversationId, settingsTab },
              '',
              targetUrl
            );
          }
        }}
      />
    );
  }

  const screenTitle =
    screen === 'overview'
      ? 'Home'
      : screen === 'research'
        ? 'Agent · Research'
        : screen === 'models'
          ? 'Agent · Models'
          : screen === 'datasets'
            ? 'Agent · Datasets'
            : screen === 'training'
              ? 'Agent · Training'
              : screen === 'evaluation'
                ? 'Agent · Evaluation'
                : screen === 'projects'
                  ? 'Workspace · Projects'
                  : screen === 'tasks' || screen === 'activity'
                    ? 'My Tasks'
                    : screen === 'create'
                      ? 'Workspace · Create'
                      : screen === 'analysis'
                        ? 'Workspace · Analysis'
                        : screen === 'artifacts'
                          ? 'Workspace · Artifacts'
                          : screen === 'workspace'
                            ? 'Agent · Chat'
                            : screen === 'terminal'
                              ? 'Workspace · Files & Tools'
                              : screen === 'inspect'
                                ? 'Workspace · Inspect'
                                : screen === 'diff'
                                  ? 'Workspace · Diff'
                                  : screen === 'test'
                                    ? 'Workspace · Tests'
                                    : screen === 'evidence'
                                      ? 'Workspace · Evidence'
                                      : screen === 'approval'
                                        ? 'Agent · Approvals'
                                        : screen === 'memory'
                                          ? 'Agent · Memory'
                                          : screen === 'drive'
                                            ? 'Workspace · Drive'
                                            : settingsTab === 'developer'
                                              ? 'Account · Developer'
                                              : settingsTab === 'admin'
                                                ? 'Account · Admin'
                                                : 'Account';

  const showGlobalComposer =
    screen === 'tasks' ||
    screen === 'activity' ||
    screen === 'terminal' ||
    screen === 'projects' ||
    screen === 'inspect' ||
    screen === 'diff' ||
    screen === 'test' ||
    screen === 'evidence' ||
    screen === 'artifacts' ||
    screen === 'drive';

  return (
    <AppShell
      activeScreen={screen}
      activeSettingsTab={user.role !== 'admin' && settingsTab === 'admin' ? 'account' : settingsTab}
      screenTitle={screenTitle}
      user={user}
      nativeReady={nativeReady}
      showBackOnMobile={
        screen === 'memory' ||
        (screen === 'settings' && settingsTab !== 'account')
      }
      hideBottomBarOnMobile={false}
      isProcessing={isCoreProcessing}
      sidebarCollapsed={uiPreferences.sidebarCollapsed}
      hideSidebarByDefault={false}
      language={uiPreferences.language}
      ambientGlow={uiPreferences.ambientGlow}
      density={uiPreferences.density}
      subHeaderSlot={
        <AgentHubBar
          activeScreen={screen}
          onNavigate={(next) => {
            if (next === 'workspace') {
              pushRoute('workspace', activeConversationId, settingsTab);
            } else {
              pushRoute(next, null, settingsTab);
            }
          }}
        />
      }
      footerSlot={
        showGlobalComposer ? (
          <PersistentComposer
            placeholder={uiPreferences.composerPlaceholder || 'สั่งงาน ZYRQUEN Agent...'}
            sending={sending}
            disabled={!nativeReady && !sending}
            mode={defaultMode}
            onSend={(prompt, mode, attachment) =>
              void handleStartPrompt(prompt, mode, attachment)
            }
          />
        ) : undefined
      }
      onToggleSidebar={() =>
        updateUiPreferences({ sidebarCollapsed: !uiPreferences.sidebarCollapsed })
      }
      onOpenCustomizer={() => setCustomizerOpen(true)}
      onNavigate={(next, nextTab) => {
        if (next === 'settings') {
          const safeTab: SettingsTab =
            nextTab === 'admin' && user.role !== 'admin' ? 'account' : nextTab || 'account';
          pushRoute('settings', null, safeTab);
        } else if (next === 'workspace') {
          pushRoute('workspace', activeConversationId, settingsTab);
        } else {
          pushRoute(next, null, settingsTab);
        }
      }}
      onBack={() => {
        if (window.history.length > 1) {
          window.history.back();
        } else {
          pushRoute('overview', null, 'account');
        }
      }}
      onOpenProfile={() => pushRoute('settings', null, 'account')}
      onOpenCommandPalette={() => setPaletteOpen(true)}
    >
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={`${screen}-${screen === 'settings' ? settingsTab : ''}`}
          className="flex min-h-0 flex-1 flex-col"
          initial={{ opacity: 0, y: 4 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.14, ease: [0.16, 1, 0.3, 1] }}
        >
          {screen === 'overview' && (
            <HomeView
              token={token}
              user={user}
              homeSummary={homeSummary}
              nativeReady={nativeReady}
              loading={homeLoading}
              error={homeError}
              selectedRunId={selectedRunId}
              activeWorkflowRun={activeWorkflowRun}
              onSelectRunId={handleSelectRunId}
              onWorkflowRunUpdated={(updated) => {
                setActiveWorkflowRun(updated);
                handleSelectRunId(updated.id);
              }}
              onRunEngineeringCommand={handleRunEngineeringCommand}
              uiPreferences={uiPreferences}
              defaultMode={defaultMode}
              selectedModelVariant={selectedModelVariant}
              onChangeMode={setDefaultMode}
              onChangeModelVariant={setSelectedModelVariant}
              onStartPrompt={(prompt, mode, attachment) =>
                void handleStartPrompt(prompt, mode, attachment)
              }
              onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
              onOpenAccountSettings={() => pushRoute('settings', null, 'account')}
              onOpenDeveloperSettings={() => pushRoute('settings', null, 'developer')}
              onOpenCustomizer={() => setCustomizerOpen(true)}
              onLogout={() => void handleLogout()}
              onNavigate={(next, options) => {
                if (next === 'create' && options?.preset) {
                  const preset = options.preset;
                  if (
                    preset === 'software' ||
                    preset === 'document' ||
                    preset === 'data' ||
                    preset === 'direct_file'
                  ) {
                    setCreatePreset(preset);
                  }
                }
                pushRoute(next, null, settingsTab);
              }}
              onRetry={() => void loadHomeAndConversations()}
            />
          )}

          {(screen === 'workspace' || (screen === 'settings' && settingsTab === 'admin' && user.role === 'admin')) && (
            <PerformanceMonitor
              active={screen === 'workspace' || (screen === 'settings' && settingsTab === 'admin' && user.role === 'admin')}
              streaming={sending || streamingContent !== null}
              streamingContent={streamingContent}
              messageCount={messages.length}
              getActiveStreamCount={() => (activeStreamControllerRef.current ? 1 : 0)}
              getPendingThreadLoads={() => activeThreadRequestsRef.current.size}
              getCleanupVerification={() => lastCleanupVerificationRef.current}
              onSample={handlePerfSample}
            />
          )}

          <LazyRouteErrorBoundary resetKey={screen}>
          <Suspense
            fallback={
              <div className="py-12 text-center text-sm text-[var(--color-text-muted)]">
                กำลังโหลด...
              </div>
            }
          >
            {screen === 'research' && (
              <ResearchHubView
                activeSubTab={researchSubTab}
                onChangeSubTab={setResearchSubTab}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
                conversations={conversations}
                onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
              >
                {researchSubTab === 'projects' && (
                  <ProjectsView
                    token={token}
                    conversations={conversations}
                    onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                    onCreateProject={handleCreateProject}
                    onDeleteProject={handleDeleteConversation}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'memory' && (
                  <MemoryWorkflowsView
                    token={token}
                    user={user}
                    selectedRunId={selectedRunId}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'analysis' && (
                  <AnalysisView
                    token={token}
                    user={user}
                    onStartTask={handleStartPrompt}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'artifacts' && (
                  <ArtifactsView
                    token={token}
                    onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'tasks' && (
                  <MyTasksView
                    token={token}
                    user={user}
                    conversations={conversations}
                    onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'create' && (
                  <CreateArtifactView
                    token={token}
                    initialKind={createPreset}
                    onStartTask={handleStartPrompt}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
                {researchSubTab === 'drive' && (
                  <GoogleDriveView
                    token={token}
                    user={user}
                    onStartPrompt={handleStartPrompt}
                    onNavigate={(next) => pushRoute(next, null, settingsTab)}
                  />
                )}
              </ResearchHubView>
            )}

            {screen === 'models' && (
              <ModelsWorkbenchView
                token={token}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'datasets' && (
              <DatasetsWorkbenchView
                token={token}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'training' && (
              <TrainingWorkbenchView
                token={token}
                user={user}
                onNavigate={(next, tab) => pushRoute(next, null, tab || settingsTab)}
              />
            )}

            {screen === 'evaluation' && <EvaluationWorkbenchView token={token} />}

            {screen === 'projects' && (
              <ProjectsView
                token={token}
                conversations={conversations}
                onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                onCreateProject={handleCreateProject}
                onDeleteProject={handleDeleteConversation}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {(screen === 'tasks' || screen === 'activity') && (
              <MyTasksView
                token={token}
                user={user}
                conversations={conversations}
                onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'create' && (
              <CreateArtifactView
                token={token}
                initialKind={createPreset}
                onStartTask={handleStartPrompt}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'analysis' && (
              <AnalysisView
                token={token}
                user={user}
                onStartTask={handleStartPrompt}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'artifacts' && (
              <ArtifactsView
                token={token}
                onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'terminal' && <TerminalWorkbench token={token} />}

            {screen === 'workspace' && (
              <WorkspaceView
                token={token}
                userRole={user.role}
                conversations={conversations}
                activeConversationId={activeConversationId}
                activeTitle={activeTitle}
                messages={messages}
                loadingThread={loadingThread}
                sending={sending}
                streamingContent={streamingContent}
                error={workspaceError}
                defaultMode={defaultMode}
                defaultModelVariant={selectedModelVariant}
                composerPlaceholder={uiPreferences.composerPlaceholder}
                showSecondaryControls={uiPreferences.showWorkspaceSecondaryBar}
                activeWorkflowRun={activeWorkflowRun}
                onWorkflowRunUpdated={(updated) => {
                  setActiveWorkflowRun(updated);
                  handleSelectRunId(updated.id);
                }}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
                onRunEngineeringCommand={handleRunEngineeringCommand}
                onChangeMode={setDefaultMode}
                onChangeModelVariant={setSelectedModelVariant}
                onSelectConversation={(cid) => {
                  if (cid !== activeConversationId) {
                    activeStreamControllerRef.current?.abort();
                    activeStreamControllerRef.current = null;
                  }
                  pushRoute('workspace', cid, settingsTab);
                }}
                onNewConversation={() => void handleNewConversation()}
                onDeleteConversation={(cid) => void handleDeleteConversation(cid)}
                onSendMessage={(content, mode, attachment, variant) =>
                  sendMessageToConversation(
                    activeConversationId,
                    content,
                    mode,
                    attachment,
                    variant || selectedModelVariant
                  )
                }
                onRefreshConversation={async () => {
                  await Promise.all([
                    activeConversationId ? loadConversationThread(activeConversationId) : Promise.resolve(),
                    loadHomeAndConversations(),
                  ]);
                }}
                onRetryLast={
                  lastFailedPrompt
                    ? () =>
                        void sendMessageToConversation(
                          activeConversationId,
                          lastFailedPrompt.content,
                          lastFailedPrompt.mode,
                          lastFailedPrompt.attachment,
                          lastFailedPrompt.modelVariant || selectedModelVariant
                        )
                    : undefined
                }
                onCancelSending={handleCancelSending}
              />
            )}

            {(screen === 'inspect' ||
              screen === 'diff' ||
              screen === 'test' ||
              screen === 'evidence' ||
              screen === 'approval') && (
              <RepositoryRepairView
                screen={screen}
                nativeReady={nativeReady}
                token={token}
                userRole={user.role}
                selectedRunId={selectedRunId}
                onSelectRunId={handleSelectRunId}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'memory' && (
              <MemoryWorkflowsView
                token={token}
                user={user}
                selectedRunId={selectedRunId}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'drive' && (
              <GoogleDriveView
                token={token}
                user={user}
                onStartPrompt={handleStartPrompt}
                onNavigate={(next) => pushRoute(next, null, settingsTab)}
              />
            )}

            {screen === 'settings' && (
              <SettingsView
                token={token}
                user={user}
                activeTab={user.role !== 'admin' && settingsTab === 'admin' ? 'account' : settingsTab}
                autoExpandTrace={autoExpandTrace}
                defaultMode={defaultMode}
                selectedModelVariant={selectedModelVariant}
                perfSamples={perfSamples}
                clientLatencies={clientLatencies}
                cleanupVerification={cleanupVerification}
                onCapturePerfSample={handleCapturePerfSampleNow}
                onChangeTab={(nextTab) => pushRoute('settings', null, nextTab)}
                onOpenMemory={() => pushRoute('memory', null, 'account')}
                onOpenDrive={() => pushRoute('drive', null, 'account')}
                onOpenCustomizer={() => setCustomizerOpen(true)}
                onUserUpdated={(updatedUser) => setUser(updatedUser)}
                onUpdatePreferences={(prefs) => {
                  if (prefs.autoExpandTrace !== undefined) setAutoExpandTrace(prefs.autoExpandTrace);
                  if (prefs.defaultMode !== undefined) setDefaultMode(prefs.defaultMode);
                  if (prefs.modelVariant !== undefined) setSelectedModelVariant(prefs.modelVariant);
                }}
                onLogout={() => void handleLogout()}
              />
            )}
          </Suspense>
          </LazyRouteErrorBoundary>
        </motion.div>
      </AnimatePresence>

      <UiCustomizerDrawer
        open={customizerOpen}
        onClose={() => setCustomizerOpen(false)}
        preferences={uiPreferences}
        onUpdate={updateUiPreferences}
        onReset={resetUiPreferences}
      />

      {paletteOpen && (
        <Suspense fallback={null}>
          <CommandPalette
            open={paletteOpen}
            user={user}
            conversations={conversations}
            onClose={() => setPaletteOpen(false)}
            onNavigate={(nextScreen, nextTab) => {
              if (nextScreen === 'settings') {
                pushRoute('settings', null, nextTab || 'account');
              } else if (nextScreen === 'workspace') {
                pushRoute('workspace', activeConversationId, settingsTab);
              } else {
                pushRoute(nextScreen, null, settingsTab);
              }
            }}
            onNewConversation={handleNewConversation}
            onOpenConversation={(cid) => pushRoute('workspace', cid, settingsTab)}
          />
        </Suspense>
      )}
    </AppShell>
  );
}
