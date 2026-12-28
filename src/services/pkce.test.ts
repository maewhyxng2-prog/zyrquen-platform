import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildAuthorizationUrl,
  createCodeChallenge,
  generateCodeVerifier,
  generateOAuthNonce,
  generateOAuthState,
  isValidCodeVerifier,
  PkceError,
} from './pkce';

test('pkce verifier state and nonce are 43 character base64url tokens', () => {
  const bytes = new Uint8Array(32).map((_, index) => index);
  const verifier = generateCodeVerifier(bytes);
  assert.equal(verifier.length, 43);
  assert.equal(isValidCodeVerifier(verifier), true);
  assert.equal(generateOAuthState(bytes).length, 43);
  assert.equal(generateOAuthNonce(bytes).length, 43);
  assert.throws(
    () => generateCodeVerifier(new Uint8Array(16)),
    (error: unknown) => error instanceof PkceError && error.code === 'PKCE_RANDOM_INVALID',
  );
});

test('pkce S256 challenge matches RFC 7636 test vector', async () => {
  const challenge = await createCodeChallenge(
    'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk',
  );
  assert.equal(challenge, 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
  await assert.rejects(
    () => createCodeChallenge('too-short'),
    (error: unknown) => error instanceof PkceError && error.code === 'PKCE_VERIFIER_INVALID',
  );
});

test('authorization URL carries code flow and S256 parameters', () => {
  const url = new URL(
    buildAuthorizationUrl({
      authorizationEndpoint: 'https://issuer.example.com/authorize',
      clientId: 'zyrquen-web',
      redirectUri: 'http://127.0.0.1:3000/auth/callback',
      scope: 'openid profile email',
      state: 'state-value-123456',
      nonce: 'nonce-value-123456',
      codeChallenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
    }),
  );
  assert.equal(url.searchParams.get('response_type'), 'code');
  assert.equal(url.searchParams.get('client_id'), 'zyrquen-web');
  assert.equal(url.searchParams.get('code_challenge_method'), 'S256');
  assert.equal(url.searchParams.get('scope'), 'openid profile email');
});

test('authorization URL fails closed on insecure or incomplete input', () => {
  const base = {
    authorizationEndpoint: 'https://issuer.example.com/authorize',
    clientId: 'zyrquen-web',
    redirectUri: 'https://app.example.com/auth/callback',
    scope: 'openid profile',
    state: 'state-value-123456',
    nonce: 'nonce-value-123456',
    codeChallenge: 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM',
  };
  assert.throws(
    () => buildAuthorizationUrl({ ...base, authorizationEndpoint: 'http://issuer.example.com/authorize' }),
    (error: unknown) => error instanceof PkceError && error.code === 'PKCE_URL_INSECURE',
  );
  assert.throws(
    () => buildAuthorizationUrl({ ...base, scope: 'profile email' }),
    (error: unknown) => error instanceof PkceError && error.code === 'PKCE_SCOPE_INVALID',
  );
  assert.throws(
    () => buildAuthorizationUrl({ ...base, state: 'short' }),
    (error: unknown) => error instanceof PkceError && error.code === 'PKCE_STATE_INVALID',
  );
});
