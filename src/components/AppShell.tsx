import React, { useEffect, useState } from 'react';
import {
  ArrowLeft,
  BookOpen,
  Home,
  ListTodo,
  MessageSquare,
  FolderKanban,
  MoreHorizontal,
  CheckSquare,
  ChevronRight,
  Cpu,
  Database,
  FileCheck2,
  Menu,
  Moon,
  PlaySquare,
  Settings,
  Sun,
  Terminal,
  User as UserIcon,
  X,
} from 'lucide-react';
import { useZyrquenTheme } from '../lib/theme';
import type { UiDensity, UiLanguage } from '../lib/uiPreferences';
import { useVisualViewport } from '../lib/useVisualViewport';
import type { AppScreen, SettingsTab, User } from '../types';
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
  onToggleSidebar?: () => void;
  onOpenCustomizer?: () => void;
  onNavigate: (screen: AppScreen, settingsTab?: SettingsTab) => void;
  onBack: () => void;
  onOpenProfile: () => void;
  onOpenCommandPalette?: () => void;
  children: React.ReactNode;
}

interface NavItemConfig {
  id: string;
  screen: AppScreen;
  matchScreens?: AppScreen[];
  settingsTab?: SettingsTab;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const WORKBENCH_NAV_ITEMS: NavItemConfig[] = [
  {
    id: 'nav-workspace',
    screen: 'overview',
    matchScreens: ['overview', 'workspace'],
    label: 'Workspace',
    icon: Terminal,
  },
  {
    id: 'nav-terminal',
    screen: 'terminal',
    label: 'Terminal',
    icon: Terminal,
  },
  {
    id: 'nav-research',
    screen: 'research',
    matchScreens: [
      'research',
      'memory',
      'projects',
      'tasks',
      'activity',
      'create',
      'analysis',
      'artifacts',
      'drive',
      'inspect',
      'diff',
    ],
    label: 'Research',
    icon: BookOpen,
  },
  {
    id: 'nav-evidence',
    screen: 'evidence',
    matchScreens: ['evidence', 'test'],
    label: 'Evidence',
    icon: FileCheck2,
  },
  {
    id: 'nav-models',
    screen: 'models',
    label: 'Models',
    icon: Cpu,
  },
  {
    id: 'nav-datasets',
    screen: 'datasets',
    label: 'Datasets',
    icon: Database,
  },
  {
    id: 'nav-training',
    screen: 'training',
    matchScreens: ['training', 'approval'],
    label: 'Training',
    icon: PlaySquare,
  },
  {
    id: 'nav-evaluation',
    screen: 'evaluation',
    label: 'Evaluation',
    icon: CheckSquare,
  },
  {
    id: 'nav-settings',
    screen: 'settings',
    settingsTab: 'account',
    label: 'Settings',
    icon: Settings,
  },
];

function isItemActive(
  item: NavItemConfig,
  activeScreen: AppScreen,
): boolean {
  if (item.screen === 'settings') {
    return activeScreen === 'settings';
  }
  if (item.matchScreens) {
    return item.matchScreens.includes(activeScreen);
  }
  return activeScreen === item.screen;
}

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

