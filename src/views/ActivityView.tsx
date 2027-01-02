import { useMemo, useState } from 'react';
import { ChevronDown, Download, Filter, Search, X } from 'lucide-react';
import type { ActivityCategory, ActivityEntry, Project } from '../types/zyrquen';
import {
  formatThaiDateTime,
  getActivityCategoryLabel,
  triggerFileDownload,
} from '../utils/formatters';
import {
  DateRangeFilter,
  EMPTY_DATE_RANGE,
  hasDateRange,
  isWithinDateRange,
  type DateRangeValue,
} from '../components/common/DateRangeFilter';

interface ActivityViewProps {
  activities: ActivityEntry[];
  projects: Project[];
  onNotify: (message: string) => void;
}

const CATEGORY_OPTIONS: ReadonlyArray<{ value: 'all' | ActivityCategory; label: string }> = [
  { value: 'all', label: 'ทุกหมวดหมู่' },
  { value: 'project', label: 'โปรเจกต์' },
  { value: 'file', label: 'ไฟล์' },
  { value: 'resource', label: 'ทรัพยากร' },
  { value: 'tool', label: 'เครื่องมือ' },
  { value: 'settings', label: 'การตั้งค่า' },
];

export function ActivityView({ activities, projects, onNotify }: ActivityViewProps) {
  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'all' | ActivityCategory>('all');
  const [dateRange, setDateRange] = useState<DateRangeValue>(EMPTY_DATE_RANGE);

  const projectNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const p of projects) map.set(p.id, p.name);
    return map;
  }, [projects]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return activities.filter((entry) => {
      if (categoryFilter !== 'all' && entry.category !== categoryFilter) return false;
      if (!isWithinDateRange(entry.timestamp, dateRange)) return false;
      if (!q) return true;
      const projectName = entry.projectId ? projectNameById.get(entry.projectId) ?? '' : '';
      const categoryLabel = getActivityCategoryLabel(entry.category);
      return (
        entry.title.toLowerCase().includes(q) ||
        entry.detail.toLowerCase().includes(q) ||
        projectName.toLowerCase().includes(q) ||
        categoryLabel.toLowerCase().includes(q)
      );
    });
  }, [activities, query, categoryFilter, dateRange, projectNameById]);

  const hasActiveFilters =
    query.trim().length > 0 || categoryFilter !== 'all' || hasDateRange(dateRange);

  const handleExportCsv = () => {
    const escapeCell = (val: string) => `"${val.replace(/"/g, '""')}"`;
    const rows = [
      ['เวลา', 'หมวดหมู่', 'หัวข้อ', 'รายละเอียด', 'ประเภทข้อมูล'].join(','),
      ...filtered.map((entry) =>
        [
          escapeCell(formatThaiDateTime(entry.timestamp)),
          escapeCell(getActivityCategoryLabel(entry.category)),
          escapeCell(entry.title),
          escapeCell(entry.detail),
          escapeCell(entry.isDemoData ? 'Legacy' : 'Session Action'),
        ].join(',')
      ),
    ];
    triggerFileDownload(
      'zyrquen-activity-log.csv',
      rows.join('\n'),
      'text/csv;charset=utf-8'
    );
    onNotify(`ส่งออกบันทึกกิจกรรม ${filtered.length} รายการเป็น CSV แล้ว`);
  };

  return (
    <div className="max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-[rgba(148,163,184,0.12)]">
        <div>
          <h1
            className="text-2xl font-semibold text-[#edf2f7]"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            กิจกรรมและผลลัพธ์
          </h1>
          <p className="text-sm text-[#8796a9] mt-1 tabular-nums">
            {hasActiveFilters
              ? `แสดง ${filtered.length} จาก ${activities.length} รายการ`
              : `ประวัติการทำงานและผลลัพธ์ที่บันทึกไว้ · ${activities.length} รายการ`}
          </p>
        </div>

        <button
          type="button"
          onClick={handleExportCsv}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.18)] hover:border-[#7aa7d9]/40 text-xs sm:text-sm font-medium text-[#edf2f7] transition-colors cursor-pointer whitespace-nowrap self-start sm:self-auto"
        >
          <Download className="w-4 h-4 text-[#7aa7d9]" />
          <span>ส่งออก CSV</span>
        </button>
      </div>

      <div className="flex flex-col sm:flex-row sm:items-center gap-3">
        <div className="relative flex-1 max-w-md">
          <Search
            className="w-4 h-4 text-[#6f7f94] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            aria-hidden="true"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="ค้นหากิจกรรม รายละเอียด หรือชื่อโปรเจกต์"
            aria-label="ค้นหากิจกรรม"
            className="w-full h-10 pl-9 pr-9 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-sm text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none transition-colors"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="ล้างคำค้นหา"
              className="w-7 h-7 rounded-md flex items-center justify-center text-[#6f7f94] hover:text-[#edf2f7] hover:bg-[#1a2438] absolute right-1.5 top-1/2 -translate-y-1/2 transition-colors cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <div className="flex items-center gap-2.5 sm:ml-auto">
          <div className="relative min-w-[180px] flex-1 sm:flex-none">
            <Filter
              className="w-4 h-4 text-[#6f7f94] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value as 'all' | ActivityCategory)}
              aria-label="กรองตามหมวดหมู่"
              className="w-full h-10 pl-9 pr-9 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] hover:border-[rgba(148,163,184,0.28)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none appearance-none transition-colors cursor-pointer"
            >
              {CATEGORY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value} className="bg-[#0e1522] text-[#edf2f7]">
                  {opt.label}
                </option>
              ))}
            </select>
            <ChevronDown
              className="w-4 h-4 text-[#6f7f94] absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
          </div>

          {hasActiveFilters && (
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setCategoryFilter('all');
                setDateRange(EMPTY_DATE_RANGE);
              }}
              className="h-10 px-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] hover:border-[#7aa7d9]/40 text-xs font-medium text-[#9aa7b8] hover:text-[#edf2f7] transition-colors whitespace-nowrap cursor-pointer"
            >
              ล้างตัวกรอง
            </button>
          )}
        </div>
      </div>

      <DateRangeFilter value={dateRange} onChange={setDateRange} label="ช่วงวันที่บันทึก" />

      <div className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
        {filtered.length === 0 ? (
          <div className="px-6 py-14 text-center space-y-3">
            <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-[#131c2c] border border-[rgba(148,163,184,0.16)] text-[#8f9bc2]">
              {activities.length === 0 ? <Filter className="h-5 w-5" /> : <Search className="h-5 w-5" />}
            </div>
            <div className="space-y-1">
              <p className="text-sm font-medium text-[#e2e8ff]">
                {activities.length === 0 ? 'ยังไม่มีบันทึกกิจกรรม' : 'ไม่พบรายการกิจกรรมที่ตรงกับเงื่อนไข'}
              </p>
              <p className="text-xs text-[#8f9bc2]">
                {activities.length === 0
                  ? 'เมื่อมีการสร้างโปรเจกต์ แก้ไขไฟล์ หรืออัปโหลดทรัพยากร รายการจะแสดงที่นี่'
                  : 'ลองปรับคำค้นหา หมวดหมู่ หรือขยายช่วงวันที่ย้อนหลัง'}
              </p>
            </div>
            {activities.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setQuery('');
                  setCategoryFilter('all');
                  setDateRange(EMPTY_DATE_RANGE);
                }}
                className="px-3.5 py-2 rounded-lg text-xs font-medium text-[#7aa7d9] hover:text-[#90b9e5] bg-[#131c2c] cursor-pointer"
              >
                ล้างตัวกรอง
              </button>
            )}
          </div>
        ) : (
          <div className="divide-y divide-[rgba(148,163,184,0.10)]">
            {filtered.map((entry) => {
              const linkedProject = entry.projectId
                ? projects.find((p) => p.id === entry.projectId)
                : null;
              return (
                <div
                  key={entry.id}
                  className="px-5 py-4 flex flex-col sm:flex-row sm:items-start justify-between gap-3"
                >
                  <div className="min-w-0 space-y-1">
                    <p className="text-sm font-medium text-[#edf2f7]">{entry.title}</p>
                    <p className="text-xs text-[#9aa7b8] leading-relaxed">{entry.detail}</p>
                    <p className="text-[11px] text-[#6f7f94]">
                      {getActivityCategoryLabel(entry.category)}
                      {linkedProject ? ` · ${linkedProject.name}` : ''}
                      {' · การกระทำในเบราว์เซอร์นี้'}
                    </p>
                  </div>
                  <span className="text-xs text-[#6f7f94] whitespace-nowrap shrink-0 tabular-nums">
                    {formatThaiDateTime(entry.timestamp)}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
