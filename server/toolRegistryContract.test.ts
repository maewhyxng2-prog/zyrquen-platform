import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  TOOL_REGISTRY, getToolContract, validateToolRegistry, withToolTimeout,
} from './workflowEngine.ts';

const entries = Object.entries(TOOL_REGISTRY);

test('P161 registry permission matches readOnly for all 67 tools', () => {
  assert.equal(entries.length, 67);
  assert.equal(entries.filter(([, c]) => c.readOnly).length, 34);
  assert.equal(entries.filter(([, c]) => !c.readOnly).length, 33);
  for (const [, contract] of entries) {
    assert.equal(contract.permission, contract.readOnly ? 'read' : 'write');
  }
});

test('P162 every tool timeout is an integer in contract range', () => {
  for (const [, contract] of entries) {
    assert.equal(Number.isInteger(contract.timeoutMs), true);
    assert.ok(contract.timeoutMs >= 1000);
    assert.ok(contract.timeoutMs <= 120000);
  }
});

test('P163 read tools are safe replay without approval', () => {
  for (const [, contract] of entries.filter(([, c]) => c.readOnly)) {
    assert.equal(contract.idempotencyClass, 'safe_replay');
    assert.equal(contract.approvalRequired, false);
  }
});

test('P164 write tools require ledger and approval', () => {
  for (const [, contract] of entries.filter(([, c]) => !c.readOnly)) {
    assert.equal(contract.idempotencyClass, 'ledger_required');
    assert.equal(contract.approvalRequired, true);
  }
});

test('P165 preview tools stay read only safe replay', () => {
  const previews = entries.filter(([name]) => name.startsWith('workspace.preview_'));
  assert.ok(previews.length > 0);
  for (const [, contract] of previews) {
    assert.equal(contract.readOnly, true);
    assert.equal(contract.idempotencyClass, 'safe_replay');
    assert.equal(contract.approvalRequired, false);
  }
});

test('P166 heavy write tools get at least 60 second timeout', () => {
  const heavy = [
    'workspace.create_files_batch', 'workspace.delete_files_batch',
    'workspace.patch_files_batch', 'workspace.clone_project',
    'workspace.import_bundle', 'workspace.restore_bundle',
    'workspace.copy_files_to_project', 'workspace.replace_text_batch',
    'workspace.repair_files',
  ];
  for (const name of heavy) assert.ok(TOOL_REGISTRY[name].timeoutMs >= 60000);
});

test('P167 registry contains no terminal shell or exec tool class', () => {
  for (const [name] of entries) {
    assert.match(name, /^workspace\.[a-z_]+$/);
    assert.doesNotMatch(name, /(terminal|shell|command|exec)/);
  }
});

test('P168 validateToolRegistry passes real registry and catches broken contract', () => {
  assert.deepEqual(validateToolRegistry(), []);
  const errors = validateToolRegistry({
    'workspace.bad_tool': {
      ...TOOL_REGISTRY['workspace.read_file'],
      permission: 'write',
      timeoutMs: 10,
      idempotencyClass: 'ledger_required',
      approvalRequired: true,
    },
  });
  assert.ok(errors.length >= 4);
});

test('P169 getToolContract fails closed for unknown and terminal tools', () => {
  assert.equal(getToolContract('workspace.read_file')?.permission, 'read');
  assert.equal(getToolContract('workspace.write_file')?.permission, 'write');
  assert.equal(getToolContract('workspace.unknown_tool'), null);
  assert.equal(getToolContract('terminal.execute'), null);
});

test('P170 executor uses contract timeout and ledger class', async () => {
  assert.equal(await withToolTimeout(Promise.resolve('ok'), 1000, 'workspace.read_file'), 'ok');
  await assert.rejects(
    withToolTimeout(
      new Promise((resolve) => setTimeout(() => resolve('late'), 50)),
      5,
      'workspace.read_file',
    ),
    /TOOL_TIMEOUT:workspace\.read_file/,
  );
  const workflowSource = readFileSync(new URL('./workflow.ts', import.meta.url), 'utf8');
  const engineSource = readFileSync(new URL('./workflowEngine.ts', import.meta.url), 'utf8');
  assert.match(workflowSource, /contract\.idempotencyClass === 'ledger_required'/);
  assert.match(workflowSource, /contract\.timeoutMs/);
  assert.match(engineSource, /TOOL_REGISTRY_INVALID/);
});
