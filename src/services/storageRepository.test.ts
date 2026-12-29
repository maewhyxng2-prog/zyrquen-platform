import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { zyrquenRepository } from './storageRepository.ts';

class FakeStorage {
  values = new Map<string, string>();
  getItem(key: string) { return this.values.get(key) ?? null; }
  setItem(key: string, value: string) { this.values.set(key, value); }
  removeItem(key: string) { this.values.delete(key); }
}
const storage = new FakeStorage();
(globalThis as { window?: unknown }).window = { localStorage: storage };

function snapshotWithDemo() {
  return {
    projects: [
      { id: 'demo-1', isDemoData: true },
      { id: 'real-1', isDemoData: false },
    ],
    files: [{ id: 'demo-file', isDemoData: true }],
    resources: [],
    activities: [{ id: 'demo-act', isDemoData: true }],
    preferences: {
      displayName: 'ผู้ใช้งานต้นแบบ',
      roleLabel: 'Product Workspace',
      defaultRoute: 'home',
      sidebarCollapsedByDefault: false,
      compactDensity: false,
      reduceMotion: false,
      storageQuotaBytes: 123,
    },
  };
}

test('repository starts empty with no demo data', () => {
  storage.values.clear();
  assert.equal(zyrquenRepository.mode, 'local');
  const snapshot = zyrquenRepository.loadSnapshot();
  assert.deepEqual(snapshot.projects, []);
  assert.deepEqual(snapshot.files, []);
  assert.deepEqual(snapshot.resources, []);
  assert.deepEqual(snapshot.activities, []);
  assert.equal(snapshot.preferences.displayName, '');
});
test('loadSnapshot returns an independent clone', () => {
  storage.values.clear();
  const first = zyrquenRepository.loadSnapshot();
  first.projects.push({} as (typeof first.projects)[number]);
  assert.equal(zyrquenRepository.loadSnapshot().projects.length, 0);
});
test('legacy demo storage is stripped and real local items kept', () => {
  storage.values.clear();
  storage.setItem('zyrquen.workspace.demo.v1',
    JSON.stringify(snapshotWithDemo()));
  const snapshot = zyrquenRepository.loadSnapshot();
  assert.deepEqual(snapshot.projects.map((p) => p.id), ['real-1']);
  assert.deepEqual(snapshot.files, []);
  assert.deepEqual(snapshot.activities, []);
  assert.equal(snapshot.preferences.displayName, '');
  assert.equal(storage.getItem('zyrquen.workspace.demo.v1'), null);
  assert.ok(storage.getItem('zyrquen.workspace.v3'));
});
test('saveSnapshot never persists demo items', () => {
  storage.values.clear();
  zyrquenRepository.saveSnapshot(
    snapshotWithDemo() as never);
  const saved = JSON.parse(storage.getItem('zyrquen.workspace.v3') ?? '{}');
  assert.deepEqual(saved.projects.map((p: { id: string }) => p.id), ['real-1']);
});
test('v2 storage migrates to v3 with demo stripped', () => {
  storage.values.clear();
  storage.setItem('zyrquen.workspace.v2',
    JSON.stringify(snapshotWithDemo()));
  const snapshot = zyrquenRepository.loadSnapshot();
  assert.deepEqual(snapshot.projects.map((p) => p.id), ['real-1']);
  assert.equal(storage.getItem('zyrquen.workspace.v2'), null);
  assert.ok(storage.getItem('zyrquen.workspace.v3'));
});
test('clearSnapshot returns empty snapshot', () => {
  const snapshot = zyrquenRepository.clearSnapshot();
  assert.deepEqual(snapshot.projects, []);
  assert.equal(snapshot.preferences.displayName, '');
});
test('demo seed and reset demo UI are gone', () => {
  assert.equal(existsSync(new URL('../data/demoSeed.ts', import.meta.url)), false);
  const app = readFileSync(new URL('../App.tsx', import.meta.url), 'utf8');
  const settings = readFileSync(
    new URL('../views/SettingsView.tsx', import.meta.url), 'utf8');
  const repo = readFileSync(
    new URL('./storageRepository.ts', import.meta.url), 'utf8');
  assert.ok(!app.includes('local-demo'));
  assert.ok(!app.includes('onRequestResetDemo'));
  assert.ok(!settings.includes('Demo Data'));
  assert.ok(!repo.includes('DEMO_SEED_SNAPSHOT'));
});
