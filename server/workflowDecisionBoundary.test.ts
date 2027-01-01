import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const source = readFileSync(new URL('./workflow.ts', import.meta.url), 'utf8');

function segment(startMarker: string, endMarker?: string): string {
  const start = source.indexOf(startMarker);
  assert.notEqual(start, -1, 'route marker not found: ' + startMarker);
  if (!endMarker) return source.slice(start);
  const end = source.indexOf(endMarker, start);
  assert.notEqual(end, -1, 'route end marker not found: ' + endMarker);
  return source.slice(start, end);
}

test('P149 approvals list is owner scoped', () => {
  const approvals = segment(
    "router.get('/approvals'",
    "router.get('/runs/:runId/events'",
  );
  assert.ok(approvals.includes("WHERE s.owner_subject=$1 AND s.state='waiting_approval'"));
});

test('P150 decision requires admin and owner scoped run lookup', () => {
  const decision = segment(
    "router.post('/runs/:runId/steps/:stepKey/decision'",
  );
  assert.ok(decision.includes('requireAdmin()'));
  assert.ok(decision.includes(
    'FROM workflow_runs WHERE id=$1 AND owner_subject=$2',
  ));
  assert.ok(decision.includes('[req.params.runId, subject]'));
  assert.ok(decision.includes(
    "WHERE run_id=$1 AND step_key=$2 AND owner_subject=$3 AND state='waiting_approval'",
  ));
});

test('P151 decision never executes as another run owner', () => {
  const decision = segment(
    "router.post('/runs/:runId/steps/:stepKey/decision'",
  );
  assert.equal(decision.includes('runOwner'), false);
  assert.ok(decision.includes('recordEvent(subject, routeParam(req.params.runId)'));
  assert.ok(decision.includes('executeRun(subject, routeParam(req.params.runId))'));
  assert.ok(decision.includes('syncRunState(subject, routeParam(req.params.runId))'));
});
