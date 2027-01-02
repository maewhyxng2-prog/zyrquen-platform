import { useMemo, useState } from 'react';
import {
  Copy,
  FolderOpen,
  Pencil,
  Plus,
  Search,
  Trash2,
} from 'lucide-react';
import type { Project, ProjectStatus, WorkspaceFile } from '../types/zyrquen';
import {
  formatThaiDate,
  getProjectStatusLabel,
  getProjectStatusTone,
} from '../utils/formatters';
import {
  DateRangeFilter,
  EMPTY_DATE_RANGE,
  hasDateRange,
  isWithinDateRange,
  type DateRangeValue,
} from '../components/common/DateRangeFilter';

interface ProjectsViewProps {
  projects: Project[];
  files: WorkspaceFile[];
  onCreateProject: () => void;
  onEditProject: (project: Project) => void;
  onDuplicateProject: (project: Project) => void;
  onRequestDeleteProject: (project: Project) => void;
  onOpenWorkspace: (projectId: string) => void;
}

export function ProjectsView({
  projects,
  files,
  onCreateProject,
  onEditProject,
  onDuplicateProject,
  onRequestDeleteProject,
  onOpenWorkspace,
}: ProjectsViewProps) {
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | ProjectStatus>('all');
  const [sortBy, setSortBy] = useState<'updated' | 'name'>('updated');
  const [dateRange, setDateRange] = useState<DateRangeValue>(EMPTY_DATE_RANGE);

  const filteredProjects = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = projects.filter((project) => {
      if (statusFilter !== 'all' && project.status !== statusFilter) return false;
      if (!isWithinDateRange(project.updatedAt, dateRange)) return false;
      if (!q) return true;
      return (
        project.name.toLowerCase().includes(q) ||
        project.description.toLowerCase().includes(q) ||
        project.category.toLowerCase().includes(q) ||
        project.owner.toLowerCase().includes(q)
      );
    });
    return [...list].sort((a, b) => {
      if (sortBy === 'name') return a.name.localeCompare(b.name, 'th');
      return new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime();
    });
  }, [projects, query, statusFilter, dateRange, sortBy]);

  const hasActiveFilters =
    query.trim().length > 0 || statusFilter !== 'all' || hasDateRange(dateRange);

  return (
    <div className="max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-[rgba(148,163,184,0.12)]">
        <div>
          <h1
            className="text-2xl font-semibold text-[#edf2f7]"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            โปรเจกต์ทั้งหมด
          </h1>
          <p className="text-sm text-[#8796a9] mt-1 tabular-nums">
            {hasActiveFilters
              ? `แสดง ${filteredProjects.length} จาก ${projects.length} โปรเจกต์`
              : `จัดการและติดตามโปรเจกต์ทั้งหมด · ${projects.length} โปรเจกต์`}
          </p>
        </div>

        <button
          type="button"
          onClick={onCreateProject}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>สร้างโปรเจกต์ใหม่</span>
        </button>
      </div>

      {/* Controls Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search
            className="w-4 h-4 text-[#6f7f94] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="ค้นหาชื่อโปรเจกต์ หมวดหมู่ หรือผู้รับผิดชอบ"
            aria-label="ค้นหาโปรเจกต์"
            className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-sm text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none transition-colors"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 p-1 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-x-auto max-w-full">
            {(
              [
                { key: 'all', label: 'ทั้งหมด' },
                { key: 'active', label: 'กำลังดำเนินการ' },
                { key: 'draft', label: 'แบบร่าง' },
                { key: 'paused', label: 'พักชั่วคราว' },
                { key: 'completed', label: 'เสร็จสิ้น' },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setStatusFilter(tab.key)}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                  statusFilter === tab.key
                    ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                    : 'text-[#8796a9] hover:text-[#edf2f7]'
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as 'updated' | 'name')}
            aria-label="เรียงลำดับโปรเจกต์"
            className="h-10 px-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-xs font-medium text-[#cbd5e1] focus:border-[#7aa7d9] focus:outline-none"
          >
            <option value="updated">อัปเดตล่าสุด</option>
            <option value="name">เรียงตามชื่อ ก–ฮ</option>
          </select>
        </div>
      </div>

      <DateRangeFilter value={dateRange} onChange={setDateRange} label="ช่วงวันที่อัปเดต" />

      {/* Project Table / Cards */}
      {filteredProjects.length === 0 ? (
        <div className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] px-6 py-14 text-center space-y-3">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-[#131c2c] border border-[rgba(148,163,184,0.16)] text-[#8f9bc2]">
            {projects.length === 0 ? <FolderOpen className="h-5 w-5" /> : <Search className="h-5 w-5" />}
          </div>
          <div className="space-y-1">
            <p className="text-sm font-medium text-[#e2e8ff]">
              {projects.length === 0 ? 'ยังไม่มีโปรเจกต์ในพื้นที่ทำงาน' : 'ไม่พบโปรเจกต์ที่ตรงกับเงื่อนไขการค้นหา'}
            </p>
            <p className="text-xs text-[#8f9bc2]">
              {projects.length === 0
                ? 'เริ่มต้นสร้างโปรเจกต์แรกเพื่อจัดระเบียบไฟล์ เวิร์กโฟลว์ และทรัพยากรของคุณ'
                : 'ลองเปลี่ยนคำค้นหา ล้างตัวกรองสถานะ หรือสร้างโปรเจกต์ใหม่'}
            </p>
          </div>
          <div className="flex items-center justify-center gap-3 pt-1">
            {projects.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setQuery('');
                  setStatusFilter('all');
                  setDateRange(EMPTY_DATE_RANGE);
                }}
                className="px-3.5 py-2 rounded-lg text-xs font-medium text-[#9aa7b8] hover:text-[#edf2f7] bg-[#131c2c] cursor-pointer"
              >
                ล้างตัวกรอง
              </button>
            )}
            <button
              type="button"
              onClick={onCreateProject}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold text-[#07101c] bg-[#7aa7d9] hover:bg-[#90b9e5] cursor-pointer"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>สร้างโปรเจกต์ใหม่</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[680px]">
            <thead>
              <tr className="border-b border-[rgba(148,163,184,0.12)] text-xs font-medium text-[#6f7f94]">
                <th className="py-3 px-5">ชื่อโปรเจกต์</th>
                <th className="py-3 px-4">หมวดหมู่</th>
                <th className="py-3 px-4">สถานะ</th>
                <th className="py-3 px-4 text-right">ไฟล์</th>
                <th className="py-3 px-4 text-right">อัปเดตล่าสุด</th>
                <th className="py-3 px-5 text-right">การจัดการ</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[rgba(148,163,184,0.10)] text-sm">
              {filteredProjects.map((project) => {
                const fileCount = files.filter((f) => f.projectId === project.id).length;
                return (
                  <tr
                    key={project.id}
                    className="hover:bg-[#131c2c]/80 transition-colors"
                  >
                    <td className="py-3.5 px-5 max-w-[340px]">
                      <button
                        type="button"
                        onClick={() => onOpenWorkspace(project.id)}
                        className="text-left group cursor-pointer block w-full"
                      >
                        <p className="font-medium text-[#edf2f7] group-hover:text-[#7aa7d9] transition-colors truncate">
                          {project.name}
                        </p>
                        <p className="text-xs text-[#6f7f94] mt-0.5 truncate">
                          {project.description}
                        </p>
                        <p className="text-[11px] text-[#5c6b7e] mt-0.5">
                          ผู้รับผิดชอบ: {project.owner}
                        </p>
                      </button>
                    </td>
                    <td className="py-3.5 px-4 text-xs text-[#9aa7b8] whitespace-nowrap">
                      {project.category}
                    </td>
                    <td className={`py-3.5 px-4 text-xs font-medium whitespace-nowrap ${getProjectStatusTone(project.status)}`}>
                      {getProjectStatusLabel(project.status)}
                    </td>
                    <td
                      className="py-3.5 px-4 text-right text-xs text-[#cbd5e1] tabular-nums whitespace-nowrap"
                      style={{ fontFamily: 'var(--font-mono)' }}
                    >
                      {fileCount}
                    </td>
                    <td className="py-3.5 px-4 text-right text-xs text-[#8796a9] tabular-nums whitespace-nowrap">
                      {formatThaiDate(project.updatedAt)}
                    </td>
                    <td className="py-3.5 px-5">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          type="button"
                          onClick={() => onOpenWorkspace(project.id)}
                          title="เปิดใน Workspace"
                          aria-label={`เปิด ${project.name} ใน Workspace`}
                          className="w-8 h-8 rounded-md flex items-center justify-center text-[#7aa7d9] hover:bg-[#7aa7d9]/14 transition-colors cursor-pointer"
                        >
                          <FolderOpen className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onEditProject(project)}
                          title="แก้ไขรายละเอียด"
                          aria-label={`แก้ไข ${project.name}`}
                          className="w-8 h-8 rounded-md flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#1a2538] transition-colors cursor-pointer"
                        >
                          <Pencil className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onDuplicateProject(project)}
                          title="สร้างสำเนา"
                          aria-label={`สร้างสำเนา ${project.name}`}
                          className="w-8 h-8 rounded-md flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#1a2538] transition-colors cursor-pointer"
                        >
                          <Copy className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => onRequestDeleteProject(project)}
                          title="ลบโปรเจกต์"
                          aria-label={`ลบ ${project.name}`}
                          className="w-8 h-8 rounded-md flex items-center justify-center text-[#8796a9] hover:text-[#d97373] hover:bg-[#d97373]/12 transition-colors cursor-pointer"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
