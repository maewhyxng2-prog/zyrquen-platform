export type ShortcutCategory = 'status' | 'workflow' | 'builder' | 'evidence';

export interface PromptShortcut {
  id: string;
  command: string;
  label: string;
  description: string;
  category: ShortcutCategory;
  prompt: string;
  /** True only for safe read-only commands; false inserts into composer for review/attachment first. */
  autoSend: boolean;
}

export interface AttachedArtifact {
  id: string;
  source: 'workspace' | 'local';
  workspaceFileId?: string;
  projectId?: string;
  name: string;
  folder?: string;
  format: string;
  sizeBytes: number;
  contentPreview: string;
  isDemoData: boolean;
}

export const MAX_ATTACHMENTS = 5;
export const MAX_LOCAL_ATTACHMENT_BYTES = 256 * 1024;
export const MAX_PREVIEW_CHARS = 4000;
export const ALLOWED_LOCAL_EXTENSIONS = [
  '.md',
  '.txt',
  '.json',
  '.csv',
  '.ts',
  '.tsx',
  '.js',
  '.jsx',
  '.py',
  '.sql',
  '.yaml',
  '.yml',
] as const;

export const SHORTCUT_CATEGORIES: ReadonlyArray<{ id: 'all' | ShortcutCategory; label: string }> = [
  { id: 'all', label: 'ทั้งหมด' },
  { id: 'status', label: 'ตรวจระบบ' },
  { id: 'workflow', label: 'Planner' },
  { id: 'builder', label: 'App Builder' },
  { id: 'evidence', label: 'หลักฐาน' },
];

export const AGENT_PROMPT_SHORTCUTS: ReadonlyArray<PromptShortcut> = [
  {
    id: 'status',
    command: '/status',
    label: 'สถานะระบบ',
    description: 'ตรวจสถานะ Workspace และ Terminal Backend จริง',
    category: 'status',
    prompt: 'สถานะ',
    autoSend: true,
  },
  {
    id: 'tools',
    command: '/tools',
    label: 'รายการเครื่องมือ',
    description: 'แสดง Registered Tools และสิทธิ์ Read/Write',
    category: 'status',
    prompt: 'เครื่องมือ',
    autoSend: true,
  },
  {
    id: 'history',
    command: '/history',
    label: 'ประวัติงาน',
    description: 'ดึงประวัติ Workflow Runs และ Terminal Audit ล่าสุด',
    category: 'evidence',
    prompt: 'ประวัติ',
    autoSend: true,
  },
  {
    id: 'evidence',
    command: '/evidence',
    label: 'หลักฐานไฟล์',
    description: 'ตรวจรายการไฟล์และสถานะ Git ของโปรเจกต์ที่เลือก',
    category: 'evidence',
    prompt: 'หลักฐาน',
    autoSend: true,
  },
  {
    id: 'inspect',
    command: '/inspect',
    label: 'ตรวจสอบโปรเจกต์',
    description: 'ให้ Planner วางแผน inspect project พร้อมไฟล์ที่แนบ',
    category: 'workflow',
    prompt: 'inspect project',
    autoSend: false,
  },
  {
    id: 'validate',
    command: '/validate',
    label: 'ตรวจความถูกต้อง',
    description: 'วางแผน validate project ผ่าน Registered Tools',
    category: 'workflow',
    prompt: 'validate project',
    autoSend: false,
  },
  {
    id: 'analytics',
    command: '/analytics',
    label: 'วิเคราะห์โปรเจกต์',
    description: 'วางแผนสรุปสถิติและโครงสร้างของโปรเจกต์',
    category: 'workflow',
    prompt: 'project analytics',
    autoSend: false,
  },
  {
    id: 'app-expense',
    command: '/app-expense',
    label: 'สร้างแอปรายรับรายจ่าย',
    description: 'สร้าง AppBuilder Plan (ยังไม่เขียนไฟล์จนกดอนุมัติ)',
    category: 'builder',
    prompt: 'สร้างแอปจัดการรายรับรายจ่าย มีหน้า Dashboard เพิ่มรายการ ค้นหา และบันทึกข้อมูล',
    autoSend: false,
  },
  {
    id: 'app-inventory',
    command: '/app-inventory',
    label: 'สร้างแอปจัดการสินค้า',
    description: 'สร้าง AppBuilder Plan สำหรับ SKU ราคา และสต็อก',
    category: 'builder',
    prompt: 'สร้างแอปจัดการสินค้าในร้านค้า มี SKU ราคา สต็อก หมวดหมู่ ค้นหา และ Dashboard',
    autoSend: false,
  },
];

export function formatDurationMs(ms: number): string {
  if (!Number.isFinite(ms) || ms < 0) return '0 ms';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1)}s`;
}

export function formatCompactBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function isAllowedLocalFileName(fileName: string): boolean {
  const lower = fileName.trim().toLowerCase();
  return ALLOWED_LOCAL_EXTENSIONS.some((ext) => lower.endsWith(ext));
}

export function inferFormatFromFileName(fileName: string): string {
  const lower = fileName.trim().toLowerCase();
  if (lower.endsWith('.json')) return 'json';
  if (lower.endsWith('.csv')) return 'csv';
  if (lower.endsWith('.md')) return 'markdown';
  if (lower.endsWith('.ts') || lower.endsWith('.tsx')) return 'typescript';
  if (lower.endsWith('.js') || lower.endsWith('.jsx')) return 'javascript';
  if (lower.endsWith('.py')) return 'python';
  if (lower.endsWith('.sql')) return 'sql';
  if (lower.endsWith('.yaml') || lower.endsWith('.yml')) return 'yaml';
  return 'text';
}
