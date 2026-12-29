import { useEffect, useMemo, useState } from 'react';
import {
  Activity,
  ArrowRight,
  Bot,
  CheckCircle2,
  CircleAlert,
  Clock3,
  Code2,
  FolderKanban,
  FolderOpen,
  HardDrive,
  LayoutPanelLeft,
  Plus,
  ShieldCheck,
  TerminalSquare,
  Wrench,
  XCircle,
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
}: HomeDashboardProps) {
  const [backendStatus, setBackendStatus] = useState<WorkspaceStatus | null>(null);
  const [backendStatusLoading, setBackendStatusLoading] = useState(true);
  const [backendStatusError, setBackendStatusError] = useState(false);

  // Connectivity is always based on the live backend response, never local UI state.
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
        if (!cancelled) {
          setBackendStatusError(true);
          setBackendStatus(null);
        }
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

  const projectStats = useMemo(() => ({
    total: projects.length,
    active: projects.filter((project) => project.status === 'active').length,
    draft: projects.filter((project) => project.status === 'draft').length,
    completed: projects.filter((project) => project.status === 'completed').length,
  }), [projects]);

  const recentProjects = useMemo(
    () => [...projects].sort((a, b) =>
      new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime()
    ).slice(0, 4),
    [projects]
  );
  const recentActivities = useMemo(() => activities.slice(0, 4), [activities]);
  const totalStorage = files.reduce((sum, file) => sum + file.sizeBytes, 0)
    + resources.reduce((sum, item) => sum + item.sizeBytes, 0);

  const statusLabel = backendStatusLoading
    ? 'กำลังตรวจสอบการเชื่อมต่อ'
    : backendStatusError
      ? 'ติดต่อ Backend ไม่สำเร็จ'
      : backendStatus?.ok
        ? 'Backend ตอบกลับปกติ'
        : 'Backend รายงานข้อจำกัด';
  const statusTone = backendStatusLoading
    ? 'border-amber-400/25 bg-amber-400/10 text-amber-200'
    : backendStatusError
      ? 'border-rose-400/25 bg-rose-400/10 text-rose-200'
      : backendStatus?.ok
        ? 'border-emerald-400/25 bg-emerald-400/10 text-emerald-200'
        : 'border-amber-400/25 bg-amber-400/10 text-amber-200';

  const launchItems: {
    title: string;
    detail: string;
    icon: typeof LayoutPanelLeft;
    tone: string;
    action: () => void;
  }[] = [
    {
      title: 'เปิด Workspace',
      detail: 'จัดการไฟล์และพื้นที่ทำงานของโปรเจกต์',
      icon: FolderOpen,
      tone: 'from-violet-600/25 to-indigo-600/10 border-violet-400/25 text-violet-200',
      action: () => onOpenWorkspace(recentProjects[0]?.id),
    },
    {
      title: 'เปิด Terminal',
      detail: 'ใช้เทอร์มินัลและตรวจสอบคำสั่ง',
      icon: TerminalSquare,
      tone: 'from-emerald-600/25 to-teal-600/10 border-emerald-400/25 text-emerald-200',
      action: () => onNavigate('terminal'),
    },
    {
      title: 'Agent Workflow',
      detail: 'จัดการขั้นตอนงานและการทำงานร่วมกับเครื่องมือ',
      icon: Bot,
      tone: 'from-sky-600/25 to-blue-600/10 border-sky-400/25 text-sky-200',
      action: () => onNavigate('agent'),
    },
    {
      title: 'Repository',
      detail: 'ดูโปรเจกต์และไฟล์ที่จัดการอยู่',
      icon: Code2,
      tone: 'from-amber-600/25 to-orange-600/10 border-amber-400/25 text-amber-200',
      action: () => onNavigate('projects'),
    },
  ];

  return (
    <div className="mx-auto w-full max-w-[1600px] space-y-6 px-4 py-5 sm:px-6 lg:px-8 lg:py-7">
      <section className="relative isolate overflow-hidden rounded-2xl border border-violet-400/20 bg-[#0c1024] px-6 py-8 sm:px-9 sm:py-10">
        <div className="pointer-events-none absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_78%_48%,rgba(91,45,210,0.36),transparent_42%),radial-gradient(ellipse_at_18%_110%,rgba(0,170,255,0.17),transparent_48%)]" />
        <div className="pointer-events-none absolute -right-12 -top-24 -z-10 h-72 w-72 rounded-full border border-cyan-300/20 shadow-[0_0_90px_rgba(59,130,246,0.18)]" />
        <div className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-cyan-200/80">
            ZYRQUEN · Agent Platform
          </p>
          <h1 className="mt-3 text-3xl font-bold tracking-tight text-white sm:text-5xl">
            ทำงานได้จริง <span className="bg-gradient-to-r from-violet-300 to-cyan-300 bg-clip-text text-transparent">ปลอดภัย โปร่งใส</span>
          </h1>
          <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-300 sm:text-base">
            ศูนย์กลางสำหรับโปรเจกต์ พื้นที่ทำงาน เทอร์มินัล และเวิร์กโฟลว์ Agent
            พร้อมแสดงสถานะจากระบบที่ตรวจสอบได้
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => onOpenWorkspace(recentProjects[0]?.id)}
              className="inline-flex items-center gap-2 rounded-lg bg-violet-600 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-violet-950/30 transition hover:bg-violet-500"
            >
              <LayoutPanelLeft className="h-4 w-4" /> เข้าสู่ Workspace
            </button>
            <button
              type="button"
              onClick={onCreateProject}
              className="inline-flex items-center gap-2 rounded-lg border border-white/15 bg-white/5 px-4 py-2.5 text-sm font-medium text-slate-100 transition hover:bg-white/10"
            >
              <Plus className="h-4 w-4" /> สร้างโปรเจกต์
            </button>
          </div>
        </div>
        <div className="mt-8 flex flex-wrap items-center gap-2 text-xs text-slate-400">
          <ShieldCheck className="h-4 w-4 text-cyan-300" />
          <span>การทำงานที่ต้องได้รับอนุมัติยังคงผ่าน ApprovalGate</span>
        </div>
      </section>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="space-y-3">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-slate-100">เริ่มใช้งานด่วน</h2>
              <p className="mt-1 text-xs text-slate-500">ทางลัดไปยังงานหลักของแพลตฟอร์ม</p>
            </div>
            <span className="hidden rounded-full border border-white/10 px-3 py-1 text-[11px] text-slate-400 sm:inline-flex">
              WORKSPACE · EXECUTION · TOOLS
            </span>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {launchItems.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.title}
                  type="button"
                  onClick={item.action}
                  className={`group flex min-h-28 items-center gap-4 rounded-xl border bg-gradient-to-br p-4 text-left transition hover:-translate-y-0.5 hover:border-white/25 hover:brightness-110 ${item.tone}`}
                >
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-black/20">
                    <Icon className="h-6 w-6" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-white">{item.title}</span>
                    <span className="mt-1 block text-xs leading-5 text-slate-300">{item.detail}</span>
                  </span>
                  <ArrowRight className="h-4 w-4 shrink-0 opacity-60 transition group-hover:translate-x-1" />
                </button>
              );
            })}
          </div>
        </section>

        <section className="rounded-xl border border-white/10 bg-[#101827] p-5">
          <div className="flex items-center gap-2">
            {backendStatusError
              ? <XCircle className="h-5 w-5 text-rose-400" />
              : backendStatus?.ok
                ? <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                : <CircleAlert className="h-5 w-5 text-amber-300" />}
            <h2 className="text-base font-semibold text-slate-100">สถานะการเชื่อมต่อ</h2>
          </div>
          <div className={`mt-4 rounded-lg border px-3 py-3 text-sm font-medium ${statusTone}`}>
            {statusLabel}
          </div>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between gap-3">
              <dt className="text-slate-400">แหล่งข้อมูล</dt>
              <dd className="text-right text-slate-200">
                {backendStatus?.dataSource === 'postgresql' ? 'PostgreSQL' : backendStatus?.dataSource ?? 'ยังไม่ยืนยัน'}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-slate-400">สถานะเซิร์ฟเวอร์</dt>
              <dd className="text-right text-slate-200">{backendStatus?.state ?? 'ไม่ทราบ'}</dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-slate-400">เงื่อนไขที่ค้าง</dt>
              <dd className="text-right text-slate-200">{backendStatus?.blockers?.length ?? 'ไม่ทราบ'}</dd>
            </div>
          </dl>
          <p className="mt-4 border-t border-white/10 pt-3 text-[11px] leading-5 text-slate-500">
            สถานะนี้อ่านจาก Backend โดยตรง ไม่ใช้ข้อมูลจำลองหรือสถานะจากเบราว์เซอร์
          </p>
        </section>
      </div>

      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {[
          { label: 'โปรเจกต์ทั้งหมด', value: projectStats.total, note: `กำลังทำ ${projectStats.active} · แบบร่าง ${projectStats.draft}`, icon: FolderKanban, action: () => onNavigate('projects') },
          { label: 'ไฟล์ใน Workspace', value: files.length, note: 'ไฟล์ที่จัดเก็บในโปรเจกต์', icon: HardDrive, action: () => onNavigate('workspace') },
          { label: 'พื้นที่ข้อมูลที่ใช้', value: formatBytes(totalStorage), note: `${resources.length} รายการในคลังข้อมูล`, icon: HardDrive, action: () => onNavigate('resources') },
          { label: 'กิจกรรมที่บันทึก', value: activities.length, note: `${projectStats.completed} โปรเจกต์เสร็จสิ้น`, icon: Activity, action: () => onNavigate('activity') },
        ].map((metric) => {
          const Icon = metric.icon;
          return (
            <button
              key={metric.label}
              type="button"
              onClick={metric.action}
              className="rounded-xl border border-white/10 bg-[#101827] p-4 text-left transition hover:border-violet-400/30 hover:bg-[#131f32]"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs text-slate-400">{metric.label}</span>
                <Icon className="h-4 w-4 text-violet-300" />
              </div>
              <p className="mt-3 text-2xl font-semibold tracking-tight text-white">{metric.value}</p>
              <p className="mt-1 text-[11px] text-slate-500">{metric.note}</p>
            </button>
          );
        })}
      </section>

      <div className="grid gap-4 xl:grid-cols-2">
        <section className="overflow-hidden rounded-xl border border-white/10 bg-[#101827]">
          <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">โปรเจกต์ล่าสุด</h2>
              <p className="mt-1 text-xs text-slate-500">เลือกโปรเจกต์เพื่อเปิดใน Workspace</p>
            </div>
            <button type="button" onClick={() => onNavigate('projects')} className="inline-flex items-center gap-1 text-xs text-violet-300 hover:text-violet-200">
              ดูทั้งหมด <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
          {recentProjects.length === 0 ? (
            <div className="px-5 py-9 text-center">
              <FolderKanban className="mx-auto h-7 w-7 text-slate-600" />
              <p className="mt-2 text-sm text-slate-300">ยังไม่มีโปรเจกต์</p>
              <button type="button" onClick={onCreateProject} className="mt-3 text-xs font-medium text-violet-300 hover:text-violet-200">สร้างโปรเจกต์แรก</button>
            </div>
          ) : (
            <div className="divide-y divide-white/5">
              {recentProjects.map((project) => (
                <button key={project.id} type="button" onClick={() => onOpenWorkspace(project.id)} className="flex w-full items-center justify-between gap-3 px-5 py-3.5 text-left transition hover:bg-white/[0.03]">
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium text-slate-100">{project.name}</span>
                    <span className="mt-1 block truncate text-xs text-slate-500">{project.category} · อัปเดต {formatThaiDate(project.updatedAt)}</span>
                  </span>
                  <span className={`shrink-0 text-xs ${getProjectStatusTone(project.status)}`}>{getProjectStatusLabel(project.status)}</span>
                </button>
              ))}
            </div>
          )}
        </section>

        <section className="overflow-hidden rounded-xl border border-white/10 bg-[#101827]">
          <div className="flex items-center justify-between border-b border-white/10 px-5 py-4">
            <div>
              <h2 className="text-sm font-semibold text-slate-100">กิจกรรมล่าสุด</h2>
              <p className="mt-1 text-xs text-slate-500">รายการที่บันทึกไว้ในระบบ</p>
            </div>
            <button type="button" onClick={() => onNavigate('activity')} className="inline-flex items-center gap-1 text-xs text-violet-300 hover:text-violet-200">
              ดูทั้งหมด <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </div>
          {recentActivities.length === 0 ? (
            <div className="px-5 py-9 text-center text-sm text-slate-500">ยังไม่มีกิจกรรมที่บันทึกไว้</div>
          ) : (
            <div className="divide-y divide-white/5">
              {recentActivities.map((entry) => (
                <div key={entry.id} className="px-5 py-3.5">
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-sm font-medium text-slate-100">{entry.title}</p>
                    <span className="shrink-0 text-[10px] text-slate-500">{getActivityCategoryLabel(entry.category)}</span>
                  </div>
                  <p className="mt-1 text-xs leading-5 text-slate-400">{entry.detail}</p>
                  <p className="mt-1 inline-flex items-center gap-1 text-[10px] text-slate-600"><Clock3 className="h-3 w-3" />{formatThaiDateTime(entry.timestamp)}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
