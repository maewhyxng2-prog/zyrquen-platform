import assert from 'node:assert/strict';
import test from 'node:test';
import { WorkspaceApiError, type WorkspaceSnapshot } from './workspaceApi';
import { toZyrquenSnapshot } from './workspaceSnapshotAdapter';

function validSnapshot(): WorkspaceSnapshot {
  return {
    projects: [
      {
        id: 'p1',
        name: 'Real Project',
        description: '',
        category: 'system',
        status: 'active',
        owner: 'owner-1',
        createdAt: '2026-12-29T00:00:00.000Z',
        updatedAt: '2026-12-29T00:00:00.000Z',
        isDemoData: false,
        extraField: 'must be stripped',
      },
    ],
    files: [
      {
        id: 'f1',
        projectId: 'p1',
        name: 'notes.md',
        folder: 'notes',
        format: 'markdown',
        sizeBytes: 12,
        content: 'hello',
        checklist: [{ id: 'c1', text: 'done item', done: true }],
        updatedAt: '2026-12-29T00:00:00.000Z',
        createdAt: '2026-12-29T00:00:00.000Z',
        isDemoData: false,
      },
    ],
    resources: [
      {
        id: 'r1',
        name: 'Reference',
        category: 'reference',
        format: 'text',
        sizeBytes: 3,
        description: '',
        projectId: null,
        contentPreview: 'abc',
        addedAt: '2026-12-29T00:00:00.000Z',
        isDemoData: false,
      },
    ],
    activities: [
      {
        id: 'a1',
        title: 'Created',
        detail: '',
        category: 'project',
        projectId: 'p1',
        timestamp: '2026-12-29T00:00:00.000Z',
        isDemoData: false,
      },
    ],
    preferences: {
      displayName: 'Owner',
      roleLabel: 'Architect',
      defaultRoute: 'home',
      sidebarCollapsedByDefault: false,
      compactDensity: false,
      reduceMotion: false,
      storageQuotaBytes: 1048576,
    },
  };
}

test('remote snapshot adapter converts valid records and strips extra fields', () => {
  const snapshot = toZyrquenSnapshot(validSnapshot());
  assert.equal(snapshot.projects[0].name, 'Real Project');
  assert.equal('extraField' in snapshot.projects[0], false);
  assert.equal(snapshot.files[0].checklist?.[0].done, true);
  assert.equal(snapshot.resources[0].projectId, null);
  assert.equal(snapshot.preferences.defaultRoute, 'home');
});

test('remote snapshot adapter fails closed when preferences are not initialized', () => {
  const snapshot = validSnapshot();
  snapshot.preferences = null;
  assert.throws(
    () => toZyrquenSnapshot(snapshot),
    (error: unknown) =>
      error instanceof WorkspaceApiError &&
      error.code === 'WORKSPACE_PREFERENCES_NOT_INITIALIZED',
  );
});

test('remote snapshot adapter rejects demo data from remote workspace', () => {
  const snapshot = validSnapshot();
  snapshot.projects[0].isDemoData = true;
  assert.throws(
    () => toZyrquenSnapshot(snapshot),
    (error: unknown) =>
      error instanceof WorkspaceApiError &&
      error.code === 'WORKSPACE_DEMO_DATA_REJECTED',
  );
});

test('remote snapshot adapter rejects invalid enum and missing fields', () => {
  const badStatus = validSnapshot();
  badStatus.projects[0].status = 'unknown';
  assert.throws(() => toZyrquenSnapshot(badStatus), /WORKSPACE_SNAPSHOT_INVALID/);

  const missingName = validSnapshot();
  delete missingName.files[0].name;
  assert.throws(() => toZyrquenSnapshot(missingName), /WORKSPACE_SNAPSHOT_INVALID/);
});
