export interface DriveSourcePreset {
  id: string;
  kind: 'folder' | 'file';
  label: string;
  url: string;
  description: string;
}

export const PINNED_DRIVE_SOURCES: readonly DriveSourcePreset[] = [
  {
    id: '1NHfC5xa-v6wsNNop5JXe2B7Rvj1DfoSU',
    kind: 'folder',
    label: 'โฟลเดอร์หลัก 1 (1NHfC5...)',
    url: 'https://drive.google.com/drive/folders/1NHfC5xa-v6wsNNop5JXe2B7Rvj1DfoSU',
    description: 'โฟลเดอร์เป้าหมายหลักจาก Google Drive',
  },
  {
    id: '1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ',
    kind: 'file',
    label: 'ไฟล์เป้าหมาย 1 (1WV1BQ...)',
    url: 'https://drive.google.com/file/d/1WV1BQzQ6R2rvmtpZrm--MXbi2h3g8vRZ/view?usp=drivesdk',
    description: 'ไฟล์สำคัญที่ส่งมาโดยตรง #1',
  },
  {
    id: '1GdzQJ5CK8oHCnMNcw36-Yj3NMBHZ6Gvb',
    kind: 'folder',
    label: 'โฟลเดอร์หลัก 2 (1GdzQJ...)',
    url: 'https://drive.google.com/drive/folders/1GdzQJ5CK8oHCnMNcw36-Yj3NMBHZ6Gvb',
    description: 'โฟลเดอร์เป้าหมายหลักจาก Google Drive #2',
  },
  {
    id: '1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj',
    kind: 'file',
    label: 'ไฟล์เป้าหมาย 2 (1G-dxP...)',
    url: 'https://drive.google.com/file/d/1G-dxPXwrQQDMaamVIpGj0uKqcsxyYagj/view?usp=drivesdk',
    description: 'ไฟล์สำคัญที่ส่งมาโดยตรง #2',
  },
] as const;

export const PINNED_FILE_IDS = new Set<string>(
  PINNED_DRIVE_SOURCES.filter((s) => s.kind === 'file').map((s) => s.id)
);

export const PINNED_FOLDER_IDS = new Set<string>(
  PINNED_DRIVE_SOURCES.filter((s) => s.kind === 'folder').map((s) => s.id)
);

const DRIVE_ID_RE = /^[a-zA-Z0-9_-]{10,128}$/;
const DRIVE_API_BASE = 'https://www.googleapis.com/drive/v3';
const MAX_PREVIEW_BYTES = 512 * 1024;

export class DriveApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export interface DriveOwner {
  displayName?: string;
  emailAddress?: string;
  photoLink?: string;
}

export interface DriveRawFile {
  id: string;
  name: string;
  mimeType: string;
  size?: string;
  modifiedTime?: string;
  createdTime?: string;
  webViewLink?: string;
  iconLink?: string;
  starred?: boolean;
  parents?: string[];
  description?: string;
  owners?: DriveOwner[];
}

export type DriveItemCategory = 'documents' | 'code_data' | 'folders' | 'media_binary';

export interface ScoredDriveItem extends DriveRawFile {
  sourceLabel: string;
  sourceFolderId?: string;
  isPinnedTarget: boolean;
  isFolder: boolean;
  sizeBytes: number | null;
  category: DriveItemCategory;
  priorityScore: number;
  isImportant: boolean;
  priorityReasons: string[];
}

export interface DriveAboutInfo {
  user: {
    displayName?: string;
    emailAddress?: string;
    photoLink?: string;
  };
  storageQuota?: {
    limit?: string;
    usage?: string;
    usageInDrive?: string;
  };
}

export interface DriveContentPreview {
  readable: boolean;
  truncated: boolean;
  formatLabel: string;
  content: string;
  byteLength: number;
  note?: string;
}

export interface ParsedDriveTarget {
  id: string;
  kind: 'folder' | 'file' | 'unknown';
}

