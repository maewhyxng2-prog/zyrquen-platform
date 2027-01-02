import assert from 'node:assert/strict';
import test from 'node:test';
import {
  filterCashflowByDateRange,
  formatBaht,
  summarizeCashflowByCategory,
  type CashflowEntry,
} from './cashflowStorage';

const SAMPLE_ENTRIES: CashflowEntry[] = [
  {
    id: '1',
    type: 'income',
    title: 'เงินเดือนมกราคม',
    category: 'เงินเดือน',
    amount: 45000,
    entryDate: '2027-01-01',
    note: '',
    updatedAt: '2027-01-01T09:00:00.000Z',
  },
  {
    id: '2',
    type: 'expense',
    title: 'ค่าอาหารกลางวัน',
    category: 'อาหาร',
    amount: 120,
    entryDate: '2027-01-02',
    note: '',
    updatedAt: '2027-01-02T05:00:00.000Z',
  },
  {
    id: '3',
    type: 'expense',
    title: 'ค่ากาแฟ',
    category: 'อาหาร',
    amount: 80,
    entryDate: '2027-01-02',
    note: '',
    updatedAt: '2027-01-02T06:00:00.000Z',
  },
  {
    id: '4',
    type: 'income',
    title: 'ขายของมือสอง',
    category: 'ทั่วไป',
    amount: 1500,
    entryDate: '2026-12-20',
    note: '',
    updatedAt: '2026-12-20T08:00:00.000Z',
  },
  {
    id: '5',
    type: 'expense',
    title: 'ค่าเดินทาง',
    category: 'ทั่วไป',
    amount: 500,
    entryDate: '2026-12-25',
    note: '',
    updatedAt: '2026-12-25T08:00:00.000Z',
  },
];

test('summarizeCashflowByCategory aggregates income, expense, net, and sorts descending', () => {
  const summary = summarizeCashflowByCategory(SAMPLE_ENTRIES);
  assert.equal(summary.totalIncome, 46500);
  assert.equal(summary.totalExpense, 700);
  assert.equal(summary.netBalance, 45800);
  assert.equal(summary.rows.length, 3);
  assert.equal(summary.rows[0]?.category, 'เงินเดือน');
  assert.equal(summary.rows[0]?.income, 45000);
  assert.equal(summary.rows[1]?.category, 'ทั่วไป');
  assert.equal(summary.rows[1]?.income, 1500);
  assert.equal(summary.rows[1]?.expense, 500);
  assert.equal(summary.rows[1]?.total, 2000);
  assert.equal(summary.rows[1]?.count, 2);
  assert.equal(summary.rows[2]?.category, 'อาหาร');
  assert.equal(summary.rows[2]?.expense, 200);
  assert.equal(summary.rows[2]?.count, 2);
});

test('filterCashflowByDateRange filters inclusively and returns empty on inverted range', () => {
  const janOnly = filterCashflowByDateRange(SAMPLE_ENTRIES, {
    start: '2027-01-01',
    end: '2027-01-31',
  });
  assert.equal(janOnly.length, 3);

  const exactDay = filterCashflowByDateRange(SAMPLE_ENTRIES, {
    start: '2027-01-02',
    end: '2027-01-02',
  });
  assert.equal(exactDay.length, 2);

  const inverted = filterCashflowByDateRange(SAMPLE_ENTRIES, {
    start: '2027-01-10',
    end: '2027-01-01',
  });
  assert.equal(inverted.length, 0);

  const all = filterCashflowByDateRange(SAMPLE_ENTRIES, { start: '', end: '' });
  assert.equal(all.length, SAMPLE_ENTRIES.length);
});

test('formatBaht handles positive, negative, and decimals', () => {
  assert.equal(formatBaht(1500), '฿1,500');
  assert.equal(formatBaht(-250.5), '-฿250.50');
  assert.equal(formatBaht(0), '฿0');
});
