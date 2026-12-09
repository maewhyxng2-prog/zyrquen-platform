// @vitest-environment node
import { execFileSync } from 'node:child_process';
import crypto from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { IntelligenceWorkflowOverview, IntelligenceWorkflowRun } from '../types';

function git(cwd: string, ...args: string[]): string {
  return execFileSync('git', ['-C', cwd, ...args], { encoding: 'utf8' }).trim();
}

describe('HTTP E2E: Real Repository Workflow -> Code Diff Viewer -> Tier-2 HMAC ApprovalGate', () => {
  let server: http.Server;
  let baseUrl = '';
  let tmpDataDir = '';
  let tmpRepoDir = '';
  let origHead = '';
  let prevDataDir: string | undefined;
  let prevNoAutostart: string | undefined;

  const buggyCalc = 'def add(a: int, b: int) -> int:\n    return a - b\n';
  const testCalc =
    'import unittest\nfrom calc import add\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n';

  beforeAll(async () => {
    tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-repo-e2e-data-'));
    tmpRepoDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-repo-e2e-git-'));

    fs.writeFileSync(path.join(tmpRepoDir, 'calc.py'), buggyCalc, 'utf8');
    fs.writeFileSync(path.join(tmpRepoDir, 'test_calc.py'), testCalc, 'utf8');
    git(tmpRepoDir, 'init');
    git(tmpRepoDir, 'config', 'user.name', 'E2E Bot');
    git(tmpRepoDir, 'config', 'user.email', 'e2e@zyrquen.local');
    git(tmpRepoDir, 'add', '.');
    git(tmpRepoDir, 'commit', '-m', 'Initial buggy repo');
    origHead = git(tmpRepoDir, 'rev-parse', 'HEAD');

    prevDataDir = process.env.ZYRQUEN_DATA_DIR;
    prevNoAutostart = process.env.ZYRQUEN_NO_AUTOSTART;
    process.env.ZYRQUEN_DATA_DIR = tmpDataDir;
    process.env.ZYRQUEN_NO_AUTOSTART = '1';

    const { createApp } = await import('../../server');
    const app = await createApp({ attachVite: false });
    await new Promise<void>((resolve) => {
      server = app.listen(0, '127.0.0.1', () => resolve());
    });
    const addr = server.address();
    if (!addr || typeof addr === 'string') {
      throw new Error('Failed to bind ephemeral E2E server port');
    }
    baseUrl = `http://127.0.0.1:${addr.port}`;
  }, 30_000);

  afterAll(async () => {
    await new Promise<void>((resolve) => {
      if (!server) return resolve();
      server.close(() => resolve());
    });
    if (prevDataDir === undefined) delete process.env.ZYRQUEN_DATA_DIR;
    else process.env.ZYRQUEN_DATA_DIR = prevDataDir;
    if (prevNoAutostart === undefined) delete process.env.ZYRQUEN_NO_AUTOSTART;
    else process.env.ZYRQUEN_NO_AUTOSTART = prevNoAutostart;
    for (const dir of [tmpDataDir, tmpRepoDir]) {
      try {
        fs.rmSync(dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
      } catch {
        // ignore cleanup contention
      }
    }
  });

  it('Executes isolated repo workflow, rejects invalid/spoofed inputs fail-closed, preserves repo pre-approval, and applies via Tier-2 HMAC', async () => {
    const adminSetup = await fetch(`${baseUrl}/api/auth/claim-admin`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'repo-admin@zyrquen.local',
        displayName: 'Repo Admin',
        password: 'AdminPassword123!',
      }),
    });
    expect(adminSetup.status).toBe(201);
    const { token: adminToken } = (await adminSetup.json()) as { token: string };

    const memberReg = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'repo-member@zyrquen.local',
        displayName: 'Repo Member',
        password: 'MemberPassword123!',
      }),
    });
    expect(memberReg.status).toBe(201);
    const { token: userToken } = (await memberReg.json()) as { token: string };

    const adminHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${adminToken}` };
    const userHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${userToken}` };

    // 1. Invalid repository path must fail closed with HTTP 400
    const badRepoRes = await fetch(`${baseUrl}/api/intelligence-workflow/repo-repair`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({
        repoPath: '/path/that/does/not/exist/zyrquen_missing',
        command: 'Inspect missing repo',
      }),
    });
    expect(badRepoRes.status).toBe(400);
    const badRepoJson = (await badRepoRes.json()) as { ok: boolean; reason?: string };
    expect(badRepoJson.ok).toBe(false);
    expect(badRepoJson.reason).toBe('INVALID_REPOSITORY');

    // 2. Real repo repair workflow with spoofed client diffSha256 (must be ignored/overridden by real byte SHA-256)
    const spoofHash = '0'.repeat(64);
    const runRes = await fetch(`${baseUrl}/api/intelligence-workflow/repo-repair`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({
        repoPath: tmpRepoDir,
        command: 'Fix add subtraction bug in calc.py',
        testPaths: ['test_calc.py'],
        diffSha256: spoofHash,
      }),
    });
    expect(runRes.status).toBe(201);
    const runJson = (await runRes.json()) as { ok: boolean; run: IntelligenceWorkflowRun };
    const pendingRun = runJson.run;
    expect(runJson.ok).toBe(true);
    expect(pendingRun.status).toBe('PENDING_APPROVAL');
    expect(pendingRun.repo_context?.head).toBe(origHead);
    expect(pendingRun.repo_context?.working_tree_status).toBe('CLEAN');
    expect(pendingRun.inspection?.inspected_files).toContain('calc.py');
    expect(pendingRun.inspection?.exit_status).toBe(0);
    expect(pendingRun.verification.unit_tests.status).toBe('PASS');
    expect(pendingRun.verification.unit_tests.exit_code).toBe(0);
    expect(pendingRun.verification.regression.status).toBe('PASS');
    expect(pendingRun.verification.regression.regression_detected).toBe(false);
    expect(pendingRun.diff_summary?.changed_files).toEqual(['calc.py']);
    expect(pendingRun.diff_summary?.diff_sha256).not.toBe(spoofHash);

    const actualSha = crypto
      .createHash('sha256')
      .update(pendingRun.diff_summary!.unified_diff, 'utf8')
      .digest('hex');
    expect(pendingRun.diff_summary?.diff_sha256).toBe(actualSha);
    expect(pendingRun.evidence_manifest?.diff_sha256).toBe(actualSha);

    // Original repository MUST still be unmodified
    expect(fs.readFileSync(path.join(tmpRepoDir, 'calc.py'), 'utf8')).toBe(buggyCalc);
    expect(git(tmpRepoDir, 'status', '--porcelain')).toBe('');

    // 3. Non-admin cannot approve; mismatched expectedDiffSha256 is refused even for admin
    const memberApprove = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${pendingRun.id}/approve`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({ decision: 'approve' }),
    });
    expect(memberApprove.status).toBe(403);

    const spoofApprove = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${pendingRun.id}/approve`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        decision: 'approve',
        expectedDiffSha256: spoofHash,
      }),
    });
    expect(spoofApprove.status).toBe(403);
    expect(fs.readFileSync(path.join(tmpRepoDir, 'calc.py'), 'utf8')).toBe(buggyCalc);

    // 4. Admin approves with matching diff SHA-256 & Tier-2 HMAC ticket
    const adminApprove = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${pendingRun.id}/approve`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        decision: 'approve',
        approvalId: pendingRun.tier2_approval?.approval_id,
        expectedDiffSha256: actualSha,
        reason: 'Verified isolated diff and unit tests',
      }),
    });
    expect(adminApprove.status).toBe(200);
    const approvedRun = ((await adminApprove.json()) as { run: IntelligenceWorkflowRun }).run;
    expect(approvedRun.status).toBe('PASS');
    expect(approvedRun.evidence_sealed).toBe(true);
    expect(approvedRun.evidence_manifest?.immutable).toBe(true);
    expect(approvedRun.verification.can_claim_success).toBe(true);
    expect(approvedRun.verification.regression.status).toBe('PASS');
    expect(approvedRun.verification.regression.regression_detected).toBe(false);
    expect(approvedRun.verification.regression.workspace).toBe('repository');
    expect(fs.readFileSync(path.join(tmpRepoDir, 'calc.py'), 'utf8')).toContain('return a + b');
    // No auto-commit or push occurred
    expect(git(tmpRepoDir, 'rev-parse', 'HEAD')).toBe(origHead);

    // Overview returns sealed run & verified learning entry
    const ovRes = await fetch(`${baseUrl}/api/intelligence-workflow/overview`, { headers: adminHeaders });
    expect(ovRes.status).toBe(200);
    const ov = (await ovRes.json()) as IntelligenceWorkflowOverview;
    expect(ov.latest_run?.id).toBe(pendingRun.id);
    expect(ov.learning_queue.verified_count).toBeGreaterThanOrEqual(1);
  }, 45_000);
});