export function parseDriveUrlOrId(raw: string): ParsedDriveTarget | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;

  if (DRIVE_ID_RE.test(trimmed)) {
    return {
      id: trimmed,
      kind: PINNED_FOLDER_IDS.has(trimmed) ? 'folder' : PINNED_FILE_IDS.has(trimmed) ? 'file' : 'unknown',
    };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return null;
  }

  const host = parsed.hostname.toLowerCase();
  if (
    host !== 'drive.google.com' &&
    host !== 'docs.google.com' &&
    !host.endsWith('.drive.google.com')
  ) {
    return null;
  }

  const folderMatch = parsed.pathname.match(/\/folders\/([a-zA-Z0-9_-]{10,128})/);
  if (folderMatch && DRIVE_ID_RE.test(folderMatch[1])) {
    return { id: folderMatch[1], kind: 'folder' };
  }

  const fileMatch = parsed.pathname.match(/\/(?:file|document|spreadsheets|presentation|forms)\/d\/([a-zA-Z0-9_-]{10,128})/);
  if (fileMatch && DRIVE_ID_RE.test(fileMatch[1])) {
    return { id: fileMatch[1], kind: 'file' };
  }

  const queryId = parsed.searchParams.get('id');
  if (queryId && DRIVE_ID_RE.test(queryId)) {
    return { id: queryId, kind: 'unknown' };
  }

  return null;
}

export function isGoogleFolderMime(mimeType: string): boolean {
  return mimeType === 'application/vnd.google-apps.folder';
}

const HIGH_SIGNAL_NAME_RE =
  /(readme|spec|plan|report|manifest|summary|important|core|main|config|schema|dataset|benchmark|audit|repair|zyrquen|guide|manual|architecture|changelog|notes|สำคัญ|สรุป|แผน|รายงาน|คู่มือ|ข้อมูล)/i;

const DOC_MIME_SET = new Set([
  'application/vnd.google-apps.document',
  'application/vnd.google-apps.presentation',
  'application/pdf',
  'text/markdown',
  'text/plain',
  'application/msword',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
]);

const CODE_DATA_MIME_SET = new Set([
  'application/vnd.google-apps.spreadsheet',
  'application/vnd.google-apps.script',
  'application/json',
  'text/csv',
  'text/tab-separated-values',
  'application/xml',
  'text/xml',
  'text/yaml',
  'application/x-yaml',
  'application/javascript',
  'text/javascript',
  'application/typescript',
  'text/x-python',
  'application/sql',
]);

const CODE_DATA_EXT_RE =
  /\.(py|ts|tsx|js|jsx|json|jsonl|csv|tsv|sql|yaml|yml|toml|ini|env|sh|ps1|xml|html|css|ipynb|parquet|log)$/i;
const DOC_EXT_RE = /\.(md|markdown|txt|pdf|doc|docx|rtf|ppt|pptx)$/i;

export function categorizeDriveMime(name: string, mimeType: string): DriveItemCategory {
  if (isGoogleFolderMime(mimeType)) return 'folders';
  if (CODE_DATA_MIME_SET.has(mimeType) || CODE_DATA_EXT_RE.test(name)) return 'code_data';
  if (DOC_MIME_SET.has(mimeType) || DOC_EXT_RE.test(name)) return 'documents';
  if (mimeType.startsWith('text/')) return 'documents';
  return 'media_binary';
}

export function scoreDriveItemImportance(
  raw: DriveRawFile,
  context: { sourceLabel: string; sourceFolderId?: string }
): ScoredDriveItem {
  const isFolder = isGoogleFolderMime(raw.mimeType);
  const isPinnedTarget = PINNED_FILE_IDS.has(raw.id) || PINNED_FOLDER_IDS.has(raw.id);
  const category = categorizeDriveMime(raw.name || '', raw.mimeType || '');
  const parsedSize = raw.size !== undefined ? Number(raw.size) : NaN;
  const sizeBytes = Number.isFinite(parsedSize) ? parsedSize : null;

  let score = 0;
  const reasons: string[] = [];

  if (isPinnedTarget) {
    score += 48;
    reasons.push('ไฟล์เป้าหมายที่ส่งมา');
  }
  if (raw.starred) {
    score += 24;
    reasons.push('ติดดาวใน Drive');
  }
  if (category === 'code_data') {
    score += 24;
    reasons.push('โค้ด/ข้อมูล/ตาราง');
  } else if (category === 'documents') {
    score += 22;
    reasons.push('เอกสาร/สเปก/รายงาน');
  } else if (category === 'folders') {
    score += 12;
  }

  if (HIGH_SIGNAL_NAME_RE.test(raw.name || '')) {
    score += 22;
    reasons.push('ชื่อไฟล์สำคัญ');
  }

  if (raw.description && raw.description.trim().length > 0) {
    score += 8;
    reasons.push('มีคำอธิบายกำกับ');
  }

  if (raw.modifiedTime) {
    const modMs = Date.parse(raw.modifiedTime);
    if (!Number.isNaN(modMs)) {
      const daysOld = (Date.now() - modMs) / (1000 * 60 * 60 * 24);
      if (daysOld <= 7) {
        score += 14;
        reasons.push('อัปเดตใน 7 วัน');
      } else if (daysOld <= 30) {
        score += 8;
        reasons.push('อัปเดตล่าสุด');
      }
    }
  }

  const clamped = Math.min(100, score);
  const isImportant = isPinnedTarget || Boolean(raw.starred) || (!isFolder && clamped >= 40) || clamped >= 50;

  return {
    ...raw,
    sourceLabel: context.sourceLabel,
    sourceFolderId: context.sourceFolderId,
    isPinnedTarget,
    isFolder,
    sizeBytes,
    category,
    priorityScore: clamped,
    isImportant,
    priorityReasons: reasons.length > 0 ? reasons : isFolder ? ['โฟลเดอร์'] : ['ไฟล์ทั่วไป'],
  };
}

