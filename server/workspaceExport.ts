import { createHash } from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { resolveWorkspaceDir, resolveSafeFilePath, validateWorkspaceId } from './appBuilder.ts';

const SECRET_FILE_RE = /(?:^|\/)(?:\.env(?:\..+)?|.*\.pem|.*\.key|id_rsa|id_ed25519|credentials\.json|secrets\.json)$/i;
const SECRET_CONTENT_PATTERNS = [
  /AKIA[0-9A-Z]{16}/,
  /gh[pousr]_[A-Za-z0-9_]{30,}/,
  /AIza[0-9A-Za-z\-_]{35}/,
  /sk-[A-Za-z0-9]{20,}/,
  /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/,
];

// Standard CRC-32 (IEEE 802.3) table — zero external dependencies
const CRC_TABLE = new Uint32Array(256);
for (let i = 0; i < 256; i += 1) {
  let c = i;
  for (let j = 0; j < 8; j += 1) {
    c = (c & 1) !== 0 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  }
  CRC_TABLE[i] = c >>> 0;
}

export function crc32(buf: Buffer): number {
  let crc = 0xffffffff;
  for (let i = 0; i < buf.length; i += 1) {
    crc = CRC_TABLE[(crc ^ buf[i]) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

function dosDateTime(date: Date): { dosTime: number; dosDate: number } {
  const year = Math.max(1980, date.getFullYear());
  const month = date.getMonth() + 1;
  const day = date.getDate();
  const hours = date.getHours();
  const minutes = date.getMinutes();
  const seconds = Math.floor(date.getSeconds() / 2);
  return {
    dosTime: (hours << 11) | (minutes << 5) | seconds,
    dosDate: ((year - 1980) << 9) | (month << 5) | day,
  };
}

/**
 * Pure Node.js PKZIP archive creator (STORE method, CRC-32, UTF-8 filenames).
 * Requires zero external npm dependencies.
 */
export function buildZipBuffer(entries: Array<{ name: string; data: Buffer; mtime?: Date }>): Buffer {
  const localParts: Buffer[] = [];
  const centralParts: Buffer[] = [];
  let offset = 0;

  for (const entry of entries) {
    const nameBuf = Buffer.from(entry.name.replace(/\\/g, '/'), 'utf8');
    const data = entry.data;
    const sum = crc32(data);
    const { dosTime, dosDate } = dosDateTime(entry.mtime ?? new Date());

    // Local file header (30 bytes + filename)
    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0); // signature
    localHeader.writeUInt16LE(20, 4); // version needed
    localHeader.writeUInt16LE(0x0800, 6); // UTF-8 flag
    localHeader.writeUInt16LE(0, 8); // compression: STORE
    localHeader.writeUInt16LE(dosTime, 10);
    localHeader.writeUInt16LE(dosDate, 12);
    localHeader.writeUInt32LE(sum, 14);
    localHeader.writeUInt32LE(data.length, 18); // compressed size
    localHeader.writeUInt32LE(data.length, 22); // uncompressed size
    localHeader.writeUInt16LE(nameBuf.length, 26);
    localHeader.writeUInt16LE(0, 28); // extra len

    localParts.push(localHeader, nameBuf, data);

    // Central directory header (46 bytes + filename)
    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0); // signature
    centralHeader.writeUInt16LE(20, 4); // version made by
    centralHeader.writeUInt16LE(20, 6); // version needed
    centralHeader.writeUInt16LE(0x0800, 8); // UTF-8 flag
    centralHeader.writeUInt16LE(0, 10); // STORE
    centralHeader.writeUInt16LE(dosTime, 12);
    centralHeader.writeUInt16LE(dosDate, 14);
    centralHeader.writeUInt32LE(sum, 16);
    centralHeader.writeUInt32LE(data.length, 20);
    centralHeader.writeUInt32LE(data.length, 24);
    centralHeader.writeUInt16LE(nameBuf.length, 28);
    centralHeader.writeUInt16LE(0, 30); // extra len
    centralHeader.writeUInt16LE(0, 32); // comment len
    centralHeader.writeUInt16LE(0, 34); // disk start
    centralHeader.writeUInt16LE(0, 36); // internal attrs
    centralHeader.writeUInt32LE(0, 38); // external attrs
    centralHeader.writeUInt32LE(offset, 42); // relative offset

    centralParts.push(centralHeader, nameBuf);
    offset += localHeader.length + nameBuf.length + data.length;
  }

  const centralDir = Buffer.concat(centralParts);
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(0x06054b50, 0); // EOCD signature
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(entries.length, 8);
  eocd.writeUInt16LE(entries.length, 10);
  eocd.writeUInt32LE(centralDir.length, 12);
  eocd.writeUInt32LE(offset, 16);
  eocd.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDir, eocd]);
}

export interface WorkspaceZipExport {
  workspaceId: string;
  filename: string;
  buffer: Buffer;
  bytes: number;
  sha256: string;
  fileCount: number;
  skippedFiles: Array<{ path: string; reason: string }>;
}

export async function exportWorkspaceZip(workspaceIdRaw: string): Promise<WorkspaceZipExport> {
  const workspaceId = validateWorkspaceId(workspaceIdRaw);
  const wsReal = await resolveWorkspaceDir(workspaceId, false);
  const entries: Array<{ name: string; data: Buffer; mtime: Date }> = [];
  const skippedFiles: Array<{ path: string; reason: string }> = [];

  async function walk(dir: string, relBase: string) {
    const list = await fs.readdir(dir, { withFileTypes: true });
    for (const item of list) {
      if (item.name === '.zyrquen' || item.name === 'node_modules' || item.name === 'dist') {
        continue;
      }
      const rel = relBase ? `${relBase}/${item.name}` : item.name;
      if (item.isSymbolicLink()) {
        skippedFiles.push({ path: rel, reason: 'SYMLINK_EXCLUDED' });
        continue;
      }
      const full = path.join(dir, item.name);
      if (item.isDirectory()) {
        await walk(full, rel);
      } else if (item.isFile()) {
        if (SECRET_FILE_RE.test(rel)) {
          skippedFiles.push({ path: rel, reason: 'SECRET_FILE_EXCLUDED' });
          continue;
        }
        const { safeRel, fullPath } = await resolveSafeFilePath(wsReal, rel);
        const data = await fs.readFile(fullPath);
        const text = data.toString('utf8');
        if (SECRET_CONTENT_PATTERNS.some((re) => re.test(text))) {
          skippedFiles.push({ path: safeRel, reason: 'SECRET_CONTENT_EXCLUDED' });
          continue;
        }
        const st = await fs.stat(fullPath);
        entries.push({
          name: `${workspaceId}/${safeRel}`,
          data,
          mtime: st.mtime,
        });
      }
    }
  }

  await walk(wsReal, '');
  entries.sort((a, b) => a.name.localeCompare(b.name));

  const buffer = buildZipBuffer(entries);
  const sha256 = createHash('sha256').update(buffer).digest('hex');

  return {
    workspaceId,
    filename: `${workspaceId}.zip`,
    buffer,
    bytes: buffer.length,
    sha256,
    fileCount: entries.length,
    skippedFiles,
  };
}
