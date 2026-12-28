export interface EnvPreflightResult {
  ready: boolean;
  blockers: string[];
  warnings: string[];
}

type EnvRecord = { [key: string]: string | undefined };

function value(env: EnvRecord, key: string): string {
  return (env[key] ?? '').trim();
}

function isSecureUrl(raw: string): boolean {
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return false;
  }
  const localHosts = ['localhost', '127.0.0.1', '[::1]'];
  const localHttp = url.protocol === 'http:' && localHosts.includes(url.hostname);
  return url.protocol === 'https:' || localHttp;
}

function isValidDatabaseUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === 'postgres:' || parsed.protocol === 'postgresql:';
  } catch {
    // libpq Unix socket form: postgresql://user@/dbname?host=/abs/socket/dir
    const match = /^postgres(?:ql)?:\/\/([^@\/?#\s]+)@\/([^\/?#\s]+)(?:\?([^#\s]*))?$/.exec(raw);
    if (!match) return false;
    const host = new URLSearchParams(match[3] || '').get('host');
    return Boolean(host && host.startsWith('/'));
  }
}
export function checkEnv(env: EnvRecord): EnvPreflightResult {
  const blockers: string[] = [];
  const warnings: string[] = [];

  const jwksUrl = value(env, 'ZYRQUEN_AUTH_JWKS_URL');
  const issuer = value(env, 'ZYRQUEN_AUTH_ISSUER');
  const audience = value(env, 'ZYRQUEN_AUTH_AUDIENCE');
  const clientId = value(env, 'ZYRQUEN_AUTH_CLIENT_ID');
  const scopes = value(env, 'ZYRQUEN_AUTH_SCOPES') || 'openid profile email';
  const databaseUrl = value(env, 'DATABASE_URL');
  const databaseSsl = value(env, 'DATABASE_SSL').toLowerCase();

  if (!jwksUrl) blockers.push('AUTH_JWKS_URL_NOT_CONFIGURED');
  else if (!isSecureUrl(jwksUrl)) blockers.push('AUTH_JWKS_URL_INVALID');

  if (!issuer) blockers.push('AUTH_ISSUER_NOT_CONFIGURED');
  else if (!isSecureUrl(issuer)) blockers.push('AUTH_ISSUER_INVALID');

  if (!audience) blockers.push('AUTH_AUDIENCE_NOT_CONFIGURED');
  if (!clientId) blockers.push('AUTH_CLIENT_ID_NOT_CONFIGURED');
  else if (/\s/.test(clientId)) blockers.push('AUTH_CLIENT_ID_INVALID');

  if (!scopes.split(/\s+/).filter(Boolean).includes('openid')) {
    blockers.push('AUTH_SCOPES_MISSING_OPENID');
  }

  if (!databaseUrl) {
    blockers.push('DATABASE_URL_NOT_CONFIGURED');
  } else if (!isValidDatabaseUrl(databaseUrl)) {
    blockers.push('DATABASE_URL_INVALID');
  }

  if (databaseSsl && databaseSsl !== 'true' && databaseSsl !== 'false') {
    blockers.push('DATABASE_SSL_INVALID');
  }

  if (!value(env, 'ZYRQUEN_AUTH_ADMIN_ROLE_VALUE')) {
    warnings.push('ADMIN_ROLE_NOT_CONFIGURED');
  }

  return { ready: blockers.length === 0, blockers, warnings };
}
