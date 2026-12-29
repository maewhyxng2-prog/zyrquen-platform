import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Bell,
  ChevronDown,
  FileText,
  FolderKanban,
  Keyboard,
  Menu,
  Plus,
  Search,
  Database,
  ArrowRight,
} from 'lucide-react';
import type {
  ActivityEntry,
  Project,
  ResourceItem,
  RouteKey,
  UserPreferences,
  WorkspaceFile,
} from '../../types/zyrquen';
import { formatThaiDateTime } from '../../utils/formatters';
import { NAV_ITEMS } from './Sidebar';

interface TopHeaderProps {
  activeRoute: RouteKey;
  activeProjectName?: string;
  preferences: UserPreferences;
  projects: Project[];
  files: WorkspaceFile[];
  resources: ResourceItem[];
  activities: ActivityEntry[];
  apiReachable: boolean | null;
  dbConnected: boolean;
  onOpenMobileMenu: () => void;
  onCreateProject: () => void;
  onNavigate: (route: RouteKey) => void;
  onOpenWorkspace: (projectId?: string) => void;
  onOpenShortcuts?: () => void;
}

export function TopHeader({
  activeRoute,
  preferences,
  projects,
  files,
  resources,
  activities,
  apiReachable,
  dbConnected,
  onOpenMobileMenu,
  onCreateProject,
  onNavigate,
  onOpenWorkspace,
  onOpenShortcuts,
}: TopHeaderProps) {
  const [query, setQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const searchRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const notifRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        inputRef.current?.focus();
        setSearchOpen(true);
      } else if (event.key === 'Escape') {
        setSearchOpen(false);
        setNotifOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (searchRef.current && !searchRef.current.contains(target)) {
        setSearchOpen(false);
      }
      if (notifRef.current && !notifRef.current.contains(target)) {
        setNotifOpen(false);
      }
    };
    document.addEventListener('mousedown', onPointerDown);
    return () => document.removeEventListener('mousedown', onPointerDown);
  }, []);

  const searchResults = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) {
      return {
        routes: NAV_ITEMS.slice(0, 5),
        projects: projects.slice(0, 3),
        files: files.slice(0, 3),
        resources: [] as ResourceItem[],
      };
    }
    return {
      routes: NAV_ITEMS.filter(
        (item) =>
          item.label.toLowerCase().includes(needle) ||
          (item.sublabel?.toLowerCase().includes(needle) ?? false) ||
          item.key.toLowerCase().includes(needle)
      ).slice(0, 4),
      projects: projects
        .filter(
          (p) =>
            p.name.toLowerCase().includes(needle) ||
            p.category.toLowerCase().includes(needle)
        )
        .slice(0, 4),
      files: files
        .filter((f) => f.name.toLowerCase().includes(needle))
        .slice(0, 4),
      resources: resources
        .filter(
          (r) =>
            r.name.toLowerCase().includes(needle) ||
            r.description.toLowerCase().includes(needle)
        )
        .slice(0, 3),
    };
  }, [query, projects, files, resources]);

  const hasResults =
    searchResults.routes.length > 0 ||
    searchResults.projects.length > 0 ||
    searchResults.files.length > 0 ||
    searchResults.resources.length > 0;

  const userInitial = (preferences.displayName.trim().slice(0, 1) || 'Z').toUpperCase();
  const statusLabel =
    apiReachable === null
      ? 'กำลังตรวจสอบ'
      : !apiReachable
        ? 'ออฟไลน์'
        : dbConnected
          ? 'ระบบออนไลน์'
          : 'API ออนไลน์';
  const statusDot =
    apiReachable === null
      ? 'bg-[#94a3b8]'
      : !apiReachable
        ? 'bg-[#ef4444]'
        : dbConnected
          ? 'bg-[#22c55e]'
          : 'bg-[#f59e0b]';

  const recentCount = activities.length;

  return (
    <header className="sticky top-0 z-30 h-[68px] bg-[#090d1b]/95 backdrop-blur-md border-b border-[rgba(148,163,214,0.12)] px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0">
      <div className="flex items-center gap-3 min-w-0 flex-1">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          className="lg:hidden w-10 h-10 -ml-1.5 rounded-xl flex items-center justify-center text-[#9aa7cc] hover:text-white hover:bg-[#161d36] transition-colors shrink-0 cursor-pointer"
          aria-label="เปิดเมนูนำทาง"
        >
          <Menu className="w-5 h-5" />
        </button>

        {/* Global Search Bar */}
        <div ref={searchRef} className="relative w-full max-w-[540px]">
          <Search
            className="w-4 h-4 text-[#7d8ab0] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            ref={inputRef}
            type="search"
            value={query}
            onFocus={() => setSearchOpen(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              setSearchOpen(true);
            }}
            placeholder="ค้นหา... (Ctrl+K)"
            aria-label="ค้นหาโปรเจกต์ ไฟล์ หรือเมนู"
            className="w-full h-10 pl-10 pr-4 rounded-xl bg-[#13192f] border border-[rgba(148,163,214,0.16)] hover:border-[rgba(148,163,214,0.28)] focus:border-[#7c5cff] text-sm text-[#eef2ff] placeholder:text-[#7f8cb0] focus:outline-none transition-colors"
          />

          {searchOpen && (
            <div className="absolute left-0 right-0 mt-2 rounded-xl bg-[#0e1326] border border-[rgba(148,163,214,0.2)] shadow-[0_18px_40px_rgba(2,6,23,0.65)] overflow-hidden z-50 max-h-[380px] overflow-y-auto">
              {!hasResults ? (
                <div className="px-4 py-6 text-center text-xs text-[#8f9bc2]">
                  ไม่พบรายการที่ตรงกับ &ldquo;{query}&rdquo;
                </div>
              ) : (
                <div className="p-2 space-y-2">
                  {searchResults.routes.length > 0 && (
                    <div>
                      <p className="px-2.5 py-1 text-[11px] font-medium text-[#707c9e]">
                        เมนูนำทาง
                      </p>
                      {searchResults.routes.map((item) => {
                        const Icon = item.icon;
                        return (
                          <button
                            key={item.key}
                            type="button"
                            onClick={() => {
                              onNavigate(item.key);
                              setSearchOpen(false);
                              setQuery('');
                            }}
                            className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-sm text-[#d9e0f5] hover:bg-[#192140] transition-colors cursor-pointer"
                          >
                            <span className="flex items-center gap-2.5 min-w-0">
                              <Icon className="w-4 h-4 text-[#8b7cff] shrink-0" />
                              <span className="truncate">{item.label}</span>
                            </span>
                            {item.sublabel && (
                              <span className="text-[11px] text-[#707c9e] shrink-0">
                                {item.sublabel}
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {searchResults.projects.length > 0 && (
                    <div className="border-t border-[rgba(148,163,214,0.1)] pt-2">
                      <p className="px-2.5 py-1 text-[11px] font-medium text-[#707c9e]">
                        โปรเจกต์
                      </p>
                      {searchResults.projects.map((project) => (
                        <button
                          key={project.id}
                          type="button"
                          onClick={() => {
                            onOpenWorkspace(project.id);
                            setSearchOpen(false);
                            setQuery('');
                          }}
                          className="w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-sm text-[#d9e0f5] hover:bg-[#192140] transition-colors cursor-pointer"
                        >
                          <span className="flex items-center gap-2.5 min-w-0">
                            <FolderKanban className="w-4 h-4 text-[#60a5fa] shrink-0" />
                            <span className="truncate">{project.name}</span>
                          </span>
                          <span className="text-[11px] text-[#707c9e] shrink-0">
                            {project.category}
                          </span>
                        </button>
                      ))}
                    </div>
                  )}

                  {searchResults.files.length > 0 && (
                    <div className="border-t border-[rgba(148,163,214,0.1)] pt-2">
                      <p className="px-2.5 py-1 text-[11px] font-medium text-[#707c9e]">
                        ไฟล์ใน Workspace
                      </p>
                      {searchResults.files.map((file) => (
                        <button
                          key={file.id}
                          type="button"
                          onClick={() => {
                            onOpenWorkspace(file.projectId);
                            setSearchOpen(false);
                            setQuery('');
                          }}
                          className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-sm text-[#d9e0f5] hover:bg-[#192140] transition-colors cursor-pointer"
                        >
                          <FileText className="w-4 h-4 text-[#34d399] shrink-0" />
                          <span className="truncate">{file.name}</span>
                        </button>
                      ))}
                    </div>
                  )}

                  {searchResults.resources.length > 0 && (
                    <div className="border-t border-[rgba(148,163,214,0.1)] pt-2">
                      <p className="px-2.5 py-1 text-[11px] font-medium text-[#707c9e]">
                        คลังข้อมูล
                      </p>
                      {searchResults.resources.map((res) => (
                        <button
                          key={res.id}
                          type="button"
                          onClick={() => {
                            onNavigate('resources');
                            setSearchOpen(false);
                            setQuery('');
                          }}
                          className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-sm text-[#d9e0f5] hover:bg-[#192140] transition-colors cursor-pointer"
                        >
                          <Database className="w-4 h-4 text-[#fbbf24] shrink-0" />
                          <span className="truncate">{res.name}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Right Status, Notifications, Profile */}
      <div className="flex items-center gap-2.5 sm:gap-4 shrink-0">
        {activeRoute !== 'home' && (
          <button
            type="button"
            onClick={onCreateProject}
            className="hidden md:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#6d4aff] hover:bg-[#7c5cff] text-white text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>สร้างโปรเจกต์</span>
          </button>
        )}

        <button
          type="button"
          onClick={() => onNavigate('system')}
          className="hidden sm:inline-flex items-center gap-2 px-2.5 py-1.5 rounded-lg hover:bg-[#141a31] text-xs font-medium text-[#dce4ff] transition-colors whitespace-nowrap shrink-0 cursor-pointer"
          title="ดูสถานะระบบและ Backend"
        >
          <span className={`w-2.5 h-2.5 rounded-full ${statusDot} shrink-0`} aria-hidden="true" />
          <span>{statusLabel}</span>
        </button>

        {onOpenShortcuts && (
          <button
            type="button"
            onClick={onOpenShortcuts}
            className="hidden sm:inline-flex w-9 h-9 rounded-xl items-center justify-center text-[#c7d0ee] hover:text-white hover:bg-[#161d36] transition-colors cursor-pointer"
            aria-label="เปิดคีย์ลัดแป้นพิมพ์ (?)"
            title="คีย์ลัดแป้นพิมพ์ (?)"
          >
            <Keyboard className="w-[18px] h-[18px]" />
          </button>
        )}

        {/* Notifications / Recent Activity Dropdown */}
        <div ref={notifRef} className="relative">
          <button
            type="button"
            onClick={() => setNotifOpen((prev) => !prev)}
            className="relative w-9 h-9 rounded-xl flex items-center justify-center text-[#c7d0ee] hover:text-white hover:bg-[#161d36] transition-colors cursor-pointer"
            aria-label="ดูแจ้งเตือนกิจกรรมล่าสุด"
          >
            <Bell className="w-[18px] h-[18px]" />
            {recentCount > 0 && (
              <span className="absolute top-1 right-1 min-w-[16px] h-4 px-1 rounded-full bg-[#ef4444] text-[10px] font-semibold text-white flex items-center justify-center tabular-nums">
                {recentCount > 9 ? '9+' : recentCount}
              </span>
            )}
          </button>

          {notifOpen && (
            <div className="absolute right-0 mt-2 w-[310px] max-w-[85vw] rounded-xl bg-[#0e1326] border border-[rgba(148,163,214,0.2)] shadow-[0_18px_40px_rgba(2,6,23,0.65)] overflow-hidden z-50">
              <div className="px-4 py-3 border-b border-[rgba(148,163,214,0.12)] flex items-center justify-between">
                <p className="text-xs font-semibold text-white">กิจกรรมล่าสุด</p>
                <button
                  type="button"
                  onClick={() => {
                    onNavigate('activity');
                    setNotifOpen(false);
                  }}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[#9075ff] hover:text-[#b19eff] cursor-pointer"
                >
                  <span>ดูทั้งหมด</span>
                  <ArrowRight className="w-3 h-3" />
                </button>
              </div>
              {activities.length === 0 ? (
                <p className="px-4 py-6 text-center text-xs text-[#7f8cb0]">
                  ยังไม่มีกิจกรรมล่าสุด
                </p>
              ) : (
                <div className="divide-y divide-[rgba(148,163,214,0.08)] max-h-[280px] overflow-y-auto">
                  {activities.slice(0, 5).map((entry) => (
                    <div key={entry.id} className="px-4 py-3 hover:bg-[#141b33] transition-colors">
                      <p className="text-xs font-medium text-[#eef2ff] leading-snug">
                        {entry.title}
                      </p>
                      <p className="text-[11px] text-[#7f8cb0] mt-0.5 tabular-nums">
                        {formatThaiDateTime(entry.timestamp)}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* User Profile */}
        <button
          type="button"
          onClick={() => onNavigate('settings')}
          className="inline-flex items-center gap-2.5 pl-1 pr-2 py-1 rounded-full hover:bg-[#141a31] transition-colors shrink-0 cursor-pointer"
          title="ตั้งค่าบัญชีและพื้นที่ทำงาน"
        >
          <span className="w-8 h-8 rounded-full bg-gradient-to-br from-[#2563eb] to-[#4f46e5] flex items-center justify-center text-xs font-bold text-white shrink-0">
            {userInitial}
          </span>
          <span className="hidden md:inline text-[13px] font-medium text-[#eef2ff] max-w-[130px] truncate">
            {preferences.displayName || 'ผู้ใช้งาน'}
          </span>
          <ChevronDown className="hidden md:block w-3.5 h-3.5 text-[#7f8cb0]" aria-hidden="true" />
        </button>
      </div>
    </header>
  );
}
