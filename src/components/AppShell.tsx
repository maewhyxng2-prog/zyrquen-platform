import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  Bot,
  ChevronRight,
  Cpu,
  Database,
  FileCheck2,
  FolderKanban,
  HardDrive,
  Home,
  ListTodo,
  Menu,
  Moon,
  PlaySquare,
  ShieldCheck,
  Sun,
  User as UserIcon,
  X,
} from 'lucide-react';
import { useZyrquenTheme } from '../lib/theme';
import type { UiDensity, UiLanguage } from '../lib/uiPreferences';
import { useVisualViewport } from '../lib/useVisualViewport';
import type { AppScreen, SettingsTab, User } from '../types';
import { resolvePrimaryGroup } from './AgentHubBar';
import { ZyrquenEmblem } from './ZyrquenEmblem';

export type WorkerStatus = 'running' | 'idle' | 'blocked' | 'error';

interface AppShellProps {
  activeScreen: AppScreen;
  activeSettingsTab?: SettingsTab;
  screenTitle: string;
  user: User;
  nativeReady?: boolean;
  workerStatus?: WorkerStatus;
  workerStatusDetail?: string;
  showBackOnMobile?: boolean;
  hideBottomBarOnMobile?: boolean;
  isProcessing?: boolean;
  sidebarCollapsed?: boolean;
  hideSidebarByDefault?: boolean;
  language?: UiLanguage;
  ambientGlow?: boolean;
  density?: UiDensity;
  footerSlot?: React.ReactNode;
  subHeaderSlot?: React.ReactNode;
  onToggleSidebar?: () => void;
  onOpenCustomizer?: () => void;
  onNavigate: (screen: AppScreen, settingsTab?: SettingsTab) => void;
  onBack: () => void;
  onOpenProfile: () => void;
  onOpenCommandPalette?: () => void;
  children: React.ReactNode;
}

interface PrimaryNavItem {
  id: 'home' | 'tasks' | 'workspace' | 'agent' | 'account';
  screen: AppScreen;
  settingsTab?: SettingsTab;
  label: string;
  shortLabel: string;
  icon: React.ComponentType<{ className?: string }>;
}

const PRIMARY_NAV_ITEMS: PrimaryNavItem[] = [
  { id: 'home', screen: 'overview', label: 'หน้าหลัก', shortLabel: 'หน้าหลัก', icon: Home },
  { id: 'tasks', screen: 'tasks', label: 'งานของฉัน', shortLabel: 'งาน', icon: ListTodo },
  { id: 'workspace', screen: 'terminal', label: 'พื้นที่ทำงาน', shortLabel: 'ทำงาน', icon: FolderKanban },
  { id: 'agent', screen: 'workspace', label: 'เอเจนต์', shortLabel: 'เอเจนต์', icon: Bot },
  { id: 'account', screen: 'settings', settingsTab: 'account', label: 'บัญชี', shortLabel: 'บัญชี', icon: UserIcon },
];

const DRAWER_SECONDARY_ITEMS: Array<{
  screen: AppScreen;
  label: string;
  group: 'พื้นที่ทำงาน' | 'เอเจนต์';
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { screen: 'evidence', label: 'หลักฐานและทดสอบ', group: 'พื้นที่ทำงาน', icon: FileCheck2 },
  { screen: 'restoreproof', label: 'RestoreProof', group: 'พื้นที่ทำงาน', icon: ShieldCheck },
  { screen: 'drive', label: 'Google Drive', group: 'พื้นที่ทำงาน', icon: HardDrive },
  { screen: 'models', label: 'โมเดล', group: 'เอเจนต์', icon: Cpu },
  { screen: 'datasets', label: 'ชุดข้อมูล', group: 'เอเจนต์', icon: Database },
  { screen: 'training', label: 'การฝึกโมเดล', group: 'เอเจนต์', icon: PlaySquare },
];

const WORKER_STATUS_META: Record<
  WorkerStatus,
  { label: string; code: string; dotClass: string; textClass: string; borderClass: string }
> = {
  running: {
    label: 'กำลังทำงาน',
    code: 'RUNNING',
    dotClass: 'bg-[var(--color-accent)]',
    textClass: 'text-[var(--color-accent)]',
    borderClass: 'border-[var(--color-accent)]/30 bg-[var(--color-violet-bg)]',
  },
  idle: {
    label: 'พร้อมทำงาน',
    code: 'IDLE',
    dotClass: 'bg-[var(--color-success)]',
    textClass: 'text-[var(--color-text-secondary)]',
    borderClass: 'border-[var(--color-border)] bg-[var(--color-surface)]',
  },
  blocked: {
    label: 'ถูกบล็อก',
    code: 'BLOCKED',
    dotClass: 'bg-[var(--color-warning)]',
    textClass: 'text-[var(--color-warning)]',
    borderClass: 'border-[var(--color-warning)]/35 bg-[var(--color-warning-bg)]',
  },
  error: {
    label: 'ผิดพลาด',
    code: 'ERROR',
    dotClass: 'bg-[var(--color-danger)]',
    textClass: 'text-[var(--color-danger)]',
    borderClass: 'border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)]',
  },
};

