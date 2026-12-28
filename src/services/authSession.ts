import type { ConfiguredAuthConfig, LoginTransaction } from './authLogin';
import type { OidcDiscovery } from './oidcDiscovery';

export interface TokenSet {
  accessToken: string;
  tokenType: 'Bearer';
  expiresAt: number;
  scope: string | null;
  subject: string;
}

export class AuthTokenError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status = 0, message = code) {
    super(message);
    this.name = 'AuthTokenError';
    this.code = code;
    this.status = status;
  }
}

type JsonRecord = { [key: string]: unknown };

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function decodeJwtPayload(token: string): JsonRecord {
  const parts = token.split('.');
  if (parts.length !== 3 || !parts[1]) {
    throw new AuthTokenError('AUTH_ID_TOKEN_INVALID');
  }
  const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4);
  let parsed: unknown;
  try {
    const binary = atob(padded);
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0));
    parsed = JSON.parse(new TextDecoder().decode(bytes));
  } catch {
    throw new AuthTokenError('AUTH_ID_TOKEN_INVALID');
  }
  if (!isRecord(parsed)) {
    throw new AuthTokenError('AUTH_ID_TOKEN_INVALID');
  }
  return parsed;
}

export function parseTokenResponse(
  data: unknown,
  config: ConfiguredAuthConfig,
  transaction: LoginTransaction,
  now: number = Date.now(),
): TokenSet {
  if (!isRecord(data)) {
    throw new AuthTokenError('AUTH_TOKEN_RESPONSE_INVALID');
  }
  if (typeof data.access_token !== 'string' || !data.access_token.trim()) {
    throw new AuthTokenError('AUTH_TOKEN_RESPONSE_INVALID');
  }
  if (typeof data.token_type !== 'string' || data.token_type.toLowerCase() !== 'bearer') {
    throw new AuthTokenError('AUTH_TOKEN_TYPE_INVALID');
  }
  if (
    typeof data.expires_in !== 'number' ||
    !Number.isFinite(data.expires_in) ||
    data.expires_in <= 0 ||
    data.expires_in > 86400
  ) {
    throw new AuthTokenError('AUTH_TOKEN_EXPIRY_INVALID');
  }
  if (typeof data.id_token !== 'string' || !data.id_token.trim()) {
    throw new AuthTokenError('AUTH_ID_TOKEN_MISSING');
  }

  const claims = decodeJwtPayload(data.id_token);
  const audience = claims.aud;
  const audienceOk =
    audience === config.clientId ||
    (Array.isArray(audience) && audience.includes(config.clientId));
  if (
    claims.iss !== config.issuer ||
    !audienceOk ||
    claims.nonce !== transaction.nonce ||
    typeof claims.sub !== 'string' ||
    !claims.sub.trim() ||
    typeof claims.exp !== 'number' ||
    claims.exp * 1000 <= now
  ) {
    throw new AuthTokenError('AUTH_ID_TOKEN_CLAIMS_INVALID');
  }

  return {
    accessToken: data.access_token,
    tokenType: 'Bearer',
    expiresAt: now + data.expires_in * 1000,
    scope: typeof data.scope === 'string' ? data.scope : null,
    subject: claims.sub,
  };
}

export interface TokenRequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export type TokenTransport = (
  url: string,
  body: string,
  options: TokenRequestOptions,
) => Promise<{ ok: boolean; status: number; data: unknown }>;

