export class HttpJsonTimeoutError extends Error {
  constructor() {
    super('HTTP_JSON_TIMEOUT');
    this.name = 'HttpJsonTimeoutError';
  }
}

export interface HttpJsonInit {
  method?: string;
  headers?: Record<string, string>;
  body?: string;
}

export interface HttpJsonOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

export interface HttpJsonResult {
  status: number;
  ok: boolean;
  data: unknown;
}

function abortError(): Error {
  const error = new Error('AbortError');
  error.name = 'AbortError';
  return error;
}

async function fetchRequest(
  path: string,
  init: HttpJsonInit,
  options: HttpJsonOptions,
  timeoutMs: number,
): Promise<HttpJsonResult> {
  if (options.signal?.aborted) throw abortError();
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onAbort = () => controller.abort();
  options.signal?.addEventListener('abort', onAbort, { once: true });
  try {
    const response = await fetch(path, {
      method: init.method ?? 'GET',
      headers: { Accept: 'application/json', ...(init.headers ?? {}) },
      body: init.body,
      signal: controller.signal,
    });
    const data: unknown = await response.json().catch(() => null);
    return { status: response.status, ok: response.ok, data };
  } catch (error) {
    if (timedOut) throw new HttpJsonTimeoutError();
    if (options.signal?.aborted) throw abortError();
    throw error;
  } finally {
    clearTimeout(timer);
    options.signal?.removeEventListener('abort', onAbort);
  }
}

function xhrRequest(
  path: string,
  init: HttpJsonInit,
  options: HttpJsonOptions,
  timeoutMs: number,
): Promise<HttpJsonResult> {
  return new Promise((resolve, reject) => {
    if (options.signal?.aborted) {
      reject(abortError());
      return;
    }
    const xhr = new XMLHttpRequest();
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const finish = (fn: () => void) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      options.signal?.removeEventListener('abort', onAbort);
      fn();
    };
    const onAbort = () => {
      try { xhr.abort(); } catch { /* ignore */ }
      finish(() => reject(abortError()));
    };
    options.signal?.addEventListener('abort', onAbort, { once: true });
    try {
      xhr.open(init.method ?? 'GET', path, true);
      xhr.timeout = timeoutMs;
      xhr.setRequestHeader('Accept', 'application/json');
      for (const [name, value] of Object.entries(init.headers ?? {})) {
        xhr.setRequestHeader(name, value);
      }
      xhr.onload = () => finish(() => {
        let data: unknown = null;
        try { data = xhr.responseText ? JSON.parse(xhr.responseText) : null; } catch { data = null; }
        resolve({ status: xhr.status, ok: xhr.status >= 200 && xhr.status < 300, data });
      });
      xhr.onerror = () => finish(() => reject(new Error('XHR_NETWORK_ERROR')));
      xhr.ontimeout = () => finish(() => reject(new HttpJsonTimeoutError()));
      timer = setTimeout(() => {
        try { xhr.abort(); } catch { /* ignore */ }
        finish(() => reject(new HttpJsonTimeoutError()));
      }, timeoutMs);
      xhr.send(init.body);
    } catch (error) {
      finish(() => reject(error instanceof Error ? error : new Error('XHR_FAILED')));
    }
  });
}

export async function requestJson(
  path: string,
  init: HttpJsonInit = {},
  options: HttpJsonOptions = {},
): Promise<HttpJsonResult> {
  const timeoutMs = options.timeoutMs ?? 5000;
  if (typeof XMLHttpRequest !== 'undefined') {
    try {
      return await xhrRequest(path, init, options, timeoutMs);
    } catch (error) {
      if (error instanceof HttpJsonTimeoutError) throw error;
      if (error instanceof Error && error.name === 'AbortError') throw error;
      return fetchRequest(path, init, options, Math.min(timeoutMs, 3000));
    }
  }
  return fetchRequest(path, init, options, timeoutMs);
}
