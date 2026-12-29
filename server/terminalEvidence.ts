import { execFile } from 'node:child_process';
import { createHash } from 'node:crypto';
import { lstat, readdir, readFile, realpath } from 'node:fs/promises';
import path from 'node:path';
import { findExecutableSync } from './resourceLimits.ts';

const SECRET_RULES: ReadonlyArray<{ pattern: RegExp; replacement: string }> = [
  {
    pattern:
      /(\b(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|auth[_-]?token|database[_-]?url|private[_-]?key)\s*[=:]\s*)([^\s"']+|"[^"]*"|'[^']*')/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern:
      /(--?(?:password|token|api-key|apikey|secret|auth)\s+)([^\s"']+|"[^"]*"|'[^']*')/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern: /(Authorization\s*:\s*Bearer\s+)([^\s"']+)/gi,
    replacement: '$1[REDACTED]',
  },
  {
    pattern:
      /\b(sk-[a-zA-Z0-9_-]{12,}|AIza[0-9A-Za-z_-]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|eyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,})\b/g,
    replacement: '[REDACTED]',
  },
];

export function redactCommandSecrets(raw: string): { sanitized: string; redacted: boolean } {
  let sanitized = raw;
  let redacted = false;
  for (const rule of SECRET_RULES) {
    const next = sanitized.replace(rule.pattern, rule.replacement);
    if (next !== sanitized) {
      redacted = true;
      sanitized = next;
    }
  }
  return { sanitized, redacted };
}

export function ownerNamespaceSegment(ownerSubject: string): string {
  const trimmed = typeof ownerSubject === 'string' ? ownerSubject.trim() : '';
  if (!trimmed) {
    throw new Error('AUTH_IDENTITY_MISSING');
  }
  const digest = createHash('sha256').update(trimmed, 'utf8').digest('hex').slice(0, 32);
  return `owner_${digest}`;
}

export function buildOwnerEvidenceRelativeCwd(
  ownerSubject: string,
  projectId: string,
  folder?: string,
): string {
  const ownerKey = ownerNamespaceSegment(ownerSubject);
  const cleanFolder = typeof folder === 'string' ? folder.trim() : '';
  return cleanFolder
    ? `owners/${ownerKey}/projects/${projectId}/${cleanFolder}`
    : `owners/${ownerKey}/projects/${projectId}`;
}

function isInsideRoot(rootReal: string, targetReal: string): boolean {
  const relative = path.relative(rootReal, targetReal);
  return (
    relative === '' ||
    (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative))
  );
}

const SKIP_DIRS = new Set(['node_modules', '.git', 'dist', 'build', '.cache']);
const MAX_EVIDENCE_FILES = 50;
const MAX_FILE_BYTES_FOR_HASH = 2 * 1024 * 1024;
const MAX_DIFF_BYTES = 64 * 1024;
const MAX_DEPTH = 4;

export interface WorkspaceFileDigest {
  path: string;
  sizeBytes: number;
  sha256: string | null;
  skippedReason?: string;
}

export interface WorkspaceEvidenceResult {
  ok: true;
  projectId: string;
  cwd: string;
  files: WorkspaceFileDigest[];
  truncated: boolean;
  git: {
    available: boolean;
    statusShort: string[];
    diff: string;
    diffTruncated: boolean;
    diffRedacted: boolean;
  };
  generatedAt: string;
}

export interface WorkspaceEvidenceError {
  ok: false;
  code: 'WORKSPACE_ROOT_NOT_CONFIGURED' | 'CWD_OUTSIDE_WORKSPACE' | 'WORKSPACE_CWD_UNAVAILABLE';
  message: string;
}

