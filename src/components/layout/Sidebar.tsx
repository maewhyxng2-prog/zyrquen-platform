import { useEffect } from 'react';
import {
  Activity,
  Bot,
  Code2,
  Database,
  FolderKanban,
  Home,
  LayoutPanelLeft,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShieldCheck,
  Wrench,
  X,
} from 'lucide-react';
import type { RouteKey, UserPreferences } from '../../types/zyrquen';
import { BrandMark } from '../BrandMark';
import sidebarCardImage from '../../assets/images/zyrquen_sidebar_card_1798555003375.jpg';

export interface NavItemConfig {
  key: RouteKey;
  label: string;
  sublabel?: string;
  icon: typeof Home;
  section: 'main' | 'utility';
}

export const NAV_ITEMS: NavItemConfig[] = [
  { key: 'home', label: 'หน้าหลัก', icon: Home, section: 'main' },
  { key: 'workspace', label: 'Workspace', sublabel: 'พื้นที่ทำงาน', icon: LayoutPanelLeft, section: 'main' },
  { key: 'agent', label: 'เวิร์กโฟลว์ Agent', sublabel: 'Agent', icon: Bot, section: 'main' },
  { key: 'projects', label: 'Projects', sublabel: 'จัดการโปรเจกต์', icon: FolderKanban, section: 'main' },
  { key: 'datasets', label: 'Dataset Explorer', sublabel: 'ชุดข้อมูลวิจัย M5.2–M6.8', icon: Database, section: 'main' },
  { key: 'resources', label: 'Repository', sublabel: 'คลังข้อมูล', icon: Code2, section: 'main' },
  { key: 'tools', label: 'Tools', sublabel: 'เครื่องมือ', icon: Wrench, section: 'main' },
  { key: 'system', label: 'RestoreProof', sublabel: 'ตรวจสอบและกู้คืน', icon: ShieldCheck, section: 'main' },
  { key: 'activity', label: 'กิจกรรมล่าสุด', icon: Activity, section: 'utility' },
  { key: 'settings', label: 'การตั้งค่า', icon: Settings, section: 'utility' },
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

const SIDEBAR_CARD_IMAGE = sidebarCardImage;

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

  const mainItems = NAV_ITEMS.filter((item) => item.section === 'main');
  const utilityItems = NAV_ITEMS.filter((item) => item.section === 'utility');

  const renderNavItem = (item: NavItemConfig, isMobile = false) => {
    const Icon = item.icon;
    const isActive = activeRoute === item.key;
    const isCompact = !isMobile && collapsed;

    return (
      <button
        key={item.key}
        type="button"
        onClick={() => handleSelect(item.key)}
        aria-current={isActive ? 'page' : undefined}
        title={isCompact ? item.label : undefined}
        className={`group relative w-full flex items-center rounded-xl transition-all duration-150 whitespace-nowrap cursor-pointer ${
          isCompact ? 'justify-center h-10 px-0' : item.sublabel ? 'gap-3 py-2 px-3' : 'gap-3 h-10 px-3'
        } ${
          isActive
            ? 'bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] text-white shadow-[0_6px_18px_rgba(109,74,255,0.32)]'
            : 'text-[#b6c0df] hover:text-white hover:bg-[#141a31]'
        }`}
      >
        <Icon
          className={`w-[18px] h-[18px] shrink-0 transition-colors ${
            isActive ? 'text-white' : 'text-[#9aa7cc] group-hover:text-white'
          }`}
        />
        {!isCompact && (
          <div className="min-w-0 text-left">
            <p className="text-[13.5px] leading-tight font-medium truncate">{item.label}</p>
            {item.sublabel && (
              <p
                className={`text-[11px] leading-tight truncate mt-0.5 ${
                  isActive ? 'text-white/80' : 'text-[#7380a3]'
                }`}
              >
                {item.sublabel}
              </p>
            )}
          </div>
        )}
      </button>
    );
  };

  return (
    <>
      {/* Desktop Collapsible Sidebar */}
      <aside
        aria-label="เมนูหลัก"
        className={`hidden lg:flex flex-col shrink-0 h-screen sticky top-0 bg-[#0b0f1f] border-r border-[rgba(148,163,214,0.12)] transition-[width] duration-200 ease-out ${
          collapsed ? 'w-[76px]' : 'w-[244px]'
        }`}
      >
        <div
          className={`h-[68px] flex items-center shrink-0 ${
            collapsed ? 'justify-center px-2' : 'justify-between px-4'
          }`}
        >
          <button
            type="button"
            onClick={() => handleSelect('home')}
            className="flex items-center rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#7c5cff] cursor-pointer"
            title="ZYRQUEN — หน้าหลัก"
          >
            <BrandMark collapsed={collapsed} />
          </button>

          {!collapsed && (
            <button
              type="button"
              onClick={onToggleCollapse}
              className="w-8 h-8 rounded-lg flex items-center justify-center text-[#7f8cb0] hover:text-white hover:bg-[#161d36] transition-colors shrink-0 cursor-pointer"
              aria-label="ยุบเมนูด้านข้าง"
              title="ยุบเมนูด้านข้าง"
            >
              <PanelLeftClose className="w-4 h-4" />
            </button>
          )}
        </div>

        {collapsed && (
          <div className="flex justify-center pt-1 pb-2">
            <button
              type="button"
              onClick={onToggleCollapse}
              className="w-9 h-9 rounded-lg flex items-center justify-center text-[#7f8cb0] hover:text-white hover:bg-[#161d36] transition-colors cursor-pointer"
              aria-label="ขยายเมนูด้านข้าง"
              title="ขยายเมนูด้านข้าง"
            >
              <PanelLeftOpen className="w-4 h-4" />
            </button>
          </div>
        )}

        <nav className={`flex-1 overflow-y-auto py-2 ${collapsed ? 'px-2.5' : 'px-3'} space-y-1`}>
          {mainItems.map((item) => renderNavItem(item))}

          <div className="my-3 border-t border-[rgba(148,163,214,0.12)]" />

          {utilityItems.map((item) => renderNavItem(item))}
        </nav>

        {!collapsed && (
          <div className="p-3 shrink-0">
            <button
              type="button"
              onClick={() => handleSelect('agent')}
              className="group relative w-full overflow-hidden rounded-xl border border-[rgba(124,92,255,0.28)] bg-[#0f142b] text-left cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#7c5cff]"
            >
              <img
                src={SIDEBAR_CARD_IMAGE}
                alt="ZYRQUEN Agent Platform"
                referrerPolicy="no-referrer"
                className="absolute inset-0 w-full h-full object-cover opacity-80 group-hover:scale-105 transition-transform duration-300"
              />
              <div className="absolute inset-0 bg-gradient-to-r from-[#090d1f]/95 via-[#090d1f]/70 to-transparent" />
              <div className="relative p-3.5 pr-12">
                <p className="text-[12px] font-semibold leading-snug text-white">
                  สร้างสรรค์ได้มากกว่า
                </p>
                <p className="text-[11px] font-medium text-[#b9c4e8] mt-0.5">
                  ด้วย ZYRQUEN
                </p>
              </div>
            </button>
          </div>
        )}

        {collapsed && (
          <div className="border-t border-[rgba(148,163,214,0.12)] p-3 shrink-0 flex justify-center">
            <button
              type="button"
              onClick={() => handleSelect('settings')}
              title={preferences.displayName || 'ผู้ใช้งาน'}
              className="w-9 h-9 rounded-full bg-gradient-to-br from-[#2563eb] to-[#4f46e5] flex items-center justify-center text-xs font-semibold text-white cursor-pointer"
            >
              {(preferences.displayName.trim().slice(0, 1) || 'Z').toUpperCase()}
            </button>
          </div>
        )}
      </aside>

      {/* Mobile & Tablet Drawer + Overlay */}
      <div
        className={`fixed inset-0 z-50 lg:hidden transition-opacity duration-200 ${
          mobileOpen ? 'opacity-100 pointer-events-auto' : 'opacity-0 pointer-events-none'
        }`}
        aria-hidden={!mobileOpen}
      >
        <div
          className="absolute inset-0 bg-[#040610]/80 backdrop-blur-[2px]"
          onClick={onCloseMobile}
        />

        <aside
          role="dialog"
          aria-modal="true"
          aria-label="เมนูนำทาง"
          className={`relative h-full w-[280px] max-w-[85vw] bg-[#0b0f1f] border-r border-[rgba(148,163,214,0.16)] flex flex-col transition-transform duration-200 ease-out ${
            mobileOpen ? 'translate-x-0' : '-translate-x-full'
          }`}
        >
          <div className="h-[68px] px-4 flex items-center justify-between border-b border-[rgba(148,163,214,0.12)] shrink-0">
            <button
              type="button"
              onClick={() => handleSelect('home')}
              className="flex items-center rounded-xl"
            >
              <BrandMark />
            </button>
            <button
              type="button"
              onClick={onCloseMobile}
              className="w-10 h-10 rounded-lg flex items-center justify-center text-[#9aa7cc] hover:text-white hover:bg-[#161d36] transition-colors"
              aria-label="ปิดเมนู"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <nav className="flex-1 overflow-y-auto px-3 py-3 space-y-1">
            {mainItems.map((item) => renderNavItem(item, true))}
            <div className="my-3 border-t border-[rgba(148,163,214,0.12)]" />
            {utilityItems.map((item) => renderNavItem(item, true))}
          </nav>

          <div className="p-3 shrink-0 border-t border-[rgba(148,163,214,0.12)]">
            <button
              type="button"
              onClick={() => handleSelect('settings')}
              className="w-full flex items-center gap-3 px-2.5 py-2 rounded-xl hover:bg-[#161d36] transition-colors text-left"
            >
              <div className="w-9 h-9 rounded-full bg-gradient-to-br from-[#2563eb] to-[#4f46e5] flex items-center justify-center text-xs font-semibold text-white shrink-0">
                {(preferences.displayName.trim().slice(0, 1) || 'Z').toUpperCase()}
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-white truncate">
                  {preferences.displayName || 'ผู้ใช้งาน'}
                </p>
                <p className="text-xs text-[#7f8cb0] truncate">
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
