import { useMemo, useRef, useState, type ChangeEvent } from 'react';
import {
  Download,
  FileText,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import type { Project, ResourceCategory, ResourceItem } from '../types/zyrquen';
import {
  formatBytes,
  formatThaiDate,
  getResourceCategoryLabel,
  triggerFileDownload,
} from '../utils/formatters';
import {
  DateRangeFilter,
  EMPTY_DATE_RANGE,
  hasDateRange,
  isWithinDateRange,
  type DateRangeValue,
} from '../components/common/DateRangeFilter';

interface ResourcesViewProps {
  resources: ResourceItem[];
  projects: Project[];
  onAddResource: (resource: Omit<ResourceItem, 'id' | 'addedAt' | 'isDemoData'>) => void;
  onAssignResourceProject: (resourceId: string, projectId: string | null) => void;
  onRequestDeleteResource: (resource: ResourceItem) => void;
  onNotify: (message: string) => void;
}

export function ResourcesView({
  resources,
  projects,
  onAddResource,
  onAssignResourceProject,
  onRequestDeleteResource,
  onNotify,
}: ResourcesViewProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState<'all' | ResourceCategory>('all');
  const [dateRange, setDateRange] = useState<DateRangeValue>(EMPTY_DATE_RANGE);
  const [selectedId, setSelectedId] = useState<string | null>(resources[0]?.id ?? null);

  const filteredResources = useMemo(() => {
    const q = query.trim().toLowerCase();
    return resources.filter((item) => {
      if (categoryFilter !== 'all' && item.category !== categoryFilter) return false;
      if (!isWithinDateRange(item.addedAt, dateRange)) return false;
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.format.toLowerCase().includes(q)
      );
    });
  }, [resources, query, categoryFilter, dateRange]);

  const hasActiveFilters =
    query.trim().length > 0 || categoryFilter !== 'all' || hasDateRange(dateRange);

  const selectedResource = useMemo(
    () => resources.find((item) => item.id === selectedId) ?? null,
    [resources, selectedId]
  );

  const totalSize = useMemo(
    () => resources.reduce((sum, item) => sum + item.sizeBytes, 0),
    [resources]
  );

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    const ext = file.name.split('.').pop()?.toUpperCase() || 'FILE';
    const inferredCategory: ResourceCategory =
      ext === 'CSV' || ext === 'XLSX' || ext === 'ZIP'
        ? 'dataset'
        : ext === 'JSON'
          ? 'reference'
          : ext === 'MD'
            ? 'template'
            : 'document';

    const finishImport = (preview: string) => {
      onAddResource({
        name: file.name,
        category: inferredCategory,
        format: ext,
        sizeBytes: file.size || 1024,
        description: 'ไฟล์ที่นำเข้าจากเครื่องนี้ (เก็บเฉพาะข้อมูลเมตาและตัวอย่างข้อความในเบราว์เซอร์)',
        projectId: projects[0]?.id ?? null,
        contentPreview: preview,
      });
    };

    const isReadableText =
      file.type.startsWith('text/') ||
      ['MD', 'CSV', 'JSON', 'TXT'].includes(ext);

    if (isReadableText && file.size <= 250 * 1024) {
      const reader = new FileReader();
      reader.onload = () => {
        const text = typeof reader.result === 'string' ? reader.result : '';
        finishImport(text.slice(0, 1800) || '(ไฟล์ข้อความว่าง)');
      };
      reader.onerror = () => {
        finishImport('ไม่สามารถอ่านตัวอย่างข้อความจากไฟล์นี้ได้');
      };
      reader.readAsText(file);
    } else {
      finishImport(
        `นำเข้าข้อมูลเมตาแล้ว: ${file.name} (${formatBytes(file.size)}) — โหมดเครื่องนี้ยังไม่อัปโหลดไฟล์ไปยังเซิร์ฟเวอร์`
      );
    }

    event.target.value = '';
  };

  const handleDownloadPreview = (item: ResourceItem) => {
    triggerFileDownload(
      `${item.name}.preview.txt`,
      `ชื่อไฟล์: ${item.name}\nหมวดหมู่: ${getResourceCategoryLabel(item.category)}\nรูปแบบ: ${item.format}\nขนาด: ${formatBytes(item.sizeBytes)}\n---\n${item.contentPreview}\n`,
      'text/plain;charset=utf-8'
    );
    onNotify(`ดาวน์โหลดข้อมูลสรุปของ ${item.name} แล้ว`);
  };

  return (
    <div className="max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 pb-5 border-b border-[rgba(148,163,184,0.12)]">
        <div>
          <h1
            className="text-2xl font-semibold text-[#edf2f7]"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            คลังข้อมูลและทรัพยากร
          </h1>
          <p className="text-sm text-[#8796a9] mt-1 tabular-nums">
            {hasActiveFilters
              ? `แสดง ${filteredResources.length} จาก ${resources.length} รายการ · ${formatBytes(totalSize)}`
              : `รายการข้อมูลในพื้นที่นี้ · ${resources.length} รายการ · ${formatBytes(totalSize)} · การนำเข้าไฟล์ยังจัดเก็บเฉพาะข้อมูลเมตาในเบราว์เซอร์`}
          </p>
        </div>

        <div>
          <input
            ref={fileInputRef}
            type="file"
            className="hidden"
            onChange={handleFileChange}
            accept=".csv,.json,.md,.txt,.pdf,.xlsx,.zip"
          />
          <button
            type="button"
            onClick={() => fileInputRef.current?.click()}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] text-sm font-semibold transition-colors cursor-pointer whitespace-nowrap"
          >
            <Upload className="w-4 h-4" />
            <span>นำเข้าไฟล์จากเครื่อง</span>
          </button>
        </div>
      </div>

      {/* Filters */}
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
            placeholder="ค้นหาชื่อไฟล์ คำอธิบาย หรือนามสกุลไฟล์"
            aria-label="ค้นหาทรัพยากร"
            className="w-full h-10 pl-9 pr-3 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] text-sm text-[#edf2f7] placeholder:text-[#6f7f94] focus:border-[#7aa7d9] focus:outline-none"
          />
        </div>

        <div className="flex items-center gap-1 p-1 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-x-auto max-w-full">
          {(
            [
              { key: 'all', label: 'ทั้งหมด' },
              { key: 'document', label: 'เอกสาร' },
              { key: 'dataset', label: 'ชุดข้อมูล' },
              { key: 'template', label: 'เทมเพลต' },
              { key: 'reference', label: 'ไฟล์อ้างอิง' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setCategoryFilter(tab.key)}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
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

      <DateRangeFilter value={dateRange} onChange={setDateRange} label="ช่วงวันที่นำเข้า" />

      {/* Main Split: List + Preview */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        <div className="lg:col-span-7 rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
          {filteredResources.length === 0 ? (
            <div className="px-6 py-14 text-center space-y-3">
              <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-[#131c2c] border border-[rgba(148,163,184,0.16)] text-[#8f9bc2]">
                {resources.length === 0 ? <Upload className="h-5 w-5" /> : <Search className="h-5 w-5" />}
              </div>
              <div className="space-y-1">
                <p className="text-sm font-medium text-[#e2e8ff]">
                  {resources.length === 0 ? 'ยังไม่มีไฟล์ในคลังทรัพยากร' : 'ไม่พบไฟล์ที่ตรงกับคำค้นหา'}
                </p>
                <p className="text-xs text-[#8f9bc2]">
                  {resources.length === 0
                    ? 'อัปโหลดเอกสาร สคริปต์ หรือไฟล์ข้อมูลเพื่อนำมาผูกกับโปรเจกต์ได้'
                    : 'ลองเปลี่ยนคำค้นหาหรือล้างตัวกรองหมวดหมู่'}
                </p>
              </div>
              <div className="flex items-center justify-center gap-3 pt-1">
                {resources.length > 0 ? (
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
                ) : (
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold text-[#07101c] bg-[#7aa7d9] hover:bg-[#90b9e5] cursor-pointer"
                  >
                    <Upload className="h-3.5 w-3.5" />
                    <span>นำเข้าไฟล์แรก</span>
                  </button>
                )}
              </div>
            </div>
          ) : (
            <div className="divide-y divide-[rgba(148,163,184,0.10)]">
              {filteredResources.map((item) => {
                const isSelected = selectedResource?.id === item.id;
                const linkedProject = projects.find((p) => p.id === item.projectId);
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedId(item.id)}
                    className={`w-full px-5 py-3.5 text-left transition-colors flex items-start justify-between gap-4 cursor-pointer ${
                      isSelected ? 'bg-[#7aa7d9]/10' : 'hover:bg-[#131c2c]'
                    }`}
                  >
                    <div className="flex items-start gap-3 min-w-0">
                      <FileText
                        className={`w-4 h-4 mt-0.5 shrink-0 ${
                          isSelected ? 'text-[#7aa7d9]' : 'text-[#6f7f94]'
                        }`}
                        aria-hidden="true"
                      />
                      <div className="min-w-0">
                        <p className="text-sm font-medium text-[#edf2f7] truncate">
                          {item.name}
                        </p>
                        <p className="text-xs text-[#6f7f94] mt-0.5 truncate">
                          {getResourceCategoryLabel(item.category)} · {item.format}
                          {linkedProject ? ` · ${linkedProject.name}` : ' · ยังไม่ผูกโปรเจกต์'}
                        </p>
                      </div>
                    </div>
                    <div className="text-right text-xs shrink-0 tabular-nums">
                      <p
                        className="text-[#cbd5e1]"
                        style={{ fontFamily: 'var(--font-mono)' }}
                      >
                        {formatBytes(item.sizeBytes)}
                      </p>
                      <p className="text-[#6f7f94] mt-0.5">{formatThaiDate(item.addedAt)}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Preview Panel */}
        <aside className="lg:col-span-5 rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-hidden">
          {!selectedResource ? (
            <div className="px-6 py-12 text-center text-sm text-[#8796a9]">
              เลือกไฟล์จากรายการด้านซ้ายเพื่อดูรายละเอียดและตัวอย่างเนื้อหา
            </div>
          ) : (
            <div className="p-5 space-y-5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs text-[#6f7f94]">
                    {getResourceCategoryLabel(selectedResource.category)} ·{' '}
                    {selectedResource.format}
                  </p>
                  <h2 className="text-base font-semibold text-[#edf2f7] mt-1 break-words">
                    {selectedResource.name}
                  </h2>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedId(null)}
                  className="w-8 h-8 rounded-md flex items-center justify-center text-[#8796a9] hover:text-[#edf2f7] hover:bg-[#131c2c] shrink-0 cursor-pointer"
                  aria-label="ปิดแผงตัวอย่าง"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              <p className="text-sm text-[#9aa7b8] leading-relaxed">
                {selectedResource.description}
              </p>

              <div className="space-y-2 pt-2 border-t border-[rgba(148,163,184,0.10)] text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-[#6f7f94]">ขนาดไฟล์</span>
                  <span
                    className="text-[#cbd5e1] tabular-nums"
                    style={{ fontFamily: 'var(--font-mono)' }}
                  >
                    {formatBytes(selectedResource.sizeBytes)}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#6f7f94]">วันที่เพิ่ม</span>
                  <span className="text-[#cbd5e1] tabular-nums">
                    {formatThaiDate(selectedResource.addedAt)}
                  </span>
                </div>
                <div className="pt-2">
                  <label
                    htmlFor="resource-project-assign"
                    className="block text-[#6f7f94] mb-1.5"
                  >
                    ผูกกับโปรเจกต์
                  </label>
                  <select
                    id="resource-project-assign"
                    value={selectedResource.projectId ?? ''}
                    onChange={(e) =>
                      onAssignResourceProject(
                        selectedResource.id,
                        e.target.value || null
                      )
                    }
                    className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none"
                  >
                    <option value="">ยังไม่ผูกโปรเจกต์</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-1.5">
                <p className="text-xs font-medium text-[#cbd5e1]">ตัวอย่างข้อมูล</p>
                <pre
                  className="p-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.12)] text-xs text-[#9aa7b8] whitespace-pre-wrap break-words max-h-56 overflow-y-auto leading-relaxed"
                  style={{ fontFamily: 'var(--font-mono)' }}
                >
                  {selectedResource.contentPreview}
                </pre>
              </div>

              <div className="flex items-center gap-2 pt-2 border-t border-[rgba(148,163,184,0.10)]">
                <button
                  type="button"
                  onClick={() => handleDownloadPreview(selectedResource)}
                  className="flex-1 inline-flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-[#131c2c] hover:bg-[#1a2538] text-xs font-medium text-[#edf2f7] transition-colors cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>ดาวน์โหลดสรุป</span>
                </button>
                <button
                  type="button"
                  onClick={() => onRequestDeleteResource(selectedResource)}
                  className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium text-[#d97373] hover:bg-[#d97373]/12 transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>ลบ</span>
                </button>
              </div>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
