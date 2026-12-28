import assert from 'node:assert/strict';
import test from 'node:test';
import type { UserPreferences, ZyrquenSnapshot } from '../types/zyrquen';
import type { WorkspaceSnapshot } from './workspaceApi';
import {
  loadRemoteWorkspace,
  RemoteWorkspaceError,
  type RemoteWorkspaceDeps,
} from './remoteWorkspace';

const fallbackPreferences = { displayName: 'Maew' } as UserPreferences;
const adapted = { projects: [] } as unknown as ZyrquenSnapshot;

function remoteSnapshot(preferences: unknown): WorkspaceSnapshot {
  return {
    projects: [],
    files: [],
    resources: [],
    activities: [],
    preferences,
  } as unknown as WorkspaceSnapshot;
}

function makeDeps(overrides: Partial<RemoteWorkspaceDeps>): RemoteWorkspaceDeps {
  return {
    getAccessToken: () => 'token-123',
    fetchSnapshot: async () => remoteSnapshot({ displayName: 'Remote' }),
    savePreferences: async () => ({}),
    adapt: () => adapted,
    ...overrides,
  };
}

test('remote workspace load without session fails before any request', async () => {
  let requests = 0;
  const deps = makeDeps({
    getAccessToken: () => null,
    fetchSnapshot: async () => {
      requests += 1;
      return remoteSnapshot({});
    },
  });

  await assert.rejects(
    loadRemoteWorkspace(deps, fallbackPreferences),
    (error: unknown) =>
      error instanceof RemoteWorkspaceError && error.code === 'AUTH_SESSION_REQUIRED',
  );
  assert.equal(requests, 0);
});

test('remote workspace load adapts an initialized snapshot', async () => {
  const seenTokens: string[] = [];
  const deps = makeDeps({
    fetchSnapshot: async (token) => {
      seenTokens.push(token);
      return remoteSnapshot({ displayName: 'Remote' });
    },
  });

  const result = await loadRemoteWorkspace(deps, fallbackPreferences);
  assert.equal(result.snapshot, adapted);
  assert.equal(result.initializedPreferences, false);
  assert.deepEqual(seenTokens, ['token-123']);
});

test('remote workspace load initializes missing preferences then reloads', async () => {
  let fetches = 0;
  const saved: Array<{ token: string; preferences: UserPreferences }> = [];
  const deps = makeDeps({
    fetchSnapshot: async () => {
      fetches += 1;
      return remoteSnapshot(fetches === 1 ? null : { displayName: 'Maew' });
    },
    savePreferences: async (token, preferences) => {
      saved.push({ token, preferences });
      return {};
    },
  });

  const result = await loadRemoteWorkspace(deps, fallbackPreferences);
  assert.equal(result.initializedPreferences, true);
  assert.equal(fetches, 2);
  assert.deepEqual(saved, [{ token: 'token-123', preferences: fallbackPreferences }]);
});

test('remote workspace load fails closed when preferences stay uninitialized', async () => {
  const deps = makeDeps({
    fetchSnapshot: async () => remoteSnapshot(null),
  });

  await assert.rejects(
    loadRemoteWorkspace(deps, fallbackPreferences),
    (error: unknown) =>
      error instanceof RemoteWorkspaceError &&
      error.code === 'REMOTE_PREFERENCES_NOT_INITIALIZED',
  );
});

test('remote workspace load preserves backend error codes', async () => {
  const deps = makeDeps({
    fetchSnapshot: async () => {
      throw new Error('WORKSPACE_BLOCKED');
    },
  });

  await assert.rejects(
    loadRemoteWorkspace(deps, fallbackPreferences),
    (error: unknown) =>
      error instanceof RemoteWorkspaceError && error.code === 'WORKSPACE_BLOCKED',
  );
});
