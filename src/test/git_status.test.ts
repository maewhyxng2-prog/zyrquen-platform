// @vitest-environment node
import { describe, expect, it, vi } from 'vitest';
import {
  extractGitHubRepoSlug,
  getAdminGitSyncStatus,
  sanitizeGitRemoteUrl,
  type GitCommandRunner,
} from '../server/server_git_status';

const SHA_LOCAL = 'e86e4fd111111111111111111111111111111111';
const SHA_ORIGIN = '378d007222222222222222222222222222222222';

describe('server_git_status', () => {
  it('strips embedded credentials from git remote URLs and extracts owner/repo slug', () => {
    expect(
      sanitizeGitRemoteUrl('https://maewhyxng2-prog:ghp_secretToken123@github.com/maewhyxng2-prog/zyrquen-platform.git')
    ).toBe('https://github.com/maewhyxng2-prog/zyrquen-platform.git');

    expect(
      sanitizeGitRemoteUrl('git@github.com:maewhyxng2-prog/zyrquen-platform.git')
    ).toBe('ssh://github.com/maewhyxng2-prog/zyrquen-platform.git');

    expect(
      extractGitHubRepoSlug('https://user:secret@github.com/maewhyxng2-prog/zyrquen-platform.git')
    ).toBe('maewhyxng2-prog/zyrquen-platform');
  });

  it('reports UP_TO_DATE when local HEAD matches origin/main via git ls-remote', async () => {
    const gitRunner: GitCommandRunner = async (args) => {
      const cmd = args.join(' ');
      if (cmd === 'rev-parse --is-inside-work-tree') return { ok: true, stdout: 'true\n', stderr: '' };
      if (cmd === 'rev-parse HEAD') return { ok: true, stdout: `${SHA_ORIGIN}\n`, stderr: '' };
      if (cmd === 'rev-parse --short=7 HEAD') return { ok: true, stdout: '378d007\n', stderr: '' };
      if (cmd === 'rev-parse --abbrev-ref HEAD') return { ok: true, stdout: 'main\n', stderr: '' };
      if (cmd.startsWith('log -1')) {
        return {
          ok: true,
          stdout: 'fix: handle AST normalization errors\x1f2026-11-28T14:00:00Z\n',
          stderr: '',
        };
      }
      if (cmd === 'status --porcelain') return { ok: true, stdout: '', stderr: '' };
      if (cmd === 'remote get-url origin') {
        return {
          ok: true,
          stdout: 'https://token_user:secret@github.com/maewhyxng2-prog/zyrquen-platform.git\n',
          stderr: '',
        };
      }
      if (cmd === 'ls-remote origin refs/heads/main') {
        return { ok: true, stdout: `${SHA_ORIGIN}\trefs/heads/main\n`, stderr: '' };
      }
      return { ok: false, stdout: '', stderr: 'unexpected' };
    };

    const status = await getAdminGitSyncStatus({
      cwd: '/tmp/fake-repo',
      gitRunner,
      fetchFn: vi.fn() as unknown as typeof fetch,
    });

    expect(status.sync_status).toBe('UP_TO_DATE');
    expect(status.local_git_available).toBe(true);
    expect(status.local_short_sha).toBe('378d007');
    expect(status.origin_short_sha).toBe('378d007');
    expect(status.origin_url_safe).toBe('https://github.com/maewhyxng2-prog/zyrquen-platform.git');
    expect(status.ahead_count).toBe(0);
    expect(status.behind_count).toBe(0);
    expect(status.dirty_worktree).toBe(false);
  });

  it('reports BEHIND with exact behind_count when local HEAD trails origin/main', async () => {
    const gitRunner: GitCommandRunner = async (args) => {
      const cmd = args.join(' ');
      if (cmd === 'rev-parse --is-inside-work-tree') return { ok: true, stdout: 'true\n', stderr: '' };
      if (cmd === 'rev-parse HEAD') return { ok: true, stdout: `${SHA_LOCAL}\n`, stderr: '' };
      if (cmd === 'rev-parse --short=7 HEAD') return { ok: true, stdout: 'e86e4fd\n', stderr: '' };
      if (cmd === 'rev-parse --abbrev-ref HEAD') return { ok: true, stdout: 'main\n', stderr: '' };
      if (cmd === 'log -1 --format=%s%x1f%cI') {
        return { ok: true, stdout: 'feat(v4): old commit\x1f2026-11-28T10:00:00Z\n', stderr: '' };
      }
      if (cmd === 'status --porcelain') return { ok: true, stdout: ' M server.ts\n', stderr: '' };
      if (cmd === 'remote get-url origin') {
        return { ok: true, stdout: 'https://github.com/maewhyxng2-prog/zyrquen-platform.git\n', stderr: '' };
      }
      if (cmd === 'ls-remote origin refs/heads/main') {
        return { ok: true, stdout: `${SHA_ORIGIN}\trefs/heads/main\n`, stderr: '' };
      }
      if (cmd === `cat-file -e ${SHA_ORIGIN}^{commit}`) {
        return { ok: true, stdout: '', stderr: '' };
      }
      if (cmd === `rev-list --left-right --count HEAD...${SHA_ORIGIN}`) {
        return { ok: true, stdout: '0\t2\n', stderr: '' };
      }
      return { ok: false, stdout: '', stderr: '' };
    };

    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          sha: SHA_ORIGIN,
          commit: {
            message: 'fix: handle AST normalization errors',
            committer: { date: '2026-11-28T14:20:00Z' },
          },
        }),
        { status: 200 }
      )
    );

    const status = await getAdminGitSyncStatus({
      cwd: '/tmp/fake-repo',
      gitRunner,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    expect(status.sync_status).toBe('BEHIND');
    expect(status.ahead_count).toBe(0);
    expect(status.behind_count).toBe(2);
    expect(status.dirty_worktree).toBe(true);
    expect(status.origin_short_sha).toBe('378d007');
    expect(status.origin_subject).toBe('fix: handle AST normalization errors');
  });

  it('reports NO_LOCAL_GIT honestly when .git is missing and fetches latest origin commit via GitHub API', async () => {
    const gitRunner: GitCommandRunner = async () => ({
      ok: false,
      stdout: '',
      stderr: 'fatal: not a git repository',
    });
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          sha: SHA_ORIGIN,
          commit: {
            message: 'fix: handle AST normalization errors in experience replay',
            committer: { date: '2026-11-28T14:20:00Z' },
          },
        }),
        { status: 200 }
      )
    );

    const status = await getAdminGitSyncStatus({
      cwd: '/tmp/no-git',
      env: {},
      gitRunner,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    expect(status.local_git_available).toBe(false);
    expect(status.local_source).toBe('none');
    expect(status.sync_status).toBe('NO_LOCAL_GIT');
    expect(status.origin_short_sha).toBe('378d007');
    expect(status.origin_source).toBe('github_api');
  });

  it('compares ZYRQUEN_GIT_SHA against GitHub API when .git is absent', async () => {
    const gitRunner: GitCommandRunner = async () => ({
      ok: false,
      stdout: '',
      stderr: 'not a git repo',
    });
    const fetchMock = vi.fn(async () =>
      new Response(
        JSON.stringify({
          sha: SHA_ORIGIN,
          commit: {
            message: 'latest deploy',
            committer: { date: '2026-11-28T14:20:00Z' },
          },
        }),
        { status: 200 }
      )
    );

    const status = await getAdminGitSyncStatus({
      cwd: '/tmp/no-git',
      env: { ZYRQUEN_GIT_SHA: '378d007' },
      gitRunner,
      fetchFn: fetchMock as unknown as typeof fetch,
    });

    expect(status.local_git_available).toBe(false);
    expect(status.local_source).toBe('env');
    expect(status.sync_status).toBe('UP_TO_DATE');
    expect(status.local_short_sha).toBe('378d007');
    expect(status.origin_short_sha).toBe('378d007');
  });
});
