type JsonRecord = Record<string, unknown>;

export type AuthConfig =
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

export class AuthApiError extends Error {
  readonly code: string;
  readonly status: number;

  constructor(code: string, status: number, message = code) {
    super(message);
    this.name = 'AuthApiError';
    this.code = code;
    this.status = status;
  }
}

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function invalid(): never {
  throw new AuthApiError('AUTH_CONFIG_INVALID', 0);
}

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((entry) => typeof entry === 'string');
}

export function parseAuthConfig(data: unknown): AuthConfig {
  if (!isRecord(data) || data.ok !== true) invalid();

  if (data.configured === true) {
    if (
      data.state !== 'CONFIGURED' ||
      typeof data.issuer !== 'string' ||
      typeof data.clientId !== 'string' ||
      !data.clientId.trim() ||
      /\s/.test(data.clientId) ||
      typeof data.audience !== 'string' ||
      !data.audience.trim() ||
      !isStringArray(data.scopes) ||
      !data.scopes.includes('openid')
    ) {
      invalid();
    }
    let issuerUrl: URL;
    try {
      issuerUrl = new URL(data.issuer);
    } catch {
      invalid();
    }
    if (
      issuerUrl.protocol !== 'https:' &&
      issuerUrl.hostname !== 'localhost'
    ) {
      invalid();
    }
    return {
      configured: true,
      state: 'CONFIGURED',
      issuer: data.issuer,
      clientId: data.clientId,
      audience: data.audience,
      scopes: data.scopes,
    };
  }

  if (data.configured === false) {
    if (
      data.state !== 'NOT_CONFIGURED' ||
      data.code !== 'AUTH_NOT_CONFIGURED' ||
      !isStringArray(data.blockers) ||
      data.blockers.length === 0
    ) {
      invalid();
    }
    return {
      configured: false,
      state: 'NOT_CONFIGURED',
      code: 'AUTH_NOT_CONFIGURED',
      blockers: data.blockers,
    };
  }

  invalid();
}

interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export async function fetchAuthConfig(
  options: RequestOptions = {},
): Promise<AuthConfig> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, options.timeoutMs ?? 5000);
  const onAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onAbort, { once: true });

  try {
    const response = await fetch('/api/auth/config', {
      method: 'GET',
      cache: 'no-store',
      signal: controller.signal,
      headers: { Accept: 'application/json' },
    });
    const data: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const code =
        isRecord(data) && typeof data.code === 'string'
          ? data.code
          : `AUTH_HTTP_${response.status}`;
      throw new AuthApiError(code, response.status);
    }
    return parseAuthConfig(data);
  } catch (error) {
    if (timedOut) throw new AuthApiError('AUTH_CONFIG_TIMEOUT', 0);
    throw error;
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', onAbort);
  }
}
