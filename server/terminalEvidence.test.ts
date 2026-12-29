import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, rm, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { inspectWorkspaceEvidence, redactCommandSecrets } from './terminalEvidence.ts';

test('redactCommandSecrets hides tokens, passwords, and JWTs', () => {
  const res = redactCommandSecrets(
    'curl -H "Authorization: Bearer secret123" --token abc123 DATABASE_URL=postgres://user:pass@host/db'
  );
  assert.equal(res.redacted, true);
  assert.doesNotMatch(res.sanitized, /secret123|abc123|user:pass/);
  assert.match(res.sanitized, /\[REDACTED\]/);
});

test('inspectWorkspaceEvidence computes real SHA-256 and blocks traversal/symlink escapes', async () => {
  const root = await mkdtemp(join(tmpdir(), 'zyrquen-ev-root-'));
  const outside = await mkdtemp(join(tmpdir(), 'zyrquen-ev-outside-'));
  try {
    const projDir = join(root, 'projects', 'p1');
    await mkdir(projDir, { recursive: true });
    const content = 'hello zyrquen evidence\n';
    await writeFile(join(projDir, 'note.txt'), content, 'utf8');
    await writeFile(join(outside, 'secret.txt'), 'top-secret', 'utf8');
    await symlink(outside, join(root, 'projects', 'escape-proj'), 'dir');

    const ok = await inspectWorkspaceEvidence(root, 'p1', 'projects/p1');
    assert.equal(ok.ok, true);
    if (ok.ok) {
      assert.equal(ok.files.length, 1);
      assert.equal(ok.files[0].path, 'note.txt');
      assert.equal(ok.files[0].sha256, createHash('sha256').update(content).digest('hex'));
    }

    const traversal = await inspectWorkspaceEvidence(root, 'p1', '../outside');
    assert.equal(traversal.ok, false);
    if (!traversal.ok) assert.equal(traversal.code, 'CWD_OUTSIDE_WORKSPACE');

    const symlinkEscape = await inspectWorkspaceEvidence(root, 'escape-proj', 'projects/escape-proj');
    assert.equal(symlinkEscape.ok, false);
    if (!symlinkEscape.ok) assert.equal(symlinkEscape.code, 'CWD_OUTSIDE_WORKSPACE');

    const missingRoot = await inspectWorkspaceEvidence('', 'p1', 'projects/p1');
    assert.equal(missingRoot.ok, false);
    if (!missingRoot.ok) assert.equal(missingRoot.code, 'WORKSPACE_ROOT_NOT_CONFIGURED');
  } finally {
    await rm(root, { recursive: true, force: true });
    await rm(outside, { recursive: true, force: true });
  }
});
