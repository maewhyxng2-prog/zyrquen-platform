// @vitest-environment node
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import type { IntelligenceWorkflowOverview, IntelligenceWorkflowRun } from '../types';

describe('Full-Stack HTTP E2E: ZYRQUEN Ω∞ Native Intelligence Workflow', () => {
  let server: http.Server;
  let baseUrl = '';
  let tmpDataDir = '';
  let prevDataDir: string | undefined;
  let prevNoAutostart: string | undefined;

  beforeAll(async () => {
    tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-iw-e2e-'));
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
    try {
      fs.rmSync(tmpDataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    } catch {
      // ignore cleanup contention
    }
  });

  it('Enforces RBAC, 5-stage Intelligence Cycle, Fail-Closed ApprovalGate, NO_EVIDENCE rejection, OHEM curation, and Tier-2 Candidate/Active checkpoints', async () => {
    // Unauthenticated access must fail closed
    const unauth = await fetch(`${baseUrl}/api/intelligence-workflow/overview`);
    expect(unauth.status).toBe(401);

    // 1. Setup Admin & Member accounts
    const adminSetup = await fetch(`${baseUrl}/api/auth/claim-admin`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'iw-admin@zyrquen.local',
        displayName: 'IW Admin',
        password: 'AdminPassword123!',
      }),
    });
    expect(adminSetup.status).toBe(201);
    const { token: adminToken } = (await adminSetup.json()) as { token: string };

    const memberReg = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'iw-member@zyrquen.local',
        displayName: 'IW Member',
        password: 'MemberPassword123!',
      }),
    });
    expect(memberReg.status).toBe(201);
    const { token: userToken } = (await memberReg.json()) as { token: string };

    const adminHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${adminToken}` };
    const userHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${userToken}` };

    // 2. Member executes read-only repository inspection cycle
    const inspectRes = await fetch(`${baseUrl}/api/intelligence-workflow/commands`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({
        command: 'Inspect python_core/intelligence_workflow.py structure and dependency DAG',
        targetPath: 'python_core/intelligence_workflow.py',
        permissionPolicy: 'read_only',
      }),
    });
    expect(inspectRes.status).toBe(201);
    const inspectJson = (await inspectRes.json()) as { ok: boolean; run: IntelligenceWorkflowRun };
    expect(inspectJson.ok).toBe(true);
    expect(inspectJson.run.status, JSON.stringify({ verification: inspectJson.run.verification, cycle: inspectJson.run.cycle, source_attribution: inspectJson.run.source_attribution }, null, 2)).toBe('PASS');
    expect(inspectJson.run.cycle.map((s) => s.stage)).toEqual(['UNDERSTAND', 'REASON', 'ACT', 'VERIFY', 'LEARN']);
    expect(inspectJson.run.source_attribution.native_model.source_name).toBe('ZYRQUEN Native Model');
    expect(inspectJson.run.source_attribution.native_model.is_primary).toBe(true);
    expect(inspectJson.run.source_attribution.workflow_engine.source_name).toBe('Workflow Engine');
    expect(inspectJson.run.source_attribution.verified_memory.source_name).toBe('Verified Memory');
    expect(inspectJson.run.source_attribution.external_runtime?.source_name).toBe('Gemini External Runtime');
    expect(inspectJson.run.source_attribution.external_runtime?.status).toBe('DISABLED_BY_DEFAULT');
    expect(inspectJson.run.source_attribution.external_runtime?.used).toBe(false);
    expect(inspectJson.run.source_attribution.external_runtime?.fallback_allowed).toBe(false);
    expect(inspectJson.run.source_attribution.provenance?.primary_intelligence).toBe('ZYRQUEN Native Model');
    expect(inspectJson.run.source_attribution.provenance?.execution_mode).toBe('NATIVE_FIRST');
    expect(inspectJson.run.source_attribution.provenance?.fallback_to_external_forbidden).toBe(true);
    expect(inspectJson.run.verification.can_claim_success).toBe(true);

    // 3. NO_EVIDENCE path rejects claim_success with HTTP 422
    const noEvRes = await fetch(`${baseUrl}/api/intelligence-workflow/commands`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({
        command: 'Run without verification evidence',
        permissionPolicy: 'read_only',
        skipVerify: true,
      }),
    });
    expect(noEvRes.status).toBe(201);
    const noEvRun = ((await noEvRes.json()) as { run: IntelligenceWorkflowRun }).run;
    expect(noEvRun.status).toBe('NO_EVIDENCE');

    const fakeClaimRes = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${noEvRun.id}/verify`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({ action: 'claim_success' }),
    });
    expect(fakeClaimRes.status).toBe(422);
    const fakeClaimJson = (await fakeClaimRes.json()) as { rejected?: boolean; status?: string };
    expect(fakeClaimJson.rejected).toBe(true);
    expect(fakeClaimJson.status).toBe('NO_EVIDENCE');

    // 4. Member requests sandbox repair under approval_required -> PENDING_APPROVAL; non-admin cannot approve; admin approves -> PASS
    const repairReqRes = await fetch(`${baseUrl}/api/intelligence-workflow/commands`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({
        command: 'Fix subtract bug in math_helper.py and verify unit tests',
        permissionPolicy: 'approval_required',
        workspace: 'e2e_repair',
        sandboxFiles: {
          'math_helper.py': 'def multiply(a: int, b: int) -> int:\n    return a + b\n',
          'test_math_helper.py':
            'import unittest\nfrom math_helper import multiply\nclass T(unittest.TestCase):\n    def test_m(self):\n        self.assertEqual(multiply(3, 4), 12)\nif __name__ == "__main__":\n    unittest.main()\n',
        },
        candidateEdits: {
          'math_helper.py': 'def multiply(a: int, b: int) -> int:\n    return a * b\n',
        },
      }),
    });
    expect(repairReqRes.status).toBe(201);
    const pendingRun = ((await repairReqRes.json()) as { run: IntelligenceWorkflowRun }).run;
    expect(pendingRun.status).toBe('PENDING_APPROVAL');

    const userApprove = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${pendingRun.id}/approve`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({ decision: 'approve' }),
    });
    expect(userApprove.status).toBe(403);

    const adminApprove = await fetch(`${baseUrl}/api/intelligence-workflow/runs/${pendingRun.id}/approve`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ decision: 'approve' }),
    });
    expect(adminApprove.status).toBe(200);
    const approvedRun = ((await adminApprove.json()) as { run: IntelligenceWorkflowRun }).run;
    expect(approvedRun.status).toBe('PASS');
    expect(approvedRun.verification.unit_tests.status).toBe('PASS');
    expect(approvedRun.verification.can_claim_success).toBe(true);

    // 5. Learning curation strictly rejects external runtime outputs even if verification flags are supplied
    const geminiReject = await fetch(`${baseUrl}/api/intelligence-workflow/learning/curate`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        inputText: 'External runtime advice on module architecture',
        expectedOutput: 'Use external LLM truth',
        sourceOrigin: 'Gemini External Runtime',
        verifiedByRunner: true,
        independentVerificationPassed: true,
        evidenceSha256: 'f'.repeat(64),
      }),
    });
    expect(geminiReject.status).toBe(400);
    const geminiRejectJson = (await geminiReject.json()) as { reason?: string };
    expect(geminiRejectJson.reason).toBe('UNVERIFIED_EXTERNAL_OUTPUT_CANNOT_BE_GROUND_TRUTH');

    const verifiedInputs = [
      ['Validate SHA256 digest of checkpoint weights before promotion', 'PASS(sha256_ok)', 'train'],
      ['Block repository mutation when read_only policy is selected', 'PASS(policy_ok)', 'train'],
      ['Enforce split quarantine when unseen_test overlaps training prompt', 'PASS(leakage_guard)', 'validation'],
    ];
    for (const [inp, exp, sp] of verifiedInputs) {
      const cRes = await fetch(`${baseUrl}/api/intelligence-workflow/learning/curate`, {
        method: 'POST',
        headers: adminHeaders,
        body: JSON.stringify({
          inputText: inp,
          expectedOutput: exp,
          sourceOrigin: 'Workflow Engine',
          verifiedByRunner: true,
          independentVerificationPassed: true,
          evidenceSha256: 'e'.repeat(64),
          preferredSplit: sp,
          hardnessHint: 1.5,
          buildManifest: true,
        }),
      });
      expect(cRes.status).toBe(201);
    }

    // 6. Tier-2 Gate blocks non-admin and unconfirmed admin, then creates Candidate without mutating Active
    const userTrain = await fetch(`${baseUrl}/api/intelligence-workflow/learning/train`, {
      method: 'POST',
      headers: userHeaders,
      body: JSON.stringify({ tier2Authorized: true }),
    });
    expect(userTrain.status).toBe(403);

    const adminNoTier2 = await fetch(`${baseUrl}/api/intelligence-workflow/learning/train`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ tier2Authorized: false }),
    });
    expect(adminNoTier2.status).toBe(403);

    const adminTrain = await fetch(`${baseUrl}/api/intelligence-workflow/learning/train`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ tier2Authorized: true, epochs: 3 }),
    });
    expect(adminTrain.status).toBe(201);
    const trainJson = (await adminTrain.json()) as {
      ok: boolean;
      active_weights_untouched: boolean;
      active_checkpoint_id: string | null;
      candidate_checkpoint: { id: string };
    };
    expect(trainJson.ok).toBe(true);
    expect(trainJson.active_weights_untouched).toBe(true);
    expect(trainJson.active_checkpoint_id).toBeNull();

    // Promote Candidate -> Active via Tier-2 Admin Authorization
    const promoteRes = await fetch(`${baseUrl}/api/intelligence-workflow/learning/promote`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        tier2Authorized: true,
        candidateCheckpointId: trainJson.candidate_checkpoint.id,
      }),
    });
    expect(promoteRes.status).toBe(200);
    const promoteJson = (await promoteRes.json()) as { ok: boolean; active_checkpoint_id: string };
    expect(promoteJson.active_checkpoint_id).toBe(trainJson.candidate_checkpoint.id);

    // 7. Overview reflects active checkpoint, manifest hash, verified learning queue, and runs
    const overviewRes = await fetch(`${baseUrl}/api/intelligence-workflow/overview`, {
      headers: adminHeaders,
    });
    expect(overviewRes.status).toBe(200);
    const overviewJson = (await overviewRes.json()) as IntelligenceWorkflowOverview;
    expect(overviewJson.ok).toBe(true);
    expect(overviewJson.native_model_status.active_checkpoint?.id).toBe(trainJson.candidate_checkpoint.id);
    expect(overviewJson.dataset_manifests.length).toBeGreaterThanOrEqual(1);
    expect(overviewJson.runs.length).toBeGreaterThanOrEqual(3);
  }, 45_000);
});
