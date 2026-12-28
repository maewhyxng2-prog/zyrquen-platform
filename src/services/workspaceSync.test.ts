import assert from 'node:assert/strict';
import test from 'node:test';
import type { ZyrquenSnapshot } from '../types/zyrquen';
import {
  applySnapshotSync,
  planSnapshotSync,
  WorkspaceSyncError,
  type WorkspaceSyncDeps,
} from './workspaceSync';

function snapshot(partial: Partial<ZyrquenSnapshot>): ZyrquenSnapshot {
  return {
    projects: [],
    files: [],
    resources: [],
    activities: [],
    preferences: { displayName: 'Maew' },
    ...partial,
  } as ZyrquenSnapshot;
}

const project = { id: 'p1', name: 'Alpha' } as ZyrquenSnapshot['projects'][number];
const file = { id: 'f1', projectId: 'p1', name: 'main.ts' } as ZyrquenSnapshot['files'][number];
const activity = { id: 'a1', title: 'created' } as ZyrquenSnapshot['activities'][number];

test('snapshot sync plan is empty when nothing changed', () => {
  const before = snapshot({ projects: [project], files: [file] });
  const after = snapshot({ projects: [{ ...project }], files: [{ ...file }] });
  assert.deepEqual(planSnapshotSync(before, after), []);
});

test('snapshot sync plan creates project before file and activity last', () => {
  const operations = planSnapshotSync(
    snapshot({}),
    snapshot({ projects: [project], files: [file], activities: [activity] }),
  );
  assert.deepEqual(
    operations.map((operation) => operation.type),
    ['createProject', 'saveFile', 'createActivity'],
  );
});

test('snapshot sync plan updates changed records and saves preferences', () => {
  const renamed = { ...project, name: 'Beta' };
  const operations = planSnapshotSync(
    snapshot({ projects: [project] }),
    snapshot({
      projects: [renamed],
      preferences: { displayName: 'New Name' } as ZyrquenSnapshot['preferences'],
    }),
  );
  assert.deepEqual(
    operations.map((operation) => operation.type),
    ['updateProject', 'savePreferences'],
  );
});

test('snapshot sync plan deletes files before their project', () => {
  const operations = planSnapshotSync(
    snapshot({ projects: [project], files: [file] }),
    snapshot({}),
  );
  assert.deepEqual(
    operations.map((operation) => operation.type),
    ['deleteFile', 'deleteProject'],
  );
});

test('snapshot sync executor runs sequentially and stops on failure', async () => {
  const calls: string[] = [];
  const deps = {
    createProject: async () => { calls.push('createProject'); },
    updateProject: async () => { calls.push('updateProject'); },
    deleteProject: async () => { calls.push('deleteProject'); },
    saveFile: async () => { throw new Error('FILE_SAVE_BLOCKED'); },
    deleteFile: async () => { calls.push('deleteFile'); },
    saveResource: async () => { calls.push('saveResource'); },
    deleteResource: async () => { calls.push('deleteResource'); },
    savePreferences: async () => { calls.push('savePreferences'); },
    createActivity: async () => { calls.push('createActivity'); },
  } as WorkspaceSyncDeps;

  const operations = planSnapshotSync(
    snapshot({}),
    snapshot({ projects: [project], files: [file], activities: [activity] }),
  );

  await assert.rejects(
    applySnapshotSync(operations, deps),
    (error: unknown) =>
      error instanceof WorkspaceSyncError &&
      error.code === 'FILE_SAVE_BLOCKED' &&
      error.completedOperations === 1 &&
      error.operationType === 'saveFile',
  );
  assert.deepEqual(calls, ['createProject']);
});
