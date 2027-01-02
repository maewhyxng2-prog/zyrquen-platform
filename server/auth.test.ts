import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_AUTH_ENV,
  authConfigurationStatus,
  readAuthConfig,
  readPublicAuthConfig,
  resolveAuthEnv,
} from './auth.ts';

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
  assert.equal(config?.adminRoleClaim, 'permissions');
  assert.equal(config?.adminRoleValue, 'admin');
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

test('default Auth0 SPA config uses permissions claim and allows env override', () => {
  const defaults = resolveAuthEnv({});
  assert.equal(defaults.ZYRQUEN_AUTH_ISSUER, 'https://dev-amj1xwyq6co2lk5p.us.auth0.com/');
  assert.equal(defaults.ZYRQUEN_AUTH_JWKS_URL, 'https://dev-amj1xwyq6co2lk5p.us.auth0.com/.well-known/jwks.json');
  assert.equal(defaults.ZYRQUEN_AUTH_AUDIENCE, 'https://zyrquen-platform-production.up.railway.app/api');
  assert.equal(defaults.ZYRQUEN_AUTH_CLIENT_ID, 'hJnC3V84GESJjwE9eCgYg37lw2DJBdLY');
  assert.equal(defaults.ZYRQUEN_AUTH_SCOPES, 'openid profile email');
  assert.equal(defaults.ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM, 'permissions');
  assert.equal(defaults.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE, 'admin');
  assert.deepEqual(defaults, DEFAULT_AUTH_ENV);

  const overridden = resolveAuthEnv({
    ZYRQUEN_AUTH_AUDIENCE: 'https://override.example/api',
    ZYRQUEN_AUTH_CLIENT_ID: 'override-client-id',
  });
  assert.equal(overridden.ZYRQUEN_AUTH_AUDIENCE, 'https://override.example/api');
  assert.equal(overridden.ZYRQUEN_AUTH_CLIENT_ID, 'override-client-id');
  assert.equal(overridden.ZYRQUEN_AUTH_ISSUER, 'https://dev-amj1xwyq6co2lk5p.us.auth0.com/');

  const runtimePublic = readPublicAuthConfig();
  assert.equal(runtimePublic.configured, true);
  if (runtimePublic.configured) {
    assert.equal(runtimePublic.clientId, process.env.ZYRQUEN_AUTH_CLIENT_ID?.trim() || 'hJnC3V84GESJjwE9eCgYg37lw2DJBdLY');
    assert.deepEqual(runtimePublic.scopes, ['openid', 'profile', 'email']);
  }
});
