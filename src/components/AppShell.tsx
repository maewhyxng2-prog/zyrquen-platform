import React, { useEffect, useState } from 'react';
import {
  Archive,
  Activity,
  ArrowLeft,
  BarChart3,
  BookOpen,
  Box,
  CheckSquare,
  ChevronLeft,
  Code2,
  ChevronDown,
  ChevronRight,
  Folder,
  FolderKanban,
  HardDrive,
  Home,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Search,
  Settings,
  Shield,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  User as UserIcon,
  FileCheck2,
  TestTube2,
  Wrench,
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
  settingsTab?: SettingsTab;
  labelEn: string;
  labelTh: string;
  icon: React.ComponentType<{ className?: string }>;
}

const CORE_NAV_ITEMS: NavItemConfig[] = [
  { id: 'home', screen: 'overview', labelEn: 'Home', labelTh: 'หน้าหลัก', icon: Home },
  {
    id: 'workspace',
    screen: 'workspace',
    labelEn: 'Workspace',
    labelTh: 'พื้นที่ทำงาน',
    icon: MessageSquare,
  },
  {
    id: 'model-training',
    screen: 'settings',
    settingsTab: 'developer',
    labelEn: 'Model & Training',
    labelTh: 'โมเดลและการฝึก',
    icon: Box,
  },
  {
    id: 'knowledge',
    screen: 'memory',
    labelEn: 'Knowledge',
    labelTh: 'คลังความรู้',
    icon: BookOpen,
  },
  {
    id: 'system',
    screen: 'settings',
    settingsTab: 'account',
    labelEn: 'System',
    labelTh: 'ระบบ',
    icon: Settings,
  },
];

const ENGINEERING_PLATFORM_ITEMS: NavItemConfig[] = [
  { id: 'eng-command', screen: 'overview', labelEn: 'Command Center', labelTh: 'ศูนย์บัญชาการ', icon: Home },
  { id: 'eng-repo', screen: 'inspect', labelEn: 'Repository Workspace', labelTh: 'คลังโค้ด Git', icon: Search },
  { id: 'eng-diff', screen: 'diff', labelEn: 'Code Diff Viewer', labelTh: 'ตรวจ Diff & SHA', icon: Code2 },
  { id: 'eng-orchestrator', screen: 'test', labelEn: 'Workflow Orchestrator', labelTh: 'ตัวคุม DAG และทดสอบ', icon: TestTube2 },
  { id: 'eng-evidence', screen: 'evidence', labelEn: 'Evidence Center', labelTh: 'ศูนย์หลักฐาน', icon: FileCheck2 },
  { id: 'eng-governance', screen: 'approval', labelEn: 'Governance Console', labelTh: 'ธรรมาภิบาล Tier-2', icon: Shield },
  { id: 'eng-memory', screen: 'memory', labelEn: 'Verified Memory', labelTh: 'ความจำที่ยืนยันแล้ว', icon: BookOpen },
];

const PRODUCT_NAV_ITEMS: NavItemConfig[] = [
  { id: 'product-home', screen: 'overview', labelEn: 'Chat', labelTh: 'แชต', icon: MessageSquare },
  { id: 'product-repo', screen: 'inspect', labelEn: 'Repo', labelTh: 'คลังโค้ด', icon: Folder },
  { id: 'product-diff', screen: 'diff', labelEn: 'Diff', labelTh: 'Diff', icon: Code2 },
  { id: 'product-evidence', screen: 'evidence', labelEn: 'Evidence', labelTh: 'หลักฐาน', icon: ShieldCheck },
];

