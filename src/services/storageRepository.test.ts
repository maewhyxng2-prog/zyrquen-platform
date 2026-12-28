import assert from 'node:assert/strict';
import test from 'node:test';
import { zyrquenRepository } from './storageRepository';

test('repository mode is explicitly local demo, not remote persistence', () => {
  assert.equal(zyrquenRepository.mode, 'local-demo');
});

test('loadSnapshot returns a cloned seed with real collections', () => {
  const first = zyrquenRepository.loadSnapshot();
  assert.equal(Array.isArray(first.projects), true);
  assert.equal(Array.isArray(first.files), true);
  assert.equal(Array.isArray(first.resources), true);
  assert.equal(Array.isArray(first.activities), true);
  assert.equal(typeof first.preferences, 'object');
  const originalLength = first.projects.length;
  first.projects.push({} as (typeof first.projects)[number]);
  const second = zyrquenRepository.loadSnapshot();
  assert.equal(second.projects.length, originalLength);
});

test('resetToDemoSeed returns a fresh valid seed snapshot', () => {
  const snapshot = zyrquenRepository.resetToDemoSeed();
  assert.equal(Array.isArray(snapshot.projects), true);
  assert.equal(Array.isArray(snapshot.files), true);
  assert.equal(Array.isArray(snapshot.resources), true);
  assert.equal(Array.isArray(snapshot.activities), true);
  assert.equal(typeof snapshot.preferences, 'object');
});
