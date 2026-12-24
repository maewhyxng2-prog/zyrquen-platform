import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  Bot,
  ChevronRight,
  Cpu,
  Database,
  FileCheck2,
  FolderKanban,
  Home,
  ListTodo,
  Menu,
  Moon,
  PlaySquare,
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

interface AppShellProps {
  activeScreen: AppScreen;
  activeSettingsTab?: SettingsTab;
  screenTitle: string;
  user: User;
  nativeReady?: boolean;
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
  { id: 'home', screen: 'overview', label: 'Home', shortLabel: 'Home', icon: Home },
  { id: 'tasks', screen: 'tasks', label: 'My Tasks', shortLabel: 'Tasks', icon: ListTodo },
  { id: 'workspace', screen: 'terminal', label: 'Workspace', shortLabel: 'Workspace', icon: FolderKanban },
  { id: 'agent', screen: 'workspace', label: 'Agent', shortLabel: 'Agent', icon: Bot },
  { id: 'account', screen: 'settings', settingsTab: 'account', label: 'Account', shortLabel: 'Account', icon: UserIcon },
];

const DRAWER_SECONDARY_ITEMS: Array<{
  screen: AppScreen;
  label: string;
  group: 'Workspace' | 'Agent';
  icon: React.ComponentType<{ className?: string }>;
}> = [
  { screen: 'evidence', label: 'Evidence', group: 'Workspace', icon: FileCheck2 },
  { screen: 'models', label: 'Models', group: 'Agent', icon: Cpu },
  { screen: 'datasets', label: 'Datasets', group: 'Agent', icon: Database },
  { screen: 'training', label: 'Training', group: 'Agent', icon: PlaySquare },
];

