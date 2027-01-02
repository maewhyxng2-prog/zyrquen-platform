export type CashflowType = 'income' | 'expense';

export interface CashflowEntry {
  id: string;
  type: CashflowType;
  title: string;
  category: string;
  amount: number;
  entryDate: string; // YYYY-MM-DD
  note: string;
  updatedAt: string; // ISO string
}

export interface CategorySummaryRow {
  category: string;
  income: number;
  expense: number;
  total: number;
  count: number;
}

export const INCOME_CATEGORIES: ReadonlyArray<string> = [
  'เงินเดือน',
  'รายได้เสริม',
  'ขายสินค้า',
  'ลงทุน/ปันผล',
  'ทั่วไป',
];

export const EXPENSE_CATEGORIES: ReadonlyArray<string> = [
  'อาหาร',
  'เดินทาง',
  'บิล/สาธารณูปโภค',
  'ที่พัก',
  'สุขภาพ',
  'บันเทิง',
  'ทั่วไป',
];

export const CATEGORY_COLORS: Readonly<Record<string, string>> = {
  เงินเดือน: '#34d399',
  รายได้เสริม: '#2dd4bf',
  ขายสินค้า: '#60a5fa',
  'ลงทุน/ปันผล': '#38bdf8',
  อาหาร: '#fb923c',
  เดินทาง: '#f59e0b',
  'บิล/สาธารณูปโภค': '#f87171',
  ที่พัก: '#a78bfa',
  สุขภาพ: '#f472b6',
  บันเทิง: '#818cf8',
  ทั่วไป: '#94a3b8',
};

const FALLBACK_COLORS = [
  '#7c5cff',
  '#38bdf8',
  '#34d399',
  '#fb923c',
  '#f472b6',
  '#facc15',
  '#60a5fa',
  '#f87171',
];

export function getCategoryColor(category: string, index = 0): string {
  return CATEGORY_COLORS[category] ?? FALLBACK_COLORS[index % FALLBACK_COLORS.length];
}

const STORAGE_KEY = 'zyrquen.cashflow.v1';

function isValidEntry(value: unknown): value is CashflowEntry {
  if (!value || typeof value !== 'object') return false;
  const r = value as Partial<CashflowEntry>;
  return (
    typeof r.id === 'string' &&
    r.id.trim().length > 0 &&
    (r.type === 'income' || r.type === 'expense') &&
    typeof r.title === 'string' &&
    typeof r.category === 'string' &&
    r.category.trim().length > 0 &&
    typeof r.amount === 'number' &&
    Number.isFinite(r.amount) &&
    r.amount > 0 &&
    typeof r.entryDate === 'string' &&
    /^\d{4}-\d{2}-\d{2}$/.test(r.entryDate) &&
    typeof r.note === 'string' &&
    typeof r.updatedAt === 'string'
  );
}

export function loadCashflowEntries(): CashflowEntry[] {
  try {
    if (typeof window === 'undefined') return [];
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(isValidEntry);
  } catch {
    return [];
  }
}

export function saveCashflowEntries(entries: CashflowEntry[]): void {
  try {
    if (typeof window === 'undefined') return;
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(entries));
  } catch {
    // Ignore storage quota or private mode failures.
  }
}

export function filterCashflowByDateRange(
  entries: ReadonlyArray<CashflowEntry>,
  range: { start: string; end: string },
): CashflowEntry[] {
  if (!range.start && !range.end) return [...entries];
  if (range.start && range.end && range.start > range.end) return [];
  return entries.filter((entry) => {
    if (range.start && entry.entryDate < range.start) return false;
    if (range.end && entry.entryDate > range.end) return false;
    return true;
  });
}

export function summarizeCashflowByCategory(
  entries: ReadonlyArray<CashflowEntry>,
): {
  totalIncome: number;
  totalExpense: number;
  netBalance: number;
  rows: CategorySummaryRow[];
} {
  let totalIncome = 0;
  let totalExpense = 0;
  const map = new Map<string, CategorySummaryRow>();

  for (const entry of entries) {
    if (!Number.isFinite(entry.amount) || entry.amount <= 0) continue;
    const key = entry.category.trim() || 'ทั่วไป';
    const current = map.get(key) ?? {
      category: key,
      income: 0,
      expense: 0,
      total: 0,
      count: 0,
    };
    if (entry.type === 'income') {
      current.income += entry.amount;
      totalIncome += entry.amount;
    } else {
      current.expense += entry.amount;
      totalExpense += entry.amount;
    }
    current.total = current.income + current.expense;
    current.count += 1;
    map.set(key, current);
  }

  const rows = Array.from(map.values()).sort((a, b) => b.total - a.total);
  return {
    totalIncome,
    totalExpense,
    netBalance: totalIncome - totalExpense,
    rows,
  };
}

export function formatBaht(amount: number): string {
  const abs = Math.abs(amount);
  const formatted = new Intl.NumberFormat('th-TH', {
    minimumFractionDigits: abs % 1 === 0 ? 0 : 2,
    maximumFractionDigits: 2,
  }).format(abs);
  return `${amount < 0 ? '-' : ''}฿${formatted}`;
}
