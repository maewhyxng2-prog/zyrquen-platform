import test from 'node:test';
import assert from 'node:assert/strict';
import { authConfigurationStatus, readAuthConfig } from './auth.ts';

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
