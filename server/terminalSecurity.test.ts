import test from 'node:test';
import assert from 'node:assert/strict';
import { executionIntentHashes, resolveExecutionProfile, terminalStatus, validatePreflightInput } from './terminalSecurity.ts';

test('preflight accepts only complete bounded request shapes', () => {
  const valid = validatePreflightInput({
    sessionId: 's1', executionId: 'e1', workspaceProjectId: 'p1',
    command: 'npm test', cwd: '/projects/p1',
  });
  assert.equal(valid.valid, true);
});

test('preflight rejects missing identifiers and malformed bodies', () => {
  assert.equal(validatePreflightInput(null).valid, false);
  assert.equal(validatePreflightInput({ command: 'ls' }).valid, false);
});

test('preflight rejects oversized command and path values', () => {
  const base = { sessionId: 's', executionId: 'e', workspaceProjectId: 'p', cwd: '/projects/p' };
  assert.equal(validatePreflightInput({ ...base, command: 'x'.repeat(4097) }).valid, false);
  assert.equal(validatePreflightInput({ ...base, command: 'ls', cwd: 'x'.repeat(1025) }).valid, false);
});

test('status never grants approval or execution before security dependencies exist', () => {
  const status = terminalStatus(false);
  assert.equal(status.controlPlane, 'BLOCKED');
  assert.equal(status.approved, false);
  assert.equal(status.executionAllowed, false);
  assert.equal(status.resourceLimitsEnforced, false);
  assert.equal(status.authentication, 'NOT_CONFIGURED');
  assert.equal(status.worker, 'NOT_CONNECTED');
});

test('execution intent hashes bind command, working directory and workspace', () => {
 const first=executionIntentHashes('npm test','/workspace/app','app');
 assert.deepEqual(first,executionIntentHashes('npm test','/workspace/app','app'));
 assert.notEqual(first.commandSha256,executionIntentHashes('npm test','/workspace/other','app').commandSha256);
 assert.notEqual(first.commandSha256,executionIntentHashes('npm run build','/workspace/app','app').commandSha256);
});

test('execution profiles reject arbitrary shell commands', () => {
 assert.equal(resolveExecutionProfile('npm test'),'node-test');
 assert.equal(resolveExecutionProfile('npm run build'),'node-build');
 assert.equal(resolveExecutionProfile('python3 -m pytest -q'),'python-test');
 assert.equal(resolveExecutionProfile('rm -rf /'),null);
 assert.equal(resolveExecutionProfile('npm test && whoami'),null);
});

test('execution readiness remains approval-gated even when dependencies verify', () => {
 const status=terminalStatus(true,true,{state:'CONNECTED',isolationVerified:true,blockers:[]});
 assert.equal(status.controlPlane,'APPROVAL_GATED');
 assert.equal(status.execution,'APPROVAL_GATED');
 assert.equal(status.capabilities.execution,true);
 assert.equal(status.executionAllowed,false);
 assert.equal(status.approved,false);
});