  const navigateItem = (item: NavItemConfig) => {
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

  return (
    <div
      data-keyboard-open={viewport.keyboardOpen ? 'true' : 'false'}
      style={shellStyle}
      className="flex h-[100dvh] w-full max-w-full overflow-hidden bg-[var(--color-bg)] text-[var(--color-text)]"
    >
      {/* Persistent Desktop Left Sidebar — Exact 8 Workbench Sections */}
      {!hideSidebarByDefault && (
        <aside
          aria-label="แถบนำทางด้านข้าง"
          className={`hidden shrink-0 flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] transition-[width] duration-150 md:flex ${
            sidebarCollapsed ? 'w-16' : 'w-56'
          }`}
        >
          <div className="flex h-12 shrink-0 items-center justify-between border-b border-[var(--color-border)] px-3">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="ZYRQUEN Ω∞"
              className="flex min-w-0 items-center gap-2 rounded-md px-1 py-1 text-left text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <ZyrquenEmblem size={18} animated={false} active={isProcessing} />
              {!sidebarCollapsed && (
                <span className="truncate font-display text-xs font-semibold tracking-wider text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              )}
            </button>
          </div>

          <nav aria-label="เมนูหลัก" className="flex-1 space-y-1 overflow-y-auto px-2 py-3">
            {WORKBENCH_NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active = isItemActive(item, activeScreen);
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => navigateItem(item)}
                  aria-label={item.label}
                  aria-current={active ? 'page' : undefined}
                  title={sidebarCollapsed ? item.label : undefined}
                  className={`flex w-full items-center rounded-md border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                    sidebarCollapsed
                      ? 'justify-center px-2 py-2.5'
                      : `${navHeightClass} gap-2.5 px-2.5 text-[13px]`
                  } ${
                    active
                      ? 'zyrq-nav-active font-medium'
                      : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
                  }`}
                >
                  <Icon
                    className={`h-4 w-4 shrink-0 ${active ? 'text-[var(--color-accent)]' : 'opacity-85'}`}
                    aria-hidden="true"
                  />
                  {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
                </button>
              );
            })}
          </nav>

          <div className="border-t border-[var(--color-border)] px-3 py-2.5">
            {!sidebarCollapsed ? (
              <div className="flex items-center justify-between text-[11px] text-[var(--color-text-muted)]">
                <span className="truncate font-mono">{user.role}</span>
                <span
                  aria-label={nativeReady ? 'Core Ready' : 'Core Offline'}
                  className="inline-flex items-center gap-1.5 font-mono"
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
        {/* Compact Minimal Top Bar */}
        <header className="app-header sticky top-0 z-30 shrink-0 border-b border-[var(--color-border)] bg-[var(--color-bg)] pt-safe">
          <div className="flex h-12 items-center justify-between gap-2 px-3 sm:px-4">
            <div className="app-header-left flex min-w-0 flex-1 items-center gap-2">
              {showBackOnMobile && (
                <button
                  type="button"
                  onClick={onBack}
                  aria-label="ย้อนกลับ"
                  className="flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-md text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:hidden"
                >
                  <ArrowLeft className="h-4 w-4" />
                </button>
              )}

              {/* Mobile Navigation Drawer Toggle */}
              <button
                type="button"
                onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                aria-label="เปิดเมนูนำทาง"
                aria-expanded={drawerOpen}
                aria-haspopup="dialog"
                className={`flex min-h-[40px] min-w-[40px] shrink-0 items-center justify-center rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] ${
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
                  title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                  className="hidden h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:flex"
                >
                  <Menu className="h-3.5 w-3.5" />
                </button>
              )}

              {/* Small Mobile Brand Mark */}
              <button
                type="button"
                onClick={() => onNavigate('overview')}
                className={`flex min-w-0 items-center gap-1.5 rounded-md px-1 py-1 text-left ${
                  hideSidebarByDefault ? '' : 'md:hidden'
                }`}
              >
                <ZyrquenEmblem size={18} animated={false} active={isProcessing} />
                <span className="truncate font-display text-xs font-semibold tracking-wider text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              </button>

              {/* Screen Context Label */}
              <div className="hidden min-w-0 items-center gap-1.5 text-xs text-[var(--color-text-muted)] sm:flex">
                <ChevronRight className="h-3.5 w-3.5 shrink-0 opacity-60" aria-hidden="true" />
                <span className="truncate font-medium text-[var(--color-text-secondary)]">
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
                <span className="hidden min-[350px]:inline">
                  {nativeReady ? 'Ready' : 'Offline'}
                </span>
              </span>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                title={theme === 'dark' ? 'Light theme' : 'Dark theme'}
                className="flex min-h-[36px] min-w-[36px] items-center justify-center rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                {theme === 'dark' ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              </button>

              <button
                type="button"
                onClick={onOpenProfile}
                aria-label="บัญชีผู้ใช้งาน"
                title={user.display_name}
                className="flex min-h-[36px] min-w-[36px] items-center justify-center gap-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface)] px-2 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
              >
                <UserIcon className="h-3.5 w-3.5 shrink-0" />
                <span className="hidden max-w-[110px] truncate md:inline">
                  {user.display_name}
                </span>
              </button>
            </div>
          </div>
        </header>

        {/* Main Scrollable or Fixed-Composer Area */}
        <main
          className={`flex min-h-0 min-w-0 flex-1 flex-col ${
            lockMainScroll ? 'overflow-hidden' : 'overflow-y-auto overflow-x-hidden pb-8 pb-safe'
          }`}
        >
          {children}
        </main>
        {!hideBottomBarOnMobile && (
          <nav aria-label="แถบนำทางมือถือ" className="mobile-bottom-nav z-40 grid shrink-0 grid-cols-5 border-t border-[var(--color-border)] bg-[var(--color-surface)] px-1 pt-1 pb-safe md:hidden">
            <button type="button" onClick={() => onNavigate('overview')} aria-current={activeScreen === 'overview' ? 'page' : undefined} className={`flex min-h-14 flex-col items-center justify-center gap-1 rounded-lg text-[10px] ${activeScreen === 'overview' ? 'text-[var(--color-accent)]' : 'text-[var(--color-text-muted)]'}`}>
              <Home className="h-5 w-5" /><span>Home</span>
            </button>
            <button type="button" onClick={() => onNavigate('tasks')} aria-current={activeScreen === 'tasks' || activeScreen === 'activity' ? 'page' : undefined} className={`flex min-h-14 flex-col items-center justify-center gap-1 rounded-lg text-[10px] ${activeScreen === 'tasks' || activeScreen === 'activity' ? 'text-[var(--color-accent)]' : 'text-[var(--color-text-muted)]'}`}>
              <ListTodo className="h-5 w-5" /><span>Tasks</span>
            </button>
            <button type="button" onClick={() => onNavigate('workspace')} aria-current={activeScreen === 'workspace' ? 'page' : undefined} aria-label="เปิด Chat" className="flex min-h-14 flex-col items-center justify-center gap-1 text-[10px] text-[var(--color-accent)]">
              <span className="flex h-9 w-11 items-center justify-center rounded-2xl bg-[var(--color-accent)] text-white shadow-lg shadow-blue-500/20"><MessageSquare className="h-5 w-5" /></span><span>Chat</span>
            </button>
            <button type="button" onClick={() => onNavigate('terminal')} aria-current={activeScreen === 'terminal' ? 'page' : undefined} className={`flex min-h-14 flex-col items-center justify-center gap-1 rounded-lg text-[10px] ${activeScreen === 'terminal' ? 'text-[var(--color-accent)]' : 'text-[var(--color-text-muted)]'}`}>
              <FolderKanban className="h-5 w-5" /><span>Workspace</span>
            </button>
            <button type="button" onClick={() => setDrawerOpenAt(routeKey)} aria-expanded={drawerOpen} aria-label="เปิดเมนูเพิ่มเติม" className="flex min-h-14 flex-col items-center justify-center gap-1 rounded-lg text-[10px] text-[var(--color-text-muted)]">
              <MoreHorizontal className="h-5 w-5" /><span>More</span>
            </button>
          </nav>
        )}
      </div>

      {/* Mobile Navigation Drawer */}
      {drawerOpen && (
        <div className={`fixed inset-0 z-50 ${hideSidebarByDefault ? '' : 'md:hidden'}`}>
          <button
            type="button"
            aria-label="ปิดเมนูนำทาง"
            onClick={() => setDrawerOpenAt(null)}
            className="fixed inset-0 bg-black/60"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="เมนูนำทาง ZYRQUEN"
            className="fixed inset-y-0 left-0 z-50 flex w-[264px] max-w-[84vw] flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] pt-safe pb-safe"
          >
            <div className="flex h-12 items-center justify-between border-b border-[var(--color-border)] px-4">
              <div className="flex items-center gap-2">
                <ZyrquenEmblem size={18} animated={false} active={isProcessing} />
                <span className="font-display text-xs font-semibold tracking-wider text-[var(--color-text)]">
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

            <nav aria-label="เมนูหลักมือถือ" className="flex-1 space-y-1 overflow-y-auto overscroll-contain p-3">
              {WORKBENCH_NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = isItemActive(item, activeScreen);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      setDrawerOpenAt(null);
                      navigateItem(item);
                    }}
                    aria-current={active ? 'page' : undefined}
                    className={`flex min-h-[42px] w-full items-center gap-3 rounded-md border px-3 text-sm transition-colors ${
                      active
                        ? 'zyrq-nav-active font-medium'
                        : 'border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-raised)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <Icon
                      className={`h-4 w-4 shrink-0 ${active ? 'text-[var(--color-accent)]' : 'opacity-85'}`}
                      aria-hidden="true"
                    />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </nav>

            <div className="border-t border-[var(--color-border)] p-3 text-xs">
              <div className="flex items-center justify-between gap-2 pb-2 text-[11px] text-[var(--color-text-muted)]">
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
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-[var(--color-text-secondary)] hover:text-[var(--color-text)]"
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
                className="flex min-h-[42px] w-full items-center gap-2.5 rounded-md border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 py-2 text-left"
              >
                <UserIcon className="h-4 w-4 shrink-0 text-[var(--color-text-secondary)]" />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-[var(--color-text)]">{user.display_name}</p>
                  <p className="truncate font-mono text-[10px] text-[var(--color-text-muted)]">{user.role}</p>
                </div>
              </button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
