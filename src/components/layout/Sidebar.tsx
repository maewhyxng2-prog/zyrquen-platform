import { useEffect } from 'react';
import {
  Activity,
  Bot,
  Database,
  FolderKanban,
  Home,
  LayoutPanelLeft,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  Gauge,
  TerminalSquare,
  Wrench,
  X,
} from 'lucide-react';
import type { RouteKey, UserPreferences } from '../../types/zyrquen';
import { BrandMark } from '../BrandMark';

export interface NavItemConfig {
  key: RouteKey;
  label: string;
  icon: typeof Home;
}

export const NAV_ITEMS: NavItemConfig[] = [
  { key: 'home', label: 'หน้าหลัก', icon: Home },
  { key: 'projects', label: 'โปรเจกต์', icon: FolderKanban },
  { key: 'workspace', label: 'พื้นที่ทำงาน', icon: LayoutPanelLeft },
  { key: 'agent', label: 'เวิร์กโฟลว์ Agent', icon: Bot },
  { key: 'terminal', label: 'เทอร์มินัล', icon: TerminalSquare },
  { key: 'resources', label: 'คลังข้อมูล', icon: Database },
  { key: 'tools', label: 'เครื่องมือ', icon: Wrench },
  { key: 'activity', label: 'กิจกรรมและผลลัพธ์', icon: Activity },
  { key: 'system', label: 'สถานะระบบ', icon: Gauge },
  { key: 'settings', label: 'ตั้งค่า', icon: Settings },
];

interface SidebarProps {
  activeRoute: RouteKey;
  onNavigate: (route: RouteKey) => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  preferences: UserPreferences;
}

