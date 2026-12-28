import assert from 'node:assert/strict';
import test from 'node:test';
import {
  fetchOidcDiscovery,
  OidcDiscoveryError,
  parseOidcDiscovery,
} from './oidcDiscovery';

const validDiscovery = {
  issuer: 'https://issuer.example.com',
  authorization_endpoint: 'https://issuer.example.com/authorize',
  token_endpoint: 'https://issuer.example.com/token',
  jwks_uri: 'https://issuer.example.com/jwks',
  response_types_supported: ['code'],
  grant_types_supported: ['authorization_code'],
  code_challenge_methods_supported: ['S256'],
  scopes_supported: ['openid', 'profile', 'email'],
};

test('oidc discovery parser accepts a valid S256 provider', () => {
  const discovery = parseOidcDiscovery(validDiscovery, 'https://issuer.example.com/');
  assert.equal(discovery.authorizationEndpoint, 'https://issuer.example.com/authorize');
  assert.equal(discovery.tokenEndpoint, 'https://issuer.example.com/token');
});

test('oidc discovery parser rejects issuer mismatch and missing S256', () => {
  assert.throws(
    () => parseOidcDiscovery(validDiscovery, 'https://other.example.com'),
    /OIDC_DISCOVERY_INVALID/,
  );
  assert.throws(
    () =>
      parseOidcDiscovery(
        { ...validDiscovery, code_challenge_methods_supported: ['plain'] },
        'https://issuer.example.com',
      ),
    /OIDC_DISCOVERY_INVALID/,
  );
});

test('oidc discovery parser rejects insecure endpoints', () => {
  assert.throws(
    () =>
      parseOidcDiscovery(
        { ...validDiscovery, token_endpoint: 'http://issuer.example.com/token' },
        'https://issuer.example.com',
      ),
    /OIDC_DISCOVERY_INVALID/,
  );
});

test('oidc discovery fetch uses well-known URL and maps HTTP failure', async () => {
  let requestedUrl = '';
  const discovery = await fetchOidcDiscovery(
    'https://issuer.example.com/',
    {},
    async (url) => {
      requestedUrl = url;
      return { ok: true, status: 200, data: validDiscovery };
    },
  );
  assert.equal(
    requestedUrl,
    'https://issuer.example.com/.well-known/openid-configuration',
  );
  assert.equal(discovery.jwksUri, 'https://issuer.example.com/jwks');

  await assert.rejects(
    () =>
      fetchOidcDiscovery('https://issuer.example.com', {}, async () => ({
        ok: false,
        status: 503,
        data: null,
      })),
    (error: unknown) =>
      error instanceof OidcDiscoveryError &&
      error.code === 'OIDC_DISCOVERY_HTTP_503',
  );
});
