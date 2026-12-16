import React, { useEffect, useState } from 'react';
import {
  Activity,
  Archive,
  ArrowLeft,
  BarChart3,
  BookOpen,
  ChevronDown,
  ChevronRight,
  Code2,
  Cpu,
  FileCheck2,
  FolderKanban,
  HardDrive,
  Home,
  Menu,
  MessageSquare,
  Moon,
  Plus,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  User as UserIcon,
  X,
} from 'lucide-react';
import { useZyrquenTheme } from '../lib/theme';
import type { UiDensity, UiLanguage } from '../lib/uiPreferences';
import { useVisualViewport } from '../lib/useVisualViewport';
import type { AppScreen, SettingsTab, User } from '../types';
import { ZyrquenEmblem, ZyrquenInfinityMark } from './ZyrquenEmblem';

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
  labelEn: string;
  labelTh: string;
  icon: React.ComponentType<{ className?: string }>;
}

const PRIMARY_NAV_ITEMS: NavItemConfig[] = [
  {
    id: 'nav-home',
    screen: 'overview',
    labelEn: 'Home',
    labelTh: 'หน้าหลัก',
    icon: Home,
  },
  {
    id: 'nav-chat',
    screen: 'workspace',
    labelEn: 'Chat',
    labelTh: 'แชต',
    icon: MessageSquare,
  },
  {
    id: 'nav-repair',
    screen: 'inspect',
    matchScreens: ['inspect', 'diff'],
    labelEn: 'Repair',
    labelTh: 'ซ่อมโค้ด',
    icon: Code2,
  },
  {
    id: 'nav-activity',
    screen: 'activity',
    matchScreens: ['activity', 'tasks'],
    labelEn: 'Activity',
    labelTh: 'กิจกรรม',
    icon: Activity,
  },
  {
    id: 'nav-evidence',
    screen: 'evidence',
    matchScreens: ['evidence', 'test'],
    labelEn: 'Evidence',
    labelTh: 'หลักฐาน',
    icon: FileCheck2,
  },
  {
    id: 'nav-settings',
    screen: 'settings',
    settingsTab: 'account',
    labelEn: 'Settings',
    labelTh: 'ตั้งค่า',
    icon: Settings,
  },
];

const SECONDARY_NAV_ITEMS: NavItemConfig[] = [
  {
    id: 'training',
    screen: 'settings',
    settingsTab: 'developer',
    labelEn: 'Training & Models',
    labelTh: 'ฝึกโมเดลและ Checkpoints',
    icon: Cpu,
  },
  {
    id: 'monitor',
    screen: 'test',
    labelEn: 'Orchestrator',
    labelTh: 'ติดตาม Workflow',
    icon: Activity,
  },
  {
    id: 'security',
    screen: 'approval',
    labelEn: 'Governance',
    labelTh: 'การอนุมัติและความปลอดภัย',
    icon: ShieldCheck,
  },
  {
    id: 'knowledge',
    screen: 'memory',
    labelEn: 'Knowledge',
    labelTh: 'คลังความรู้',
    icon: BookOpen,
  },
  {
    id: 'projects',
    screen: 'projects',
    labelEn: 'Projects',
    labelTh: 'โปรเจกต์',
    icon: FolderKanban,
  },
  {
    id: 'create',
    screen: 'create',
    labelEn: 'Create',
    labelTh: 'สร้างงาน',
    icon: Plus,
  },
  {
    id: 'analysis',
    screen: 'analysis',
    labelEn: 'Analysis',
    labelTh: 'วิเคราะห์',
    icon: BarChart3,
  },
  {
    id: 'artifacts',
    screen: 'artifacts',
    labelEn: 'Artifacts',
    labelTh: 'คลังผลงาน',
    icon: Archive,
  },
  {
    id: 'drive',
    screen: 'drive',
    labelEn: 'Google Drive',
    labelTh: 'Google Drive',
    icon: HardDrive,
  },
  {
    id: 'admin',
    screen: 'settings',
    settingsTab: 'admin',
    labelEn: 'Security & Admin',
    labelTh: 'สิทธิ์และความปลอดภัย',
    icon: Shield,
  },
];

function getItemLabel(item: NavItemConfig, language: UiLanguage): string {
  return language === 'th' ? item.labelTh : item.labelEn;
}

