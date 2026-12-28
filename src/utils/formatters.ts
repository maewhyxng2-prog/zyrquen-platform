import type { ActivityCategory, FileFolder, ProjectStatus, ResourceCategory } from '../types/zyrquen';

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  const exp = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const val = bytes / Math.pow(1024, exp);
  return `${val >= 100 || exp === 0 ? val.toFixed(0) : val.toFixed(1)} ${units[exp]}`;
}

export function formatThaiDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat('th-TH', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  }).format(date);
}

export function formatThaiDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat('th-TH', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function getProjectStatusLabel(status: ProjectStatus): string {
  switch (status) {
    case 'active':
      return 'กำลังดำเนินการ';
    case 'draft':
      return 'แบบร่าง';
    case 'paused':
      return 'พักชั่วคราว';
    case 'completed':
      return 'เสร็จสิ้น';
  }
}

export function getProjectStatusTone(status: ProjectStatus): string {
  switch (status) {
    case 'active':
      return 'text-[#7aa7d9]';
    case 'draft':
      return 'text-[#9aa7b8]';
    case 'paused':
      return 'text-[#d4a35d]';
    case 'completed':
      return 'text-[#64b891]';
  }
}

export function getFolderLabel(folder: FileFolder): string {
  switch (folder) {
    case 'documents':
      return 'เอกสาร';
    case 'datasets':
      return 'ชุดข้อมูล';
    case 'templates':
      return 'เทมเพลต';
    case 'notes':
      return 'บันทึก';
  }
}

export function getResourceCategoryLabel(category: ResourceCategory): string {
  switch (category) {
    case 'document':
      return 'เอกสาร';
    case 'dataset':
      return 'ชุดข้อมูล';
    case 'template':
      return 'เทมเพลต';
    case 'reference':
      return 'ไฟล์อ้างอิง';
  }
}

export function getActivityCategoryLabel(category: ActivityCategory): string {
  switch (category) {
    case 'project':
      return 'โปรเจกต์';
    case 'file':
      return 'เอกสารและไฟล์';
    case 'resource':
      return 'ทรัพยากร';
    case 'tool':
      return 'เครื่องมือ';
    case 'settings':
      return 'การตั้งค่า';
  }
}

export function parseCsvRows(raw: string): { headers: string[]; rows: string[][] } {
  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
  if (lines.length === 0) return { headers: [], rows: [] };

  const parseLine = (line: string): string[] => {
    const cells: string[] = [];
    let current = '';
    let inQuotes = false;
    for (let i = 0; i < line.length; i += 1) {
      const ch = line[i];
      if (ch === '"') {
        if (inQuotes && line[i + 1] === '"') {
          current += '"';
          i += 1;
        } else {
          inQuotes = !inQuotes;
        }
      } else if (ch === ',' && !inQuotes) {
        cells.push(current.trim());
        current = '';
      } else {
        current += ch;
      }
    }
    cells.push(current.trim());
    return cells;
  };

  const headers = parseLine(lines[0]);
  const rows = lines.slice(1).map(parseLine);
  return { headers, rows };
}

export function getTextStats(content: string) {
  const trimmed = content.trim();
  const characters = content.length;
  const lines = content === '' ? 0 : content.split(/\r?\n/).length;
  const words = trimmed === '' ? 0 : trimmed.split(/\s+/).length;
  const estimatedBytes = new Blob([content]).size;
  return { characters, lines, words, estimatedBytes };
}

export function triggerFileDownload(filename: string, content: string, mimeType: string): void {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  document.body.removeChild(anchor);
  URL.revokeObjectURL(url);
}

export function createId(prefix: string): string {
  const random = Math.random().toString(36).slice(2, 8);
  return `${prefix}-${Date.now().toString(36)}-${random}`;
}