export function AppShell({
  activeScreen,
  activeSettingsTab = 'account',
  screenTitle,
  user,
  nativeReady = true,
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
  const navHeightClass = density === 'compact' ? 'min-h-[38px]' : 'min-h-[42px]';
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
      style={shellStyle}
      className="flex h-[100dvh] w-full max-w-full overflow-hidden bg-[var(--color-bg)] text-[var(--color-text)]"
    >
      {/* Desktop / Tablet Persistent Sidebar — 5 Unified Sections */}
      {!hideSidebarByDefault && (
        <aside
          aria-label="แถบนำทางด้านข้าง"
          className={`hidden shrink-0 flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] transition-[width] duration-150 md:flex ${
            sidebarCollapsed ? 'w-16' : 'w-60'
          }`}
        >
          <div className="flex h-13 shrink-0 items-center justify-between border-b border-[var(--color-border)] px-3.5">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="ZYRQUEN Ω∞"
              className="flex min-w-0 items-center gap-2.5 rounded-lg px-1 py-1 text-left text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <ZyrquenEmblem size={20} animated={false} active={isProcessing} />
              {!sidebarCollapsed && (
                <span className="truncate font-display text-sm font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              )}
            </button>
          </div>

          <nav aria-label="เมนูหลัก" className="flex-1 space-y-1 overflow-y-auto px-2.5 py-3">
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
                  className={`flex w-full items-center rounded-xl border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                    sidebarCollapsed
                      ? 'justify-center px-2 py-2.5'
                      : `${navHeightClass} gap-3 px-3 text-[13.5px]`
                  } ${
                    active
                      ? 'zyrq-nav-active font-medium'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <Icon
                    className={`h-[18px] w-[18px] shrink-0 ${active ? 'text-[var(--color-accent)]' : 'opacity-80'}`}
                    aria-hidden="true"
                  />
                  {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                </button>
              );
            })}
          </nav>

          <div className="border-t border-[var(--color-border)] px-3.5 py-3">
            {!sidebarCollapsed ? (
              <div className="flex items-center justify-between text-xs text-[var(--color-text-muted)]">
                <span className="truncate">{user.display_name}</span>
                <span
                  aria-label={nativeReady ? 'Core Ready' : 'Core Offline'}
                  className="inline-flex shrink-0 items-center gap-1.5 font-mono text-[11px]"
                >
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
                    }`}
                  />
                  <span>{nativeReady ? 'Ready' : 'Offline'}</span>
                </span>
              </div>
            ) : (
              <div className="flex justify-center" title={nativeReady ? 'Ready' : 'Offline'}>
                <span
                  className={`h-2 w-2 rounded-full ${
                    nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
                  }`}
                />
              </div>
            )}
          </div>
        </aside>
      )}

      {/* Main Content Column */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-[var(--color-bg)]">
        {/* Clean Minimal Top Bar */}
        <header className="app-header sticky top-0 z-30 shrink-0 border-b border-[var(--color-border)] bg-[var(--color-bg)]/95 backdrop-blur-sm pt-safe">
          <div className="flex h-13 items-center justify-between gap-2 px-3 sm:px-5">
            <div className="app-header-left flex min-w-0 flex-1 items-center gap-2">
              {showBackOnMobile && (
                <button
                  type="button"
                  onClick={onBack}
                  aria-label="ย้อนกลับ"
                  className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:hidden"
                >
                  <ArrowLeft className="h-4.5 w-4.5" />
                </button>
              )}

              {/* Compact Drawer Trigger for secondary tools / quick navigation */}
              <button
                type="button"
                onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                aria-label="เปิดเมนูนำทาง"
                aria-expanded={drawerOpen}
                aria-haspopup="dialog"
                className={`flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] ${
                  hideSidebarByDefault ? '' : 'md:hidden'
                }`}
              >
                <Menu className="h-4.5 w-4.5" />
              </button>

              {/* Desktop Sidebar Collapse Toggle */}
              {!hideSidebarByDefault && (
                <button
                  type="button"
                  onClick={handleToggleCollapse}
                  aria-label={sidebarCollapsed ? 'ขยายแถบด้านข้าง' : 'ย่อแถบด้านข้าง'}
                  aria-expanded={!sidebarCollapsed}
                  title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                  className="hidden h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:flex"
                >
                  <Menu className="h-4 w-4" />
                </button>
              )}

              {/* Mobile Brand Wordmark */}
              <button
                type="button"
                onClick={() => onNavigate('overview')}
                className={`flex min-w-0 items-center gap-2 rounded-lg px-1 py-1 text-left ${
                  hideSidebarByDefault ? '' : 'md:hidden'
                }`}
              >
                <ZyrquenEmblem size={18} animated={false} active={isProcessing} />
                <span className="truncate font-display text-sm font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              </button>

              {/* Screen Context Label (Tablet / Desktop) */}
              <div className="hidden min-w-0 items-center gap-1.5 text-xs text-[var(--color-text-muted)] sm:flex">
                <ChevronRight className="h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden="true" />
                <span className="truncate text-sm font-medium text-[var(--color-text-secondary)]">
                  {screenTitle}
                </span>
              </div>
            </div>

            <div className="app-header-right flex shrink-0 items-center gap-1.5 sm:gap-2">
              <span
                aria-label={nativeReady ? 'สถานะระบบ: Ready' : 'สถานะระบบ: Offline'}
                className="inline-flex h-8 items-center gap-1.5 px-2 font-mono text-[11px] text-[var(--color-text-secondary)] whitespace-nowrap"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
                  }`}
                />
                <span className="hidden min-[360px]:inline">
                  {nativeReady ? 'Ready' : 'Offline'}
                </span>
              </span>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
                className="flex min-h-[40px] min-w-[40px] items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>

              <button
                type="button"
                onClick={onOpenProfile}
                aria-label="บัญชีผู้ใช้งาน"
                title={user.display_name}
                className="hidden min-h-[38px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-2.5 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] sm:flex"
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

        {/* Persistent Composer Slot (positioned cleanly above Bottom Navigation) */}
        {footerSlot}

        {/* Android-First Bottom Navigation — Exact 5 Sections (hidden when soft keyboard is open) */}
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
                  className={`relative flex min-h-[54px] flex-col items-center justify-center gap-1 rounded-xl px-1 text-[11px] font-medium transition-colors whitespace-nowrap focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                    active
                      ? 'text-[var(--color-accent)]'
                      : 'text-[var(--color-text-muted)] hover:text-[var(--color-text-secondary)]'
                  }`}
                >
                  <Icon className="h-5 w-5 shrink-0" aria-hidden="true" />
                  <span className="truncate max-w-full">{item.shortLabel}</span>
                </button>
              );
            })}
          </nav>
        )}
      </div>

      {/* Slide-Over Quick Drawer (5 Primary + Quick Links to Specialized Tools) */}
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
            <div className="flex h-13 items-center justify-between border-b border-[var(--color-border)] px-4">
              <div className="flex items-center gap-2">
                <ZyrquenEmblem size={18} animated={false} active={isProcessing} />
                <span className="font-display text-sm font-semibold tracking-tight text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              </div>
              <button
                type="button"
                onClick={() => setDrawerOpenAt(null)}
                aria-label="ปิดแถบเมนู"
                className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <nav aria-label="เมนูหลักมือถือ" className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-3">
              <div className="space-y-1">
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
                      className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl border px-3 text-sm transition-colors ${
                        active
                          ? 'zyrq-nav-active font-medium'
                          : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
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
                <p className="mb-1.5 px-3 text-xs font-medium text-[var(--color-text-muted)]">
                  Tools
                </p>
                <div className="space-y-1">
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
                        className={`flex min-h-[42px] w-full items-center justify-between gap-2 rounded-xl px-3 text-sm transition-colors ${
                          active
                            ? 'bg-[var(--color-surface-raised)] font-medium text-[var(--color-text)]'
                            : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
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
              <div className="flex items-center justify-between gap-2 pb-2.5 text-[11px] text-[var(--color-text-muted)]">
                <span className="inline-flex items-center gap-1.5 font-mono">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
                    }`}
                  />
                  <span>{nativeReady ? 'Ready' : 'Offline'}</span>
                </span>
                <button
                  type="button"
                  onClick={toggleTheme}
                  aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[var(--color-text-secondary)] hover:text-[var(--color-text)]"
                >
                  {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
                  <span>{theme === 'dark' ? 'Light' : 'Dark'}</span>
                </button>
              </div>
              <button
                type="button"
                onClick={() => {
                  setDrawerOpenAt(null);
                  onOpenProfile();
                }}
                className="flex min-h-[44px] w-full items-center gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 py-2 text-left"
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
