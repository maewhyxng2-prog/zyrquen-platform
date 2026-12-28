import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createWorkspaceSyncDeps,
  type WorkspaceSyncApi,
} from './workspaceSync';

test('workspace sync deps map operations to real API argument order', async () => {
  const calls: Array<{ name: string; args: unknown[] }> = [];
  const record =
    (name: string) =>
    async (...args: unknown[]) => {
      calls.push({ name, args });
      return {};
    };
  const api = {
    createProject: record('createProject'),
    updateProject: record('updateProject'),
    deleteProject: record('deleteProject'),
    saveFile: record('saveFile'),
    deleteFile: record('deleteFile'),
    saveResource: record('saveResource'),
    deleteResource: record('deleteResource'),
    savePreferences: record('savePreferences'),
    createActivity: record('createActivity'),
  } as unknown as WorkspaceSyncApi;

  const deps = createWorkspaceSyncDeps(() => 'token-123', api);
  await deps.updateProject('p1', { id: 'p1', name: 'Alpha' } as never);
  await deps.saveFile({ id: 'f1', name: 'main.ts' } as never);
  await deps.saveResource({ id: 'r1', name: 'GPU' } as never);

  assert.deepEqual(calls, [
    { name: 'updateProject', args: ['token-123', 'p1', { id: 'p1', name: 'Alpha' }] },
    { name: 'saveFile', args: ['token-123', 'f1', { id: 'f1', name: 'main.ts' }] },
    { name: 'saveResource', args: ['token-123', 'r1', { id: 'r1', name: 'GPU' }] },
  ]);
});

test('workspace sync deps fail before API call without session token', async () => {
  let calls = 0;
  const api = {
    createProject: async () => {
      calls += 1;
      return {};
    },
  } as unknown as WorkspaceSyncApi;

  const deps = createWorkspaceSyncDeps(() => null, api);
  await assert.rejects(
    deps.createProject({ id: 'p1' } as never),
    /AUTH_SESSION_REQUIRED/,
  );
  assert.equal(calls, 0);
});
