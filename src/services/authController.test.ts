import assert from 'node:assert/strict';
import test from 'node:test';
import {
  AuthControllerError,
  buildRedirectUri,
  handleAuthCallback,
  startLogin,
  type AuthControllerDeps,
} from './authController';
import { loadLoginTransaction, type TransactionStorage } from './authLogin';
import { AuthSessionStore, AuthTokenError } from './authSession';

const now = 1700000000000;

const configured = {
  configured: true as const,
  state: 'CONFIGURED' as const,
  issuer: 'https://issuer.example.com',
  clientId: 'zyrquen-web',
  audience: 'https://api.zyrquen.example.com',
  scopes: ['openid', 'profile'],
};

const discovery = {
  issuer: 'https://issuer.example.com',
  authorizationEndpoint: 'https://issuer.example.com/authorize',
  tokenEndpoint: 'https://issuer.example.com/token',
  jwksUri: 'https://issuer.example.com/jwks',
  scopesSupported: ['openid', 'profile'],
};

const transaction = {
  verifier: 'verifier-value-1234567890-abcdefghijklmnopqrstu',
  state: 'state-value-123456',
  nonce: 'nonce-value-123456',
  redirectUri: 'http://127.0.0.1:3000/auth/callback',
  createdAt: now,
};

function memoryStorage(): TransactionStorage {
  const values: { [key: string]: string } = {};
  return {
    getItem: (key) => values[key] ?? null,
    setItem: (key, value) => {
      values[key] = value;
    },
    removeItem: (key) => {
      delete values[key];
    },
  };
}

function makeDeps(overrides: Partial<AuthControllerDeps> = {}): AuthControllerDeps {
  return {
    fetchConfig: async () => configured,
    fetchDiscovery: async () => discovery,
    prepare: async () => ({
      authorizationUrl: 'https://issuer.example.com/authorize?state=' + transaction.state,
      transaction,
    }),
    exchange: async () => ({
      accessToken: 'access-token-value',
      tokenType: 'Bearer' as const,
      expiresAt: now + 3600000,
      scope: 'openid profile',
      subject: 'user-123',
    }),
    storage: memoryStorage(),
    sessionStore: new AuthSessionStore(),
    now: () => now,
    ...overrides,
  };
}

test('redirect URI is origin plus auth callback and rejects insecure origin', () => {
  assert.equal(
    buildRedirectUri('http://127.0.0.1:3000'),
    'http://127.0.0.1:3000/auth/callback',
  );
  assert.equal(
    buildRedirectUri('https://app.example.com'),
    'https://app.example.com/auth/callback',
  );
  assert.throws(() => buildRedirectUri('http://app.example.com'), /AUTH_ORIGIN_INSECURE/);
});

test('startLogin refuses when auth is not configured', async () => {
  const deps = makeDeps({
    fetchConfig: async () => ({
      configured: false as const,
      state: 'NOT_CONFIGURED' as const,
      code: 'AUTH_NOT_CONFIGURED' as const,
      blockers: ['AUTH_CLIENT_ID_NOT_CONFIGURED'],
    }),
  });
  await assert.rejects(
    () => startLogin(transaction.redirectUri, deps),
    (error: unknown) =>
      error instanceof AuthControllerError &&
      error.code === 'AUTH_NOT_CONFIGURED' &&
      error.blockers.length === 1,
  );
  assert.equal(loadLoginTransaction(deps.storage, now), null);
});

test('startLogin saves transaction and returns authorization URL', async () => {
  const deps = makeDeps();
  const result = await startLogin(transaction.redirectUri, deps);
  assert.match(result.authorizationUrl, /issuer\.example\.com\/authorize/);
  assert.deepEqual(loadLoginTransaction(deps.storage, now), transaction);
});

test('callback exchanges code, sets session, and clears transaction', async () => {
  const deps = makeDeps();
  await startLogin(transaction.redirectUri, deps);
  const result = await handleAuthCallback(
    transaction.redirectUri + '?code=auth-code&state=' + transaction.state,
    deps,
  );
  assert.equal(result.subject, 'user-123');
  assert.equal(deps.sessionStore.getAccessToken(now), 'access-token-value');
  assert.equal(loadLoginTransaction(deps.storage, now), null);
});

test('callback state mismatch clears transaction and sets no session', async () => {
  const deps = makeDeps();
  await startLogin(transaction.redirectUri, deps);
  await assert.rejects(
    () =>
      handleAuthCallback(
        transaction.redirectUri + '?code=auth-code&state=wrong-state',
        deps,
      ),
    /AUTH_CALLBACK_STATE_MISMATCH/,
  );
  assert.equal(deps.sessionStore.getAccessToken(now), null);
  assert.equal(loadLoginTransaction(deps.storage, now), null);
});

test('callback network error keeps transaction for retry', async () => {
  const deps = makeDeps({
    exchange: async () => {
      throw new AuthTokenError('AUTH_TOKEN_NETWORK_ERROR');
    },
  });
  await startLogin(transaction.redirectUri, deps);
  await assert.rejects(
    () =>
      handleAuthCallback(
        transaction.redirectUri + '?code=auth-code&state=' + transaction.state,
        deps,
      ),
    /AUTH_TOKEN_NETWORK_ERROR/,
  );
  assert.deepEqual(loadLoginTransaction(deps.storage, now), transaction);
});