function runGitReadOnly(
  gitBin: string,
  args: string[],
  cwd: string,
): Promise<{ ok: boolean; stdout: string; truncated: boolean }> {
  return new Promise((resolve) => {
    execFile(
      gitBin,
      args,
      {
        cwd,
        timeout: 4_000,
        maxBuffer: MAX_DIFF_BYTES + 4_096,
        env: { PATH: process.env.PATH ?? '', GIT_OPTIONAL_LOCKS: '0' },
      },
      (error, stdout) => {
        const text = String(stdout ?? '');
        const buf = Buffer.from(text, 'utf8');
        if (error) {
          resolve({ ok: false, stdout: '', truncated: false });
          return;
        }
        if (buf.length > MAX_DIFF_BYTES) {
          resolve({
            ok: true,
            stdout: buf.subarray(0, MAX_DIFF_BYTES).toString('utf8'),
            truncated: true,
          });
          return;
        }
        resolve({ ok: true, stdout: text, truncated: false });
      },
    );
  });
}

const HASH_CONCURRENCY = 6;

interface DiscoveredFile {
  relPath: string;
  fileReal: string;
  sizeBytes: number;
}

async function discoverWorkspaceFiles(
  rootReal: string,
  targetReal: string,
  currentDir: string,
  depth: number,
  out: DiscoveredFile[],
): Promise<boolean> {
  if (depth > MAX_DEPTH || out.length >= MAX_EVIDENCE_FILES) return out.length >= MAX_EVIDENCE_FILES;
  let entries;
  try {
    entries = await readdir(currentDir, { withFileTypes: true });
  } catch {
    return false;
  }
  entries.sort((a, b) => a.name.localeCompare(b.name));
  let truncated = false;
  for (const entry of entries) {
    if (out.length >= MAX_EVIDENCE_FILES) return true;
    if (entry.name.startsWith('.') && entry.name !== '.env.example') continue;
    const fullPath = path.join(currentDir, entry.name);
    let info;
    try {
      info = await lstat(fullPath);
    } catch {
      continue;
    }
    if (info.isSymbolicLink()) continue;
    if (info.isDirectory()) {
      if (SKIP_DIRS.has(entry.name)) continue;
      if (await discoverWorkspaceFiles(rootReal, targetReal, fullPath, depth + 1, out)) {
        truncated = true;
      }
      continue;
    }
    if (!info.isFile()) continue;
    let fileReal: string;
    try {
      fileReal = await realpath(fullPath);
    } catch {
      continue;
    }
    if (!isInsideRoot(rootReal, fileReal)) continue;
    const relPath = path.relative(targetReal, fileReal).split(path.sep).join('/');
    out.push({ relPath, fileReal, sizeBytes: info.size });
  }
  return truncated;
}

async function collectFileDigests(
  rootReal: string,
  targetReal: string,
  currentDir: string,
  depth: number,
  out: WorkspaceFileDigest[],
): Promise<boolean> {
  const discovered: DiscoveredFile[] = [];
  const truncated = await discoverWorkspaceFiles(rootReal, targetReal, currentDir, depth, discovered);
  const results = new Array<WorkspaceFileDigest>(discovered.length);
  let cursor = 0;

  const workers = Array.from(
    { length: Math.min(HASH_CONCURRENCY, discovered.length) },
    async () => {
      for (;;) {
        const index = cursor;
        cursor += 1;
        if (index >= discovered.length) return;
        const item = discovered[index];
        if (item.sizeBytes > MAX_FILE_BYTES_FOR_HASH) {
          results[index] = {
            path: item.relPath,
            sizeBytes: item.sizeBytes,
            sha256: null,
            skippedReason: 'FILE_TOO_LARGE',
          };
          continue;
        }
        try {
          const content = await readFile(item.fileReal);
          const hash = createHash('sha256').update(content).digest('hex');
          results[index] = { path: item.relPath, sizeBytes: item.sizeBytes, sha256: hash };
        } catch {
          results[index] = {
            path: item.relPath,
            sizeBytes: item.sizeBytes,
            sha256: null,
            skippedReason: 'READ_FAILED',
          };
        }
      }
    },
  );
  await Promise.all(workers);
  out.push(...results);
  return truncated;
}

