import assert from 'node:assert/strict';
import test from 'node:test';
import {
  clearLoginTransaction,
  loadLoginTransaction,
  parseAuthorizationCallback,
  prepareLogin,
  saveLoginTransaction,
  type TransactionStorage,
} from './authLogin';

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

test('prepareLogin builds PKCE authorization URL with audience', async () => {
  const prepared = await prepareLogin(
    config,
    discovery,
    'http://127.0.0.1:3000/auth/callback',
    1000,
  );
  const url = new URL(prepared.authorizationUrl);
  assert.equal(url.searchParams.get('state'), prepared.transaction.state);
  assert.equal(url.searchParams.get('nonce'), prepared.transaction.nonce);
  assert.equal(url.searchParams.get('audience'), 'https://api.zyrquen.example.com');
  assert.equal(url.searchParams.get('resource'), 'https://api.zyrquen.example.com');
  assert.equal(url.searchParams.get('code_challenge_method'), 'S256');
  assert.equal(prepared.transaction.createdAt, 1000);
});

test('prepareLogin rejects discovery from another issuer', async () => {
  await assert.rejects(
    () =>
      prepareLogin(
        config,
        { ...discovery, issuer: 'https://other.example.com' },
        'http://127.0.0.1:3000/auth/callback',
      ),
    /AUTH_DISCOVERY_ISSUER_MISMATCH/,
  );
});

test('login transaction storage round-trips and expires', async () => {
  const storage = memoryStorage();
  const prepared = await prepareLogin(
    config,
    discovery,
    'http://127.0.0.1:3000/auth/callback',
    1000,
  );
  saveLoginTransaction(storage, prepared.transaction);
  assert.deepEqual(loadLoginTransaction(storage, 2000), prepared.transaction);
  assert.equal(loadLoginTransaction(storage, 1000 + 11 * 60 * 1000), null);
  saveLoginTransaction(storage, prepared.transaction);
  clearLoginTransaction(storage);
  assert.equal(loadLoginTransaction(storage, 2000), null);
});

test('authorization callback requires matching state and no error', () => {
  assert.deepEqual(
    parseAuthorizationCallback(
      'http://127.0.0.1:3000/auth/callback?code=abc&state=xyz',
      'xyz',
    ),
    { code: 'abc', state: 'xyz' },
  );
  assert.throws(
    () =>
      parseAuthorizationCallback(
        'http://127.0.0.1:3000/auth/callback?code=abc&state=wrong',
        'xyz',
      ),
    /AUTH_CALLBACK_STATE_MISMATCH/,
  );
  assert.throws(
    () =>
      parseAuthorizationCallback(
        'http://127.0.0.1:3000/auth/callback?error=access_denied&state=xyz',
        'xyz',
      ),
    /AUTH_CALLBACK_ERROR/,
  );
});
