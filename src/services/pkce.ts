export class PkceError extends Error {
  code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = 'PkceError';
    this.code = code;
  }
}

function base64UrlEncode(bytes: Uint8Array): string {
  let binary = '';
  bytes.forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return btoa(binary)
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/g, '');
}

function randomToken(randomBytes?: Uint8Array): string {
  const bytes = randomBytes ?? crypto.getRandomValues(new Uint8Array(32));
  if (bytes.length !== 32) {
    throw new PkceError('PKCE_RANDOM_INVALID', 'PKCE random source must provide exactly 32 bytes');
  }
  return base64UrlEncode(bytes);
}

export function generateCodeVerifier(randomBytes?: Uint8Array): string {
  return randomToken(randomBytes);
}

export function generateOAuthState(randomBytes?: Uint8Array): string {
  return randomToken(randomBytes);
}

export function generateOAuthNonce(randomBytes?: Uint8Array): string {
  return randomToken(randomBytes);
}

export function isValidCodeVerifier(value: string): boolean {
  return /^[A-Za-z0-9\-._~]{43,128}$/.test(value);
}

export async function createCodeChallenge(verifier: string): Promise<string> {
  if (!isValidCodeVerifier(verifier)) {
    throw new PkceError('PKCE_VERIFIER_INVALID', 'PKCE code verifier format is invalid');
  }
  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(verifier),
  );
  return base64UrlEncode(new Uint8Array(digest));
}

export interface AuthorizationUrlInput {
  authorizationEndpoint: string;
  clientId: string;
  redirectUri: string;
  scope: string;
  state: string;
  nonce: string;
  codeChallenge: string;
}

function parseSecureUrl(value: string, label: string): URL {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    throw new PkceError('PKCE_URL_INVALID', label + ' is not a valid URL');
  }
  const localHosts = ['localhost', '127.0.0.1', '[::1]'];
  const localHttp = url.protocol === 'http:' && localHosts.includes(url.hostname);
  if (url.protocol !== 'https:' && !localHttp) {
    throw new PkceError(
      'PKCE_URL_INSECURE',
      label + ' must use HTTPS except on localhost',
    );
  }
  return url;
}

export function buildAuthorizationUrl(input: AuthorizationUrlInput): string {
  const endpoint = parseSecureUrl(input.authorizationEndpoint, 'Authorization endpoint');
  const redirectUri = parseSecureUrl(input.redirectUri, 'Redirect URI');

  if (!input.clientId.trim()) {
    throw new PkceError('PKCE_CLIENT_ID_INVALID', 'OIDC client id is required');
  }
  const scopes = input.scope.split(/\s+/).filter(Boolean);
  if (!scopes.includes('openid')) {
    throw new PkceError('PKCE_SCOPE_INVALID', 'OIDC scope must include openid');
  }
  if (input.state.length < 16 || input.nonce.length < 16) {
    throw new PkceError('PKCE_STATE_INVALID', 'OAuth state and nonce must be at least 16 characters');
  }
  if (!/^[A-Za-z0-9\-_]{43}$/.test(input.codeChallenge)) {
    throw new PkceError('PKCE_CHALLENGE_INVALID', 'PKCE S256 challenge format is invalid');
  }

  endpoint.searchParams.set('response_type', 'code');
  endpoint.searchParams.set('client_id', input.clientId.trim());
  endpoint.searchParams.set('redirect_uri', redirectUri.toString());
  endpoint.searchParams.set('scope', scopes.join(' '));
  endpoint.searchParams.set('state', input.state);
  endpoint.searchParams.set('nonce', input.nonce);
  endpoint.searchParams.set('code_challenge', input.codeChallenge);
  endpoint.searchParams.set('code_challenge_method', 'S256');
  return endpoint.toString();
}
