import { fetchAuthConfig, type AuthConfig } from './authApi';
import {
  clearLoginTransaction,
  loadLoginTransaction,
  parseAuthorizationCallback,
  prepareLogin,
  saveLoginTransaction,
  type ConfiguredAuthConfig,
  type LoginTransaction,
  type PreparedLogin,
  type TransactionStorage,
} from './authLogin';
import {
  AuthSessionStore,
  exchangeAuthorizationCode,
  type TokenSet,
} from './authSession';
import { fetchOidcDiscovery, type OidcDiscovery } from './oidcDiscovery';

export class AuthControllerError extends Error {
  readonly code: string;
  readonly blockers: string[];

  constructor(code: string, blockers: string[] = [], message = code) {
    super(message);
    this.name = 'AuthControllerError';
    this.code = code;
    this.blockers = blockers;
  }
}

export interface AuthControllerDeps {
  fetchConfig: () => Promise<AuthConfig>;
  fetchDiscovery: (issuer: string) => Promise<OidcDiscovery>;
  prepare: (
    config: ConfiguredAuthConfig,
    discovery: OidcDiscovery,
    redirectUri: string,
    now: number,
  ) => Promise<PreparedLogin>;
  exchange: (input: {
    config: ConfiguredAuthConfig;
    discovery: OidcDiscovery;
    code: string;
    transaction: LoginTransaction;
  }) => Promise<TokenSet>;
  storage: TransactionStorage;
  sessionStore: AuthSessionStore;
  now: () => number;
}

export const authSessionStore = new AuthSessionStore();

function browserDeps(): AuthControllerDeps {
  if (typeof window === 'undefined') {
    throw new AuthControllerError('AUTH_BROWSER_UNAVAILABLE');
  }
  return {
    fetchConfig: () => fetchAuthConfig(),
    fetchDiscovery: (issuer) => fetchOidcDiscovery(issuer),
    prepare: (config, discovery, redirectUri, now) =>
      prepareLogin(config, discovery, redirectUri, now),
    exchange: (input) => exchangeAuthorizationCode(input),
    storage: window.sessionStorage,
    sessionStore: authSessionStore,
    now: () => Date.now(),
  };
}

export function buildRedirectUri(origin: string): string {
  let url: URL;
  try {
    url = new URL(origin);
  } catch {
    throw new AuthControllerError('AUTH_ORIGIN_INVALID');
  }
  const localHosts = ['localhost', '127.0.0.1', '[::1]'];
  const localHttp = url.protocol === 'http:' && localHosts.includes(url.hostname);
  if (url.protocol !== 'https:' && !localHttp) {
    throw new AuthControllerError('AUTH_ORIGIN_INSECURE');
  }
  return url.origin + '/auth/callback';
}

async function requireConfigured(
  deps: AuthControllerDeps,
): Promise<ConfiguredAuthConfig> {
  const config = await deps.fetchConfig();
  if (!config.configured) {
    throw new AuthControllerError('AUTH_NOT_CONFIGURED', config.blockers);
  }
  return config;
}

export async function startLogin(
  redirectUri: string,
  deps: AuthControllerDeps,
): Promise<{ authorizationUrl: string }> {
  const config = await requireConfigured(deps);
  const discovery = await deps.fetchDiscovery(config.issuer);
  const prepared = await deps.prepare(config, discovery, redirectUri, deps.now());
  saveLoginTransaction(deps.storage, prepared.transaction);
  return { authorizationUrl: prepared.authorizationUrl };
}

export function startBrowserLogin(): Promise<{ authorizationUrl: string }> {
  return startLogin(buildRedirectUri(window.location.origin), browserDeps());
}

function errorCode(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'code' in error) {
    const code = (error as { code: unknown }).code;
    if (typeof code === 'string') return code;
  }
  return 'AUTH_CALLBACK_FAILED';
}

export async function handleAuthCallback(
  callbackUrl: string,
  deps: AuthControllerDeps,
): Promise<{ subject: string; expiresAt: number }> {
  const transaction = loadLoginTransaction(deps.storage, deps.now());
  if (!transaction) {
    throw new AuthControllerError('AUTH_TRANSACTION_MISSING');
  }
  let code: string;
  try {
    code = parseAuthorizationCallback(callbackUrl, transaction.state).code;
  } catch (error) {
    clearLoginTransaction(deps.storage);
    throw error;
  }
  const config = await requireConfigured(deps);
  const discovery = await deps.fetchDiscovery(config.issuer);
  try {
    const tokenSet = await deps.exchange({ config, discovery, code, transaction });
    deps.sessionStore.set(tokenSet);
    clearLoginTransaction(deps.storage);
    return { subject: tokenSet.subject, expiresAt: tokenSet.expiresAt };
  } catch (error) {
    const codeValue = errorCode(error);
    if (codeValue !== 'AUTH_TOKEN_NETWORK_ERROR' && codeValue !== 'AUTH_TOKEN_TIMEOUT') {
      clearLoginTransaction(deps.storage);
    }
    throw error;
  }
}

export function handleBrowserAuthCallback(
  callbackUrl: string,
): Promise<{ subject: string; expiresAt: number }> {
  return handleAuthCallback(callbackUrl, browserDeps());
}
