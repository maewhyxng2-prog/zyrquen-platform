import assert from 'node:assert/strict';
import test from 'node:test';
import {
  AuthSessionStore,
  exchangeAuthorizationCode,
  parseTokenResponse,
} from './authSession';

const now = 1700000000000;

const config = {
  configured: true as const,
  state: 'CONFIGURED' as const,
  issuer: 'https://issuer.example.com',
  clientId: 'zyrquen-web',
  audience: 'https://api.zyrquen.example.com',
  scopes: ['openid', 'profile', 'email'],
};

const discovery = {
  issuer: 'https://issuer.example.com',
  authorizationEndpoint: 'https://issuer.example.com/authorize',
  tokenEndpoint: 'https://issuer.example.com/token',
  jwksUri: 'https://issuer.example.com/jwks',
  scopesSupported: ['openid', 'profile', 'email'],
};

const transaction = {
  verifier: 'verifier-value-1234567890-abcdefghijklmnopqrstu',
  state: 'state-value-123456',
  nonce: 'nonce-value-123456',
  redirectUri: 'http://127.0.0.1:3000/auth/callback',
  createdAt: now,
};

function idToken(overrides: { [key: string]: unknown } = {}): string {
  const encode = (value: unknown) =>
    Buffer.from(JSON.stringify(value)).toString('base64url');
  return [
    encode({ alg: 'RS256', typ: 'JWT' }),
    encode({
      iss: config.issuer,
      aud: config.clientId,
      sub: 'user-123',
      nonce: transaction.nonce,
      exp: Math.floor(now / 1000) + 3600,
      ...overrides,
    }),
    'signature',
  ].join('.');
}

function tokenResponse(overrides: { [key: string]: unknown } = {}) {
  return {
    access_token: 'access-token-value',
    token_type: 'Bearer',
    expires_in: 3600,
    scope: 'openid profile email',
    id_token: idToken(),
    refresh_token: 'must-be-discarded',
    ...overrides,
  };
}

test('token response parser accepts valid tokens and discards refresh token', () => {
  const tokenSet = parseTokenResponse(tokenResponse(), config, transaction, now);
  assert.equal(tokenSet.accessToken, 'access-token-value');
  assert.equal(tokenSet.subject, 'user-123');
  assert.equal(tokenSet.expiresAt, now + 3600000);
  assert.equal('refreshToken' in tokenSet, false);
});

test('token response parser rejects bad type expiry and nonce', () => {
  assert.throws(
    () => parseTokenResponse(tokenResponse({ token_type: 'MAC' }), config, transaction, now),
    /AUTH_TOKEN_TYPE_INVALID/,
  );
  assert.throws(
    () => parseTokenResponse(tokenResponse({ expires_in: 0 }), config, transaction, now),
    /AUTH_TOKEN_EXPIRY_INVALID/,
  );
  assert.throws(
    () =>
      parseTokenResponse(
        tokenResponse({ id_token: idToken({ nonce: 'wrong-nonce' }) }),
        config,
        transaction,
        now,
      ),
    /AUTH_ID_TOKEN_CLAIMS_INVALID/,
  );
  assert.throws(
    () => parseTokenResponse(tokenResponse({ id_token: undefined }), config, transaction, now),
    /AUTH_ID_TOKEN_MISSING/,
  );
});

test('authorization code exchange sends PKCE form to token endpoint', async () => {
  let requestedUrl = '';
  let requestedBody = '';
  const tokenSet = await exchangeAuthorizationCode(
    { config, discovery, code: 'auth-code-123', transaction },
    {},
    async (url, body) => {
      requestedUrl = url;
      requestedBody = body;
      return { ok: true, status: 200, data: tokenResponse() };
    },
    now,
  );
  assert.equal(requestedUrl, 'https://issuer.example.com/token');
  const form = new URLSearchParams(requestedBody);
  assert.equal(form.get('grant_type'), 'authorization_code');
  assert.equal(form.get('code'), 'auth-code-123');
  assert.equal(form.get('code_verifier'), transaction.verifier);
  assert.equal(form.get('redirect_uri'), transaction.redirectUri);
  assert.equal(tokenSet.subject, 'user-123');
});

test('authorization code exchange maps provider error', async () => {
  await assert.rejects(
    () =>
      exchangeAuthorizationCode(
        { config, discovery, code: 'bad-code', transaction },
        {},
        async () => ({
          ok: false,
          status: 400,
          data: { error: 'invalid_grant' },
        }),
        now,
      ),
    /AUTH_TOKEN_INVALID_GRANT/,
  );
});

test('session store keeps token in memory and expires with skew', () => {
  const store = new AuthSessionStore();
  assert.equal(store.getAccessToken(now), null);
  store.set({
    accessToken: 'access-token-value',
    tokenType: 'Bearer',
    expiresAt: now + 60000,
    scope: 'openid',
    subject: 'user-123',
  });
  assert.equal(store.getAccessToken(now), 'access-token-value');
  assert.equal(store.getState(now).authenticated, true);
  assert.equal(store.getAccessToken(now + 40000), null);
  assert.equal(store.getState(now + 40000).authenticated, false);
  store.set({
    accessToken: 'access-token-value',
    tokenType: 'Bearer',
    expiresAt: now + 60000,
    scope: 'openid',
    subject: 'user-123',
  });
  store.clear();
  assert.equal(store.getAccessToken(now), null);
});
