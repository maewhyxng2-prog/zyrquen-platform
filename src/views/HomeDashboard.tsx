import { useEffect, useMemo, useState } from 'react';
import {
  ArrowRight,
  Database,
  FolderPlus,
  HardDrive,
  LayoutPanelLeft,
  Plus,
  Settings,
  Upload,
  Wrench,
} from 'lucide-react';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import type {
  ActivityEntry,
  Project,
  ProjectStatus,
  ResourceItem,
  RouteKey,
  UserPreferences,
  WorkspaceFile,
} from '../types/zyrquen';
import {
  formatBytes,
  formatThaiDate,
  formatThaiDateTime,
  getActivityCategoryLabel,
  getProjectStatusLabel,
  getProjectStatusTone,
  getResourceCategoryLabel,
} from '../utils/formatters';

interface HomeDashboardProps {
  preferences: UserPreferences;
  projects: Project[];
  files: WorkspaceFile[];
  resources: ResourceItem[];
  activities: ActivityEntry[];
  onCreateProject: () => void;
  onOpenWorkspace: (projectId?: string) => void;
  onNavigate: (route: RouteKey) => void;
  onQuickImportResource: () => void;
}

export function HomeDashboard({
  preferences,
  projects,
  files,
  resources,
  activities,
  onCreateProject,
  onOpenWorkspace,
  onNavigate,
  onQuickImportResource,
}: HomeDashboardProps) {
  const [projectFilter, setProjectFilter] = useState<'all' | ProjectStatus>('all');
  const [backendStatus, setBackendStatus] = useState<WorkspaceStatus | null>(null);
  const [backendStatusLoading, setBackendStatusLoading] = useState(true);
  const [backendStatusError, setBackendStatusError] = useState(false);

  // Show real backend health; never infer connectivity from local browser data.
  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    let controller: AbortController | null = null;

    const refresh = async () => {
      if (inFlight || document.hidden) return;
      inFlight = true;
      const current = new AbortController();
      controller = current;
      try {
        const status = await fetchWorkspaceStatus({ signal: current.signal, timeoutMs: 5000 });
        if (!cancelled) {
          setBackendStatus(status);
          setBackendStatusError(false);
        }
      } catch {
        if (!cancelled) setBackendStatusError(true);
      } finally {
        inFlight = false;
        if (controller === current) controller = null;
        if (!cancelled) setBackendStatusLoading(false);
      }
    };

    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    const onVisibilityChange = () => {
      if (!document.hidden) void refresh();
    };
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('online', onVisibilityChange);
    window.addEventListener('focus', onVisibilityChange);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      window.removeEventListener('online', onVisibilityChange);
      window.removeEventListener('focus', onVisibilityChange);
      controller?.abort();
    };
  }, []);

  const projectStats = useMemo(() => {
    const active = projects.filter((p) => p.status === 'active').length;
    const draft = projects.filter((p) => p.status === 'draft').length;
    const completed = projects.filter((p) => p.status === 'completed').length;
    return { total: projects.length, active, draft, completed };
  }, [projects]);

  const storageSummary = useMemo(() => {
    const filesBytes = files.reduce((sum, file) => sum + file.sizeBytes, 0);
    const resourcesBytes = resources.reduce((sum, res) => sum + res.sizeBytes, 0);
    const totalUsed = filesBytes + resourcesBytes;
    const quota = preferences.storageQuotaBytes;
    const usedPercent = quota > 0 ? Math.min(100, (totalUsed / quota) * 100) : 0;

    const byCategory = (['dataset', 'document', 'reference', 'template'] as const).map(
      (cat) => ({
        category: cat,
        label: getResourceCategoryLabel(cat),
        bytes: resources
          .filter((item) => item.category === cat)
          .reduce((sum, item) => sum + item.sizeBytes, 0),
        count: resources.filter((item) => item.category === cat).length,
      })
    );

    return {
      filesBytes,
      resourcesBytes,
      totalUsed,
      quota,
      usedPercent,
      byCategory,
    };
  }, [files, resources, preferences.storageQuotaBytes]);

  const visibleProjects = useMemo(() => {
    const filtered =
      projectFilter === 'all'
        ? projects
        : projects.filter((project) => project.status === projectFilter);
    return [...filtered]
      .sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime())
      .slice(0, 5);
  }, [projects, projectFilter]);

  const recentActivities = useMemo(() => activities.slice(0, 5), [activities]);

  const quickActions = [
    {
      id: 'qa-create',
      label: 'สร้างโปรเจกต์ใหม่',
      desc: 'เริ่มต้นพื้นที่ทำงานพร้อมไฟล์โครงร่าง',
      icon: FolderPlus,
      onClick: onCreateProject,
    },
    {
      id: 'qa-workspace',
      label: 'เปิด Workspace',
      desc: 'จัดการเอกสารและไฟล์ในโปรเจกต์ล่าสุด',
      icon: LayoutPanelLeft,
      onClick: () => onOpenWorkspace(projects[0]?.id),
    },
    {
      id: 'qa-import',
      label: 'นำเข้าไฟล์จากเครื่อง',
      desc: 'เพิ่มข้อมูลเข้าคลัง Data & Resources',
      icon: Upload,
      onClick: onQuickImportResource,
    },
    {
      id: 'qa-tools',
      label: 'เปิดเครื่องมือ Tools',
      desc: 'CSV Inspector, JSON Formatter และเครื่องคิดเลข',
      icon: Wrench,
      onClick: () => onNavigate('tools'),
    },
    {
      id: 'qa-resources',
      label: 'จัดการ Data & Resources',
      desc: 'ดูไฟล์และเทมเพลตที่พร้อมใช้งาน',
      icon: Database,
      onClick: () => onNavigate('resources'),
    },
    {
      id: 'qa-settings',
      label: 'ตั้งค่าพื้นที่ทำงาน',
      desc: 'ปรับชื่อผู้ใช้ มุมมอง และรีเซ็ตข้อมูลตัวอย่าง',
      icon: Settings,
      onClick: () => onNavigate('settings'),
    },
  ];

  const cellPad = preferences.compactDensity ? 'p-4' : 'p-5';

  return (
    <div className="max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-8">
      {/* Welcome Section */}
      <section className="flex flex-col lg:flex-row lg:items-end justify-between gap-6 pb-6 border-b border-[rgba(148,163,184,0.12)]">
        <div className="space-y-2 max-w-2xl">
          <p className="text-xs text-[#8796a9]">
            พื้นที่ทำงานส่วนกลางของคุณ
          </p>
          <h1
            className="text-2xl sm:text-3xl font-semibold tracking-tight text-[#edf2f7]"
            style={{ fontFamily: 'var(--font-display)', textWrap: 'balance' }}
          >
            ยินดีต้อนรับ, {preferences.displayName}
          </h1>
          <p className="text-sm sm:text-[15px] text-[#9aa7b8] leading-relaxed">
            โปรเจกต์ของฉัน พื้นที่จัดเก็บข้อมูล ทรัพยากร และกิจกรรมล่าสุดภายใน ZYRQUEN
            จัดการโปรเจกต์ ไฟล์ งาน และเครื่องมือจากพื้นที่เดียว
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={() => onOpenWorkspace(projects[0]?.id)}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.2)] hover:border-[#7aa7d9]/50 hover:bg-[#131c2c] text-sm font-medium text-[#edf2f7] transition-colors cursor-pointer whitespace-nowrap"
          >
            <LayoutPanelLeft className="w-4 h-4 text-[#7aa7d9]" />
            <span>เปิด Workspace</span>
          </button>
          <button
            type="button"
            onClick={onCreateProject}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap"
          >
            <Plus className="w-4 h-4" />
            <span>สร้างโปรเจกต์ใหม่</span>
          </button>
        </div>
      </section>

      <section
        aria-label="สถานะการเชื่อมต่อ Backend"
        className="rounded-xl border border-[rgba(148,163,184,0.16)] bg-[linear-gradient(115deg,rgba(19,34,54,0.92),rgba(14,21,34,0.96))] px-4 py-3.5 sm:px-5 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
      >
        <div className="flex items-start gap-3 min-w-0">
          <span
            className={`mt-1.5 w-2.5 h-2.5 rounded-full shrink-0 ${
              backendStatusError
                ? 'bg-[#d97373]'
                : backendStatus?.ok
                  ? 'bg-[#64b891]'
                  : 'bg-[#d4a35d]'
            }`}
            aria-hidden="true"
          />
          <div className="min-w-0">
            <p className="text-sm font-semibold text-[#edf2f7]">
              {backendStatusLoading
                ? 'กำลังตรวจสอบ Backend'
                : backendStatusError
                  ? 'ยังเชื่อมต่อ Backend ไม่ได้'
                  : backendStatus?.ok
                    ? 'เชื่อมต่อ Backend แล้ว'
                    : 'Backend ตอบกลับว่ามีข้อจำกัด'}
            </p>
            <p className="text-xs text-[#9aa7b8] mt-1 leading-relaxed">
              {backendStatusError
                ? 'ตรวจสอบการเชื่อมต่อเครือข่ายหรือสถานะเซิร์ฟเวอร์'
                : backendStatus?.dataSource
                  ? `แหล่งข้อมูล: ${
                      backendStatus.dataSource === 'postgresql'
                        ? 'PostgreSQL'
                        : backendStatus.dataSource
                    } · สถานะ: ${backendStatus.state ?? 'ไม่ระบุ'}`
                  : 'กำลังอ่านสถานะจากเซิร์ฟเวอร์จริง'}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 sm:justify-end shrink-0">
          <span className="rounded-md border border-[rgba(212,163,93,0.25)] bg-[rgba(212,163,93,0.08)] px-2.5 py-1.5 text-[11px] font-medium text-[#d9b77e]">
            {backendStatus?.executionAllowed === true && backendStatus?.approved === true
              ? 'Execute ผ่าน Gate'
              : 'Execute ปิดอยู่เพื่อความปลอดภัย'}
          </span>
          <span className="text-[11px] text-[#6f7f94]">
            {backendStatus?.blockers?.length
              ? `เงื่อนไขค้าง ${backendStatus.blockers.length}`
              : backendStatusError
                ? 'ไม่ทราบสถานะ'
                : 'ตรวจอัตโนมัติ'}
          </span>
        </div>
      </section>

      {/* Summary Strip (single-elevation hairline grid) */}
      <section aria-label="สรุปภาพรวม" className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <button
          type="button"
          onClick={() => onNavigate('projects')}
          className={`text-left rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] hover:border-[rgba(148,163,184,0.28)] transition-colors ${cellPad} cursor-pointer`}
        >
          <p className="text-xs text-[#8796a9]">ภาพรวมโปรเจกต์</p>
          <p
            className="text-2xl font-semibold text-[#edf2f7] mt-2 tabular-nums"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {projectStats.total}
          </p>
          <p className="text-xs text-[#6f7f94] mt-2 tabular-nums">
            กำลังดำเนินการ {projectStats.active} · แบบร่าง {projectStats.draft} · เสร็จสิ้น{' '}
            {projectStats.completed}
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('resources')}
          className={`text-left rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] hover:border-[rgba(148,163,184,0.28)] transition-colors ${cellPad} cursor-pointer`}
        >
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs text-[#8796a9]">พื้นที่จัดเก็บข้อมูล</p>
            <HardDrive className="w-4 h-4 text-[#6f7f94]" aria-hidden="true" />
          </div>
          <p
            className="text-2xl font-semibold text-[#edf2f7] mt-2 tabular-nums"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {formatBytes(storageSummary.totalUsed)}
          </p>
          <div className="mt-2.5 h-1.5 rounded-full bg-[#1a2538] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#7aa7d9]"
              style={{ width: `${Math.max(storageSummary.usedPercent, 3)}%` }}
            />
          </div>
          <p className="text-xs text-[#6f7f94] mt-2 tabular-nums">
            โควตาตัวอย่าง {formatBytes(storageSummary.quota)} (
            {storageSummary.usedPercent.toFixed(1)}%)
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('resources')}
          className={`text-left rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] hover:border-[rgba(148,163,184,0.28)] transition-colors ${cellPad} cursor-pointer`}
        >
          <p className="text-xs text-[#8796a9]">ทรัพยากรที่พร้อมใช้งาน</p>
          <p
            className="text-2xl font-semibold text-[#edf2f7] mt-2 tabular-nums"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {resources.length}
          </p>
          <p className="text-xs text-[#6f7f94] mt-2 tabular-nums">
            ไฟล์ในโปรเจกต์ {files.length} รายการ · คลังกลาง {resources.length} รายการ
          </p>
        </button>

        <button
          type="button"
          onClick={() => onNavigate('activity')}
          className={`text-left rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] hover:border-[rgba(148,163,184,0.28)] transition-colors ${cellPad} cursor-pointer`}
        >
          <p className="text-xs text-[#8796a9]">กิจกรรมที่บันทึกไว้</p>
          <p
            className="text-2xl font-semibold text-[#edf2f7] mt-2 tabular-nums"
            style={{ fontFamily: 'var(--font-mono)' }}
          >
            {activities.length}
          </p>
          <p className="text-xs text-[#6f7f94] mt-2 truncate">
            {recentActivities[0]
              ? `ล่าสุด: ${formatThaiDate(recentActivities[0].timestamp)}`
              : 'ยังไม่มีกิจกรรม'}
          </p>
        </button>
      </section>

      {/* Main 2-Column Content */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left Column: Projects Overview + ทางลัด */}
        <div className="lg:col-span-7 space-y-6">
          {/* Project Overview Table/List */}
          <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
            <div className="px-5 py-4 border-b border-[rgba(148,163,184,0.12)] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-semibold text-[#edf2f7]">ภาพรวมโปรเจกต์</h2>
                <p className="text-xs text-[#6f7f94] mt-0.5">คลิกที่โปรเจกต์เพื่อเปิดทำงานใน Workspace</p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('projects')}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-[#7aa7d9] hover:text-[#90b9e5] transition-colors cursor-pointer whitespace-nowrap self-start sm:self-auto"
              >
                <span>ดูทั้งหมด</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="px-5 py-2.5 border-b border-[rgba(148,163,184,0.10)] flex items-center gap-1 overflow-x-auto">
              {(
                [
                  { key: 'all', label: 'ทั้งหมด' },
                  { key: 'active', label: 'กำลังดำเนินการ' },
                  { key: 'draft', label: 'แบบร่าง' },
                  { key: 'paused', label: 'พักชั่วคราว' },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setProjectFilter(tab.key)}
                  className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                    projectFilter === tab.key
                      ? 'bg-[#7aa7d9]/14 text-[#edf2f7]'
                      : 'text-[#8796a9] hover:text-[#edf2f7] hover:bg-[#131c2c]'
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {visibleProjects.length === 0 ? (
              <div className="px-5 py-10 text-center">
                <p className="text-sm text-[#9aa7b8]">ไม่พบโปรเจกต์ในสถานะที่เลือก</p>
                <button
                  type="button"
                  onClick={() => setProjectFilter('all')}
                  className="mt-3 text-xs font-medium text-[#7aa7d9] hover:text-[#90b9e5] cursor-pointer"
                >
                  แสดงโปรเจกต์ทั้งหมด
                </button>
              </div>
            ) : (
              <div className="divide-y divide-[rgba(148,163,184,0.10)]">
                {visibleProjects.map((project) => {
                  const fileCount = files.filter((f) => f.projectId === project.id).length;
                  return (
                    <button
                      key={project.id}
                      type="button"
                      onClick={() => onOpenWorkspace(project.id)}
                      className="w-full px-5 py-3.5 text-left hover:bg-[#131c2c] transition-colors flex flex-col sm:flex-row sm:items-center justify-between gap-2 cursor-pointer"
                    >
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-[#edf2f7] truncate">
                          {project.name}
                        </p>
                        <p className="text-xs text-[#6f7f94] mt-0.5 truncate">
                          {project.category} · {project.owner} · {fileCount} ไฟล์
                          {project.isDemoData ? ' · Demo Data' : ''}
                        </p>
                      </div>
                      <div className="flex items-center gap-4 text-xs shrink-0 tabular-nums">
                        <span className={getProjectStatusTone(project.status)}>
                          {getProjectStatusLabel(project.status)}
                        </span>
                        <span className="text-[#6f7f94] hidden sm:inline">
                          {formatThaiDate(project.updatedAt)}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          {/* Quick Actions */}
          <section aria-label="Quick Actions" className="space-y-3">
            <h2 className="text-[15px] font-semibold text-[#edf2f7]">Quick Actions</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {quickActions.map((action) => {
                const Icon = action.icon;
                return (
                  <button
                    key={action.id}
                    type="button"
                    onClick={action.onClick}
                    className="group text-left p-4 rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] hover:border-[#7aa7d9]/40 hover:bg-[#131c2c] transition-colors flex items-start gap-3.5 cursor-pointer"
                  >
                    <div className="w-9 h-9 rounded-lg bg-[#131c2c] border border-[rgba(148,163,184,0.14)] group-hover:border-[#7aa7d9]/30 flex items-center justify-center text-[#7aa7d9] shrink-0">
                      <Icon className="w-4 h-4" />
                    </div>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-[#edf2f7] truncate">
                        {action.label}
                      </p>
                      <p className="text-xs text-[#6f7f94] mt-0.5 leading-relaxed">
                        {action.desc}
                      </p>
                    </div>
                  </button>
                );
              })}
            </div>
          </section>
        </div>

        {/* Right Column: Storage Breakdown + Recent Activity */}
        <div className="lg:col-span-5 space-y-6">
          {/* Storage Breakdown */}
          <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] p-5 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-semibold text-[#edf2f7]">
                  สัดส่วนพื้นที่จัดเก็บข้อมูล
                </h2>
                <p className="text-xs text-[#6f7f94] mt-0.5">
                  คำนวณจากไฟล์ตัวอย่างในระบบ (Demo Quota)
                </p>
              </div>
              <span
                className="text-xs text-[#9aa7b8] tabular-nums shrink-0"
                style={{ fontFamily: 'var(--font-mono)' }}
              >
                {formatBytes(storageSummary.totalUsed)} / {formatBytes(storageSummary.quota)}
              </span>
            </div>

            <div className="space-y-3 pt-1">
              {storageSummary.byCategory.map((item) => {
                const share =
                  storageSummary.totalUsed > 0
                    ? (item.bytes / storageSummary.totalUsed) * 100
                    : 0;
                return (
                  <div key={item.category} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="text-[#cbd5e1]">
                        {item.label} <span className="text-[#6f7f94]">· {item.count} รายการ</span>
                      </span>
                      <span
                        className="text-[#9aa7b8] tabular-nums"
                        style={{ fontFamily: 'var(--font-mono)' }}
                      >
                        {formatBytes(item.bytes)}
                      </span>
                    </div>
                    <div className="h-1.5 rounded-full bg-[#1a2538] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[#7aa7d9]/80"
                        style={{ width: `${Math.max(item.bytes > 0 ? share : 0, item.bytes > 0 ? 2 : 0)}%` }}
                      />
                    </div>
                  </div>
                );
              })}

              <div className="pt-2 border-t border-[rgba(148,163,184,0.10)] flex items-center justify-between text-xs">
                <span className="text-[#8796a9]">ไฟล์ใน Workspace รวม</span>
                <span
                  className="text-[#cbd5e1] tabular-nums"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  {formatBytes(storageSummary.filesBytes)}
                </span>
              </div>
            </div>
          </section>

          {/* Recent Activity */}
          <section className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
            <div className="px-5 py-4 border-b border-[rgba(148,163,184,0.12)] flex items-center justify-between gap-3">
              <div>
                <h2 className="text-[15px] font-semibold text-[#edf2f7]">กิจกรรมล่าสุด</h2>
                <p className="text-xs text-[#6f7f94] mt-0.5">ประวัติการแก้ไขในโปรเจกต์และทรัพยากร</p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('activity')}
                className="inline-flex items-center gap-1.5 text-xs font-medium text-[#7aa7d9] hover:text-[#90b9e5] transition-colors cursor-pointer whitespace-nowrap"
              >
                <span>ดูทั้งหมด</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {recentActivities.length === 0 ? (
              <div className="px-5 py-10 text-center text-sm text-[#8796a9]">
                ยังไม่มีกิจกรรมที่บันทึกไว้
              </div>
            ) : (
              <div className="divide-y divide-[rgba(148,163,184,0.10)]">
                {recentActivities.map((entry) => (
                  <div key={entry.id} className="px-5 py-3.5">
                    <div className="flex items-start justify-between gap-3">
                      <p className="text-sm font-medium text-[#edf2f7] leading-snug">
                        {entry.title}
                      </p>
                      <span className="text-[11px] text-[#6f7f94] whitespace-nowrap shrink-0 tabular-nums">
                        {getActivityCategoryLabel(entry.category)}
                      </span>
                    </div>
                    <p className="text-xs text-[#8796a9] mt-1 leading-relaxed">
                      {entry.detail}
                    </p>
                    <p className="text-[11px] text-[#6f7f94] mt-1 tabular-nums">
                      {formatThaiDateTime(entry.timestamp)}
                      {entry.isDemoData ? ' · Demo Data' : ''}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
