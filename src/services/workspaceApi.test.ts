import assert from 'node:assert/strict';
import test from 'node:test';
import {
  fetchWorkspaceSnapshot,
  fetchWorkspaceStatus,
  parseWorkspaceSnapshot,
  parseWorkspaceStatus,
  WorkspaceApiError,
} from './workspaceApi';

test('workspace status parser accepts fail-closed blocked shape', () => {
  const status = parseWorkspaceStatus({
    ok: false,
    state: 'BLOCKED',
    code: 'AUTH_NOT_CONFIGURED',
    approved: false,
    executionAllowed: false,
  });
  assert.equal(status.code, 'AUTH_NOT_CONFIGURED');
  assert.equal(status.executionAllowed, false);
});

test('workspace status parser rejects non-boolean ok', () => {
  assert.throws(
    () => parseWorkspaceStatus({ ok: 'false' }),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'WORKSPACE_STATUS_INVALID',
  );
});

test('workspace snapshot parser requires real collections', () => {
  const snapshot = parseWorkspaceSnapshot({
    projects: [{ id: 'p1' }],
    files: [],
    activities: [],
    resources: [{ id: 'r1' }],
    preferences: { theme: 'dark' },
  });
  assert.equal(snapshot.projects.length, 1);
  assert.equal(snapshot.resources.length, 1);
  assert.throws(
    () =>
      parseWorkspaceSnapshot({
        projects: [],
        files: [],
        activities: [],
        preferences: null,
      }),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'WORKSPACE_SNAPSHOT_INVALID',
  );
});

test('workspace snapshot without token fails before any request', async () => {
  await assert.rejects(
    () => fetchWorkspaceSnapshot(''),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'AUTH_NOT_CONFIGURED',
  );
});

test('workspace status maps backend blocked error code', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async () =>
    new Response(
      JSON.stringify({ ok: false, state: 'BLOCKED', code: 'AUTH_NOT_CONFIGURED' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } },
    )) as typeof fetch;
  try {
    await assert.rejects(
      () => fetchWorkspaceStatus(),
      (error: unknown) =>
        error instanceof WorkspaceApiError &&
        error.code === 'AUTH_NOT_CONFIGURED' &&
        error.status === 503,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});

import {
  createWorkspaceProject,
  deleteWorkspaceResource,
  saveWorkspacePreferences,
} from './workspaceApi';

test('workspace write sends bearer token and JSON body', async () => {
  const originalFetch = globalThis.fetch;
  let capturedUrl = '';
  let capturedInit: RequestInit | undefined;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    capturedUrl = String(input);
    capturedInit = init;
    return new Response(JSON.stringify({ ok: true, id: 'p1' }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  try {
    const result = await createWorkspaceProject('token-1', { id: 'p1', name: 'Alpha' });
    assert.equal(result.id, 'p1');
    assert.equal(capturedUrl, '/api/workspace/projects');
    assert.equal(capturedInit?.method, 'POST');
    assert.equal(
      (capturedInit?.headers as Record<string, string>).Authorization,
      'Bearer token-1',
    );
    assert.deepEqual(JSON.parse(String(capturedInit?.body)), { id: 'p1', name: 'Alpha' });
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('workspace delete encodes resource id', async () => {
  const originalFetch = globalThis.fetch;
  let capturedUrl = '';
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    capturedUrl = String(input);
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  try {
    await deleteWorkspaceResource('token-1', 'resource/with space');
    assert.equal(capturedUrl, '/api/workspace/resources/resource%2Fwith%20space');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('workspace write without token or id fails before request', async () => {
  await assert.rejects(
    () => saveWorkspacePreferences('', { theme: 'dark' }),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'AUTH_NOT_CONFIGURED',
  );
  await assert.rejects(
    () => deleteWorkspaceResource('token-1', ''),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'WORKSPACE_ID_INVALID',
  );
});

test('workspace status parser rejects bad blockers and data source', () => {
  assert.throws(
    () => parseWorkspaceStatus({ ok: false, blockers: 'AUTH_NOT_CONFIGURED' }),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'WORKSPACE_STATUS_INVALID',
  );
  assert.throws(
    () => parseWorkspaceStatus({ ok: false, dataSource: 123 }),
    (error: unknown) =>
      error instanceof WorkspaceApiError && error.code === 'WORKSPACE_STATUS_INVALID',
  );
});

test('workspace snapshot parser accepts null preferences but rejects scalar preferences', () => {
  const base = {
    projects: [],
    files: [],
    activities: [],
    resources: [],
    preferences: null,
  };
  assert.equal(parseWorkspaceSnapshot(base).preferences, null);
  assert.throws(
    () => parseWorkspaceSnapshot({ ...base, preferences: 'bad' }),
    /WORKSPACE_SNAPSHOT_INVALID/,
  );
});
