import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import type { AdminGitSyncStatus, GitSyncState } from '../types';

const execFileAsync = promisify(execFile);

export const DEFAULT_GITHUB_REPO = 'maewhyxng2-prog/zyrquen-platform';
const DEFAULT_GIT_BRANCH = 'main';
const CACHE_TTL_MS = 30_000;
const GIT_TIMEOUT_MS = 4_500;
const GITHUB_API_TIMEOUT_MS = 4_500;

export type GitCommandRunner = (
  args: string[],
  cwd: string
) => Promise<{ ok: boolean; stdout: string; stderr: string }>;

export interface GitStatusOptions {
  cwd?: string;
  refresh?: boolean;
  env?: NodeJS.ProcessEnv;
  gitRunner?: GitCommandRunner;
  fetchFn?: typeof fetch;
}

interface GitStatusCacheEntry {
  expiresAt: number;
  value: AdminGitSyncStatus;
}

let cachedStatus: GitStatusCacheEntry | null = null;

export function clearGitStatusCache(): void {
  cachedStatus = null;
}

export function isValidSha(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{7,40}$/i.test(value.trim());
}

export function isValidBranch(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  const trimmed = value.trim();
  if (!trimmed || trimmed.length > 120) return false;
  if (trimmed.startsWith('-') || trimmed.startsWith('/') || trimmed.endsWith('/')) return false;
  if (trimmed.includes('..') || /\s/.test(trimmed)) return false;
  return /^[A-Za-z0-9_.\-/]+$/.test(trimmed);
}

export function isValidRepoSlug(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  return /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(value.trim());
}

export function sanitizeGitRemoteUrl(rawUrl: string | null | undefined): string | null {
  if (!rawUrl || typeof rawUrl !== 'string') return null;
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;

  // Handle standard http/https/ssh/git scheme URLs via URL parser and strip credentials
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:\/\//.test(trimmed)) {
    try {
      const parsed = new URL(trimmed);
      parsed.username = '';
      parsed.password = '';
      return parsed.toString().replace(/\/+$/, '');
    } catch {
      return null;
    }
  }

  // Handle SCP-style git URLs like git@github.com:owner/repo.git (or user:token@host:owner/repo.git)
  const scpMatch = trimmed.match(/^(?:[^@/\s]+@)?([A-Za-z0-9.-]+):([A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+(?:\.git)?)$/);
  if (scpMatch) {
    const host = scpMatch[1];
    const repoPath = scpMatch[2];
    return `ssh://${host}/${repoPath}`;
  }

  return null;
}

export function extractGitHubRepoSlug(rawUrl: string | null | undefined): string | null {
  if (!rawUrl || typeof rawUrl !== 'string') return null;
  const cleaned = sanitizeGitRemoteUrl(rawUrl) || rawUrl.trim();
  const match = cleaned.match(/github\.com[:/]([A-Za-z0-9_.-]+)\/([A-Za-z0-9_.-]+?)(?:\.git)?(?:\/)?$/i);
  if (!match) return null;
  const slug = `${match[1]}/${match[2]}`;
  return isValidRepoSlug(slug) ? slug : null;
}

export function resolveEnvCommitSha(env: NodeJS.ProcessEnv = process.env): {
  sha: string | null;
  shortSha: string | null;
  sourceKey: string | null;
} {
  const candidateKeys = [
    'ZYRQUEN_GIT_SHA',
    'GITHUB_SHA',
    'VERCEL_GIT_COMMIT_SHA',
    'COMMIT_SHA',
    'SOURCE_VERSION',
  ];
  for (const key of candidateKeys) {
    const raw = env[key]?.trim();
    if (raw && isValidSha(raw)) {
      const normalized = raw.toLowerCase();
      return {
        sha: normalized,
        shortSha: normalized.slice(0, 7),
        sourceKey: key,
      };
    }
  }
  return { sha: null, shortSha: null, sourceKey: null };
}

function resolveEnvBranch(env: NodeJS.ProcessEnv): string {
  const raw = env.ZYRQUEN_GIT_BRANCH?.trim();
  return raw && isValidBranch(raw) ? raw : DEFAULT_GIT_BRANCH;
}

