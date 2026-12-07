// @vitest-environment node
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';

describe('Fail-Closed Python Worker Contract (Node.js -> Express -> Python & 503 Unavailable)', () => {
  let server: http.Server;
  let baseUrl = '';
  let tmpDataDir = '';
  let prevDataDir: string | undefined;
  let prevNoAutostart: string | undefined;
  let prevPythonBin: string | undefined;
  let prevNodeFallback: string | undefined;

  beforeAll(async () => {
    tmpDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'zyrquen-fail-closed-'));
    prevDataDir = process.env.ZYRQUEN_DATA_DIR;
    prevNoAutostart = process.env.ZYRQUEN_NO_AUTOSTART;
    prevPythonBin = process.env.ZYRQUEN_PYTHON_BIN;
    prevNodeFallback = process.env.ZYRQUEN_NODE_FALLBACK;

    process.env.ZYRQUEN_DATA_DIR = tmpDataDir;
    process.env.ZYRQUEN_NO_AUTOSTART = '1';
    delete process.env.ZYRQUEN_PYTHON_BIN;
    delete process.env.ZYRQUEN_NODE_FALLBACK;

    const { createApp } = await import('../../server');
    const app = await createApp({ attachVite: false });
    await new Promise<void>((resolve) => {
      server = app.listen(0, '127.0.0.1', () => resolve());
    });
    const addr = server.address();
    if (!addr || typeof addr === 'string') {
      throw new Error('Failed to bind ephemeral port');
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

    if (prevPythonBin === undefined) delete process.env.ZYRQUEN_PYTHON_BIN;
    else process.env.ZYRQUEN_PYTHON_BIN = prevPythonBin;

    if (prevNodeFallback === undefined) delete process.env.ZYRQUEN_NODE_FALLBACK;
    else process.env.ZYRQUEN_NODE_FALLBACK = prevNodeFallback;

    for (let i = 0; i < 5; i++) {
      try {
        fs.rmSync(tmpDataDir, { recursive: true, force: true, maxRetries: 5 });
        break;
      } catch {
        if (i === 4) break;
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 100);
      }
    }
  });

  it('serves live Python worker responses when available and fails closed with HTTP 503 (no silent fallback) when unavailable', async () => {
    // 1. Live Python worker check: Node.js -> Express -> Python
    const healthOk = await fetch(`${baseUrl}/api/health`);
    expect(healthOk.status).toBe(200);
    const healthJson = (await healthOk.json()) as { ok: boolean; nativeCore: string; pythonVersion?: string };
    expect(healthJson.ok).toBe(true);
    expect(healthJson.nativeCore).toBe('ready');
    expect(healthJson.pythonVersion).toBeTruthy();

    const manifestOk = await fetch(`${baseUrl}/api/platform/manifest`);
    expect(manifestOk.status).toBe(200);
    const manifestJson = (await manifestOk.json()) as {
      native_core: { status: string; python_version?: string };
    };
    expect(manifestJson.native_core.status).toBe('ready');

    // Claim admin to obtain a real session token for authenticated endpoint tests
    const claimRes = await fetch(`${baseUrl}/api/auth/claim-admin`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: 'admin@zyrquen.local',
        displayName: 'FailClosed Admin',
        password: 'StrongPassword!2026',
      }),
    });
    expect(claimRes.status).toBe(201);
    const claimJson = (await claimRes.json()) as { token: string };
    expect(claimJson.token).toBeTruthy();
    const authHeaders = {
      Authorization: `Bearer ${claimJson.token}`,
      'Content-Type': 'application/json',
    };

    // 2. Python worker unavailable (missing binary) -> must return HTTP 503 across all endpoints
    process.env.ZYRQUEN_PYTHON_BIN = '/nonexistent/zyrquen-python-missing';
    try {
      const healthDown = await fetch(`${baseUrl}/api/health`);
      expect(healthDown.status).toBe(503);
      const healthDownJson = (await healthDown.json()) as { ok: boolean; nativeCore: string };
      expect(healthDownJson.ok).toBe(false);
      expect(healthDownJson.nativeCore).toBe('offline');

      const manifestDown = await fetch(`${baseUrl}/api/platform/manifest`);
      expect(manifestDown.status).toBe(503);
      const manifestDownJson = (await manifestDown.json()) as { native_core: { status: string } };
      expect(manifestDownJson.native_core.status).toBe('offline');

      const authStatusDown = await fetch(`${baseUrl}/api/auth/status`);
      expect(authStatusDown.status).toBe(503);
      const authStatusJson = (await authStatusDown.json()) as { ok: boolean; code?: string };
      expect(authStatusJson.ok).toBe(false);
      expect(authStatusJson.code).toBe('PYTHON_BACKEND_UNAVAILABLE');

      const homeDown = await fetch(`${baseUrl}/api/home`, { headers: authHeaders });
      expect(homeDown.status).toBe(503);
      const homeDownJson = (await homeDown.json()) as { ok: boolean; code?: string };
      expect(homeDownJson.ok).toBe(false);
      expect(homeDownJson.code).toBe('PYTHON_BACKEND_UNAVAILABLE');

      const rpDown = await fetch(`${baseUrl}/api/restoreproof/status`, { headers: authHeaders });
      expect(rpDown.status).toBe(503);

      const benchDown = await fetch(`${baseUrl}/api/developer/benchmark`, {
        method: 'POST',
        headers: authHeaders,
        body: JSON.stringify({ modelVersion: 'zyrquen-omega-v1' }),
      });
      expect(benchDown.status).toBe(503);
    } finally {
      delete process.env.ZYRQUEN_PYTHON_BIN;
    }

    // 3. ZYRQUEN_NODE_FALLBACK=1 must NOT enable any in-memory fallback; must fail closed with 503
    process.env.ZYRQUEN_NODE_FALLBACK = '1';
    try {
      const fallbackBlockedHealth = await fetch(`${baseUrl}/api/health`);
      expect(fallbackBlockedHealth.status).toBe(503);

      const fallbackBlockedAuth = await fetch(`${baseUrl}/api/auth/status`);
      expect(fallbackBlockedAuth.status).toBe(503);
      const fallbackBlockedJson = (await fallbackBlockedAuth.json()) as { ok: boolean; code?: string };
      expect(fallbackBlockedJson.ok).toBe(false);
      expect(fallbackBlockedJson.code).toBe('PYTHON_BACKEND_UNAVAILABLE');
    } finally {
      delete process.env.ZYRQUEN_NODE_FALLBACK;
    }

    // 4. Recovery: once Python worker is available again, live requests succeed with HTTP 200
    const healthRecovered = await fetch(`${baseUrl}/api/health`);
    expect(healthRecovered.status).toBe(200);
    const healthRecoveredJson = (await healthRecovered.json()) as { ok: boolean; nativeCore: string };
    expect(healthRecoveredJson.ok).toBe(true);
    expect(healthRecoveredJson.nativeCore).toBe('ready');
  });
});
