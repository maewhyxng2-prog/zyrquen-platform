import assert from 'node:assert/strict';
import test from 'node:test';
import { AuthApiError, fetchAuthConfig, parseAuthConfig } from './authApi';

test('auth config parser accepts configured OIDC shape', () => {
  const config = parseAuthConfig({
    ok: true,
    configured: true,
    state: 'CONFIGURED',
    issuer: 'https://id.example/',
    clientId: 'zyrquen-web',
    audience: 'zyrquen-api',
    scopes: ['openid', 'profile'],
  });
  assert.equal(config.configured, true);
  if (config.configured) assert.equal(config.clientId, 'zyrquen-web');
});

test('auth config parser accepts fail-closed blockers', () => {
  const config = parseAuthConfig({
    ok: true,
    configured: false,
    state: 'NOT_CONFIGURED',
    code: 'AUTH_NOT_CONFIGURED',
    blockers: ['AUTH_CLIENT_ID_NOT_CONFIGURED'],
  });
  assert.equal(config.configured, false);
  if (!config.configured) assert.deepEqual(config.blockers, ['AUTH_CLIENT_ID_NOT_CONFIGURED']);
});

test('auth config parser rejects configured shape without openid', () => {
  assert.throws(
    () =>
      parseAuthConfig({
        ok: true,
        configured: true,
        state: 'CONFIGURED',
        issuer: 'https://id.example/',
        clientId: 'zyrquen-web',
        audience: 'zyrquen-api',
        scopes: ['profile'],
      }),
    (error: unknown) => error instanceof AuthApiError && error.code === 'AUTH_CONFIG_INVALID',
  );
});

test('auth config fetch maps backend error code', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (async () =>
    new Response(JSON.stringify({ ok: false, code: 'AUTH_NOT_CONFIGURED' }), {
      status: 503,
      headers: { 'Content-Type': 'application/json' },
    })) as typeof fetch;
  try {
    await assert.rejects(
      () => fetchAuthConfig(),
      (error: unknown) =>
        error instanceof AuthApiError &&
        error.code === 'AUTH_NOT_CONFIGURED' &&
        error.status === 503,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});
