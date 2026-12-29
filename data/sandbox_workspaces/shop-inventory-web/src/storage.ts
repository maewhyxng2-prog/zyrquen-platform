import type { ProductItem } from './types';

const STORAGE_KEY = 'zyrquen_shop_inventory_web_v1';

export function loadRecords(): ProductItem[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? (parsed as ProductItem[]) : [];
  } catch {
    return [];
  }
}

export function saveRecords(records: ProductItem[]): void {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
}