export function AppShell({
  activeScreen,
  activeSettingsTab = 'account',
  screenTitle,
  user,
  nativeReady = true,
  workerStatus,
  workerStatusDetail,
  showBackOnMobile = false,
  isProcessing = false,
  sidebarCollapsed: controlledCollapsed,
  hideSidebarByDefault = false,
  hideBottomBarOnMobile = false,
  density = 'comfortable',
  footerSlot,
  subHeaderSlot,
  onToggleSidebar,
  onNavigate,
  onBack,
  onOpenProfile,
  children,
}: AppShellProps) {
  const { theme, toggleTheme } = useZyrquenTheme();
  const viewport = useVisualViewport();
  const [internalCollapsed, setInternalCollapsed] = useState(false);
  const sidebarCollapsed = controlledCollapsed ?? internalCollapsed;

  const activeGroup = resolvePrimaryGroup(activeScreen);
  const routeKey = `${activeScreen}:${activeSettingsTab}`;
  const [drawerOpenAt, setDrawerOpenAt] = useState<string | null>(null);
  const drawerOpen = drawerOpenAt === routeKey;

  const resolvedWorkerStatus: WorkerStatus =
    workerStatus ?? (!nativeReady ? 'error' : isProcessing ? 'running' : 'idle');
  const statusMeta = WORKER_STATUS_META[resolvedWorkerStatus];
  const statusAriaLabel = workerStatusDetail
    ? `สถานะระบบ: ${statusMeta.label} (${statusMeta.code}) — ${workerStatusDetail}`
    : `สถานะระบบ: ${statusMeta.label} (${statusMeta.code})`;

  useEffect(() => {
    if (!drawerOpen) return undefined;
    const prevOverflow = typeof document !== 'undefined' ? document.body.style.overflow : '';
    if (typeof document !== 'undefined') {
      document.body.style.overflow = 'hidden';
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpenAt(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      if (typeof document !== 'undefined') {
        document.body.style.overflow = prevOverflow;
      }
    };
  }, [drawerOpen]);

  const handleToggleCollapse = () => {
    if (onToggleSidebar) {
      onToggleSidebar();
    } else {
      setInternalCollapsed((prev) => !prev);
    }
  };

  const navigatePrimary = (item: PrimaryNavItem) => {
    if (item.screen === 'settings') {
      onNavigate('settings', item.settingsTab || 'account');
      return;
    }
    onNavigate(item.screen);
  };

  const lockMainScroll = activeScreen === 'overview' || activeScreen === 'workspace';
  const navHeightClass = density === 'compact' ? 'min-h-[36px]' : 'min-h-[40px]';
  const useDynamicVisualHeight =
    viewport.height > 0 && (viewport.keyboardOpen || viewport.offsetTop > 0);
  const shellStyle: React.CSSProperties | undefined = useDynamicVisualHeight
    ? {
        height: `${viewport.height}px`,
        transform: viewport.offsetTop > 0 ? `translateY(${viewport.offsetTop}px)` : undefined,
      }
    : undefined;

  const showMobileBottomNav = !hideBottomBarOnMobile && !viewport.keyboardOpen;

  return (
    <div
      data-keyboard-open={viewport.keyboardOpen ? 'true' : 'false'}
      data-worker-status={resolvedWorkerStatus}
      style={shellStyle}
      className="flex h-[100dvh] w-full max-w-full overflow-hidden bg-[var(--color-bg)] text-[var(--color-text)]"
    >
      {/* Desktop / Tablet Persistent Sidebar */}
      {!hideSidebarByDefault && (
        <aside
          aria-label="แถบนำทางด้านข้าง"
          className={`hidden shrink-0 flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] transition-[width] duration-150 md:flex ${
            sidebarCollapsed ? 'w-16' : 'w-56'
          }`}
        >
          <div className="flex h-12 shrink-0 items-center justify-between border-b border-[var(--color-border)] px-3.5">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="ZYRQUEN Ω∞"
              className="flex min-w-0 items-center gap-2.5 rounded-md px-1 py-1 text-left text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <ZyrquenEmblem size={18} animated={false} active={resolvedWorkerStatus === 'running'} />
              {!sidebarCollapsed && (
                <span className="truncate font-display text-[13.5px] font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              )}
            </button>
          </div>

          <nav aria-label="เมนูหลัก" className="flex-1 space-y-0.5 overflow-y-auto px-2 py-2.5">
            {PRIMARY_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeGroup === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => navigatePrimary(item)}
                  aria-label={item.label}
                  aria-current={active ? 'page' : undefined}
                  title={sidebarCollapsed ? item.label : undefined}
                  className={`flex w-full items-center rounded-lg border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                    sidebarCollapsed
                      ? 'justify-center px-2 py-2'
                      : `${navHeightClass} gap-2.5 px-2.5 text-[13px]`
                  } ${
                    active
                      ? 'zyrq-nav-active font-medium'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <Icon
                    className={`h-[17px] w-[17px] shrink-0 ${active ? 'text-[var(--color-accent)]' : 'opacity-80'}`}
                    aria-hidden="true"
                  />
                  {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                </button>
              );
            })}

          </nav>

          {!sidebarCollapsed && (
            <div aria-label="เครื่องมือด่วน" className="border-t border-[var(--color-border)] px-2 py-2.5">
              <p className="mb-1 px-2.5 text-[11px] font-medium text-[var(--color-text-muted)]">
                เครื่องมือด่วน
              </p>
              <div className="space-y-0.5">
                <button
                  type="button"
                  onClick={() => onNavigate('restoreproof')}
                  aria-current={activeScreen === 'restoreproof' ? 'page' : undefined}
                  className={`flex min-h-[34px] w-full items-center gap-2.5 rounded-lg border px-2.5 text-[12.5px] transition-colors whitespace-nowrap ${
                    activeScreen === 'restoreproof'
                      ? 'zyrq-nav-active font-medium'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <ShieldCheck
                    className={`h-4 w-4 shrink-0 ${activeScreen === 'restoreproof' ? 'text-[var(--color-accent)]' : 'opacity-80'}`}
                    aria-hidden="true"
                  />
                  <span className="truncate">RestoreProof</span>
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('drive')}
                  aria-current={activeScreen === 'drive' ? 'page' : undefined}
                  className={`flex min-h-[34px] w-full items-center gap-2.5 rounded-lg border px-2.5 text-[12.5px] transition-colors whitespace-nowrap ${
                    activeScreen === 'drive'
                      ? 'zyrq-nav-active font-medium'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <HardDrive
                    className={`h-4 w-4 shrink-0 ${activeScreen === 'drive' ? 'text-[var(--color-accent)]' : 'opacity-80'}`}
                    aria-hidden="true"
                  />
                  <span className="truncate">Google Drive</span>
                </button>
              </div>
            </div>
          )}

          <div className="border-t border-[var(--color-border)] px-3 py-2.5">
            {!sidebarCollapsed ? (
              <div className="flex items-center justify-between gap-2 text-xs text-[var(--color-text-muted)]">
                <span className="truncate text-[12px] text-[var(--color-text-secondary)]">
                  {user.display_name}
                </span>
                <span
                  aria-label={statusAriaLabel}
                  title={workerStatusDetail || statusMeta.label}
                  className={`inline-flex shrink-0 items-center gap-1.5 font-mono text-[10.5px] ${statusMeta.textClass}`}
                >
                  <span className={`h-1.5 w-1.5 rounded-full ${statusMeta.dotClass}`} />
                  <span>{statusMeta.code}</span>
                </span>
              </div>
            ) : (
              <div className="flex justify-center" title={statusAriaLabel}>
                <span className={`h-2 w-2 rounded-full ${statusMeta.dotClass}`} />
              </div>
            )}
          </div>
        </aside>
      )}

      {/* Main Content Column */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-[var(--color-bg)]">
        {/* Clean Minimal Top Bar */}
        <header className="app-header sticky top-0 z-30 shrink-0 border-b border-[var(--color-border)] bg-[var(--color-bg)]/95 backdrop-blur-sm pt-safe">
          <div className="flex h-12 items-center justify-between gap-2 px-3 sm:px-5">
            <div className="app-header-left flex min-w-0 flex-1 items-center gap-2">
              {showBackOnMobile && (
                <button
                  type="button"
                  onClick={onBack}
                  aria-label="ย้อนกลับ"
                  className="flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-lg text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:hidden"
                >
                  <ArrowLeft className="h-4 w-4" />
                </button>
              )}

              {/* Mobile / Drawer Trigger */}
              <button
                type="button"
                onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                aria-label="เปิดเมนูนำทาง"
                aria-expanded={drawerOpen}
                aria-haspopup="dialog"
                className={`flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-lg text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] ${
                  hideSidebarByDefault ? '' : 'md:hidden'
                }`}
              >
                <Menu className="h-4 w-4" />
              </button>

              {/* Desktop Sidebar Collapse Toggle */}
              {!hideSidebarByDefault && (
                <button
                  type="button"
                  onClick={handleToggleCollapse}
                  aria-label={sidebarCollapsed ? 'ขยายแถบด้านข้าง' : 'ย่อแถบด้านข้าง'}
                  aria-expanded={!sidebarCollapsed}
                  title={sidebarCollapsed ? 'ขยายแถบด้านข้าง' : 'ย่อแถบด้านข้าง'}
                  className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:flex"
                >
                  <Menu className="h-4 w-4" />
                </button>
              )}

              {/* Mobile Brand Wordmark */}
              <button
                type="button"
                onClick={() => onNavigate('overview')}
                className={`flex min-w-0 items-center gap-2 rounded-md px-1 py-1 text-left ${
                  hideSidebarByDefault ? '' : 'md:hidden'
                }`}
              >
                <ZyrquenEmblem size={17} animated={false} active={resolvedWorkerStatus === 'running'} />
                <span className="truncate font-display text-sm font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              </button>

              {/* Screen Context Breadcrumb (Tablet / Desktop) */}
              <div className="hidden min-w-0 items-center gap-1.5 text-xs text-[var(--color-text-muted)] sm:flex">
                <ChevronRight className="h-3.5 w-3.5 shrink-0 opacity-50" aria-hidden="true" />
                <span className="truncate text-[13px] font-medium text-[var(--color-text)]">
                  {screenTitle}
                </span>
              </div>
            </div>

            <div className="app-header-right flex shrink-0 items-center gap-1.5 sm:gap-2">
              <span
                aria-label={statusAriaLabel}
                title={workerStatusDetail || statusAriaLabel}
                className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2 font-mono text-[10.5px] whitespace-nowrap ${statusMeta.borderClass} ${statusMeta.textClass}`}
              >
                <span className={`h-1.5 w-1.5 rounded-full ${statusMeta.dotClass}`} />
                <span className="hidden min-[420px]:inline font-sans text-[11px] font-medium">
                  {statusMeta.label}
                </span>
                <span className="hidden sm:inline opacity-75">{statusMeta.code}</span>
              </span>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                title={theme === 'dark' ? 'โหมดสว่าง' : 'โหมดมืด'}
                className="flex min-h-[34px] min-w-[34px] items-center justify-center rounded-md text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>

              <button
                type="button"
                onClick={onOpenProfile}
                aria-label="บัญชีผู้ใช้งาน"
                title={user.display_name}
                className="hidden min-h-[34px] items-center justify-center gap-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] sm:flex"
              >
                <UserIcon className="h-3.5 w-3.5 shrink-0" />
                <span className="max-w-[120px] truncate">{user.display_name}</span>
              </button>
            </div>
          </div>
        </header>

        {/* Contextual Sub-Navigation inside Workspace & Agent */}
        {subHeaderSlot}

        {/* Main Scrollable or Fixed-Composer Content Area */}
        <main
          className={`flex min-h-0 min-w-0 flex-1 flex-col ${
            lockMainScroll
              ? 'overflow-hidden'
              : `overflow-y-auto overflow-x-hidden ${footerSlot ? 'pb-4' : 'pb-6 pb-safe'}`
          }`}
        >
          {children}
        </main>

        {/* Persistent Composer Slot */}
        {footerSlot}

        {/* Mobile Bottom Navigation */}
        {showMobileBottomNav && (
          <nav
            aria-label="แถบนำทางมือถือ"
            className="mobile-bottom-nav z-40 grid shrink-0 grid-cols-5 border-t border-[var(--color-border)] bg-[var(--color-surface)]/95 backdrop-blur-md px-1 pt-1 pb-safe md:hidden"
          >
            {PRIMARY_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = activeGroup === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => navigatePrimary(item)}
                  aria-label={item.label}
                  aria-current={active ? 'page' : undefined}
                  className={`relative flex min-h-[52px] flex-col items-center justify-center gap-1 rounded-md px-1 text-[11px] font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                    active
                      ? 'text-[var(--color-accent)]'
                      : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                  }`}
                >
                  <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                  <span className="truncate max-w-full">{item.shortLabel}</span>
                </button>
              );
            })}
          </nav>
        )}
      </div>

      {/* Slide-Over Quick Drawer */}
      {drawerOpen && (
        <div className={`fixed inset-0 z-50 ${hideSidebarByDefault ? '' : 'md:hidden'}`}>
          <button
            type="button"
            aria-label="ปิดเมนูนำทาง"
            onClick={() => setDrawerOpenAt(null)}
            className="fixed inset-0 bg-black/60 backdrop-blur-[2px]"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="เมนูนำทาง ZYRQUEN"
            className="fixed inset-y-0 left-0 z-50 flex w-[272px] max-w-[84vw] flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] pt-safe pb-safe"
          >
            <div className="flex h-12 items-center justify-between border-b border-[var(--color-border)] px-4">
              <div className="flex items-center gap-2">
                <ZyrquenEmblem size={17} animated={false} active={resolvedWorkerStatus === 'running'} />
                <span className="font-display text-sm font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              </div>
              <button
                type="button"
                onClick={() => setDrawerOpenAt(null)}
                aria-label="ปิดแถบเมนู"
                className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-md text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <nav aria-label="เมนูหลักมือถือ" className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-3">
              <div className="space-y-0.5">
                {PRIMARY_NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = activeGroup === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setDrawerOpenAt(null);
                        navigatePrimary(item);
                      }}
                      aria-current={active ? 'page' : undefined}
                      className={`flex min-h-[42px] w-full items-center gap-3 rounded-lg border px-3 text-sm transition-colors ${
                        active
                          ? 'zyrq-nav-active font-medium'
                          : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                      }`}
                    >
                      <Icon
                        className={`h-4 w-4 shrink-0 ${active ? 'text-[var(--color-accent)]' : 'opacity-80'}`}
                        aria-hidden="true"
                      />
                      <span className="truncate">{item.label}</span>
                    </button>
                  );
                })}
              </div>

              <div className="border-t border-[var(--color-border)] pt-3">
                <p className="mb-1.5 px-3 text-[11px] font-medium text-[var(--color-text-muted)]">
                  เครื่องมือและโมดูล
                </p>
                <div className="space-y-0.5">
                  {DRAWER_SECONDARY_ITEMS.map((item) => {
                    const Icon = item.icon;
                    const active = activeScreen === item.screen;
                    return (
                      <button
                        key={item.screen}
                        type="button"
                        aria-label={item.label}
                        onClick={() => {
                          setDrawerOpenAt(null);
                          onNavigate(item.screen);
                        }}
                        aria-current={active ? 'page' : undefined}
                        className={`flex min-h-[40px] w-full items-center justify-between gap-2 rounded-lg px-3 text-sm transition-colors ${
                          active
                            ? 'bg-[var(--color-surface-raised)] font-medium text-[var(--color-text)]'
                            : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                        }`}
                      >
                        <span className="flex items-center gap-3">
                          <Icon className="h-4 w-4 shrink-0 opacity-80" aria-hidden="true" />
                          <span className="truncate">{item.label}</span>
                        </span>
                        <span className="text-[11px] text-[var(--color-text-muted)]">
                          {item.group}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </nav>

            <div className="border-t border-[var(--color-border)] p-3 text-xs">
              <div className="flex items-center justify-between gap-2 pb-2.5 text-[11px]">
                <span
                  aria-label={statusAriaLabel}
                  title={workerStatusDetail || statusAriaLabel}
                  className={`inline-flex items-center gap-1.5 font-mono ${statusMeta.textClass}`}
                >
                  <span className={`h-1.5 w-1.5 rounded-full ${statusMeta.dotClass}`} />
                  <span className="font-sans">{statusMeta.label}</span>
                  <span className="opacity-75">{statusMeta.code}</span>
                </span>
                <button
                  type="button"
                  onClick={toggleTheme}
                  aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                  className="inline-flex min-h-[34px] items-center gap-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[var(--color-text-secondary)] hover:text-[var(--color-text)]"
                >
                  {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                  <span>{theme === 'dark' ? 'สว่าง' : 'มืด'}</span>
                </button>
              </div>
              <button
                type="button"
                onClick={() => {
                  setDrawerOpenAt(null);
                  onOpenProfile();
                }}
                className="flex min-h-[42px] w-full items-center gap-2.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 py-2 text-left"
              >
                <UserIcon className="h-4 w-4 shrink-0 text-[var(--color-text-secondary)]" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-[var(--color-text)]">{user.display_name}</p>
                  <p className="truncate text-[11px] text-[var(--color-text-muted)]">{user.email}</p>
                </div>
              </button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
