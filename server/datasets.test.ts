import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildDatasetSummary,
  normalizeOriginType,
  queryDatasetItems,
  verifyManifestsReadOnly,
} from './datasets.ts';

test('normalizeOriginType unifies lowercase and uppercase historical tags', () => {
  assert.equal(normalizeOriginType('source_fact'), 'SOURCE_FACT');
  assert.equal(normalizeOriginType('DERIVED_EXAMPLE'), 'DERIVED_EXAMPLE');
  assert.equal(normalizeOriginType('synthetic_task'), 'SYNTHETIC_TASK');
  assert.equal(normalizeOriginType(null), 'UNCLASSIFIED_LEGACY');
});

test('buildDatasetSummary reads real M6.8 cumulative counts and keeps training blocked', () => {
  const summary = buildDatasetSummary(false);
  assert.equal(summary.ok, true);
  assert.equal(summary.readOnly, true);
  assert.equal(summary.buckets.verified, 2680);
  assert.equal(summary.modelTraining, 'NOT RUN');
  assert.equal(summary.trainingReadiness, 'BLOCKED');
  assert.equal(summary.overwritesAnyBaseline, false);
  const originSum = Object.values(summary.breakdown.originType).reduce((a, b) => a + b, 0);
  assert.equal(originSum, 2680);
});

test('queryDatasetItems enforces pagination cap and filters real M6.8 records', () => {
  const res = queryDatasetItems({ bucket: 'verified', milestone: 'm6.8', origin: 'SOURCE_FACT', limit: 999 });
  assert.equal(res.ok, true);
  assert.equal(res.limit, 100);
  assert.equal(res.total, 10);
  assert.equal(res.items.length, 10);
  assert.ok(res.items.every((item) => item.milestone === 'm6.8' && item.origin_type === 'SOURCE_FACT'));

  const searched = queryDatasetItems({ bucket: 'verified', q: 'RFC 9485', limit: 20 });
  assert.ok(searched.total >= 1);
  assert.ok(searched.items.some((item) => item.task_id.startsWith('m68_')));
});

test('verifyManifestsReadOnly reports present manifests cleanly and handles missing legacy m5.2 honestly', () => {
  const manifests = verifyManifestsReadOnly();
  assert.equal(manifests.length, 15);
  assert.equal(manifests.find((m) => m.name === 'm6.8')?.status, 'PASS');
  assert.equal(manifests.find((m) => m.name === 'm6.7')?.status, 'PASS');
  const failedCorrupt = manifests.filter((m) => m.status === 'FAILED');
  assert.equal(failedCorrupt.length, 0);
  const missingUnexpected = manifests.filter(
    (m) => m.status === 'MISSING_MANIFEST' && m.name !== 'm5.2',
  );
  assert.equal(missingUnexpected.length, 0);
  const m52 = manifests.find((m) => m.name === 'm5.2');
  assert.ok(
    m52 && (m52.status === 'PASS' || m52.status === 'INCOMPLETE_MISSING_LOGS' || m52.status === 'MISSING_MANIFEST'),
  );
});
