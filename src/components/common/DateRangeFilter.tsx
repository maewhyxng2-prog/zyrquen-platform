import { CalendarDays, X } from 'lucide-react';

export interface DateRangeValue {
  start: string; // YYYY-MM-DD or ''
  end: string;   // YYYY-MM-DD or ''
}

export const EMPTY_DATE_RANGE: DateRangeValue = { start: '', end: '' };

function toLocalDateInput(date: Date): string {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export function isWithinDateRange(iso: string, range: DateRangeValue): boolean {
  if (!range.start && !range.end) return true;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return false;
  const entryMs = parsed.getTime();

  if (range.start) {
    const [y, m, d] = range.start.split('-').map(Number);
    if (y && m && d) {
      const startMs = new Date(y, m - 1, d, 0, 0, 0, 0).getTime();
      if (entryMs < startMs) return false;
    }
  }
  if (range.end) {
    const [y, m, d] = range.end.split('-').map(Number);
    if (y && m && d) {
      const endMs = new Date(y, m - 1, d, 23, 59, 59, 999).getTime();
      if (entryMs > endMs) return false;
    }
  }
  return true;
}

export function hasDateRange(range: DateRangeValue): boolean {
  return Boolean(range.start || range.end);
}

export function isDateRangeInverted(range: DateRangeValue): boolean {
  return Boolean(range.start && range.end && range.start > range.end);
}

function getPresetRange(preset: 'all' | 'today' | '7d' | 'thisMonth' | 'lastMonth'): DateRangeValue {
  if (preset === 'all') return { start: '', end: '' };
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());

  if (preset === 'today') {
    const d = toLocalDateInput(today);
    return { start: d, end: d };
  }
  if (preset === '7d') {
    const start = new Date(today);
    start.setDate(today.getDate() - 6);
    return { start: toLocalDateInput(start), end: toLocalDateInput(today) };
  }
  if (preset === 'thisMonth') {
    const start = new Date(now.getFullYear(), now.getMonth(), 1);
    const end = new Date(now.getFullYear(), now.getMonth() + 1, 0);
    return { start: toLocalDateInput(start), end: toLocalDateInput(end) };
  }
  const start = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const end = new Date(now.getFullYear(), now.getMonth(), 0);
  return { start: toLocalDateInput(start), end: toLocalDateInput(end) };
}

interface DateRangeFilterProps {
  value: DateRangeValue;
  onChange: (next: DateRangeValue) => void;
  label?: string;
}

const PRESETS: ReadonlyArray<{ key: 'all' | 'today' | '7d' | 'thisMonth' | 'lastMonth'; label: string }> = [
  { key: 'all', label: 'ทั้งหมด' },
  { key: 'today', label: 'วันนี้' },
  { key: '7d', label: '7 วันล่าสุด' },
  { key: 'thisMonth', label: 'เดือนนี้' },
  { key: 'lastMonth', label: 'เดือนที่แล้ว' },
];

export function DateRangeFilter({ value, onChange, label = 'ช่วงวันที่' }: DateRangeFilterProps) {
  const inverted = isDateRangeInverted(value);
  const active = hasDateRange(value);

  const isPresetActive = (key: (typeof PRESETS)[number]['key']) => {
    const preset = getPresetRange(key);
    return preset.start === value.start && preset.end === value.end;
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="inline-flex items-center gap-1.5 text-xs font-medium text-[#8796a9] shrink-0">
          <CalendarDays className="w-3.5 h-3.5 text-[#7aa7d9]" aria-hidden="true" />
          <span>{label}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-[#9aa7b8]">
            <span className="whitespace-nowrap">เริ่มตั้งแต่</span>
            <input
              type="date"
              value={value.start}
              max={value.end || undefined}
              onChange={(e) => onChange({ ...value, start: e.target.value })}
              aria-label="เริ่มตั้งแต่วันที่"
              className="h-9 px-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] hover:border-[rgba(148,163,184,0.28)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none transition-colors tabular-nums"
            />
          </label>
          <span className="text-xs text-[#6f7f94]" aria-hidden="true">-</span>
          <label className="inline-flex items-center gap-1.5 text-xs text-[#9aa7b8]">
            <span className="whitespace-nowrap">สิ้นสุด</span>
            <input
              type="date"
              value={value.end}
              min={value.start || undefined}
              onChange={(e) => onChange({ ...value, end: e.target.value })}
              aria-label="ถึงวันที่"
              className="h-9 px-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] hover:border-[rgba(148,163,184,0.28)] text-xs text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none transition-colors tabular-nums"
            />
          </label>

          {active && (
            <button
              type="button"
              onClick={() => onChange(EMPTY_DATE_RANGE)}
              aria-label="ล้างช่วงวันที่"
              className="inline-flex items-center gap-1 h-9 px-2.5 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.16)] hover:border-[#7aa7d9]/40 text-xs text-[#9aa7b8] hover:text-[#edf2f7] transition-colors cursor-pointer whitespace-nowrap"
            >
              <X className="w-3.5 h-3.5" />
              <span>ล้างวันที่</span>
            </button>
          )}
        </div>

        <div
          role="group"
          aria-label="เลือกช่วงเวลาย้อนหลัง"
          className="flex items-center gap-1 p-1 rounded-lg bg-[#0e1522] border border-[rgba(148,163,184,0.14)] overflow-x-auto max-w-full sm:ml-auto"
        >
          {PRESETS.map((preset) => (
            <button
              key={preset.key}
              type="button"
              onClick={() => onChange(getPresetRange(preset.key))}
              className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors whitespace-nowrap shrink-0 cursor-pointer ${
                isPresetActive(preset.key)
                  ? 'bg-[#7aa7d9]/16 text-[#edf2f7]'
                  : 'text-[#8796a9] hover:text-[#edf2f7]'
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      {inverted && (
        <p role="alert" className="text-xs text-amber-300">
          วันที่เริ่มต้นต้องไม่เกินวันที่สิ้นสุด กรุณาเลือกช่วงวันที่ใหม่อีกครั้ง
        </p>
      )}
    </div>
  );
}
