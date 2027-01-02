import { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  BarChart3,
  ChevronDown,
  ChevronUp,
  PieChart,
  Plus,
  Trash2,
  X,
} from 'lucide-react';
import {
  DateRangeFilter,
  EMPTY_DATE_RANGE,
  hasDateRange,
  type DateRangeValue,
} from '../common/DateRangeFilter';
import {
  EXPENSE_CATEGORIES,
  INCOME_CATEGORIES,
  filterCashflowByDateRange,
  formatBaht,
  getCategoryColor,
  loadCashflowEntries,
  saveCashflowEntries,
  summarizeCashflowByCategory,
  type CashflowEntry,
  type CashflowType,
} from '../../services/cashflowStorage';

type ChartMode = 'bar' | 'pie';
type PieScope = 'expense' | 'income' | 'all';

interface FormState {
  type: CashflowType;
  title: string;
  category: string;
  amount: string;
  entryDate: string;
  note: string;
}

function getTodayInput(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function createInitialForm(type: CashflowType = 'expense'): FormState {
  return {
    type,
    title: '',
    category: type === 'income' ? INCOME_CATEGORIES[0] : EXPENSE_CATEGORIES[0],
    amount: '',
    entryDate: getTodayInput(),
    note: '',
  };
}

function polarToCartesian(cx: number, cy: number, radius: number, angleDeg: number) {
  const rad = ((angleDeg - 90) * Math.PI) / 180;
  return {
    x: cx + radius * Math.cos(rad),
    y: cy + radius * Math.sin(rad),
  };
}

function describeDonutArc(
  cx: number,
  cy: number,
  outerRadius: number,
  innerRadius: number,
  startAngle: number,
  endAngle: number,
): string {
  const sweep = endAngle - startAngle;
  if (sweep >= 359.99) {
    // Full circle using two semicircle arcs.
    return [
      `M ${cx} ${cy - outerRadius}`,
      `A ${outerRadius} ${outerRadius} 0 1 1 ${cx} ${cy + outerRadius}`,
      `A ${outerRadius} ${outerRadius} 0 1 1 ${cx} ${cy - outerRadius}`,
      `M ${cx} ${cy - innerRadius}`,
      `A ${innerRadius} ${innerRadius} 0 1 0 ${cx} ${cy + innerRadius}`,
      `A ${innerRadius} ${innerRadius} 0 1 0 ${cx} ${cy - innerRadius}`,
      'Z',
    ].join(' ');
  }
  const outerStart = polarToCartesian(cx, cy, outerRadius, startAngle);
  const outerEnd = polarToCartesian(cx, cy, outerRadius, endAngle);
  const innerEnd = polarToCartesian(cx, cy, innerRadius, endAngle);
  const innerStart = polarToCartesian(cx, cy, innerRadius, startAngle);
  const largeArc = sweep > 180 ? 1 : 0;

  return [
    `M ${outerStart.x} ${outerStart.y}`,
    `A ${outerRadius} ${outerRadius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y}`,
    `L ${innerEnd.x} ${innerEnd.y}`,
    `A ${innerRadius} ${innerRadius} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y}`,
    'Z',
  ].join(' ');
}

export function CashflowSummaryChart() {
  const [entries, setEntries] = useState<CashflowEntry[]>(() => loadCashflowEntries());
  const [chartMode, setChartMode] = useState<ChartMode>('bar');
  const [pieScope, setPieScope] = useState<PieScope>('expense');
  const [dateRange, setDateRange] = useState<DateRangeValue>(EMPTY_DATE_RANGE);
  const [formOpen, setFormOpen] = useState(false);
  const [listExpanded, setListExpanded] = useState(false);
  const [hoveredCategory, setHoveredCategory] = useState<string | null>(null);
  const [form, setForm] = useState<FormState>(() => createInitialForm('expense'));
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    saveCashflowEntries(entries);
  }, [entries]);

  const filteredEntries = useMemo(
    () => filterCashflowByDateRange(entries, dateRange),
    [entries, dateRange],
  );

  const summary = useMemo(
    () => summarizeCashflowByCategory(filteredEntries),
    [filteredEntries],
  );

  const maxBarValue = useMemo(() => {
    let max = 0;
    for (const row of summary.rows) {
      if (row.income > max) max = row.income;
      if (row.expense > max) max = row.expense;
    }
    return max;
  }, [summary.rows]);

  const pieSlices = useMemo(() => {
    const rawSlices = summary.rows
      .map((row, idx) => {
        const value =
          pieScope === 'income'
            ? row.income
            : pieScope === 'expense'
              ? row.expense
              : row.total;
        return {
          category: row.category,
          value,
          count: row.count,
          income: row.income,
          expense: row.expense,
          color: getCategoryColor(row.category, idx),
        };
      })
      .filter((s) => s.value > 0)
      .sort((a, b) => b.value - a.value);

    const total = rawSlices.reduce((acc, s) => acc + s.value, 0);
    let cursor = 0;
    return {
      total,
      slices: rawSlices.map((s) => {
        const ratio = total > 0 ? s.value / total : 0;
        const startAngle = cursor;
        const endAngle = cursor + ratio * 360;
        cursor = endAngle;
        return {
          ...s,
          percent: ratio * 100,
          startAngle,
          endAngle,
        };
      }),
    };
  }, [summary.rows, pieScope]);

  const activeSlice = useMemo(
    () => pieSlices.slices.find((s) => s.category === hoveredCategory) ?? null,
    [pieSlices.slices, hoveredCategory],
  );

  const categoryOptions = form.type === 'income' ? INCOME_CATEGORIES : EXPENSE_CATEGORIES;

  const handleTypeChange = (nextType: CashflowType) => {
    const nextOptions = nextType === 'income' ? INCOME_CATEGORIES : EXPENSE_CATEGORIES;
    setForm((prev) => ({
      ...prev,
      type: nextType,
      category: nextOptions.includes(prev.category) ? prev.category : nextOptions[0],
    }));
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const numericAmount = Number(form.amount);
    if (!form.title.trim()) {
      setFormError('กรุณากรอกชื่อรายการ');
      return;
    }
    if (!Number.isFinite(numericAmount) || numericAmount <= 0) {
      setFormError('กรุณากรอกจำนวนเงินเป็นตัวเลขมากกว่า 0');
      return;
    }
    if (!/^\d{4}-\d{2}-\d{2}$/.test(form.entryDate)) {
      setFormError('กรุณาเลือกวันที่ให้ถูกต้อง');
      return;
    }

    const entry: CashflowEntry = {
      id:
        typeof crypto !== 'undefined' && crypto.randomUUID
          ? crypto.randomUUID()
          : `cf-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
      type: form.type,
      title: form.title.trim(),
      category: form.category.trim() || 'ทั่วไป',
      amount: numericAmount,
      entryDate: form.entryDate,
      note: form.note.trim(),
      updatedAt: new Date().toISOString(),
    };

    setEntries((prev) =>
      [entry, ...prev].sort((a, b) =>
        b.entryDate === a.entryDate
          ? b.updatedAt.localeCompare(a.updatedAt)
          : b.entryDate.localeCompare(a.entryDate),
      ),
    );
    setFormError(null);
    setForm(createInitialForm(form.type));
    setFormOpen(false);
    setHoveredCategory(null);
  };

  const handleDelete = (id: string) => {
    setEntries((prev) => prev.filter((item) => item.id !== id));
    setHoveredCategory(null);
  };

  const sortedFilteredEntries = useMemo(
    () =>
      [...filteredEntries].sort((a, b) =>
        b.entryDate === a.entryDate
          ? b.updatedAt.localeCompare(a.updatedAt)
          : b.entryDate.localeCompare(a.entryDate),
      ),
    [filteredEntries],
  );

  const pieScopeLabel =
    pieScope === 'income' ? 'รายรับรวม' : pieScope === 'expense' ? 'รายจ่ายรวม' : 'ยอดหมุนเวียนรวม';

  return (
    <section
      aria-label="กราฟสรุปรายรับและรายจ่ายแยกตามหมวดหมู่"
      className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-5 shadow-[0_12px_32px_rgba(2,6,23,0.28)]"
    >
      {/* Header & Primary Controls */}
      <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
        <div className="space-y-1 min-w-0">
          <h2 className="text-[17px] font-semibold text-white leading-snug">
            สรุปรายรับ-รายจ่ายแยกตามหมวดหมู่
          </h2>
          <p className="text-xs text-[#8796a9]">
            ข้อมูลบันทึกไว้ในเบราว์เซอร์นี้
            <span aria-hidden="true"> · </span>
            <span className="tabular-nums">{filteredEntries.length} รายการ</span>
            {hasDateRange(dateRange) && entries.length !== filteredEntries.length && (
              <>
                <span aria-hidden="true"> จากทั้งหมด </span>
                <span className="tabular-nums">{entries.length} รายการ</span>
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <div
            role="group"
            aria-label="เลือกรูปแบบกราฟ"
            className="inline-flex items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.14)]"
          >
            <button
              type="button"
              onClick={() => {
                setChartMode('bar');
                setHoveredCategory(null);
              }}
              aria-pressed={chartMode === 'bar'}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                chartMode === 'bar'
                  ? 'bg-[#7c5cff]/25 text-white'
                  : 'text-[#8796a9] hover:text-[#eef2ff]'
              }`}
            >
              <BarChart3 className="w-3.5 h-3.5" aria-hidden="true" />
              <span>กราฟแท่ง</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setChartMode('pie');
                setHoveredCategory(null);
              }}
              aria-pressed={chartMode === 'pie'}
              className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                chartMode === 'pie'
                  ? 'bg-[#7c5cff]/25 text-white'
                  : 'text-[#8796a9] hover:text-[#eef2ff]'
              }`}
            >
              <PieChart className="w-3.5 h-3.5" aria-hidden="true" />
              <span>กราฟวงกลม</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              setFormOpen((prev) => !prev);
              setFormError(null);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#7c5cff] hover:bg-[#9075ff] text-white text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap"
          >
            {formOpen ? (
              <>
                <X className="w-3.5 h-3.5" aria-hidden="true" />
                <span>ปิดฟอร์ม</span>
              </>
            ) : (
              <>
                <Plus className="w-3.5 h-3.5" aria-hidden="true" />
                <span>เพิ่มรายการ</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* Inline Add Entry Form */}
      {formOpen && (
        <form
          onSubmit={handleSubmit}
          className="pt-4 border-t border-[rgba(148,163,214,0.12)] space-y-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium text-[#eef2ff]">บันทึกรายการรายรับหรือรายจ่าย</p>
            <div
              role="group"
              aria-label="ประเภทรายการ"
              className="inline-flex items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.14)]"
            >
              <button
                type="button"
                onClick={() => handleTypeChange('income')}
                className={`px-3 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                  form.type === 'income'
                    ? 'bg-emerald-500/20 text-emerald-300'
                    : 'text-[#8796a9] hover:text-[#eef2ff]'
                }`}
              >
                รายรับ
              </button>
              <button
                type="button"
                onClick={() => handleTypeChange('expense')}
                className={`px-3 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer ${
                  form.type === 'expense'
                    ? 'bg-rose-500/20 text-rose-300'
                    : 'text-[#8796a9] hover:text-[#eef2ff]'
                }`}
              >
                รายจ่าย
              </button>
            </div>
          </div>

          {formError && (
            <p role="alert" className="text-xs text-rose-300">
              {formError}
            </p>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <label className="block space-y-1">
              <span className="text-xs text-[#9aa7b8]">ชื่อรายการ</span>
              <input
                type="text"
                value={form.title}
                onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                placeholder={form.type === 'income' ? 'เช่น เงินเดือน' : 'เช่น ค่าอาหารกลางวัน'}
                className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.18)] text-xs text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs text-[#9aa7b8]">หมวดหมู่</span>
              <select
                value={form.category}
                onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}
                className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.18)] text-xs text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none"
              >
                {categoryOptions.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1">
              <span className="text-xs text-[#9aa7b8]">จำนวนเงิน (บาท)</span>
              <input
                type="number"
                step="any"
                min="0"
                value={form.amount}
                onChange={(e) => setForm((p) => ({ ...p, amount: e.target.value }))}
                placeholder="0.00"
                className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.18)] text-xs text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none tabular-nums"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-xs text-[#9aa7b8]">วันที่</span>
              <input
                type="date"
                value={form.entryDate}
                onChange={(e) => setForm((p) => ({ ...p, entryDate: e.target.value }))}
                className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.18)] text-xs text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none tabular-nums"
              />
            </label>
          </div>

          <div className="flex flex-col sm:flex-row sm:items-end gap-3">
            <label className="flex-1 block space-y-1">
              <span className="text-xs text-[#9aa7b8]">หมายเหตุ (ไม่บังคับ)</span>
              <input
                type="text"
                value={form.note}
                onChange={(e) => setForm((p) => ({ ...p, note: e.target.value }))}
                placeholder="รายละเอียดเพิ่มเติม"
                className="w-full h-9 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.18)] text-xs text-[#edf2f7] focus:border-[#7c5cff] focus:outline-none"
              />
            </label>
            <button
              type="submit"
              className="h-9 px-5 rounded-lg bg-[#7c5cff] hover:bg-[#9075ff] text-white text-xs font-semibold transition-colors cursor-pointer whitespace-nowrap"
            >
              บันทึกรายการ
            </button>
          </div>
        </form>
      )}

      {/* Totals Strip (Whitespace + Hairline dividers, no nested cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-4 border-t border-[rgba(148,163,214,0.12)] tabular-nums">
        <div>
          <p className="text-xs text-[#8796a9]">รายรับรวม</p>
          <p className="text-xl font-semibold text-[#34d399] mt-0.5 font-mono">
            {formatBaht(summary.totalIncome)}
          </p>
        </div>
        <div>
          <p className="text-xs text-[#8796a9]">รายจ่ายรวม</p>
          <p className="text-xl font-semibold text-[#f87171] mt-0.5 font-mono">
            {formatBaht(summary.totalExpense)}
          </p>
        </div>
        <div>
          <p className="text-xs text-[#8796a9]">คงเหลือสุทธิ</p>
          <p
            className={`text-xl font-semibold mt-0.5 font-mono ${
              summary.netBalance > 0
                ? 'text-[#eef2ff]'
                : summary.netBalance < 0
                  ? 'text-[#fb923c]'
                  : 'text-[#a1abc7]'
            }`}
          >
            {formatBaht(summary.netBalance)}
          </p>
        </div>
      </div>

      {/* Date Range Filter (shown once there are entries to inspect) */}
      {entries.length > 0 && (
        <div className="pt-4 border-t border-[rgba(148,163,214,0.10)]">
          <DateRangeFilter
            value={dateRange}
            onChange={setDateRange}
            label="ช่วงวันที่รายการ"
          />
        </div>
      )}

      {/* Chart Body */}
      <div className="pt-4 border-t border-[rgba(148,163,214,0.12)]">
        {entries.length === 0 ? (
          <div className="py-10 px-4 text-center space-y-3">
            <p className="text-sm font-medium text-[#eef2ff]">
              ยังไม่มีข้อมูลรายรับ-รายจ่ายสำหรับแสดงกราฟ
            </p>
            <p className="text-xs text-[#8796a9] max-w-md mx-auto leading-relaxed">
              เริ่มบันทึกรายการจริงเพื่อเปรียบเทียบยอดรายรับและรายจ่ายแยกตามหมวดหมู่ได้ทั้งแบบกราฟแท่งและกราฟวงกลม
            </p>
            <button
              type="button"
              onClick={() => setFormOpen(true)}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#7c5cff]/18 hover:bg-[#7c5cff]/28 border border-[#7c5cff]/35 text-xs font-semibold text-[#e0e7ff] transition-colors cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              <span>เพิ่มรายการแรก</span>
            </button>
          </div>
        ) : filteredEntries.length === 0 ? (
          <div className="py-9 px-4 text-center space-y-3">
            <p className="text-sm font-medium text-[#eef2ff]">
              ไม่พบรายการในช่วงวันที่ที่เลือก
            </p>
            <p className="text-xs text-[#8796a9]">
              ลองขยายช่วงวันที่หรือเลือกดูรายการทั้งหมด
            </p>
            <button
              type="button"
              onClick={() => setDateRange(EMPTY_DATE_RANGE)}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-[rgba(148,163,214,0.22)] hover:border-[#7c5cff]/45 text-xs font-medium text-[#cbd5e1] hover:text-white transition-colors cursor-pointer"
            >
              ล้างช่วงวันที่
            </button>
          </div>
        ) : chartMode === 'bar' ? (
          /* Horizontal Grouped Bar Chart by Category */
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#9aa7b8]">
              <span>เปรียบเทียบรายรับและรายจ่ายแยกตามหมวดหมู่</span>
              <div className="flex items-center gap-4">
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-xs bg-[#34d399]" aria-hidden="true" />
                  <span>รายรับ</span>
                </span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-2.5 h-2.5 rounded-xs bg-[#f87171]" aria-hidden="true" />
                  <span>รายจ่าย</span>
                </span>
              </div>
            </div>

            <div className="space-y-3.5" role="list" aria-label="กราฟแท่งแยกตามหมวดหมู่">
              {summary.rows.map((row) => {
                const incomePct = maxBarValue > 0 ? (row.income / maxBarValue) * 100 : 0;
                const expensePct = maxBarValue > 0 ? (row.expense / maxBarValue) * 100 : 0;
                const isActive = hoveredCategory === row.category;

                return (
                  <div
                    key={row.category}
                    role="listitem"
                    onMouseEnter={() => setHoveredCategory(row.category)}
                    onMouseLeave={() => setHoveredCategory(null)}
                    className={`rounded-lg py-2 px-2.5 -mx-2.5 transition-colors ${
                      isActive ? 'bg-white/[0.04]' : ''
                    }`}
                  >
                    <div className="flex items-baseline justify-between gap-3 mb-1.5">
                      <div className="min-w-0 flex items-baseline gap-2">
                        <span className="text-[13px] font-medium text-[#eef2ff] truncate">
                          {row.category}
                        </span>
                        <span className="text-[11px] text-[#707c9e] tabular-nums shrink-0">
                          {row.count} รายการ
                        </span>
                      </div>
                      <div className="flex items-baseline gap-3 text-xs font-mono tabular-nums shrink-0">
                        {row.income > 0 && (
                          <span className="text-[#34d399]">+{formatBaht(row.income)}</span>
                        )}
                        {row.expense > 0 && (
                          <span className="text-[#f87171]">-{formatBaht(row.expense)}</span>
                        )}
                      </div>
                    </div>

                    <div className="space-y-1.5">
                      {row.income > 0 && (
                        <div className="h-2.5 w-full rounded-full bg-white/[0.05] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#34d399] transition-all duration-300"
                            style={{ width: `${Math.max(incomePct, 2)}%` }}
                            aria-label={`รายรับหมวด ${row.category} ${formatBaht(row.income)}`}
                          />
                        </div>
                      )}
                      {row.expense > 0 && (
                        <div className="h-2.5 w-full rounded-full bg-white/[0.05] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#f87171] transition-all duration-300"
                            style={{ width: `${Math.max(expensePct, 2)}%` }}
                            aria-label={`รายจ่ายหมวด ${row.category} ${formatBaht(row.expense)}`}
                          />
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ) : (
          /* Donut / Pie Chart by Category */
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs text-[#9aa7b8]">สัดส่วนตามหมวดหมู่</span>
              <div
                role="group"
                aria-label="ประเภทข้อมูลในกราฟวงกลม"
                className="inline-flex items-center gap-1 p-1 rounded-lg bg-[#080d16] border border-[rgba(148,163,214,0.14)]"
              >
                {(
                  [
                    { key: 'expense', label: 'รายจ่าย' },
                    { key: 'income', label: 'รายรับ' },
                    { key: 'all', label: 'รวมทั้งหมด' },
                  ] as const
                ).map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => {
                      setPieScope(opt.key);
                      setHoveredCategory(null);
                    }}
                    className={`px-2.5 py-1 rounded-md text-xs font-medium transition-colors cursor-pointer whitespace-nowrap ${
                      pieScope === opt.key
                        ? 'bg-[#7c5cff]/25 text-white'
                        : 'text-[#8796a9] hover:text-[#eef2ff]'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            {pieSlices.slices.length === 0 ? (
              <p className="py-8 text-center text-xs text-[#8796a9]">
                ไม่มีรายการ{pieScope === 'income' ? 'รายรับ' : 'รายจ่าย'}ในช่วงวันที่ที่เลือก
              </p>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-12 gap-6 items-center">
                <div className="md:col-span-5 flex justify-center">
                  <div className="relative w-[220px] h-[220px]">
                    <svg
                      viewBox="0 0 220 220"
                      className="w-full h-full"
                      role="img"
                      aria-label={`กราฟวงกลมแสดง${pieScopeLabel}แยกตามหมวดหมู่`}
                    >
                      {pieSlices.slices.map((slice) => {
                        const isActive = hoveredCategory === slice.category;
                        const isDimmed = hoveredCategory !== null && !isActive;
                        return (
                          <path
                            key={slice.category}
                            d={describeDonutArc(
                              110,
                              110,
                              isActive ? 100 : 94,
                              60,
                              slice.startAngle,
                              slice.endAngle,
                            )}
                            fill={slice.color}
                            opacity={isDimmed ? 0.35 : 1}
                            stroke="#0f1428"
                            strokeWidth={pieSlices.slices.length > 1 ? 2 : 0}
                            className="transition-all duration-200 cursor-pointer focus-visible:outline-none"
                            tabIndex={0}
                            aria-label={`${slice.category}: ${formatBaht(slice.value)} (${slice.percent.toFixed(1)}%)`}
                            onMouseEnter={() => setHoveredCategory(slice.category)}
                            onMouseLeave={() => setHoveredCategory(null)}
                            onFocus={() => setHoveredCategory(slice.category)}
                            onBlur={() => setHoveredCategory(null)}
                          />
                        );
                      })}
                    </svg>
                    <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center px-6">
                      <span className="text-[11px] text-[#8796a9] truncate max-w-full">
                        {activeSlice ? activeSlice.category : pieScopeLabel}
                      </span>
                      <span className="text-base font-semibold text-white font-mono tabular-nums mt-0.5">
                        {formatBaht(activeSlice ? activeSlice.value : pieSlices.total)}
                      </span>
                      {activeSlice && (
                        <span className="text-[11px] text-[#a1abc7] font-mono tabular-nums mt-0.5">
                          {activeSlice.percent.toFixed(1)}%
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                <div className="md:col-span-7 divide-y divide-[rgba(148,163,214,0.08)]">
                  {pieSlices.slices.map((slice) => {
                    const isActive = hoveredCategory === slice.category;
                    return (
                      <button
                        key={slice.category}
                        type="button"
                        onMouseEnter={() => setHoveredCategory(slice.category)}
                        onMouseLeave={() => setHoveredCategory(null)}
                        onFocus={() => setHoveredCategory(slice.category)}
                        onBlur={() => setHoveredCategory(null)}
                        className={`w-full py-2.5 px-2 flex items-center justify-between gap-3 text-left transition-colors cursor-pointer rounded-md ${
                          isActive ? 'bg-white/[0.05]' : 'hover:bg-white/[0.03]'
                        }`}
                      >
                        <div className="min-w-0 flex items-center gap-2.5">
                          <span
                            className="w-2.5 h-2.5 rounded-xs shrink-0"
                            style={{ backgroundColor: slice.color }}
                            aria-hidden="true"
                          />
                          <span className="text-[13px] font-medium text-[#eef2ff] truncate">
                            {slice.category}
                          </span>
                          <span className="text-[11px] text-[#707c9e] tabular-nums shrink-0">
                            {slice.count} รายการ
                          </span>
                        </div>
                        <div className="flex items-baseline gap-3 font-mono tabular-nums shrink-0">
                          <span className="text-xs text-[#9aa7b8]">
                            {slice.percent.toFixed(1)}%
                          </span>
                          <span className="text-[13px] font-medium text-[#eef2ff]">
                            {formatBaht(slice.value)}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Expandable Entries List */}
      {sortedFilteredEntries.length > 0 && (
        <div className="pt-3 border-t border-[rgba(148,163,214,0.10)]">
          <button
            type="button"
            onClick={() => setListExpanded((prev) => !prev)}
            className="w-full flex items-center justify-between gap-2 text-xs font-medium text-[#a5b4fc] hover:text-white transition-colors cursor-pointer py-1"
          >
            <span>
              {listExpanded ? 'ซ่อนรายการ' : 'ดูรายการทั้งหมดในช่วงนี้'} ({sortedFilteredEntries.length})
            </span>
            {listExpanded ? (
              <ChevronUp className="w-4 h-4" aria-hidden="true" />
            ) : (
              <ChevronDown className="w-4 h-4" aria-hidden="true" />
            )}
          </button>

          {listExpanded && (
            <div className="mt-2 divide-y divide-[rgba(148,163,214,0.08)] max-h-[260px] overflow-y-auto">
              {sortedFilteredEntries.map((item) => (
                <div
                  key={item.id}
                  className="py-2.5 flex items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <p className="text-[13px] font-medium text-[#eef2ff] truncate">
                      {item.title}
                    </p>
                    <p className="text-[11px] text-[#707c9e] mt-0.5 tabular-nums">
                      {item.category}
                      <span aria-hidden="true"> · </span>
                      {item.type === 'income' ? 'รายรับ' : 'รายจ่าย'}
                      <span aria-hidden="true"> · </span>
                      {item.entryDate}
                      {item.note ? (
                        <>
                          <span aria-hidden="true"> · </span>
                          <span>{item.note}</span>
                        </>
                      ) : null}
                    </p>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span
                      className={`font-mono font-medium tabular-nums ${
                        item.type === 'income' ? 'text-[#34d399]' : 'text-[#f87171]'
                      }`}
                    >
                      {item.type === 'income' ? '+' : '-'}
                      {formatBaht(item.amount)}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleDelete(item.id)}
                      aria-label={`ลบรายการ ${item.title}`}
                      className="p-1.5 rounded-md text-[#707c9e] hover:text-rose-300 hover:bg-rose-500/10 transition-colors cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