async function driveJsonFetch<T>(accessToken: string, path: string): Promise<T> {
  const res = await fetch(`${DRIVE_API_BASE}${path}`, {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
  const data = (await res.json().catch(() => ({}))) as {
    error?: { message?: string; code?: number };
  } & T;

  if (!res.ok) {
    const message =
      data?.error?.message ||
      (res.status === 401
        ? 'สิทธิ์การเชื่อมต่อ Google Drive หมดอายุ กรุณาเข้าสู่ระบบใหม่'
        : res.status === 403
          ? 'บัญชี Google นี้ยังไม่มีสิทธิ์เข้าถึงรายการดังกล่าว'
          : res.status === 404
            ? 'ไม่พบไฟล์หรือโฟลเดอร์นี้ใน Google Drive'
            : `Google Drive API Error (${res.status})`);
    throw new DriveApiError(message, res.status);
  }

  return data;
}

export async function fetchDriveAbout(accessToken: string): Promise<DriveAboutInfo> {
  return driveJsonFetch<DriveAboutInfo>(
    accessToken,
    '/about?fields=user(displayName,emailAddress,photoLink),storageQuota(limit,usage,usageInDrive)'
  );
}

export async function fetchDriveFileMetadata(
  accessToken: string,
  fileId: string
): Promise<DriveRawFile> {
  if (!DRIVE_ID_RE.test(fileId)) {
    throw new DriveApiError('รหัสไฟล์ Google Drive ไม่ถูกต้อง', 400);
  }
  const fields = encodeURIComponent(
    'id,name,mimeType,size,modifiedTime,createdTime,webViewLink,iconLink,starred,parents,description,owners(displayName,emailAddress,photoLink)'
  );
  return driveJsonFetch<DriveRawFile>(
    accessToken,
    `/files/${encodeURIComponent(fileId)}?fields=${fields}&supportsAllDrives=true`
  );
}

export async function listDriveFolderFiles(
  accessToken: string,
  folderId: string,
  pageSize = 100
): Promise<DriveRawFile[]> {
  if (!DRIVE_ID_RE.test(folderId)) {
    throw new DriveApiError('รหัสโฟลเดอร์ Google Drive ไม่ถูกต้อง', 400);
  }
  const q = encodeURIComponent(`'${folderId}' in parents and trashed = false`);
  const fields = encodeURIComponent(
    'files(id,name,mimeType,size,modifiedTime,createdTime,webViewLink,iconLink,starred,parents,description,owners(displayName,emailAddress,photoLink))'
  );
  const orderBy = encodeURIComponent('starred desc,modifiedTime desc,name');
  const data = await driveJsonFetch<{ files?: DriveRawFile[] }>(
    accessToken,
    `/files?q=${q}&fields=${fields}&orderBy=${orderBy}&pageSize=${Math.min(Math.max(pageSize, 10), 200)}&supportsAllDrives=true&includeItemsFromAllDrives=true`
  );
  return Array.isArray(data.files) ? data.files : [];
}

export interface PriorityBundleResult {
  items: ScoredDriveItem[];
  sourceErrors: Array<{ sourceId: string; label: string; message: string; status: number }>;
  authExpired: boolean;
}

export async function fetchPriorityBundle(
  accessToken: string,
  sources: readonly DriveSourcePreset[] = PINNED_DRIVE_SOURCES
): Promise<PriorityBundleResult> {
  const byId = new Map<string, ScoredDriveItem>();
  const sourceErrors: PriorityBundleResult['sourceErrors'] = [];
  let authExpired = false;

  const jobs = sources.map(async (source) => {
    try {
      if (source.kind === 'folder') {
        const [folderMeta, children] = await Promise.all([
          fetchDriveFileMetadata(accessToken, source.id).catch(() => null),
          listDriveFolderFiles(accessToken, source.id, 100),
        ]);
        const folderLabel = folderMeta?.name || source.label;
        for (const child of children) {
          const scored = scoreDriveItemImportance(child, {
            sourceLabel: folderLabel,
            sourceFolderId: source.id,
          });
          const existing = byId.get(scored.id);
          if (!existing || scored.priorityScore > existing.priorityScore) {
            byId.set(scored.id, scored);
          }
        }
      } else {
        const meta = await fetchDriveFileMetadata(accessToken, source.id);
        const scored = scoreDriveItemImportance(meta, {
          sourceLabel: 'ไฟล์เป้าหมายที่ปักหมุด',
        });
        const existing = byId.get(scored.id);
        if (!existing || scored.priorityScore > existing.priorityScore) {
          byId.set(scored.id, scored);
        }
      }
    } catch (err) {
      const status = err instanceof DriveApiError ? err.status : 500;
      if (status === 401) authExpired = true;
      sourceErrors.push({
        sourceId: source.id,
        label: source.label,
        message: err instanceof Error ? err.message : 'ไม่สามารถดึงข้อมูลจากแหล่งนี้ได้',
        status,
      });
    }
  });

  await Promise.all(jobs);

  const items = Array.from(byId.values()).sort((a, b) => {
    if (b.priorityScore !== a.priorityScore) return b.priorityScore - a.priorityScore;
    const ta = a.modifiedTime ? Date.parse(a.modifiedTime) : 0;
    const tb = b.modifiedTime ? Date.parse(b.modifiedTime) : 0;
    return tb - ta;
  });

  return { items, sourceErrors, authExpired };
}

function getGoogleWorkspaceExportConfig(
  mimeType: string
): { exportMime: string; formatLabel: string } | null {
  switch (mimeType) {
    case 'application/vnd.google-apps.document':
      return { exportMime: 'text/plain', formatLabel: 'Google Docs (Text)' };
    case 'application/vnd.google-apps.spreadsheet':
      return { exportMime: 'text/csv', formatLabel: 'Google Sheets (CSV)' };
    case 'application/vnd.google-apps.presentation':
      return { exportMime: 'text/plain', formatLabel: 'Google Slides (Text)' };
    case 'application/vnd.google-apps.script':
      return { exportMime: 'application/vnd.google-apps.script+json', formatLabel: 'Apps Script JSON' };
    case 'application/vnd.google-apps.drawing':
      return { exportMime: 'image/svg+xml', formatLabel: 'Google Drawing (SVG)' };
    default:
      return null;
  }
}

function isTextReadableMimeOrName(name: string, mimeType: string): boolean {
  if (mimeType.startsWith('text/')) return true;
  if (
    mimeType === 'application/json' ||
    mimeType === 'application/xml' ||
    mimeType === 'application/javascript' ||
    mimeType === 'application/typescript' ||
    mimeType === 'application/x-yaml' ||
    mimeType === 'application/sql'
  ) {
    return true;
  }
  return /\.(txt|md|markdown|json|jsonl|csv|tsv|py|ts|tsx|js|jsx|sql|yaml|yml|xml|html|css|log|sh|toml|ini|ipynb)$/i.test(
    name
  );
}

export async function readDriveFileContent(
  accessToken: string,
  file: Pick<DriveRawFile, 'id' | 'name' | 'mimeType' | 'size'>
): Promise<DriveContentPreview> {
  if (!DRIVE_ID_RE.test(file.id)) {
    throw new DriveApiError('รหัสไฟล์ไม่ถูกต้อง', 400);
  }
  if (isGoogleFolderMime(file.mimeType)) {
    return {
      readable: false,
      truncated: false,
      formatLabel: 'Google Drive Folder',
      content: '',
      byteLength: 0,
      note: 'รายการนี้เป็นโฟลเดอร์ กด "เปิดดูในโฟลเดอร์" เพื่อแสดงรายการไฟล์ภายใน',
    };
  }

  const exportCfg = getGoogleWorkspaceExportConfig(file.mimeType);
  if (exportCfg) {
    const res = await fetch(
      `${DRIVE_API_BASE}/files/${encodeURIComponent(file.id)}/export?mimeType=${encodeURIComponent(exportCfg.exportMime)}`,
      { headers: { Authorization: `Bearer ${accessToken}` } }
    );
    if (!res.ok) {
      const errJson = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
      throw new DriveApiError(
        errJson?.error?.message || `ไม่สามารถส่งออกไฟล์ประเภทนี้ได้ (${res.status})`,
        res.status
      );
    }
    const text = await res.text();
    const truncated = text.length > MAX_PREVIEW_BYTES;
    return {
      readable: true,
      truncated,
      formatLabel: exportCfg.formatLabel,
      content: truncated ? text.slice(0, MAX_PREVIEW_BYTES) : text,
      byteLength: new TextEncoder().encode(text).byteLength,
    };
  }

  if (!isTextReadableMimeOrName(file.name, file.mimeType)) {
    return {
      readable: false,
      truncated: false,
      formatLabel: file.mimeType || 'Binary File',
      content: '',
      byteLength: file.size ? Number(file.size) || 0 : 0,
      note: 'ไฟล์นี้เป็นรูปแบบไบนารีหรือสื่อมัลติมีเดีย (เช่น PDF, รูปภาพ, ZIP) สามารถดาวน์โหลดหรือเปิดดูต้นฉบับบน Google Drive ได้โดยตรง',
    };
  }

  const res = await fetch(
    `${DRIVE_API_BASE}/files/${encodeURIComponent(file.id)}?alt=media&supportsAllDrives=true`,
    {
      headers: {
        Authorization: `Bearer ${accessToken}`,
        Range: `bytes=0-${MAX_PREVIEW_BYTES - 1}`,
      },
    }
  );

  if (!res.ok && res.status !== 206) {
    const errJson = (await res.json().catch(() => ({}))) as { error?: { message?: string } };
    throw new DriveApiError(
      errJson?.error?.message || `ไม่สามารถดาวน์โหลดเนื้อหาไฟล์ได้ (${res.status})`,
      res.status
    );
  }

  const text = await res.text();
  const totalBytes = file.size ? Number(file.size) || text.length : text.length;
  const truncated = res.status === 206 || totalBytes > MAX_PREVIEW_BYTES;

  return {
    readable: true,
    truncated,
    formatLabel: file.mimeType || 'Text',
    content: text,
    byteLength: totalBytes,
  };
}

export async function downloadDriveFileBlob(
  accessToken: string,
  file: Pick<DriveRawFile, 'id' | 'name' | 'mimeType'>
): Promise<{ blob: Blob; downloadName: string }> {
  const exportCfg = getGoogleWorkspaceExportConfig(file.mimeType);
  const url = exportCfg
    ? `${DRIVE_API_BASE}/files/${encodeURIComponent(file.id)}/export?mimeType=${encodeURIComponent(exportCfg.exportMime)}`
    : `${DRIVE_API_BASE}/files/${encodeURIComponent(file.id)}?alt=media&supportsAllDrives=true`;

  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!res.ok) {
    throw new DriveApiError(`ดาวน์โหลดไฟล์ไม่สำเร็จ (${res.status})`, res.status);
  }
  const blob = await res.blob();
  let downloadName = file.name || `drive-${file.id}`;
  if (exportCfg) {
    const ext = exportCfg.exportMime === 'text/csv' ? '.csv' : '.txt';
    if (!downloadName.toLowerCase().endsWith(ext)) {
      downloadName = `${downloadName}${ext}`;
    }
  }
  return { blob, downloadName };
}

export function sanitizeWorkspaceArtifactFilename(name: string, mimeType: string): string {
  const leafName = (name || 'drive-import').split(/[\\/]/).pop() || 'drive-import';
  const withoutExt = leafName.replace(/\.[a-zA-Z0-9]{1,8}$/, '');
  const cleanedBase = withoutExt
    .replace(/\.\.+/g, '-')
    .replace(/[^a-zA-Z0-9_-]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 64);

  const base = cleanedBase || 'drive-import';
  if (mimeType === 'application/vnd.google-apps.spreadsheet' || /\.csv$/i.test(leafName)) {
    return `${base}.csv`;
  }
  if (mimeType === 'application/json' || /\.json$/i.test(leafName)) {
    return `${base}.json`;
  }
  if (/\.md$/i.test(leafName)) {
    return `${base}.md`;
  }
  return `${base}.txt`;
}

export function formatBytesCompact(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}
