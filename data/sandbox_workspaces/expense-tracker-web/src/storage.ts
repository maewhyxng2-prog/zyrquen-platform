import type { CashflowEntry } from './types';

const STORAGE_KEY = 'zyrquen_expense_tracker_web_v1';

export function loadRecords(): CashflowEntry[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as CashflowEntry[]) : [];
  } catch {
    return [];
  }
}

export function saveRecords(records: CashflowEntry[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
}
