// @vitest-environment node
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

describe('Full-Stack HTTP E2E: Self-Repair Mining & GPU Training API', () => {
  let server: http.Server;
  let baseUrl = '';
  let tmpDataDir = '';
  let prevDataDir: string | undefined;
  let prevNoAutostart: string | undefined;
  let prevTicket: string | undefined;

  beforeAll(async () => {
    tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-sr-e2e-'));
    prevDataDir = process.env.ZYRQUEN_DATA_DIR;
    prevNoAutostart = process.env.ZYRQUEN_NO_AUTOSTART;
    prevTicket = process.env.ZYRQUEN_TRAINING_TICKET;

    process.env.ZYRQUEN_DATA_DIR = tmpDataDir;
    process.env.ZYRQUEN_NO_AUTOSTART = '1';
    process.env.ZYRQUEN_TRAINING_TICKET = 'raw-secret-ticket-do-not-expose';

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
    if (prevTicket === undefined) delete process.env.ZYRQUEN_TRAINING_TICKET;
    else process.env.ZYRQUEN_TRAINING_TICKET = prevTicket;

    try {
      fs.rmSync(tmpDataDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
    } catch {
      // ignore cleanup contention
    }
  });

  it('Enforces auth, admin RBAC, path confinement, lifecycle partitioning, and zero secret exposure', async () => {
    const unauth = await fetch(`${baseUrl}/api/self-repair/overview`);
    expect(unauth.status).toBe(401);

    const adminSetup = await fetch(`${baseUrl}/api/auth/claim-admin`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'sr-admin@zyrquen.local',
        displayName: 'SR Admin',
        password: 'AdminPassword123!',
      }),
    });
    expect(adminSetup.status).toBe(201);
    const { token: adminToken } = (await adminSetup.json()) as { token: string };

    const memberReg = await fetch(`${baseUrl}/api/auth/register`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'sr-member@zyrquen.local',
        displayName: 'SR Member',
        password: 'MemberPassword123!',
      }),
    });
    expect(memberReg.status).toBe(201);
    const { token: memberToken } = (await memberReg.json()) as { token: string };

    const adminHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${adminToken}` };
    const memberHeaders = { 'Content-Type': 'application/json', Authorization: `Bearer ${memberToken}` };

    // Member cannot probe environment or ingest runs
    const memberProbe = await fetch(`${baseUrl}/api/self-repair/probe-environment`, {
      method: 'POST',
      headers: memberHeaders,
      body: JSON.stringify({ targetPath: '.' }),
    });
    expect(memberProbe.status).toBe(403);

    const memberIngest = await fetch(`${baseUrl}/api/self-repair/ingest`, {
      method: 'POST',
      headers: memberHeaders,
      body: JSON.stringify({ repoName: 'sample', verificationStatus: 'PASS' }),
    });
    expect(memberIngest.status).toBe(403);

    // Member overview hides admin audit event details and never exposes raw secrets/tickets
    const memberOvRes = await fetch(`${baseUrl}/api/self-repair/overview`, { headers: memberHeaders });
    expect(memberOvRes.status).toBe(200);
    const memberOvText = await memberOvRes.text();
    expect(memberOvText).not.toContain('raw-secret-ticket-do-not-expose');
    const memberOv = JSON.parse(memberOvText) as {
      ok: boolean;
      security_status: { checks: { training_ticket_present: boolean }; read_only_web_governance: boolean };
      audit_lifecycle: { restricted_to_admin: boolean };
    };
    expect(memberOv.ok).toBe(true);
    expect(memberOv.security_status.checks.training_ticket_present).toBe(true);
    expect(memberOv.security_status.read_only_web_governance).toBe(true);
    expect(memberOv.audit_lifecycle.restricted_to_admin).toBe(true);

    // Admin path traversal is blocked
    const badPath = await fetch(`${baseUrl}/api/self-repair/probe-environment`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ targetPath: '../etc' }),
    });
    expect(badPath.status).toBe(400);

    // Admin probes workspace environment cleanly
    const goodProbe = await fetch(`${baseUrl}/api/self-repair/probe-environment`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({ targetPath: 'python_core' }),
    });
    expect(goodProbe.status).toBe(200);
    const probeJson = (await goodProbe.json()) as { ok: boolean; environment: { test_files_count: number } };
    expect(probeJson.ok).toBe(true);
    expect(probeJson.environment.test_files_count).toBeGreaterThan(0);

    // Admin ingests EVALUATION run
    const ingestRes = await fetch(`${baseUrl}/api/self-repair/ingest`, {
      method: 'POST',
      headers: adminHeaders,
      body: JSON.stringify({
        repoPath: '.',
        repoName: 'click-sample',
        lifecycleStage: 'EVALUATION',
        commitsSeen: 10,
        candidateCommits: 3,
        filteredTestOnlyCommits: 2,
        testBeforeCount: 4,
        testAfterCount: 4,
        verifiedPairsCount: 1,
        verificationStatus: 'PASS',
        backend: 'pure_python',
        manifestSha256: 'deadbeef1234',
      }),
    });
    expect(ingestRes.status).toBe(201);

    const adminOvRes = await fetch(`${baseUrl}/api/self-repair/overview?lifecycle=EVALUATION`, {
      headers: adminHeaders,
    });
    expect(adminOvRes.status).toBe(200);
    const adminOvText = await adminOvRes.text();
    expect(adminOvText).not.toContain('raw-secret-ticket-do-not-expose');
    const adminOv = JSON.parse(adminOvText) as {
      ok: boolean;
      summary: { test_after_total: number; verified_pairs_total: number };
      runs: Array<{ repo_name: string; lifecycle_stage: string }>;
      audit_lifecycle: {
        restricted_to_admin: boolean;
        events_by_stage: { EVALUATION: Array<{ action: string }> };
      };
    };
    expect(adminOv.summary.test_after_total).toBe(4);
    expect(adminOv.summary.verified_pairs_total).toBe(1);
    expect(adminOv.runs[0].repo_name).toBe('click-sample');
    expect(adminOv.audit_lifecycle.restricted_to_admin).toBe(false);
    expect(adminOv.audit_lifecycle.events_by_stage.EVALUATION.some((e) => e.action === 'SELF_REPAIR_ENV_PROBED')).toBe(true);
  }, 30_000);
});
