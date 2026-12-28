import { useMemo, useState } from 'react';
import { Download, Search } from 'lucide-react';
import type { ActivityCategory, ActivityEntry, Project } from '../types/zyrquen';
import {
  formatThaiDateTime,
  getActivityCategoryLabel,
  triggerFileDownload,
} from '../utils/formatters';

interface ActivityViewProps {
  activities: ActivityEntry[];
  projects: Project[];
  onNotify: (message: string) => void;
}

export function ActivityView({ activities, projects, onNotify }: ActivityViewProps) {
  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'all' | ActivityCategory>('all');

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return activities.filter((entry) => {
      if (categoryFilter !== 'all' && entry.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        entry.title.toLowerCase().includes(q) ||
        entry.detail.toLowerCase().includes(q)
      );
    });
  }, [activities, query, categoryFilter]);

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
          escapeCell(entry.isDemoData ? 'Demo Data' : 'Session Action'),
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
            Activity & Results
          </h1>
          <p className="text-sm text-[#8796a9] mt-1 tabular-nums">
            รวมประวัติกิจกรรมและการบันทึกผลลัพธ์ · ทั้งหมด {activities.length} รายการ (รายการที่ระบุ Demo Data เป็นข้อมูลตัวอย่าง)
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
            placeholder="ค้นหากิจกรรมหรือรายละเอียด"
            aria-label="ค้นหากิจกรรม"
            className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-sm text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none"
          />
        </div>

        <div className="flex items-center gap-1 p-1 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-x-auto max-w-full">
          {(
            [
              { key: 'all', label: 'ทั้งหมด' },
              { key: 'project', label: 'โปรเจกต์' },
              { key: 'file', label: 'ไฟล์' },
              { key: 'resource', label: 'ทรัพยากร' },
              { key: 'tool', label: 'เครื่องมือ' },
              { key: 'settings', label: 'การตั้งค่า' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setCategoryFilter(tab.key)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium whitespace-nowrap shrink-0 cursor-pointer ${
                categoryFilter === tab.key
                  ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                  : 'text-[#8796a9] hover:text-[#edf2f7]'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      <div className="rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
        {filtered.length === 0 ? (
          <div className="px-6 py-12 text-center space-y-2">
            <p className="text-sm text-[#9aa7b8]">ไม่พบรายการกิจกรรมที่ตรงกับเงื่อนไข</p>
            <button
              type="button"
              onClick={() => {
                setQuery('');
                setCategoryFilter('all');
              }}
              className="text-xs font-medium text-[#7aa7d9] hover:text-[#90b9e5] cursor-pointer"
            >
              ล้างตัวกรอง
            </button>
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
                      {entry.isDemoData ? ' · Demo Data' : ' · การกระทำในเบราว์เซอร์นี้'}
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
