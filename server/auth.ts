import { createRemoteJWKSet, jwtVerify, type JWTPayload } from 'jose';
import type { NextFunction, Request, Response } from 'express';

export const DEFAULT_AUTH_ENV = {
  ZYRQUEN_AUTH_ISSUER: 'https://dev-amj1xwyq6co2lk5p.us.auth0.com/',
  ZYRQUEN_AUTH_JWKS_URL: 'https://dev-amj1xwyq6co2lk5p.us.auth0.com/.well-known/jwks.json',
  ZYRQUEN_AUTH_AUDIENCE: 'https://zyrquen-platform-production.up.railway.app/api',
  ZYRQUEN_AUTH_CLIENT_ID: 'hJnC3V84GESJjwE9eCgYg37lw2DJBdLY',
  ZYRQUEN_AUTH_SCOPES: 'openid profile email',
  ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM: 'permissions',
  ZYRQUEN_AUTH_ADMIN_ROLE_VALUE: 'admin',
} as const;

export function resolveAuthEnv(env: NodeJS.ProcessEnv = process.env): NodeJS.ProcessEnv {
  const resolved: NodeJS.ProcessEnv = { ...env };
  for (const [key, fallback] of Object.entries(DEFAULT_AUTH_ENV)) {
    if (!resolved[key]?.trim()) {
      resolved[key] = fallback;
    }
  }
  return resolved;
}

export interface AuthConfig { jwksUrl: URL; issuer: string; audience: string; adminRoleClaim: string; adminRoleValue: string }
export interface AuthenticatedIdentity { subject: string; claims: JWTPayload; roles: string[] }

let cachedConfigKey = '';
let cachedJwks: ReturnType<typeof createRemoteJWKSet> | null = null;

export function readAuthConfig(env?: NodeJS.ProcessEnv): AuthConfig | null {
  const sourceEnv = env === undefined ? resolveAuthEnv(process.env) : env;
  const jwksRaw = sourceEnv.ZYRQUEN_AUTH_JWKS_URL?.trim();
  const issuer = sourceEnv.ZYRQUEN_AUTH_ISSUER?.trim();
  const audience = sourceEnv.ZYRQUEN_AUTH_AUDIENCE?.trim();
  if (!jwksRaw || !issuer || !audience) return null;
  try {
    const jwksUrl = new URL(jwksRaw);
    if (jwksUrl.protocol !== 'https:' && !(sourceEnv.NODE_ENV !== 'production' && jwksUrl.hostname === 'localhost')) return null;
    if (issuer.length > 512 || audience.length > 256) return null;
    return {
      jwksUrl,
      issuer,
      audience,
      adminRoleClaim: sourceEnv.ZYRQUEN_AUTH_ADMIN_ROLE_CLAIM?.trim() || 'permissions',
      adminRoleValue: sourceEnv.ZYRQUEN_AUTH_ADMIN_ROLE_VALUE?.trim() || 'admin',
    };
  } catch { return null; }
}
export function authConfigurationStatus(env?: NodeJS.ProcessEnv) {
  return readAuthConfig(env) ? { configured: true as const, state: 'CONFIGURED' as const } : { configured: false as const, state: 'NOT_CONFIGURED' as const };
}
function rolesFromClaim(value: unknown): string[] {
  if (typeof value === 'string') return [value];
  return Array.isArray(value) ? value.filter((entry): entry is string => typeof entry === 'string') : [];
}
export async function verifyOptionalBearerIdentity(
  req: Request,
  env?: NodeJS.ProcessEnv,
): Promise<
  | { status: 'NOT_CONFIGURED' }
  | { status: 'ANONYMOUS' }
  | { status: 'INVALID' }
  | { status: 'AUTHENTICATED'; identity: AuthenticatedIdentity; isAdmin: boolean }