export function Sidebar({
  activeRoute,
  onNavigate,
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
  preferences,
}: SidebarProps) {
  useEffect(() => {
    if (!mobileOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseMobile();
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [mobileOpen, onCloseMobile]);

  const handleSelect = (route: RouteKey) => {
    onNavigate(route);
    onCloseMobile();
  };

  const userInitial = preferences.displayName.trim().slice(0, 1) || 'Z';

  return (
    <>
      {/* Desktop Collapsible Sidebar */}
      <aside
        aria-label="เมนูหลัก"
        className={`hidden lg:flex flex-col shrink-0 h-screen sticky top-0 bg-[#0b111d] border-r border-[rgba(148,163,184,0.12)] transition-[width] duration-200 ease-out ${
          collapsed ? 'w-[72px]' : 'w-[252px]'
        }`}
      >
        <div
          className={`h-14 flex items-center border-b border-[rgba(148,163,184,0.12)] shrink-0 ${
            collapsed ? 'justify-center px-2' : 'justify-between px-4'
          }`}
        >
          <button
            type="button"
            onClick={() => handleSelect('home')}
            className="flex items-center rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#7aa7d9]"
            title="ZYRQUEN — หน้าหลัก"
          >
            <BrandMark collapsed={collapsed} />
          </button>

          {!collapsed && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="w-8 h-8 rounded-md flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors shrink-0"
              aria-label="ยุบเมนูด้านข้าง"
              title="ยุบเมนูด้านข้าง"
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
          )}
        </div>

        {collapsed && (
          <div className="flex justify-center pt-3 pb-1">
            <button
              type="button"
              onClick={onToggleCollapse}
              className="w-9 h-9 rounded-md flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors"
              aria-label="ขยายเมนูด้านข้าง"
              title="ขยายเมนูด้านข้าง"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
          </div>
        )}

        <nav className={`flex-1 overflow-y-auto py-3 ${collapsed ? 'px-2.5' : 'px-3'} space-y-1`}>
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeRoute === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => handleSelect(item.key)}
                aria-current={isActive ? 'page' : undefined}
                title={collapsed ? item.label : undefined}
                className={`group relative w-full flex items-center rounded-lg text-sm font-medium transition-colors duration-150 whitespace-nowrap ${
                  collapsed ? 'justify-center h-10 px-0' : 'gap-3 h-10 px-3'
                } ${
                  isActive
                    ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border border-[#7aa7d9]/26'
                    : 'text-[#9aa7b8] border border-transparent hover:text-[#edf2f7] hover:bg-[#131c2c]'
                }`}
              >
                <Icon
                  className={`w-[18px] h-[18px] shrink-0 transition-colors ${
                    isActive ? 'text-[#7aa7d9]' : 'text-[#8796a9] group-hover:text-[#edf2f7]'
                  }`}
                />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        <div className="border-t border-[rgba(148,163,184,0.12)] p-3 shrink-0">
          <button
            type="button"
            onClick={() => handleSelect('settings')}
            title={collapsed ? `${preferences.displayName || 'ผู้ใช้งาน'} · ${preferences.roleLabel || 'พื้นที่ทำงานในเครื่อง'}` : undefined}
            className={`w-full flex items-center rounded-lg hover:bg-[#131c2c] transition-colors ${
              collapsed ? 'justify-center p-1.5' : 'gap-3 px-2.5 py-2 text-left'
            }`}
          >
            <div className="w-8 h-8 rounded-lg bg-[#162336] border border-[rgba(148,163,184,0.18)] flex items-center justify-center text-xs font-semibold text-[#7aa7d9] shrink-0">
              {userInitial}
            </div>
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <p className="text-[13px] font-medium text-[#edf2f7] truncate">
                  {preferences.displayName || 'ผู้ใช้งาน'}
                </p>
                <p className="text-[11px] text-[#6f7f94] truncate">
                  {preferences.roleLabel || 'พื้นที่ทำงานในเครื่อง'}
                </p>
              </div>
            )}
          </button>
        </div>
      </aside>

      {/* Mobile & Tablet Drawer + Overlay */}
      <div
        className={`fixed inset-0 z-50 lg:hidden transition-opacity duration-200 ${
          mobileOpen ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
        }`}
        aria-hidden={!mobileOpen}
      >
        <div
          className="absolute inset-0 bg-[#04070d]/75 backdrop-blur-[2px]"
          onClick={onCloseMobile}
        />

        <aside
          role="dialog"
          aria-modal="true"
          aria-label="เมนูนำทาง"
          className={`relative h-full w-[280px] max-w-[85vw] bg-[#0b111d] border-r border-[rgba(148,163,184,0.16)] flex flex-col transition-transform duration-200 ease-out ${
            mobileOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
        >
          <div className="h-14 px-4 flex items-center justify-between border-b border-[rgba(148,163,184,0.12)] shrink-0">
            <button
              type="button"
              onClick={() => handleSelect('home')}
              className="flex items-center rounded-md"
            >
              <BrandMark />
            </button>
            <button
              type="button"
              onClick={onCloseMobile}
              className="w-10 h-10 rounded-lg flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors"
              aria-label="ปิดเมนู"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = activeRoute === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  onClick={() => handleSelect(item.key)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`w-full flex items-center gap-3 h-11 px-3 rounded-lg text-sm font-medium transition-colors whitespace-nowrap ${
                    isActive
                      ? 'bg-[#7aa7d9]/14 text-[#edf2f7] border border-[#7aa7d9]/26'
                      : 'text-[#9aa7b8] border border-transparent hover:text-[#edf2f7] hover:bg-[#131c2c]'
                  }`}
                >
                  <Icon
                    className={`w-[18px] h-[18px] shrink-0 ${
                      isActive ? 'text-[#7aa7d9]' : 'text-[#8796a9]'
                    }`}
                  />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
          </nav>

          <div className="border-t border-[rgba(148,163,184,0.12)] p-3 shrink-0">
            <button
              type="button"
              onClick={() => handleSelect('settings')}
              className="w-full flex items-center gap-3 px-2.5 py-2 rounded-lg hover:bg-[#131c2c] transition-colors text-left"
            >
              <div className="w-9 h-9 rounded-lg bg-[#162336] border border-[rgba(148,163,184,0.18)] flex items-center justify-center text-xs font-semibold text-[#7aa7d9] shrink-0">
                {userInitial}
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-[#edf2f7] truncate">
                  {preferences.displayName || 'ผู้ใช้งาน'}
                </p>
                <p className="text-xs text-[#6f7f94] truncate">
                  {preferences.roleLabel || 'พื้นที่ทำงานในเครื่อง'}
                </p>
              </div>
            </button>
          </div>
        </aside>
      </div>
    </>
  );
}