const SECONDARY_NAV_ITEMS: NavItemConfig[] = [
  {
    id: 'tasks',
    screen: 'tasks',
    labelEn: 'My Tasks',
    labelTh: 'งานของฉัน',
    icon: CheckSquare,
  },
  {
    id: 'projects',
    screen: 'projects',
    labelEn: 'Projects',
    labelTh: 'โปรเจกต์',
    icon: FolderKanban,
  },
  {
    id: 'activity',
    screen: 'activity',
    labelEn: 'Activity',
    labelTh: 'กิจกรรม',
    icon: Activity,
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
  { id: 'repair', screen: 'workspace', labelEn: 'Repair Session', labelTh: 'ห้องสนทนาซ่อม', icon: Wrench },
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
  return activeScreen === item.screen;
}

export function AppShell({
  activeScreen,
  activeSettingsTab = 'account',
  screenTitle,
  user,
  nativeReady = true,
  showBackOnMobile = false,
  hideBottomBarOnMobile = false,
  isProcessing = false,
  sidebarCollapsed: controlledCollapsed,
  hideSidebarByDefault,
  language = 'bilingual',
  ambientGlow = true,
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
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDrawerOpenAt(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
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
  const navPaddingClass = density === 'compact' ? 'min-h-[38px]' : 'min-h-[42px]';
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
      className="zyrq-orbital-shell flex h-[100dvh] w-full max-w-full overflow-hidden text-[var(--color-text)]"
    >
      {/* Desktop Left Sidebar (hidden by default in Workspace focus mode) */}
      {!focusWorkspaceChrome && (
        <aside
          aria-label="แถบนำทางด้านข้าง"
          className={`zyrq-sidebar-surface relative hidden h-[100dvh] shrink-0 flex-col overflow-hidden border-r border-[var(--color-border)] transition-[width] duration-200 md:flex ${
            sidebarCollapsed ? 'w-[74px]' : 'w-64'
          }`}
        >
        {/* Subtle static purple-blue bottom wave silhouette */}
        {ambientGlow && (
          <svg
            viewBox="0 0 260 120"
            preserveAspectRatio="none"
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 bottom-0 h-28 w-full opacity-55"
          >
            <defs>
              <linearGradient id="zyrq-sidebar-wave" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stopColor="var(--color-primary)" stopOpacity="0.28" />
                <stop offset="55%" stopColor="var(--color-primary-hover)" stopOpacity="0.18" />
                <stop offset="100%" stopColor="var(--color-accent)" stopOpacity="0.24" />
              </linearGradient>
            </defs>
            <path
              d="M0,78 C55,44 125,96 190,62 C222,45 244,48 260,56 L260,120 L0,120 Z"
              fill="url(#zyrq-sidebar-wave)"
            />
            <path
              d="M0,92 C72,64 135,108 260,72"
              fill="none"
              stroke="var(--color-accent)"
              strokeOpacity="0.4"
              strokeWidth="1.2"
            />
          </svg>
        )}

        {/* Sidebar Top Brand & Collapse Toggle */}
        <div
          className={`relative z-10 flex flex-col border-b border-[var(--color-border)]/70 px-3 ${
            sidebarCollapsed ? 'items-center py-3 gap-2' : 'pt-5 pb-4'
          }`}
        >
          <div
            className={`flex w-full items-center ${
              sidebarCollapsed ? 'justify-center' : 'justify-between'
            }`}
          >
            <button
              type="button"
              onClick={() => onNavigate('overview')}
              aria-label="ZYRQUEN Ω∞ หน้าหลัก"
              className={`flex min-w-0 items-center gap-2 rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                sidebarCollapsed ? 'justify-center p-1' : 'flex-1 flex-col items-center py-1 text-center'
              }`}
            >
              <ZyrquenInfinityMark size={sidebarCollapsed ? 32 : 44} glow={ambientGlow} />
              {!sidebarCollapsed && (
                <div className="mt-1 text-center">
                  <span className="block font-display text-sm font-bold tracking-[0.14em] text-[var(--color-text)]">
                    ZYRQUEN
                  </span>
                  <span className="block text-xs font-medium text-[var(--color-text-secondary)]">
                    Ω∞
                  </span>
                </div>
              )}
            </button>

            {!sidebarCollapsed && (
              <button
                type="button"
                onClick={handleToggleCollapse}
                aria-label="ย่อแถบด้านข้าง"
                aria-expanded={true}
                title="ย่อแถบด้านข้าง"
                className="flex h-8 w-8 shrink-0 self-start items-center justify-center rounded-lg text-[var(--color-text-muted)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
              >
                <PanelLeftClose className="h-4 w-4" />
              </button>
            )}
          </div>

          {sidebarCollapsed && (
            <button
              type="button"
              onClick={handleToggleCollapse}
              aria-label="ขยายแถบด้านข้าง"
              aria-expanded={false}
              title="ขยายแถบด้านข้าง"
              className="flex h-8 w-8 items-center justify-center rounded-lg text-[var(--color-text-muted)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <PanelLeftOpen className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Minimal Essential 5-Item Navigation */}
        <div className="relative z-10 flex min-h-0 flex-1 flex-col justify-between overflow-y-auto px-3 py-4">
          <div className="space-y-4">
            <nav aria-label="Engineering Platform" className="space-y-1">
              {!sidebarCollapsed && (
                <p className="px-2 text-[10px] font-semibold tracking-[0.14em] text-[var(--color-accent)]">
                  Engineering Platform
                </p>
              )}
              {ENGINEERING_PLATFORM_ITEMS.map((item) => {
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
                    className={`flex ${navPaddingClass} w-full items-center gap-3 rounded-xl px-3.5 text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                      sidebarCollapsed ? 'justify-center px-0' : ''
                    } ${
                      active
                        ? 'border border-[var(--color-accent)]/35 bg-[var(--color-surface-raised)] text-[var(--color-accent)]'
                        : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {!sidebarCollapsed && <span className="truncate">{label}</span>}
                  </button>
                );
              })}
            </nav>

            <nav aria-label="เมนูหลัก" className="space-y-1.5">
              {CORE_NAV_ITEMS.map((item) => {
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
                    className={`flex ${navPaddingClass} w-full items-center gap-3 rounded-xl px-3.5 text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] whitespace-nowrap ${
                      sidebarCollapsed ? 'justify-center px-0' : ''
                    } ${
                      active
                        ? 'zyrq-nav-active text-white font-semibold'
                        : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    {!sidebarCollapsed && <span className="truncate">{label}</span>}
                  </button>
                );
              })}
            </nav>

            {/* Clean Collapsible Secondary Tools & Workspaces */}
            <div className="border-t border-[var(--color-border)]/70 pt-3">
              {!sidebarCollapsed && (
                <button
                  type="button"
                  onClick={() => setMoreExpanded((prev) => !prev)}
                  aria-expanded={moreExpanded}
                  className="mb-1.5 flex min-h-[34px] w-full items-center justify-between rounded-lg px-2 text-xs font-medium text-[var(--color-text-muted)] transition-colors hover:text-[var(--color-text-secondary)]"
                >
                  <span>{language === 'en' ? 'More Tools' : 'เครื่องมือเพิ่มเติม'}</span>
                  {moreExpanded ? (
                    <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                </button>
              )}

              {(sidebarCollapsed || moreExpanded) && (
                <nav aria-label="เครื่องมือเพิ่มเติม" className="space-y-1">
                  {SECONDARY_NAV_ITEMS.filter(
                    (item) => item.id !== 'admin' || user.role === 'admin'
                  ).map((item) => {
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
                        className={`flex min-h-[36px] w-full items-center gap-2.5 rounded-xl px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                          sidebarCollapsed ? 'justify-center px-0' : ''
                        } ${
                          active
                            ? 'bg-[var(--color-surface-raised)] text-[var(--color-accent)] border border-[var(--color-border)]'
                            : 'text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]'
                        }`}
                      >
                        <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                        {!sidebarCollapsed && <span className="truncate">{label}</span>}
                      </button>
                    );
                  })}
                </nav>
              )}
            </div>
          </div>

          {/* Sidebar Footer Tagline + Compact Utility Controls */}
          <div className="mt-4 space-y-3 pt-2">
            {!sidebarCollapsed && (
              <div className="flex flex-col items-center gap-1 px-2 text-center">
                <p className="text-[11px] font-medium text-[var(--color-text-muted)]">
                  Built for a smarter tomorrow
                </p>
                <ZyrquenInfinityMark size={20} glow={false} className="opacity-75" />
              </div>
            )}

            <div
              className={`flex items-center gap-1.5 border-t border-[var(--color-border)]/70 pt-3 ${
                sidebarCollapsed ? 'flex-col' : 'justify-between'
              }`}
            >
              <button
                type="button"
                onClick={toggleTheme}
                aria-label={
                  theme === 'dark'
                    ? 'เปลี่ยนเป็นโหมดสว่าง (Light Mode)'
                    : 'เปลี่ยนเป็นโหมดมืด (Dark Mode)'
                }
                title={theme === 'dark' ? 'โหมดสว่าง' : 'โหมดมืด'}
                className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--color-border)]/80 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]"
              >
                {theme === 'dark' ? (
                  <Moon className="h-4 w-4 text-[var(--color-accent)]" />
                ) : (
                  <Sun className="h-4 w-4 text-[var(--color-primary)]" />
                )}
              </button>

              {onOpenCustomizer && (
                <button
                  type="button"
                  onClick={onOpenCustomizer}
                  aria-label="ปรับแต่งหน้าตา UI"
                  title="ปรับแต่งหน้าตา UI"
                  className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--color-border)]/80 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]"
                >
                  <SlidersHorizontal className="h-4 w-4" />
                </button>
              )}

              <button
                type="button"
                onClick={onOpenProfile}
                aria-label="โปรไฟล์ผู้ใช้และการตั้งค่า"
                title={`${user.display_name} · ${user.role}`}
                className={`flex h-9 items-center gap-2 rounded-xl border border-[var(--color-border)]/80 bg-[var(--color-surface-raised)]/80 px-2.5 text-xs font-medium text-[var(--color-text)] transition-colors hover:border-[var(--color-accent)]/50 hover:bg-[var(--color-surface-hover)] ${
                  sidebarCollapsed ? 'w-9 justify-center px-0' : 'min-w-0 flex-1'
                }`}
              >
                <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--color-primary)]/20 text-[11px] font-semibold text-[var(--color-accent)]">
                  {user.display_name.slice(0, 1).toUpperCase()}
                </span>
                {!sidebarCollapsed && (
                  <span className="truncate text-[11px] text-[var(--color-text-secondary)]">
                    {user.display_name}
                  </span>
                )}
              </button>
            </div>
          </div>
        </div>
        </aside>
      )}

      {/* Main Column */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col bg-[var(--color-bg)]/70">
        {/* Minimal Chat-First Responsive Top Bar */}
        <header
          className={`app-header sticky top-0 z-30 shrink-0 pt-safe ${
            focusWorkspaceChrome
              ? 'border-b border-[var(--color-border)]/50 bg-[var(--color-bg)]/88 backdrop-blur-xl'
              : 'border-b border-[var(--color-border)]/70 bg-[var(--color-surface)]/78 backdrop-blur-xl'
          }`}
        >
          {focusWorkspaceChrome ? (
            /* Distraction-Free Chat Workspace Header */
            <div className="flex h-[52px] items-center justify-between gap-2 px-3 sm:px-5">
              <div className="app-header-left flex items-center gap-2">
                {showBackOnMobile && (
                  <button
                    type="button"
                    onClick={onBack}
                    aria-label="ย้อนกลับ"
                    className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] md:hidden"
                  >
                    <ArrowLeft className="h-4 w-4" />
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => onNavigate('overview')}
                  className="flex min-w-0 items-center gap-2 rounded-lg px-1 py-1 text-left transition-colors hover:bg-[var(--color-surface-hover)]/70"
                >
                  <ZyrquenEmblem size={24} animated={false} active={isProcessing} />
                  <span className="truncate font-display text-sm font-bold tracking-wide text-[var(--color-text)]">
                    ZYRQUEN Ω∞
                  </span>
                </button>
              </div>

              <div className="app-header-right flex shrink-0 items-center gap-1.5">
                <span
                  aria-label={nativeReady ? 'สถานะระบบ: Ready' : 'สถานะระบบ: Offline'}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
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
                  <span>{nativeReady ? 'Ready' : 'Offline'}</span>
                </span>

                <button
                  type="button"
                  onClick={toggleTheme}
                  aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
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
                  onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                  aria-label="เปิดเมนูนำทาง"
                  aria-expanded={drawerOpen}
                  aria-haspopup="dialog"
                  className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]"
                >
                  {drawerOpen ? <ChevronLeft className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                </button>
              </div>
            </div>
          ) : (
            <>
              {/* Mobile Minimal Header (Logo · Ready Dot · Dark/Light · Side Arrow Drawer Toggle) */}
              <div className="flex h-[52px] items-center justify-between gap-2 px-3 md:hidden">
                <div className="app-header-left flex min-w-0 items-center gap-1.5">
                  {showBackOnMobile && (
                    <button
                      type="button"
                      onClick={onBack}
                      aria-label="ย้อนกลับ"
                      className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                    >
                      <ArrowLeft className="h-5 w-5" />
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => onNavigate('overview')}
                    className="flex min-w-0 items-center gap-2 px-0.5"
                  >
                    <ZyrquenEmblem size={26} animated={false} active={isProcessing} />
                    <span className="max-w-[165px] truncate font-display text-sm font-bold tracking-wide text-[var(--color-text)]">
                      {activeScreen === 'overview' ? 'ZYRQUEN Ω∞' : screenTitle}
                    </span>
                  </button>
                </div>

                <div className="app-header-right flex shrink-0 items-center gap-1.5">
                  <span
                    aria-label={nativeReady ? 'สถานะระบบ: Ready' : 'สถานะระบบ: Offline'}
                    className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium ${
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
                    <span>{nativeReady ? 'Ready' : 'Offline'}</span>
                  </span>

                  <button
                    type="button"
                    onClick={toggleTheme}
                    aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                    className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]"
                  >
                    {theme === 'dark' ? (
                      <Moon className="h-4 w-4 text-[var(--color-accent)]" />
                    ) : (
                      <Sun className="h-4 w-4 text-[var(--color-primary)]" />
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={() => setDrawerOpenAt(drawerOpen ? null : routeKey)}
                    aria-label="เปิดเมนูนำทาง"
                    aria-expanded={drawerOpen}
                    aria-haspopup="dialog"
                    className="flex min-h-[44px] min-w-[44px] items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface-raised)]/80 text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/60 hover:text-[var(--color-text)]"
                  >
                    {drawerOpen ? <ChevronLeft className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  </button>
                </div>
              </div>

              {/* Minimal Desktop Top Bar (52px) */}
              <div className="hidden h-[52px] items-center justify-between gap-4 px-5 md:flex">
                <nav aria-label="เส้นทางตำแหน่ง" className="flex min-w-0 items-center gap-1.5 text-xs">
                  <button
                    type="button"
                    onClick={() => onNavigate('overview')}
                    className="rounded-md px-1.5 py-1 font-medium text-[var(--color-text-secondary)] transition-colors hover:text-[var(--color-text)]"
                  >
                    ZYRQUEN Ω∞
                  </button>
                  {activeScreen !== 'overview' && (
                    <>
                      <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" />
                      <span className="truncate font-semibold text-[var(--color-text)]">
                        {screenTitle}
                      </span>
                    </>
                  )}
                </nav>

                <div className="flex shrink-0 items-center gap-2">
                  <span
                    aria-label={nativeReady ? 'สถานะระบบ: Ready' : 'สถานะระบบ: Offline'}
                    className={`inline-flex h-8 items-center gap-1.5 rounded-xl border px-2.5 text-[11px] font-medium ${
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
                    <span>{nativeReady ? 'Ready' : 'Offline'}</span>
                  </span>

                  <button
                    type="button"
                    onClick={() => onNavigate('drive')}
                    aria-label="เปิด Google Drive"
                    className={`flex h-8 items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                      activeScreen === 'drive'
                        ? 'border-[var(--color-primary)] bg-[var(--color-primary)]/15 text-[var(--color-primary)]'
                        : 'border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]'
                    }`}
                  >
                    <HardDrive className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                    <span>Google Drive</span>
                  </button>

                  {onOpenCommandPalette && (
                    <button
                      type="button"
                      onClick={onOpenCommandPalette}
                      aria-label="เปิดแผงคำสั่งด่วน (Ctrl+K)"
                      className="flex h-8 items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)] whitespace-nowrap"
                    >
                      <Search className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                      <span>ค้นหา / คำสั่งด่วน</span>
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
                      className="flex h-8 items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)] whitespace-nowrap"
                    >
                      <SlidersHorizontal className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                      <span>ปรับแต่ง UI</span>
                    </button>
                  )}

                  <button
                    type="button"
                    onClick={toggleTheme}
                    aria-label={theme === 'dark' ? 'เปลี่ยนเป็นโหมดสว่าง' : 'เปลี่ยนเป็นโหมดมืด'}
                    className="flex h-8 w-8 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)]/50 hover:text-[var(--color-text)]"
                  >
                    {theme === 'dark' ? (
                      <Moon className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                    ) : (
                      <Sun className="h-3.5 w-3.5 text-[var(--color-primary)]" />
                    )}
                  </button>

                  <button
                    type="button"
                    onClick={onOpenProfile}
                    aria-label="บัญชีผู้ใช้งาน"
                    className="flex h-8 items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-xs font-medium text-[var(--color-text)] transition-colors hover:bg-[var(--color-surface-hover)] whitespace-nowrap"
                  >
                    <UserIcon className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                    <span className="max-w-[120px] truncate">{user.display_name}</span>
                  </button>
                </div>
              </div>
            </>
          )}
        </header>

        {/* Main Workspace / Route Area */}
        <main
          className={`flex min-h-0 min-w-0 flex-1 flex-col ${
            lockMainScroll
              ? 'overflow-hidden'
              : `overflow-y-auto overflow-x-hidden pb-8 pb-safe ${hideBottomBarOnMobile ? '' : 'md:pb-8 pb-20'}`
          }`}
        >
          {children}
        </main>
      </div>

      {/* On-Demand Slide-Over Navigation Drawer (Desktop Workspace focus mode & Mobile) */}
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
            <div className="flex h-[56px] items-center justify-between border-b border-[var(--color-border)] px-4">
              <div className="flex items-center gap-2.5">
                <ZyrquenInfinityMark size={28} glow={false} />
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

            <div className="flex-1 space-y-5 overflow-y-auto overscroll-contain p-3">
              <nav aria-label="Engineering Platform มือถือ" className="space-y-1.5">
                <p className="px-2 text-[10px] font-semibold tracking-[0.14em] text-[var(--color-accent)]">
                  Engineering Platform
                </p>
                {ENGINEERING_PLATFORM_ITEMS.map((item) => {
                  const Icon = item.icon;
                  const active = isItemActive(item, activeScreen, activeSettingsTab, user.role);
                  const label = getItemLabel(item, language);
                  return (
                    <button
                      key={`product-drawer-${item.id}`}
                      type="button"
                      onClick={() => {
                        setDrawerOpenAt(null);
                        navigateItem(item);
                      }}
                      aria-current={active ? 'page' : undefined}
                      className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl px-3.5 text-sm font-medium transition-colors ${
                        active
                          ? 'border border-[var(--color-accent)]/35 bg-[var(--color-surface-raised)] text-[var(--color-accent)]'
                          : 'text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]'
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="truncate">{label}</span>
                    </button>
                  );
                })}
              </nav>

              <nav aria-label="เมนูหลักมือถือ" className="space-y-1.5">
                {CORE_NAV_ITEMS.map((item) => {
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
                      className={`flex min-h-[46px] w-full items-center gap-3 rounded-xl px-3.5 text-sm font-medium transition-colors ${
                        active
                          ? 'zyrq-nav-active text-white font-semibold'
                          : 'text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]'
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      <span className="truncate">{label}</span>
                    </button>
                  );
                })}
              </nav>

              <div className="border-t border-[var(--color-border)] pt-3">
                <p className="mb-2 px-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                  {language === 'en' ? 'More' : 'เพิ่มเติม'}
                </p>
                <nav aria-label="เมนูเพิ่มเติมในแถบข้าง" className="space-y-1">
                  {SECONDARY_NAV_ITEMS.filter(
                    (item) => item.id !== 'admin' || user.role === 'admin'
                  ).map((item) => {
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

      {!hideBottomBarOnMobile && !viewport.keyboardOpen && (
        <nav
          aria-label="เมนูหลักบนมือถือ"
          className="fixed inset-x-0 bottom-0 z-40 flex items-stretch justify-around divide-x divide-[var(--color-border)]/45 border-t border-[var(--color-border)]/80 bg-[var(--color-surface)]/92 px-1 pb-safe shadow-[0_-10px_28px_rgb(0_0_0/26%)] backdrop-blur-xl md:hidden"
        >
          {PRODUCT_NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.id === 'product-home'
                ? activeScreen === 'overview' || activeScreen === 'workspace'
                : isItemActive(item, activeScreen, activeSettingsTab, user.role);
            const label = getItemLabel(item, language);
            return (
              <button
                key={`bottom-product-${item.id}`}
                type="button"
                onClick={() => navigateItem(item)}
                aria-label={label}
                aria-current={active ? 'page' : undefined}
                className={`flex min-h-[54px] min-w-0 flex-1 flex-col items-center justify-center gap-0.5 px-1 text-[10px] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                  active ? 'zyrq-mobile-tab-active text-[var(--color-accent)]' : 'text-[var(--color-text-muted)]'
                }`}
              >
                <Icon className="h-4 w-4" aria-hidden="true" />
                <span className="max-w-full truncate">{label}</span>
              </button>
            );
          })}
        </nav>
      )}
    </div>
  );
}
