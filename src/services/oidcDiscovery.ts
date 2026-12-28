import { HttpJsonTimeoutError, requestJson } from './httpJson';

export interface OidcDiscovery {
  issuer: string;
  authorizationEndpoint: string;
  tokenEndpoint: string;
  jwksUri: string;
  scopesSupported: string[];
}

export class OidcDiscoveryError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status = 0, message = code) {
    super(message);
    this.name = 'OidcDiscoveryError';
    this.code = code;
    this.status = status;
  }
}

type JsonRecord = { [key: string]: unknown };

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === 'string');
}

function normalizeIssuer(value: string): string {
  return value.replace(/\/+$/, '');
}

function secureUrl(value: unknown): string | null {
  if (typeof value !== 'string' || !value.trim()) return null;
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    return null;
  }
  const localHosts = ['localhost', '127.0.0.1', '[::1]'];
  const localHttp = url.protocol === 'http:' && localHosts.includes(url.hostname);
  if (url.protocol !== 'https:' && !localHttp) return null;
  return value;
}

function invalid(): never {
  throw new OidcDiscoveryError('OIDC_DISCOVERY_INVALID');
}

export function parseOidcDiscovery(data: unknown, expectedIssuer: string): OidcDiscovery {
  if (!isRecord(data)) invalid();
  if (typeof data.issuer !== 'string') invalid();
  if (normalizeIssuer(data.issuer) !== normalizeIssuer(expectedIssuer)) invalid();

  const authorizationEndpoint = secureUrl(data.authorization_endpoint);
  const tokenEndpoint = secureUrl(data.token_endpoint);
  const jwksUri = secureUrl(data.jwks_uri);
  if (!authorizationEndpoint || !tokenEndpoint || !jwksUri) invalid();

  if (
    data.response_types_supported !== undefined &&
    (!isStringArray(data.response_types_supported) ||
      !data.response_types_supported.includes('code'))
  ) {
    invalid();
  }
  if (
    !isStringArray(data.code_challenge_methods_supported) ||
    !data.code_challenge_methods_supported.includes('S256')
  ) {
    invalid();
  }
  if (
    data.grant_types_supported !== undefined &&
    (!isStringArray(data.grant_types_supported) ||
      !data.grant_types_supported.includes('authorization_code'))
  ) {
    invalid();
  }
  const scopesSupported = isStringArray(data.scopes_supported)
    ? data.scopes_supported
    : [];
  if (scopesSupported.length > 0 && !scopesSupported.includes('openid')) {
    invalid();
  }

  return {
    issuer: data.issuer,
    authorizationEndpoint,
    tokenEndpoint,
    jwksUri,
    scopesSupported,
  };
}

export interface DiscoveryRequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export type DiscoveryRequest = (
  url: string,
  options: DiscoveryRequestOptions,
) => Promise<{ ok: boolean; status: number; data: unknown }>;

const defaultRequest: DiscoveryRequest = (url, options) =>
  requestJson(url, { method: 'GET' }, options);

export async function fetchOidcDiscovery(
  issuer: string,
  options: DiscoveryRequestOptions = {},
  request: DiscoveryRequest = defaultRequest,
): Promise<OidcDiscovery> {
  if (!secureUrl(issuer)) {
    throw new OidcDiscoveryError('OIDC_ISSUER_INVALID');
  }
  const url = normalizeIssuer(issuer) + '/.well-known/openid-configuration';
  try {
    const result = await request(url, options);
    if (!result.ok) {
      throw new OidcDiscoveryError(
        'OIDC_DISCOVERY_HTTP_' + String(result.status),
        result.status,
      );
    }
    return parseOidcDiscovery(result.data, issuer);
  } catch (error) {
    if (error instanceof HttpJsonTimeoutError) {
      throw new OidcDiscoveryError('OIDC_DISCOVERY_TIMEOUT');
    }
    throw error;
  }
}
