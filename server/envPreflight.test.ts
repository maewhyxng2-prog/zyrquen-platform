import assert from 'node:assert/strict';
import test from 'node:test';
import { checkEnv } from './envPreflight';

const completeEnv = {
  ZYRQUEN_AUTH_JWKS_URL: 'https://issuer.example.com/jwks',
  ZYRQUEN_AUTH_ISSUER: 'https://issuer.example.com',
  ZYRQUEN_AUTH_AUDIENCE: 'https://api.zyrquen.example.com',
  ZYRQUEN_AUTH_CLIENT_ID: 'zyrquen-web',
  ZYRQUEN_AUTH_SCOPES: 'openid profile email',
  ZYRQUEN_AUTH_ADMIN_ROLE_VALUE: 'admin',
  DATABASE_URL: 'postgresql://user:secret@db.example.com:5432/zyrquen',
  DATABASE_SSL: 'true',
};

test('env preflight reports every missing gate without leaking values', () => {
  const result = checkEnv({});
  assert.equal(result.ready, false);
  assert.deepEqual(result.blockers, [
    'AUTH_JWKS_URL_NOT_CONFIGURED',
    'AUTH_ISSUER_NOT_CONFIGURED',
    'AUTH_AUDIENCE_NOT_CONFIGURED',
    'AUTH_CLIENT_ID_NOT_CONFIGURED',
    'DATABASE_URL_NOT_CONFIGURED',
  ]);
  assert.deepEqual(result.warnings, ['ADMIN_ROLE_NOT_CONFIGURED']);
});

test('env preflight accepts complete secure configuration', () => {
  const result = checkEnv(completeEnv);
  assert.equal(result.ready, true);
  assert.deepEqual(result.blockers, []);
  assert.deepEqual(result.warnings, []);
});

test('env preflight rejects insecure issuer and bad database scheme', () => {
  const result = checkEnv({
    ...completeEnv,
    ZYRQUEN_AUTH_ISSUER: 'http://issuer.example.com',
    DATABASE_URL: 'mysql://db.example.com/zyrquen',
    DATABASE_SSL: 'yes',
    ZYRQUEN_AUTH_SCOPES: 'profile email',
  });
  assert.equal(result.ready, false);
  assert.ok(result.blockers.includes('AUTH_ISSUER_INVALID'));
  assert.ok(result.blockers.includes('DATABASE_URL_INVALID'));
  assert.ok(result.blockers.includes('DATABASE_SSL_INVALID'));
  assert.ok(result.blockers.includes('AUTH_SCOPES_MISSING_OPENID'));
});

test('env preflight allows localhost issuer for local development', () => {
  const result = checkEnv({
    ...completeEnv,
    ZYRQUEN_AUTH_ISSUER: 'http://127.0.0.1:8080',
    ZYRQUEN_AUTH_JWKS_URL: 'http://127.0.0.1:8080/jwks',
  });
  assert.equal(result.ready, true);
});

test('env preflight accepts libpq Unix socket DATABASE_URL', () => {
  const result = checkEnv({
    ...completeEnv,
    DATABASE_URL: 'postgresql://zyrquen@/zyrquen?host=/home/user/.zyrquen-pgsock',
    DATABASE_SSL: 'false',
  });
  assert.equal(result.ready, true);
});

test('env preflight rejects socket DATABASE_URL without absolute host path', () => {
  for (const databaseUrl of [
    'postgresql://zyrquen@/zyrquen',
    'postgresql://zyrquen@/zyrquen?host=relative/path',
    'postgresql://@/zyrquen?host=/abs/path',
  ]) {
    const result = checkEnv({ ...completeEnv, DATABASE_URL: databaseUrl });
    assert.ok(result.blockers.includes('DATABASE_URL_INVALID'), databaseUrl);
  }
});