> {
  const config = readAuthConfig(env);
  if (!config) return { status: 'NOT_CONFIGURED' };
  const authHeader = req.header('authorization') || '';
  if (!authHeader) return { status: 'ANONYMOUS' };
  const match = /^Bearer ([A-Za-z0-9._~-]+)$/.exec(authHeader);
  if (!match) return { status: 'INVALID' };
  try {
    const key = config.jwksUrl.href;
    if (!cachedJwks || cachedConfigKey !== key) {
      cachedJwks = createRemoteJWKSet(config.jwksUrl);
      cachedConfigKey = key;
    }
    const { payload } = await jwtVerify(match[1], cachedJwks, {
      issuer: config.issuer,
      audience: config.audience,
      algorithms: ['RS256', 'ES256'],
      clockTolerance: 5,
    });
    if (typeof payload.sub !== 'string' || !payload.sub.trim()) {
      return { status: 'INVALID' };
    }
    const roles = rolesFromClaim(payload[config.adminRoleClaim]);
    const identity: AuthenticatedIdentity = { subject: payload.sub, claims: payload, roles };
    return { status: 'AUTHENTICATED', identity, isAdmin: roles.includes(config.adminRoleValue) };
  } catch {
    return { status: 'INVALID' };
  }
}

export function requireAuth(env?: NodeJS.ProcessEnv) {
  return async (req: Request, res: Response, next: NextFunction) => {
    const result = await verifyOptionalBearerIdentity(req, env);
    if (result.status === 'NOT_CONFIGURED') {
      res.status(503).json({ ok: false, state: 'BLOCKED', code: 'AUTH_NOT_CONFIGURED', approved: false, executionAllowed: false });
      return;
    }
    if (result.status === 'ANONYMOUS') {
      res.status(401).json({ ok: false, state: 'UNAUTHENTICATED', code: 'BEARER_TOKEN_REQUIRED', approved: false, executionAllowed: false });
      return;
    }
    if (result.status === 'INVALID') {
      res.status(401).json({ ok: false, state: 'UNAUTHENTICATED', code: 'INVALID_OR_EXPIRED_TOKEN', approved: false, executionAllowed: false });
      return;
    }
    (req as Request & { authIdentity?: AuthenticatedIdentity }).authIdentity = result.identity;
    next();
  };
}
export function requireAdmin(env?: NodeJS.ProcessEnv) {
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
  env?: NodeJS.ProcessEnv,
): PublicAuthConfig {
  const sourceEnv = env === undefined ? resolveAuthEnv(process.env) : env;
  const blockers: string[] = [];
  if (!sourceEnv.ZYRQUEN_AUTH_JWKS_URL?.trim()) blockers.push('AUTH_JWKS_URL_NOT_CONFIGURED');
  if (!sourceEnv.ZYRQUEN_AUTH_ISSUER?.trim()) blockers.push('AUTH_ISSUER_NOT_CONFIGURED');
  if (!sourceEnv.ZYRQUEN_AUTH_AUDIENCE?.trim()) blockers.push('AUTH_AUDIENCE_NOT_CONFIGURED');

  const clientId = sourceEnv.ZYRQUEN_AUTH_CLIENT_ID?.trim() || '';
  if (!clientId) blockers.push('AUTH_CLIENT_ID_NOT_CONFIGURED');
  else if (clientId.length > 256 || /\s/.test(clientId)) blockers.push('AUTH_CLIENT_ID_INVALID');

  const scopes = (sourceEnv.ZYRQUEN_AUTH_SCOPES?.trim() || 'openid profile email')
    .split(/\s+/)
    .filter(Boolean);
  if (
    !scopes.includes('openid') ||
    scopes.length > 16 ||
    scopes.some((scope) => !/^[A-Za-z0-9._:-]+$/.test(scope))
  ) {
    blockers.push('AUTH_SCOPES_INVALID');
  }

  const config = readAuthConfig(sourceEnv);
  if (
    !config &&
    sourceEnv.ZYRQUEN_AUTH_JWKS_URL?.trim() &&
    sourceEnv.ZYRQUEN_AUTH_ISSUER?.trim() &&
    sourceEnv.ZYRQUEN_AUTH_AUDIENCE?.trim()
  ) {
    blockers.push('AUTH_CONFIG_INVALID');
  }

  if (config) {
    let issuerValid = false;
    try {
      const issuerUrl = new URL(config.issuer);
      issuerValid =
        issuerUrl.protocol === 'https:' ||
        (sourceEnv.NODE_ENV !== 'production' && issuerUrl.hostname === 'localhost');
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
