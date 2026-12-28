import test from 'node:test';
import assert from 'node:assert/strict';
import { authConfigurationStatus, readAuthConfig, readPublicAuthConfig } from './auth.ts';

test('auth requires JWKS, issuer and audience', () => {
  assert.equal(authConfigurationStatus({}).configured, false);
  assert.equal(readAuthConfig({ ZYRQUEN_AUTH_JWKS_URL: 'https://id.example/jwks' }), null);
});
test('production rejects insecure remote JWKS URLs', () => {
  assert.equal(readAuthConfig({ NODE_ENV: 'production', ZYRQUEN_AUTH_JWKS_URL: 'http://id.example/jwks', ZYRQUEN_AUTH_ISSUER: 'https://id.example/', ZYRQUEN_AUTH_AUDIENCE: 'zyrquen-api' }), null);
});
test('complete HTTPS OIDC config is recognized', () => {
  const config = readAuthConfig({ NODE_ENV: 'production', ZYRQUEN_AUTH_JWKS_URL: 'https://id.example/jwks', ZYRQUEN_AUTH_ISSUER: 'https://id.example/', ZYRQUEN_AUTH_AUDIENCE: 'zyrquen-api' });
  assert.equal(config?.audience, 'zyrquen-api');
});

test('public auth config fails closed without client id', () => {
  const result = readPublicAuthConfig({
    NODE_ENV: 'production',
    ZYRQUEN_AUTH_JWKS_URL: 'https://id.example/jwks',
    ZYRQUEN_AUTH_ISSUER: 'https://id.example/',
    ZYRQUEN_AUTH_AUDIENCE: 'zyrquen-api',
  });
  assert.equal(result.configured, false);
  if (!result.configured) {
    assert.ok(result.blockers.includes('AUTH_CLIENT_ID_NOT_CONFIGURED'));
  }
});

test('public auth config exposes only browser-safe OIDC fields', () => {
  const result = readPublicAuthConfig({
    NODE_ENV: 'production',
    ZYRQUEN_AUTH_JWKS_URL: 'https://id.example/jwks',
    ZYRQUEN_AUTH_ISSUER: 'https://id.example/',
    ZYRQUEN_AUTH_AUDIENCE: 'zyrquen-api',
    ZYRQUEN_AUTH_CLIENT_ID: 'zyrquen-web',
    ZYRQUEN_AUTH_SCOPES: 'openid profile',
  });
  assert.deepEqual(result, {
    configured: true,
    state: 'CONFIGURED',
    issuer: 'https://id.example/',
    clientId: 'zyrquen-web',
    audience: 'zyrquen-api',
    scopes: ['openid', 'profile'],
  });
  assert.equal('jwksUrl' in result, false);
});

test('public auth config requires openid scope', () => {
  const result = readPublicAuthConfig({
    NODE_ENV: 'production',
    ZYRQUEN_AUTH_JWKS_URL: 'https://id.example/jwks',
    ZYRQUEN_AUTH_ISSUER: 'https://id.example/',
    ZYRQUEN_AUTH_AUDIENCE: 'zyrquen-api',
    ZYRQUEN_AUTH_CLIENT_ID: 'zyrquen-web',
    ZYRQUEN_AUTH_SCOPES: 'profile email',
  });
  assert.equal(result.configured, false);
  if (!result.configured) assert.ok(result.blockers.includes('AUTH_SCOPES_INVALID'));
});