function isItemActive(
  item: NavItemConfig,
  activeScreen: AppScreen,
  activeSettingsTab: SettingsTab,
  userRole: User['role']
): boolean {
  if (item.screen === 'settings') {
    if (activeScreen !== 'settings') return false;
    if (item.settingsTab === 'admin') {
      return userRole === 'admin' && activeSettingsTab === 'admin';
    }
    return activeSettingsTab === (item.settingsTab || 'account');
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
  hideSidebarByDefault,
  language = 'bilingual',
  ambientGlow: _ambientGlow = true,
  density = 'comfortable',
  onToggleSidebar,
  onOpenCustomizer,
  onNavigate,
  onBack,
  onOpenProfile,
  onOpenCommandPalette,
  children,
}: AppShellProps) {
  const { theme, toggleTheme } = useZyrquenTheme();
  const viewport = useVisualViewport();
  const [internalCollapsed, setInternalCollapsed] = useState(false);
  const sidebarCollapsed = controlledCollapsed ?? internalCollapsed;
  const [moreExpanded, setMoreExpanded] = useState(false);
  const focusWorkspaceChrome = hideSidebarByDefault ?? activeScreen === 'workspace';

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
      const targetTab: SettingsTab =
        item.settingsTab === 'admin' && user.role !== 'admin'
          ? 'account'
          : item.settingsTab || 'account';
      onNavigate('settings', targetTab);
      return;
    }
    onNavigate(item.screen);
  };

  const lockMainScroll = activeScreen === 'overview' || activeScreen === 'workspace';
  const navPaddingClass = density === 'compact' ? 'min-h-[40px]' : 'min-h-[44px]';
  const useDynamicVisualHeight =
    viewport.height > 0 && (viewport.keyboardOpen || viewport.offsetTop > 0);
  const shellStyle: React.CSSProperties | undefined = useDynamicVisualHeight
    ? {
        height: `${viewport.height}px`,
        transform: viewport.offsetTop > 0 ? `translateY(${viewport.offsetTop}px)` : undefined,
      }
    : undefined;

  const secondaryItems = SECONDARY_NAV_ITEMS.filter(
    (item) => item.id !== 'admin' || user.role === 'admin'
  );

  return (
    <div
      data-keyboard-open={viewport.keyboardOpen ? 'true' : 'false'}
      style={shellStyle}
      className="zyrq-orbital-shell flex h-[100dvh] w-full max-w-full overflow-hidden text-[var(--color-text)]"
    >
      {/* Desktop Single Collapsible Navigation Sidebar */}
      {!focusWorkspaceChrome && (
        <aside
          aria-label="แถบนำทางด้านข้าง"
          className={`zyrq-sidebar-surface relative hidden h-[100dvh] shrink-0 flex-col overflow-hidden border-r border-[var(--color-border)] transition-[width] duration-200 md:flex ${
            sidebarCollapsed ? 'w-[76px]' : 'w-60'
          }`}
        >
          {/* Compact Top Brand Mark */}
          <div className="flex h-[52px] shrink-0 items-center justify-center border-b border-[var(--color-border)]/70 px-3">
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="ZYRQUEN Ω∞ หน้าหลัก"
              className="flex min-w-0 items-center gap-2.5 rounded-lg px-1 py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <ZyrquenInfinityMark size={26} glow={false} />
              {!sidebarCollapsed && (
                <span className="truncate font-display text-sm font-bold tracking-[0.12em] text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </span>
              )}
            </button>
          </div>

          {/* Unified 6-Item Primary Menu */}
          <div className="flex min-h-0 flex-1 flex-col justify-between overflow-y-auto px-2 py-3">
            <div className="space-y-3">
              <nav aria-label="เมนูหลัก" className="space-y-1.5">
                {PRIMARY_NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = isItemActive(item, activeScreen, activeSettingsTab, user.role);
                  const label = getItemLabel(item, language);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => navigateItem(item)}
                      aria-label={label}
                      aria-current={active ? 'page' : undefined}
                      title={sidebarCollapsed ? label : undefined}
                      className={`flex w-full items-center rounded-xl transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                        sidebarCollapsed
                          ? 'flex-col justify-center gap-1 px-1 py-2.5 text-[10px] font-medium'
                          : `${navPaddingClass} gap-3 px-3 text-sm font-medium`
                      } ${
                        active
                          ? 'border border-[var(--color-accent)]/40 bg-[var(--color-surface-raised)] text-[var(--color-accent)] font-semibold shadow-[0_0_14px_color-mix(in_srgb,var(--color-accent)_14%,transparent)]'
                          : 'border border-transparent text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                      }`}
                    >
                      <Icon className="h-[18px] w-[18px] shrink-0" aria-hidden="true" />
                      <span className={sidebarCollapsed ? 'max-w-full truncate leading-none' : 'truncate'}>
                        {label}
                      </span>
                    </button>
                  );
                })}
              </nav>

              {/* Secondary Tools only shown when sidebar is expanded */}
              {!sidebarCollapsed && (
                <div className="border-t border-[var(--color-border)]/70 pt-2.5">
                  <button
                    type="button"
                    onClick={() => setMoreExpanded((prev) => !prev)}
                    aria-expanded={moreExpanded}
                    className="mb-1 flex min-h-[34px] w-full items-center justify-between rounded-lg px-2 text-xs font-medium text-[var(--color-text-muted)] transition-colors hover:text-[var(--color-text-secondary)]"
                  >
                    <span>{language === 'en' ? 'More Tools' : 'เครื่องมือเพิ่มเติม'}</span>
                    {moreExpanded ? (
                      <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                  </button>

                  {moreExpanded && (
                    <nav aria-label="เครื่องมือเพิ่มเติม" className="space-y-1">
                      {secondaryItems.map((item) => {
                        const Icon = item.icon;
                        const active = isItemActive(item, activeScreen, activeSettingsTab, user.role);
                        const label = getItemLabel(item, language);
                        return (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => navigateItem(item)}
                            aria-label={label}
                            aria-current={active ? 'page' : undefined}
                            className={`flex min-h-[36px] w-full items-center gap-2.5 rounded-xl px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                              active
                                ? 'border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-accent)]'
                                : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                            }`}
                          >
                            <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                            <span className="truncate">{label}</span>
                          </button>
                        );
                      })}
                    </nav>
                  )}
                </div>
              )}
            </div>

            {/* Minimal Bottom Quick Utilities */}
            {!sidebarCollapsed && (
              <div className="mt-3 space-y-2 border-t border-[var(--color-border)]/70 pt-3">
                {onOpenCommandPalette && (
                  <button
                    type="button"
                    onClick={onOpenCommandPalette}
                    aria-label="เปิดแผงคำสั่งด่วน (Ctrl+K)"
                    className="flex min-h-[36px] w-full items-center justify-between rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]/80 px-3 text-xs text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]"
                  >
                    <span className="flex items-center gap-2">
                      <Search className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                      <span>ค้นหา</span>
                    </span>
                    <kbd className="rounded border border-[var(--color-border)] bg-[var(--color-surface)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--color-text-muted)]">
                      ⌘K
                    </kbd>
                  </button>
                )}
                {onOpenCustomizer && (
                  <button
                    type="button"
                    onClick={onOpenCustomizer}
                    aria-label="ปรับแต่ง UI"
                    className="flex min-h-[36px] w-full items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)]/80 px-3 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]"
                  >
                    <SlidersHorizontal className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                    <span>ปรับแต่งหน้าตา UI</span>
                  </button>
                )}
              </div>
            )}
          </div>
        </aside>
      )}

      {/* Main Column */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-[var(--color-bg)]/70">
        {/* Compact Minimal Header: Menu Toggle · Logo + ZYRQUEN Ω∞ · Status · Theme · Profile */}
        <header className="app-header sticky top-0 z-30 shrink-0 border-b border-[var(--color-border)]/70 bg-[var(--color-surface)]/85 backdrop-blur-xl pt-safe">
          <div className="flex h-[52px] items-center justify-between gap-1.5 px-2.5 sm:gap-2 sm:px-4">
            <div className="app-header-left flex min-w-0 flex-1 items-center gap-1.5 sm:gap-2">
              {showBackOnMobile && (
                <button
                  type="button"
                  onClick={onBack}
                  aria-label="ย้อนกลับ"
                  className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:hidden"
                >
                  <ArrowLeft className="h-4 w-4" />
                </button>
              )}

              {/* Menu Toggle: opens slide-over drawer on mobile or focus workspace mode */}
              <button
                type="button"
                onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                aria-label="เปิดเมนูนำทาง"
                aria-expanded={drawerOpen}
                aria-haspopup="dialog"
                className={`flex min-h-[44px] min-w-[44px] shrink-0 sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)] ${
                  focusWorkspaceChrome ? '' : 'md:hidden'
                }`}
              >
                <Menu className="h-4 w-4" />
              </button>

              {/* Desktop Sidebar Collapse Toggle */}
              {!focusWorkspaceChrome && (
                <button
                  type="button"
                  onClick={handleToggleCollapse}
                  aria-label={sidebarCollapsed ? 'ขยายแถบด้านข้าง' : 'ย่อแถบด้านข้าง'}
                  aria-expanded={!sidebarCollapsed}
                  title={sidebarCollapsed ? 'ขยายเมนู' : 'ย่อเมนู'}
                  className="hidden h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)] md:flex"
                >
                  <Menu className="h-4 w-4" />
                </button>
              )}

              <button
                type="button"
                onClick={() => onNavigate('overview')}
                className={`flex min-w-0 items-center gap-1.5 rounded-lg px-1 py-1 text-left transition-colors hover:bg-[var(--color-surface-hover)]/60 sm:gap-2 ${focusWorkspaceChrome ? '' : 'md:hidden'}`}
              >
                <ZyrquenEmblem size={24} animated={false} active={isProcessing} />
                <span className="truncate font-display text-[13px] font-bold tracking-wide text-[var(--color-text)] sm:text-sm">
                  ZYRQUEN Ω∞
                </span>
              </button>

              {activeScreen !== 'overview' && (
                <span className="hidden items-center gap-1.5 truncate text-xs text-[var(--color-text-muted)] sm:inline-flex">
                  <ChevronRight className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span className="truncate font-medium text-[var(--color-text-secondary)]">
                    {screenTitle}
                  </span>
                </span>
              )}
            </div>

            <div className="app-header-right flex shrink-0 items-center gap-1 sm:gap-2">
              <span
                aria-label={nativeReady ? 'สถานะระบบ: Ready' : 'สถานะระบบ: Offline'}
                className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2 sm:px-2.5 text-[11px] font-medium whitespace-nowrap ${
                  nativeReady
                    ? 'border-[var(--color-success)]/35 bg-[var(--color-success-bg)] text-[var(--color-success)]'
                    : 'border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)] text-[var(--color-danger)]'
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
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
                title={theme === 'dark' ? 'โหมดสว่าง' : 'โหมดมืด'}
                className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]"
              >
                {theme === 'dark' ? (
                  <Moon className="h-4 w-4 text-[var(--color-accent)]" />
                ) : (
                  <Sun className="h-4 w-4 text-[var(--color-primary)]" />
                )}
              </button>

              <button
                type="button"
                onClick={onOpenProfile}
                aria-label="บัญชีผู้ใช้งาน"
                title={user.display_name}
                className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 px-2 text-xs font-medium text-[var(--color-text)] transition-colors hover:border-[var(--color-accent)]/60 hover:bg-[var(--color-surface-hover)]"
              >
                <UserIcon className="h-4 w-4 shrink-0 text-[var(--color-accent)]" />
                <span className="hidden max-w-[110px] truncate md:inline">
                  {user.display_name}
                </span>
              </button>
            </div>
          </div>
        </header>

        {/* Main Workspace / Route Area */}
        <main
          className={`flex min-h-0 min-w-0 flex-1 flex-col ${
            lockMainScroll ? 'overflow-hidden' : 'overflow-y-auto overflow-x-hidden pb-8 pb-safe'
          }`}
        >
          {children}
        </main>
      </div>

      {/* Slide-Over Navigation Drawer (Mobile + Focus Workspace Mode; auto-closes on click) */}
      {drawerOpen && (
        <div className={`fixed inset-0 z-50 ${focusWorkspaceChrome ? '' : 'md:hidden'}`}>
          <button
            type="button"
            aria-label="ปิดเมนูนำทาง"
            onClick={() => setDrawerOpenAt(null)}
            className="fixed inset-0 bg-black/60 backdrop-blur-[1px]"
          />
          <aside
            role="dialog"
            aria-modal="true"
            aria-label="เมนูนำทาง ZYRQUEN"
            className="fixed inset-y-0 left-0 z-50 flex w-[280px] max-w-[85vw] flex-col border-r border-[var(--color-border)] bg-[var(--color-surface)] shadow-2xl pt-safe pb-safe"
          >
            <div className="flex h-[52px] items-center justify-between border-b border-[var(--color-border)] px-4">
              <div className="flex items-center gap-2.5">
                <ZyrquenInfinityMark size={24} glow={false} />
                <span className="font-display text-sm font-bold tracking-wide text-[var(--color-text)]">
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

            <div className="flex-1 space-y-4 overflow-y-auto overscroll-contain p-3">
              <nav aria-label="เมนูหลักมือถือ" className="space-y-1">
                {PRIMARY_NAV_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = isItemActive(item, activeScreen, activeSettingsTab, user.role);
                  const label = getItemLabel(item, language);
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setDrawerOpenAt(null);
                        navigateItem(item);
                      }}
                      aria-current={active ? 'page' : undefined}
                      className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl px-3.5 text-sm font-medium transition-colors ${
                        active
                          ? 'border border-[var(--color-accent)]/40 bg-[var(--color-surface-raised)] text-[var(--color-accent)] font-semibold shadow-[0_0_14px_color-mix(in_srgb,var(--color-accent)_14%,transparent)]'
                          : 'border border-transparent text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]'
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="truncate">{label}</span>
                    </button>
                  );
                })}
              </nav>

              <div className="border-t border-[var(--color-border)] pt-3">
                <button
                  type="button"
                  onClick={() => setMoreExpanded((prev) => !prev)}
                  aria-expanded={moreExpanded}
                  className="mb-1.5 flex min-h-[44px] w-full items-center justify-between rounded-xl px-2.5 text-xs font-semibold text-[var(--color-text-muted)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                >
                  <span>{language === 'en' ? 'More Tools' : 'เครื่องมือเพิ่มเติม'}</span>
                  {moreExpanded ? (
                    <ChevronDown className="h-4 w-4" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-4 w-4" aria-hidden="true" />
                  )}
                </button>

                {moreExpanded && (
                  <nav aria-label="เมนูเพิ่มเติมในแถบข้าง" className="space-y-1">
                    {secondaryItems.map((item) => {
                      const Icon = item.icon;
                      const active = isItemActive(item, activeScreen, activeSettingsTab, user.role);
                      const label = getItemLabel(item, language);
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            setDrawerOpenAt(null);
                            navigateItem(item);
                          }}
                          aria-current={active ? 'page' : undefined}
                          className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl px-3.5 text-xs font-medium transition-colors ${
                            active
                              ? 'border border-[var(--color-accent)]/35 bg-[var(--color-surface-raised)] text-[var(--color-accent)]'
                              : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                          }`}
                        >
                          <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                          <span className="truncate">{label}</span>
                        </button>
                      );
                    })}
                  </nav>
                )}
              </div>
            </div>

            <div className="space-y-2 border-t border-[var(--color-border)] p-3">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={toggleTheme}
                  aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                  className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] hover:border-[var(--color-accent)] hover:text-[var(--color-text)]"
                >
                  {theme === 'dark' ? (
                    <Sun className="h-4 w-4 text-[var(--color-accent)]" />
                  ) : (
                    <Moon className="h-4 w-4 text-[var(--color-primary)]" />
                  )}
                </button>
                {onOpenCustomizer && (
                  <button
                    type="button"
                    onClick={() => {
                      setDrawerOpenAt(null);
                      onOpenCustomizer();
                    }}
                    className="flex min-h-[44px] flex-1 items-center justify-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs font-medium text-[var(--color-text)] hover:border-[var(--color-accent)]"
                  >
                    <SlidersHorizontal className="h-4 w-4 text-[var(--color-accent)]" />
                    <span>ปรับแต่งหน้าตา UI</span>
                  </button>
                )}
              </div>

              <button
                type="button"
                onClick={() => {
                  setDrawerOpenAt(null);
                  onOpenProfile();
                }}
                className="flex min-h-[48px] w-full items-center gap-2.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 py-2 text-left"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] text-xs font-semibold text-[var(--color-accent)]">
                  {user.display_name.slice(0, 1).toUpperCase()}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-medium text-[var(--color-text)]">
                    {user.display_name}
                  </p>
                  <p className="truncate font-mono text-[10px] text-[var(--color-text-muted)]">
                    {user.role === 'admin' ? 'ผู้ดูแลระบบ (admin)' : 'ผู้ใช้งานทั่วไป (user)'}
                  </p>
                </div>
              </button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