function resolveEnvRepoSlug(env: NodeJS.ProcessEnv): string {
  const raw = env.ZYRQUEN_GITHUB_REPO?.trim();
  if (raw && isValidRepoSlug(raw)) {
    return raw;
  }
  return DEFAULT_GITHUB_REPO;
}

async function defaultGitRunner(
  args: string[],
  cwd: string
): Promise<{ ok: boolean; stdout: string; stderr: string }> {
  try {
    const { stdout, stderr } = await execFileAsync('git', args, {
      cwd,
      timeout: GIT_TIMEOUT_MS,
      maxBuffer: 512 * 1024,
      env: {
        ...process.env,
        GIT_TERMINAL_PROMPT: '0',
      },
    });
    return { ok: true, stdout: stdout.toString(), stderr: stderr.toString() };
  } catch (err) {
    const e = err as { stdout?: string | Buffer; stderr?: string | Buffer; message?: string };
    return {
      ok: false,
      stdout: e.stdout ? e.stdout.toString() : '',
      stderr: e.stderr ? e.stderr.toString() : e.message || 'git command failed',
    };
  }
}

async function fetchGitHubHeadCommit(
  repoSlug: string,
  branch: string,
  fetchFn: typeof fetch
): Promise<{ sha: string; subject: string | null; committedAt: string | null } | null> {
  if (!isValidRepoSlug(repoSlug) || !isValidBranch(branch)) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), GITHUB_API_TIMEOUT_MS);
  try {
    const url = `https://api.github.com/repos/${repoSlug}/commits/${encodeURIComponent(branch)}`;
    const res = await fetchFn(url, {
      method: 'GET',
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'Zyrquen-Platform-Admin',
      },
      signal: controller.signal,
    });
    if (!res.ok) return null;
    const data = (await res.json()) as {
      sha?: string;
      commit?: {
        message?: string;
        committer?: { date?: string };
        author?: { date?: string };
      };
    };
    if (!isValidSha(data.sha)) return null;
    const subject =
      typeof data.commit?.message === 'string'
        ? data.commit.message.split('\n')[0].trim().slice(0, 180)
        : null;
    const committedAt =
      data.commit?.committer?.date || data.commit?.author?.date || null;
    return {
      sha: data.sha.toLowerCase(),
      subject: subject || null,
      committedAt,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

async function fetchGitHubCompare(
  repoSlug: string,
  baseSha: string,
  headSha: string,
  fetchFn: typeof fetch
): Promise<{ syncStatus: GitSyncState; aheadCount: number; behindCount: number } | null> {
  if (!isValidRepoSlug(repoSlug) || !isValidSha(baseSha) || !isValidSha(headSha)) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), GITHUB_API_TIMEOUT_MS);
  try {
    const url = `https://api.github.com/repos/${repoSlug}/compare/${encodeURIComponent(baseSha)}...${encodeURIComponent(headSha)}`;
    const res = await fetchFn(url, {
      method: 'GET',
      headers: {
        Accept: 'application/vnd.github+json',
        'User-Agent': 'Zyrquen-Platform-Admin',
      },
      signal: controller.signal,
    });
    if (!res.ok) return null;
    const data = (await res.json()) as {
      status?: string;
      ahead_by?: number;
      behind_by?: number;
    };
    const originAhead = typeof data.ahead_by === 'number' ? data.ahead_by : 0;
    const originBehind = typeof data.behind_by === 'number' ? data.behind_by : 0;
    // base=local, head=origin: GitHub 'ahead' means origin has commits local lacks => local is BEHIND
    if (data.status === 'identical') {
      return { syncStatus: 'UP_TO_DATE', aheadCount: 0, behindCount: 0 };
    }
    if (data.status === 'ahead') {
      return { syncStatus: 'BEHIND', aheadCount: 0, behindCount: originAhead };
    }
    if (data.status === 'behind') {
      return { syncStatus: 'AHEAD', aheadCount: originBehind, behindCount: 0 };
    }
    if (data.status === 'diverged') {
      return { syncStatus: 'DIVERGED', aheadCount: originBehind, behindCount: originAhead };
    }
    return null;
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function parseLogLine(stdout: string): { subject: string | null; committedAt: string | null } {
  const trimmed = stdout.trim();
  if (!trimmed) return { subject: null, committedAt: null };
  const [subject, committedAt] = trimmed.split('\x1f');
  return {
    subject: subject ? subject.trim().slice(0, 180) : null,
    committedAt: committedAt ? committedAt.trim() : null,
  };
}

export async function getAdminGitSyncStatus(
  options: GitStatusOptions = {}
): Promise<AdminGitSyncStatus> {
  const cwd = options.cwd || process.cwd();
  const env = options.env || process.env;
  const refresh = Boolean(options.refresh);
  const usingCustomHooks = Boolean(options.gitRunner || options.fetchFn || options.cwd || options.env);
  const gitRunner = options.gitRunner || defaultGitRunner;
  const fetchFn = options.fetchFn || fetch;

  if (!usingCustomHooks && !refresh && cachedStatus && cachedStatus.expiresAt > Date.now()) {
    return cachedStatus.value;
  }

  const checkedAt = new Date().toISOString();
  const envRepoSlug = resolveEnvRepoSlug(env);
  const envBranch = resolveEnvBranch(env);

  const insideRes = await gitRunner(['rev-parse', '--is-inside-work-tree'], cwd);
  const localGitAvailable = insideRes.ok && insideRes.stdout.trim() === 'true';

  if (!localGitAvailable) {
    const envCommit = resolveEnvCommitSha(env);
    const ghHead = await fetchGitHubHeadCommit(envRepoSlug, envBranch, fetchFn);
    const originSha = ghHead?.sha ?? null;
    const originShortSha = originSha ? originSha.slice(0, 7) : null;

    let syncStatus: GitSyncState;
    let aheadCount: number | null = null;
    let behindCount: number | null = null;
    let note: string | null;

    if (envCommit.sha) {
      if (!originSha) {
        syncStatus = 'REMOTE_UNREACHABLE';
        note = `ตรวจพบ commit จาก ${envCommit.sourceKey} แต่ไม่สามารถเชื่อมต่อ origin (${envRepoSlug}) ได้`;
      } else if (
        originSha === envCommit.sha ||
        originSha.startsWith(envCommit.sha) ||
        envCommit.sha.startsWith(originSha)
      ) {
        syncStatus = 'UP_TO_DATE';
        aheadCount = 0;
        behindCount = 0;
        note = `เทียบจาก ${envCommit.sourceKey} กับ ${envRepoSlug} (${envBranch})`;
      } else {
        const cmp = await fetchGitHubCompare(envRepoSlug, envCommit.sha, originSha, fetchFn);
        if (cmp) {
          syncStatus = cmp.syncStatus;
          aheadCount = cmp.aheadCount;
          behindCount = cmp.behindCount;
        } else {
          syncStatus = 'DIVERGED';
        }
        note = `เทียบจาก ${envCommit.sourceKey} พบว่าไม่ตรงกับปลายทางล่าสุดบน ${envRepoSlug}`;
      }
    } else {
      syncStatus = originSha ? 'NO_LOCAL_GIT' : 'REMOTE_UNREACHABLE';
      note = originSha
        ? 'สภาพแวดล้อมรันไทม์นี้ไม่มีโฟลเดอร์ .git หรือ ZYRQUEN_GIT_SHA จึงแสดงเฉพาะ commit ล่าสุดจาก origin'
        : 'ไม่พบโฟลเดอร์ .git ในรันไทม์นี้ และไม่สามารถเชื่อมต่อ origin ได้';
    }

    const result: AdminGitSyncStatus = {
      ok: true,
      checked_at: checkedAt,
      sync_status: syncStatus,
      local_git_available: false,
      local_source: envCommit.sha ? 'env' : 'none',
      branch: envBranch,
      local_sha: envCommit.sha,
      local_short_sha: envCommit.shortSha,
      local_subject: null,
      local_committed_at: null,
      dirty_worktree: null,
      origin_repo: envRepoSlug,
      origin_url_safe: `https://github.com/${envRepoSlug}`,
      origin_source: originSha ? 'github_api' : 'none',
      origin_sha: originSha,
      origin_short_sha: originShortSha,
      origin_subject: ghHead?.subject ?? null,
      origin_committed_at: ghHead?.committedAt ?? null,
      ahead_count: aheadCount,
      behind_count: behindCount,
      note,
    };

    if (!usingCustomHooks) {
      cachedStatus = { expiresAt: Date.now() + CACHE_TTL_MS, value: result };
    }
    return result;
  }

  // Local .git repository is available
  const [headRes, shortRes, branchRes, logRes, dirtyRes, remoteRes] = await Promise.all([
    gitRunner(['rev-parse', 'HEAD'], cwd),
    gitRunner(['rev-parse', '--short=7', 'HEAD'], cwd),
    gitRunner(['rev-parse', '--abbrev-ref', 'HEAD'], cwd),
    gitRunner(['log', '-1', '--format=%s%x1f%cI'], cwd),
    gitRunner(['status', '--porcelain'], cwd),
    gitRunner(['remote', 'get-url', 'origin'], cwd),
  ]);

  const localSha = isValidSha(headRes.stdout) ? headRes.stdout.trim().toLowerCase() : null;
  const localShortSha = shortRes.ok && shortRes.stdout.trim()
    ? shortRes.stdout.trim()
    : localSha
      ? localSha.slice(0, 7)
      : null;
  const rawBranch = branchRes.ok ? branchRes.stdout.trim() : '';
  const targetBranch =
    rawBranch && rawBranch !== 'HEAD' && isValidBranch(rawBranch) ? rawBranch : envBranch;
  const displayBranch = rawBranch === 'HEAD' ? `HEAD (${targetBranch})` : targetBranch;
  const { subject: localSubject, committedAt: localCommittedAt } = logRes.ok
    ? parseLogLine(logRes.stdout)
    : { subject: null, committedAt: null };
  const dirtyWorktree = dirtyRes.ok ? dirtyRes.stdout.trim().length > 0 : null;

  const originUrlSafe = remoteRes.ok ? sanitizeGitRemoteUrl(remoteRes.stdout) : null;
  const originRepo = extractGitHubRepoSlug(originUrlSafe) || (remoteRes.ok ? null : envRepoSlug);

  let originSha: string | null = null;
  let originSource: AdminGitSyncStatus['origin_source'] = 'none';
  let originSubject: string | null = null;
  let originCommittedAt: string | null = null;

  // Query actual configured origin remote first (read-only)
  const lsRemoteRes = await gitRunner(
    ['ls-remote', 'origin', `refs/heads/${targetBranch}`],
    cwd
  );
  if (lsRemoteRes.ok && lsRemoteRes.stdout.trim()) {
    const firstToken = lsRemoteRes.stdout.trim().split(/\s+/)[0];
    if (isValidSha(firstToken)) {
      originSha = firstToken.toLowerCase();
      originSource = 'git_ls_remote';
    }
  }

  // Fallback to GitHub REST API for GitHub origins or to enrich origin commit subject/date
  const ghMeta =
    originRepo && (originSha === null || originSha !== localSha)
      ? await fetchGitHubHeadCommit(originRepo, targetBranch, fetchFn)
      : null;

  if (!originSha && ghMeta) {
    originSha = ghMeta.sha;
    originSource = 'github_api';
  }
  if (ghMeta && (!originSha || ghMeta.sha === originSha)) {
    originSubject = ghMeta.subject;
    originCommittedAt = ghMeta.committedAt;
  }

  // If remote could not be reached directly, inspect cached remote tracking ref
  if (!originSha) {
    const cachedRefRes = await gitRunner(
      ['rev-parse', '--verify', `refs/remotes/origin/${targetBranch}`],
      cwd
    );
    if (cachedRefRes.ok && isValidSha(cachedRefRes.stdout)) {
      originSha = cachedRefRes.stdout.trim().toLowerCase();
      originSource = 'cached_remote_ref';
    }
  }

  let syncStatus: GitSyncState = 'UNAVAILABLE';
  let aheadCount: number | null = null;
  let behindCount: number | null = null;
  let note: string | null = null;

  if (!localSha) {
    syncStatus = 'UNAVAILABLE';
    note = 'ไม่พบ commit HEAD ใน repository ท้องถิ่น';
  } else if (!originSha || originSource === 'cached_remote_ref') {
    syncStatus = 'REMOTE_UNREACHABLE';
    note =
      originSource === 'cached_remote_ref'
        ? `ไม่สามารถติดต่อ origin ได้ในขณะนี้ (แสดงผลอ้างอิงแคช origin/${targetBranch} ล่าสุดในเครื่อง)`
        : 'ไม่สามารถเชื่อมต่อกับ origin remote ได้';
  } else if (originSha === localSha) {
    syncStatus = 'UP_TO_DATE';
    aheadCount = 0;
    behindCount = 0;
    if (!originSubject) {
      originSubject = localSubject;
      originCommittedAt = localCommittedAt;
    }
  } else {
    // Check if originSha exists locally; if not and refresh or reachable, try safe fetch of branch ref only
    let hasOriginObject = (
      await gitRunner(['cat-file', '-e', `${originSha}^{commit}`], cwd)
    ).ok;

    if (!hasOriginObject && originSource === 'git_ls_remote') {
      const fetchRes = await gitRunner(
        ['fetch', '--no-tags', '--quiet', 'origin', targetBranch],
        cwd
      );
      if (fetchRes.ok) {
        hasOriginObject = (
          await gitRunner(['cat-file', '-e', `${originSha}^{commit}`], cwd)
        ).ok;
      }
    }

    if (hasOriginObject) {
      if (!originSubject) {
        const originLogRes = await gitRunner(
          ['log', '-1', '--format=%s%x1f%cI', originSha],
          cwd
        );
        if (originLogRes.ok) {
          const parsedOrigin = parseLogLine(originLogRes.stdout);
          originSubject = parsedOrigin.subject;
          originCommittedAt = parsedOrigin.committedAt;
        }
      }
      const countsRes = await gitRunner(
        ['rev-list', '--left-right', '--count', `HEAD...${originSha}`],
        cwd
      );
      if (countsRes.ok) {
        const parts = countsRes.stdout.trim().split(/\s+/);
        const ahead = Number(parts[0]);
        const behind = Number(parts[1]);
        if (Number.isFinite(ahead) && Number.isFinite(behind)) {
          aheadCount = ahead;
          behindCount = behind;
          if (ahead === 0 && behind === 0) {
            syncStatus = 'UP_TO_DATE';
          } else if (ahead > 0 && behind === 0) {
            syncStatus = 'AHEAD';
          } else if (ahead === 0 && behind > 0) {
            syncStatus = 'BEHIND';
          } else {
            syncStatus = 'DIVERGED';
          }
        }
      }
    } else if (originRepo) {
      const cmp = await fetchGitHubCompare(originRepo, localSha, originSha, fetchFn);
      if (cmp) {
        syncStatus = cmp.syncStatus;
        aheadCount = cmp.aheadCount;
        behindCount = cmp.behindCount;
      } else {
        syncStatus = 'DIVERGED';
        note = 'commit ท้องถิ่นต่างจาก origin และยังไม่ได้ fetch ข้อมูลประวัติจาก remote';
      }
    } else {
      syncStatus = 'DIVERGED';
      note = 'commit ท้องถิ่นต่างจาก origin (รัน git fetch เพื่อดูจำนวน commit ที่นำหน้า/ล้าหลัง)';
    }
  }

  const result: AdminGitSyncStatus = {
    ok: true,
    checked_at: checkedAt,
    sync_status: syncStatus,
    local_git_available: true,
    local_source: 'git',
    branch: displayBranch,
    local_sha: localSha,
    local_short_sha: localShortSha,
    local_subject: localSubject,
    local_committed_at: localCommittedAt,
    dirty_worktree: dirtyWorktree,
    origin_repo: originRepo,
    origin_url_safe: originUrlSafe,
    origin_source: originSource,
    origin_sha: originSha,
    origin_short_sha: originSha ? originSha.slice(0, 7) : null,
    origin_subject: originSubject,
    origin_committed_at: originCommittedAt,
    ahead_count: aheadCount,
    behind_count: behindCount,
    note,
  };

  if (!usingCustomHooks) {
    cachedStatus = { expiresAt: Date.now() + CACHE_TTL_MS, value: result };
  }
  return result;
}
