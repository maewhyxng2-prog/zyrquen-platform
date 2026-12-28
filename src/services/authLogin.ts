import {
  buildAuthorizationUrl,
  createCodeChallenge,
  generateCodeVerifier,
  generateOAuthNonce,
  generateOAuthState,
} from './pkce';
import type { OidcDiscovery } from './oidcDiscovery';

export interface ConfiguredAuthConfig {
  configured: true;
  state: 'CONFIGURED';
  issuer: string;
  clientId: string;
  audience: string;
  scopes: string[];
}

export interface LoginTransaction {
  verifier: string;
  state: string;
  nonce: string;
  redirectUri: string;
  createdAt: number;
}

export interface PreparedLogin {
  authorizationUrl: string;
  transaction: LoginTransaction;
}

export class AuthLoginError extends Error {
  readonly code: string;

  constructor(code: string, message = code) {
    super(message);
    this.name = 'AuthLoginError';
    this.code = code;
  }
}

export const AUTH_TRANSACTION_KEY = 'zyrquen.auth.transaction.v1';
const TRANSACTION_TTL_MS = 10 * 60 * 1000;

export async function prepareLogin(
  config: ConfiguredAuthConfig,
  discovery: OidcDiscovery,
  redirectUri: string,
  now: number = Date.now(),
): Promise<PreparedLogin> {
  if (discovery.issuer.replace(/\/+$/, '') !== config.issuer.replace(/\/+$/, '')) {
    throw new AuthLoginError('AUTH_DISCOVERY_ISSUER_MISMATCH');
  }
  const verifier = generateCodeVerifier();
  const state = generateOAuthState();
  const nonce = generateOAuthNonce();
  const codeChallenge = await createCodeChallenge(verifier);
  const authorizationUrl = new URL(
    buildAuthorizationUrl({
      authorizationEndpoint: discovery.authorizationEndpoint,
      clientId: config.clientId,
      redirectUri,
      scope: config.scopes.join(' '),
      state,
      nonce,
      codeChallenge,
    }),
  );
  if (config.audience && config.audience !== config.clientId) {
    authorizationUrl.searchParams.set('audience', config.audience);
    authorizationUrl.searchParams.set('resource', config.audience);
  }
  return {
    authorizationUrl: authorizationUrl.toString(),
    transaction: { verifier, state, nonce, redirectUri, createdAt: now },
  };
}

export interface TransactionStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

export function saveLoginTransaction(
  storage: TransactionStorage,
  transaction: LoginTransaction,
): void {
  storage.setItem(AUTH_TRANSACTION_KEY, JSON.stringify(transaction));
}

export function clearLoginTransaction(storage: TransactionStorage): void {
  storage.removeItem(AUTH_TRANSACTION_KEY);
}

export function loadLoginTransaction(
  storage: TransactionStorage,
  now: number = Date.now(),
): LoginTransaction | null {
  const raw = storage.getItem(AUTH_TRANSACTION_KEY);
  if (!raw) return null;
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    clearLoginTransaction(storage);
    return null;
  }
  if (typeof data !== 'object' || data === null || Array.isArray(data)) {
    clearLoginTransaction(storage);
    return null;
  }
  const record = data as { [key: string]: unknown };
  if (
    typeof record.verifier !== 'string' ||
    typeof record.state !== 'string' ||
    typeof record.nonce !== 'string' ||
    typeof record.redirectUri !== 'string' ||
    typeof record.createdAt !== 'number'
  ) {
    clearLoginTransaction(storage);
    return null;
  }
  const age = now - record.createdAt;
  if (age < -60000 || age > TRANSACTION_TTL_MS) {
    clearLoginTransaction(storage);
    return null;
  }
  return {
    verifier: record.verifier,
    state: record.state,
    nonce: record.nonce,
    redirectUri: record.redirectUri,
    createdAt: record.createdAt,
  };
}

export function parseAuthorizationCallback(
  callbackUrl: string,
  expectedState: string,
): { code: string; state: string } {
  let url: URL;
  try {
    url = new URL(callbackUrl);
  } catch {
    throw new AuthLoginError('AUTH_CALLBACK_INVALID');
  }
  if (url.searchParams.get('error')) {
    throw new AuthLoginError('AUTH_CALLBACK_ERROR');
  }
  const code = url.searchParams.get('code');
  const state = url.searchParams.get('state');
  if (!code || !state) {
    throw new AuthLoginError('AUTH_CALLBACK_INCOMPLETE');
  }
  if (state !== expectedState) {
    throw new AuthLoginError('AUTH_CALLBACK_STATE_MISMATCH');
  }
  return { code, state };
}