export async function inspectWorkspaceEvidence(
  workspaceRootRaw: string,
  projectId: string,
  relativeCwd: string,
): Promise<WorkspaceEvidenceResult | WorkspaceEvidenceError> {
  const trimmedRoot = workspaceRootRaw.trim();
  if (!trimmedRoot || !path.isAbsolute(trimmedRoot)) {
    return {
      ok: false,
      code: 'WORKSPACE_ROOT_NOT_CONFIGURED',
      message: 'ยังไม่ได้ตั้งค่า ZYRQUEN_WORKSPACE_ROOT บน Backend',
    };
  }
  let rootReal: string;
  try {
    rootReal = await realpath(path.resolve(trimmedRoot));
  } catch {
    return {
      ok: false,
      code: 'WORKSPACE_CWD_UNAVAILABLE',
      message: 'ไม่สามารถเข้าถึง Workspace Root จริงบนเซิร์ฟเวอร์ได้',
    };
  }
  const candidate = path.resolve(rootReal, relativeCwd);
  if (!isInsideRoot(rootReal, candidate)) {
    return {
      ok: false,
      code: 'CWD_OUTSIDE_WORKSPACE',
      message: 'เส้นทางอยู่นอกขอบเขต Workspace ที่อนุญาต',
    };
  }
  const normalizedRel = path.relative(rootReal, candidate);
  const segments = normalizedRel ? normalizedRel.split(path.sep).filter(Boolean) : [];
  let cursor = rootReal;
  for (const seg of segments) {
    cursor = path.join(cursor, seg);
    const st = await lstat(cursor).catch(() => null);
    if (!st) break;
    if (st.isSymbolicLink()) {
      return {
        ok: false,
        code: 'CWD_OUTSIDE_WORKSPACE',
        message: 'เส้นทางชี้ออกนอกขอบเขต Workspace (symlink rejected)',
      };
    }
  }
  let targetReal: string;
  try {
    targetReal = await realpath(candidate);
  } catch {
    return {
      ok: true,
      projectId,
      cwd: relativeCwd,
      files: [],
      truncated: false,
      git: {
        available: false,
        statusShort: [],
        diff: '',
        diffTruncated: false,
        diffRedacted: false,
      },
      generatedAt: new Date().toISOString(),
    };
  }
  if (!isInsideRoot(rootReal, targetReal)) {
    return {
      ok: false,
      code: 'CWD_OUTSIDE_WORKSPACE',
      message: 'เส้นทางชี้ออกนอกขอบเขต Workspace (symlink rejected)',
    };
  }

  const confinementRootReal =
    segments.length >= 2 && segments[0] === 'owners'
      ? path.join(rootReal, segments[0], segments[1])
      : rootReal;

  const files: WorkspaceFileDigest[] = [];
  const truncated = await collectFileDigests(confinementRootReal, targetReal, targetReal, 0, files);

  const gitBin = findExecutableSync('git');
  let git: WorkspaceEvidenceResult['git'] = {
    available: false,
    statusShort: [],
    diff: '',
    diffTruncated: false,
    diffRedacted: false,
  };
  if (gitBin) {
    const topLevel = await runGitReadOnly(gitBin, ['rev-parse', '--show-toplevel'], targetReal);
    if (topLevel.ok) {
      const repoRootReal = await realpath(topLevel.stdout.trim()).catch(() => null);
      // Only read git status/diff when the repo root stays strictly inside the user's owner/workspace root.
      if (repoRootReal && isInsideRoot(confinementRootReal, repoRootReal)) {
        const [statusRes, diffRes] = await Promise.all([
          runGitReadOnly(gitBin, ['status', '--short', '--', '.'], targetReal),
          runGitReadOnly(gitBin, ['diff', '--no-ext-diff', '--no-textconv', '--', '.'], targetReal),
        ]);
        const redactedDiff = redactCommandSecrets(diffRes.stdout);
        git = {
          available: true,
          statusShort: statusRes.ok
            ? statusRes.stdout
                .split('\n')
                .map((line) => line.trimEnd())
                .filter(Boolean)
                .slice(0, 100)
            : [],
          diff: redactedDiff.sanitized,
          diffTruncated: diffRes.truncated,
          diffRedacted: redactedDiff.redacted,
        };
      }
    }
  }

  return {
    ok: true,
    projectId,
    cwd: relativeCwd,
    files,
    truncated,
    git,
    generatedAt: new Date().toISOString(),
  };
}