const defaultTransport: TokenTransport = (url, body, options) =>
  new Promise((resolve, reject) => {
    if (options.signal?.aborted) {
      reject(new AuthTokenError('AUTH_TOKEN_ABORTED'));
      return;
    }
    if (typeof XMLHttpRequest !== 'undefined') {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', url, true);
      xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
      xhr.setRequestHeader('Accept', 'application/json');
      xhr.timeout = options.timeoutMs ?? 10000;
      const onAbort = () => xhr.abort();
      options.signal?.addEventListener('abort', onAbort, { once: true });
      xhr.onload = () => {
        options.signal?.removeEventListener('abort', onAbort);
        let data: unknown = null;
        try {
          data = JSON.parse(xhr.responseText);
        } catch {
          data = null;
        }
        resolve({ ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, data });
      };
      xhr.onerror = () => {
        options.signal?.removeEventListener('abort', onAbort);
        reject(new AuthTokenError('AUTH_TOKEN_NETWORK_ERROR'));
      };
      xhr.ontimeout = () => {
        options.signal?.removeEventListener('abort', onAbort);
        reject(new AuthTokenError('AUTH_TOKEN_TIMEOUT'));
      };
      xhr.onabort = () => {
        reject(new AuthTokenError('AUTH_TOKEN_ABORTED'));
      };
      xhr.send(body);
      return;
    }
    fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
        Accept: 'application/json',
      },
      body,
      signal: options.signal,
    })
      .then(async (response) => {
        let data: unknown = null;
        try {
          data = await response.json();
        } catch {
          data = null;
        }
        resolve({ ok: response.ok, status: response.status, data });
      })
      .catch(() => reject(new AuthTokenError('AUTH_TOKEN_NETWORK_ERROR')));
  });

export interface ExchangeInput {
  config: ConfiguredAuthConfig;
  discovery: OidcDiscovery;
  code: string;
  transaction: LoginTransaction;
}

export async function exchangeAuthorizationCode(
  input: ExchangeInput,
  options: TokenRequestOptions = {},
  transport: TokenTransport = defaultTransport,
  now: number = Date.now(),
): Promise<TokenSet> {
  if (
    input.discovery.issuer.replace(/\/+$/, '') !==
    input.config.issuer.replace(/\/+$/, '')
  ) {
    throw new AuthTokenError('AUTH_DISCOVERY_ISSUER_MISMATCH');
  }
  if (!input.code.trim()) {
    throw new AuthTokenError('AUTH_CODE_MISSING');
  }
  const body = new URLSearchParams({
    grant_type: 'authorization_code',
    code: input.code,
    redirect_uri: input.transaction.redirectUri,
    client_id: input.config.clientId,
    code_verifier: input.transaction.verifier,
  }).toString();

  const result = await transport(input.discovery.tokenEndpoint, body, options);
  if (!result.ok) {
    const providerError =
      isRecord(result.data) &&
      typeof result.data.error === 'string' &&
      /^[a-z_]+$/.test(result.data.error)
        ? result.data.error
        : null;
    throw new AuthTokenError(
      providerError ? 'AUTH_TOKEN_' + providerError.toUpperCase() : 'AUTH_TOKEN_HTTP_' + String(result.status),
      result.status,
    );
  }
  return parseTokenResponse(result.data, input.config, input.transaction, now);
}

const EXPIRY_SKEW_MS = 30000;

export class AuthSessionStore {
  private tokenSet: TokenSet | null = null;

  set(tokenSet: TokenSet): void {
    this.tokenSet = tokenSet;
  }

  clear(): void {
    this.tokenSet = null;
  }

  getAccessToken(now: number = Date.now()): string | null {
    if (!this.tokenSet) return null;
    if (this.tokenSet.expiresAt - EXPIRY_SKEW_MS <= now) {
      this.tokenSet = null;
      return null;
    }
    return this.tokenSet.accessToken;
  }

  getState(now: number = Date.now()): {
    authenticated: boolean;
    subject: string | null;
    expiresAt: number | null;
    scope: string | null;
  } {
    const accessToken = this.getAccessToken(now);
    if (!accessToken || !this.tokenSet) {
      return { authenticated: false, subject: null, expiresAt: null, scope: null };
    }
    return {
      authenticated: true,
      subject: this.tokenSet.subject,
      expiresAt: this.tokenSet.expiresAt,
      scope: this.tokenSet.scope,
    };
  }
}
