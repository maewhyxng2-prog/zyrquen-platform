import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, randomUUID } from 'node:crypto';
import { consumeApprovedIntent, createExecutionIntent, createSession, decideApproval, recordExecutionResult, verifyAuditChain } from './persistence.ts';

const enabled = process.env.ZYRQUEN_RUN_PERSISTENCE_INTEGRATION === 'true' && Boolean(process.env.DATABASE_URL);

test('PostgreSQL persists owner-bound intents, Admin decisions and verifiable append-only audit', { skip: !enabled }, async () => {
  const owner = `integration-owner-${randomUUID()}`;
  const admin = `integration-admin-${randomUUID()}`;
  const workspaceProjectId = `integration-${randomUUID()}`;
  const session = await createSession(owner, workspaceProjectId);
  const executionId = randomUUID();
  const commandSha256 = createHash('sha256').update(JSON.stringify({ command: 'npm test', cwd: '/workspace', workspaceProjectId })).digest('hex');
  const cwdSha256 = createHash('sha256').update('/workspace').digest('hex');
  const intent = await createExecutionIntent({ sessionId: session.id, executionId, workspaceProjectId, commandSha256, cwdSha256, workspaceSnapshotSha256: 'a'.repeat(64), profile: 'node-test', ownerSubject: owner });
  assert.equal('error' in intent, false);
  const decision = await decideApproval({ sessionId: session.id, executionId, workspaceProjectId, commandSha256, decision: 'APPROVED', reason: 'integration verification only', adminSubject: admin });
  assert.equal('error' in decision, false);
  if ('error' in decision) return;
  assert.equal(decision.approved, true);
  assert.equal(decision.executionAllowed, false);
  const replay = await decideApproval({ sessionId: session.id, executionId, workspaceProjectId, commandSha256, decision: 'APPROVED', reason: 'replay attempt', adminSubject: admin });
  assert.equal('error' in replay, true);
  const consumed = await consumeApprovedIntent({ sessionId: session.id, executionId, workspaceProjectId, ownerSubject: owner, workspaceSnapshotSha256: 'a'.repeat(64) });
  if ('error' in consumed) assert.fail(`consumeApprovedIntent error: ${consumed.error}`);
  assert.equal(consumed.profile, 'node-test');
  const replayGrant = await consumeApprovedIntent({ sessionId: session.id, executionId, workspaceProjectId, ownerSubject: owner, workspaceSnapshotSha256: 'a'.repeat(64) });
  assert.equal('error' in replayGrant, true);
  const recorded = await recordExecutionResult({ jti: consumed.jti, actorSubject: owner, state: 'COMPLETED', result: { exitCode: 0, outputSha256: 'b'.repeat(64) } });
  assert.equal(recorded, true);
  const duplicateResult = await recordExecutionResult({ jti: consumed.jti, actorSubject: owner, state: 'FAILED', result: { exitCode: 1 } });
  assert.equal(duplicateResult, false);
  const audit = await verifyAuditChain();
  assert.equal(audit.valid, true);
  assert.equal(audit.state, 'VERIFIED');
});
