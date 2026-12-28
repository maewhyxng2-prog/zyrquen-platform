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
