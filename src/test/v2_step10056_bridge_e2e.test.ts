// @vitest-environment node
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

describe('Full-Stack HTTP E2E: V2 Checkpoint 10056 Bridge & Tier-2 HMAC Governance', () => {
  let server: http.Server;
  let baseUrl = '';
  let tmpDataDir = '';
  let prevDataDir: string | undefined;
  let prevNoAutostart: string | undefined;
  let prevWorkflowDb: string | undefined;
  let prevApprovalSecret: string | undefined;
  let prevForceNoCuda: string | undefined;

  beforeAll(async () => {
    tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-v2-10056-e2e-'));
    prevDataDir = process.env.ZYRQUEN_DATA_DIR;
    prevNoAutostart = process.env.ZYRQUEN_NO_AUTOSTART;
    prevWorkflowDb = process.env.ZYRQUEN_WORKFLOW_DB_PATH;
    prevApprovalSecret = process.env.ZYRQUEN_APPROVAL_SECRET;
    prevForceNoCuda = process.env.ZYRQUEN_FORCE_NO_CUDA;
    process.env.ZYRQUEN_FORCE_NO_CUDA = '1';

    process.env.ZYRQUEN_DATA_DIR = tmpDataDir;
    process.env.ZYRQUEN_NO_AUTOSTART = '1';
    process.env.ZYRQUEN_WORKFLOW_DB_PATH = path.join(tmpDataDir, 'workflow_governance.db');
    delete process.env.ZYRQUEN_APPROVAL_SECRET;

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
    if (prevWorkflowDb === undefined) delete process.env.ZYRQUEN_WORKFLOW_DB_PATH;
    else process.env.ZYRQUEN_WORKFLOW_DB_PATH = prevWorkflowDb;
    if (prevApprovalSecret === undefined) delete process.env.ZYRQUEN_APPROVAL_SECRET;
    else process.env.ZYRQUEN_APPROVAL_SECRET = prevApprovalSecret;
    if (prevForceNoCuda === undefined) delete process.env.ZYRQUEN_FORCE_NO_CUDA;
    else process.env.ZYRQUEN_FORCE_NO_CUDA = prevForceNoCuda;

    try {
      fs.rmSync(tmpDataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    } catch {
      // ignore cleanup contention
    }
  });

  it('Verifies PureContinualTrainerV2 Checkpoint 10056, enforces Tier-2 HMAC governance, and fails closed when CUDA is absent', async () => {
    const unauth = await fetch(`${baseUrl}/api/native/v2/step10056/status`);
    expect(unauth.status).toBe(401);

    const adminSetup = await fetch(`${baseUrl}/api/auth/claim-admin`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'v2-admin@zyrquen.local',
        displayName: 'V2 Admin',
        password: 'AdminPassword123!',
      }),
    });
    expect(adminSetup.status).toBe(201);
    const { token: adminToken } = (await adminSetup.json()) as { token: string };

    const memberReg = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'v2-member@zyrquen.local',
        displayName: 'V2 Member',
        password: 'MemberPassword123!',
      }),
    });
    expect(memberReg.status).toBe(201);
    const { token: memberToken } = (await memberReg.json()) as { token: string };

    const adminHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${adminToken}` };
    const memberHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${memberToken}` };

    const statusRes = await fetch(`${baseUrl}/api/native/v2/step10056/status`, {
      headers: memberHeaders,
    });
    expect(statusRes.status).toBe(200);
    const statusJson = (await statusRes.json()) as {
      ok: boolean;
      trainer_class: string;
      model_class: string;
      checkpoint: { global_step: number; sha256_verified: boolean };
      governance: { secret_configured: boolean };
    };
    expect(statusJson.ok).toBe(true);
    expect(statusJson.trainer_class).toBe('PureContinualTrainerV2');
    expect(statusJson.model_class).toBe('PureNativeTransformerLMV2');
    expect(statusJson.checkpoint.global_step).toBe(10056);
    expect(statusJson.checkpoint.sha256_verified).toBe(true);
    expect(statusJson.governance.secret_configured).toBe(false);

    // Without ZYRQUEN_APPROVAL_SECRET, Tier-2 governance request must fail closed
    const blockedReq = await fetch(`${baseUrl}/api/native/v2/step10056/governance/request`, {
      method: 'POST',
      headers: memberHeaders,
      body: JSON.stringify({ datasetPreset: 'clean_coding_repair' }),
    });
    expect(blockedReq.status).toBe(403);

    // Configure Tier-2 approval secret and trigger worker refresh via trailing separator alias
    process.env.ZYRQUEN_APPROVAL_SECRET = 'zyrquen-e2e-tier2-hmac-secret-2026';
    process.env.ZYRQUEN_DATA_DIR = `${tmpDataDir}${path.sep}`;

    const reqRes = await fetch(`${baseUrl}/api/native/v2/step10056/governance/request`, {
      method: 'POST',
      headers: memberHeaders,
      body: JSON.stringify({ datasetPreset: 'clean_coding_repair' }),
    });
    expect(reqRes.status).toBe(201);
    const reqJson = (await reqRes.json()) as { ok: boolean; approval: { id: string; status: string } };
    expect(reqJson.ok).toBe(true);
    expect(reqJson.approval.status).toBe('pending');

    // Member cannot decide Tier-2 approval
    const memberDecide = await fetch(`${baseUrl}/api/native/v2/step10056/governance/decide`, {
      method: 'POST',
      headers: memberHeaders,
      body: JSON.stringify({ approvalId: reqJson.approval.id, decision: 'approve' }),
    });
    expect(memberDecide.status).toBe(403);

    // Admin signs Tier-2 HMAC approval
    const adminDecide = await fetch(`${baseUrl}/api/native/v2/step10056/governance/decide`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        approvalId: reqJson.approval.id,
        decision: 'approve',
        reason: 'E2E Tier-2 verification',
      }),
    });
    expect(adminDecide.status).toBe(200);
    const decideJson = (await adminDecide.json()) as {
      ok: boolean;
      status: string;
      approval: { signature_present: boolean };
    };
    expect(decideJson.ok).toBe(true);
    expect(decideJson.status).toBe('APPROVED');
    expect(decideJson.approval.signature_present).toBe(true);

    // Invalid ticket is blocked
    const invalidTrain = await fetch(`${baseUrl}/api/native/v2/step10056/resume-train`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ approvalId: 'invalid-ticket-id' }),
    });
    expect(invalidTrain.status).toBe(403);

    // Valid ticket on non-CUDA container fails closed with 409 WAITING_FOR_CUDA without consuming ticket
    const trainRes = await fetch(`${baseUrl}/api/native/v2/step10056/resume-train`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        approvalId: reqJson.approval.id,
        datasetPreset: 'clean_coding_repair',
        steps: 5,
      }),
    });
    expect(trainRes.status).toBe(409);
    const trainJson = (await trainRes.json()) as {
      ok: boolean;
      status: string;
      governance_verified: boolean;
      approval_ticket_consumed: boolean;
      trainer_class: string;
    };
    expect(trainJson.ok).toBe(false);
    expect(trainJson.status).toBe('WAITING_FOR_CUDA');
    expect(trainJson.governance_verified).toBe(true);
    expect(trainJson.approval_ticket_consumed).toBe(false);
    expect(trainJson.trainer_class).toBe('PureContinualTrainerV2');
  }, 45_000);
});
