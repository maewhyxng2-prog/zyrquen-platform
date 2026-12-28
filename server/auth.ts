import { createRemoteJWKSet, jwtVerify, type JWTPayload } from 'jose';
import type { NextFunction, Request, Response } from 'express';

export interface AuthConfig { jwksUrl: URL; issuer: string; audience: string; adminRoleClaim: string; adminRoleValue: string }
export interface AuthenticatedIdentity { subject: string; claims: JWTPayload; roles: string[] }

let cachedConfigKey = '';
let cachedJwks: ReturnType<typeof createRemoteJWKSet> | null = null;

export function readAuthConfig(env: NodeJS.ProcessEnv = process.env): AuthConfig | null {
  const jwksRaw = env.ZYRQUEN_AUTH_JWKS_URL?.trim();
  const issuer = env.ZYRQUEN_AUTH_ISSUER?.trim();
  const audience = env.ZYRQUEN_AUTH_AUDIENCE?.trim();
  if (!jwksRaw || !issuer || !audience) return null;
  try {
    const jwksUrl = new URL(jwksRaw);
    if (jwksUrl.protocol !== 'https:' && !(env.NODE_ENV !== 'production' && jwksUrl.hostname === 'localhost')) return null;
    if (issuer.length > 512 || audience.length > 256) return null;
    return { jwksUrl, issuer, audience, adminRoleClaim: env.ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM?.trim() || 'roles', adminRoleValue: env.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || 'admin' };
  } catch { return null; }
}
export function authConfigurationStatus(env: NodeJS.ProcessEnv = process.env) {
  return readAuthConfig(env) ? { configured: true as const, state: 'CONFIGURED' as const } : { configured: false as const, state: 'NOT_CONFIGURED' as const };
}
function rolesFromClaim(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  return Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === 'string') : [];
}
export function requireAuth(env: NodeJS.ProcessEnv = process.env) {
  return async (req: Request, res: Response, next: NextFunction) => {
    const config = readAuthConfig(env);
    if (!config) { res.status(503).json({ ok: false, state: 'BLOCKED', code: 'AUTH_NOT_CONFIGURED', approved: false, executionAllowed: false }); return; }
    const match = /^Bearer ([A-Za-z0-9._~-]+)$/.exec(req.header('authorization') || '');
    if (!match) { res.status(401).json({ ok: false, state: 'UNAUTHENTICATED', code: 'BEARER_TOKEN_REQUIRED', approved: false, executionAllowed: false }); return; }
    try {
      const key = config.jwksUrl.href;
      if (!cachedJwks || cachedConfigKey !== key) { cachedJwks = createRemoteJWKSet(config.jwksUrl); cachedConfigKey = key; }
      const { payload } = await jwtVerify(match[1], cachedJwks, { issuer: config.issuer, audience: config.audience, algorithms: ['RS256', 'ES256'], clockTolerance: 5 });
      if (typeof payload.sub !== 'string' || !payload.sub.trim()) { res.status(401).json({ ok: false, state: 'UNAUTHENTICATED', code: 'TOKEN_SUBJECT_REQUIRED', approved: false, executionAllowed: false }); return; }
      const identity: AuthenticatedIdentity = { subject: payload.sub, claims: payload, roles: rolesFromClaim(payload[config.adminRoleClaim]) };
      (req as Request & { authIdentity?: AuthenticatedIdentity }).authIdentity = identity;
      next();
    } catch { res.status(401).json({ ok: false, state: 'UNAUTHENTICATED', code: 'INVALID_OR_EXPIRED_TOKEN', approved: false, executionAllowed: false }); }
  };
}
export function requireAdmin(env: NodeJS.ProcessEnv = process.env) {
  const authenticate = requireAuth(env);
  return (req: Request, res: Response, next: NextFunction) => {
    void authenticate(req, res, () => {
      const config = readAuthConfig(env);
      const identity = (req as Request & { authIdentity?: AuthenticatedIdentity }).authIdentity;
      if (!config || !identity || !identity.roles.includes(config.adminRoleValue)) { res.status(403).json({ ok: false, state: 'FORBIDDEN', code: 'ADMIN_ROLE_REQUIRED', approved: false, executionAllowed: false }); return; }
      next();
    });
  };
}

export type PublicAuthConfig =
  | {
      configured: true;
      state: 'CONFIGURED';
      issuer: string;
      clientId: string;
      audience: string;
      scopes: string[];
    }
  | {
      configured: false;
      state: 'NOT_CONFIGURED';
      code: 'AUTH_NOT_CONFIGURED';
      blockers: string[];
    };

export function readPublicAuthConfig(
  env: NodeJS.ProcessEnv = process.env,
): PublicAuthConfig {
  const blockers: string[] = [];
  if (!env.ZYRQUEN_AUTH_JWKS_URL?.trim()) blockers.push('AUTH_JWKS_URL_NOT_CONFIGURED');
  if (!env.ZYRQUEN_AUTH_ISSUER?.trim()) blockers.push('AUTH_ISSUER_NOT_CONFIGURED');
  if (!env.ZYRQUEN_AUTH_AUDIENCE?.trim()) blockers.push('AUTH_AUDIENCE_NOT_CONFIGURED');

  const clientId = env.ZYRQUEN_AUTH_CLIENT_ID?.trim() || '';
  if (!clientId) blockers.push('AUTH_CLIENT_ID_NOT_CONFIGURED');
  else if (clientId.length > 256 || /\s/.test(clientId)) blockers.push('AUTH_CLIENT_ID_INVALID');

  const scopes = (env.ZYRQUEN_AUTH_SCOPES?.trim() || 'openid profile email')
    .split(/\s+/)
    .filter(Boolean);
  if (
    !scopes.includes('openid') ||
    scopes.length > 16 ||
    scopes.some((scope) => !/^[A-Za-z0-9._:-]+$/.test(scope))
  ) {
    blockers.push('AUTH_SCOPES_INVALID');
  }

  const config = readAuthConfig(env);
  if (
    !config &&
    env.ZYRQUEN_AUTH_JWKS_URL?.trim() &&
    env.ZYRQUEN_AUTH_ISSUER?.trim() &&
    env.ZYRQUEN_AUTH_AUDIENCE?.trim()
  ) {
    blockers.push('AUTH_CONFIG_INVALID');
  }

  if (config) {
    let issuerValid = false;
    try {
      const issuerUrl = new URL(config.issuer);
      issuerValid =
        issuerUrl.protocol === 'https:' ||
        (env.NODE_ENV !== 'production' && issuerUrl.hostname === 'localhost');
    } catch {
      issuerValid = false;
    }
    if (!issuerValid) blockers.push('AUTH_ISSUER_INVALID');
  }

  if (blockers.length > 0 || !config) {
    return {
      configured: false,
      state: 'NOT_CONFIGURED',
      code: 'AUTH_NOT_CONFIGURED',
      blockers: blockers.length > 0 ? blockers : ['AUTH_CONFIG_INVALID'],
    };
  }

  return {
    configured: true,
    state: 'CONFIGURED',
    issuer: config.issuer,
    clientId,
    audience: config.audience,
    scopes,
  };
}
