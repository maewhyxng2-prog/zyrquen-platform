import assert from 'node:assert/strict';
import test from 'node:test';
import { HttpJsonTimeoutError, requestJson } from './httpJson';

test('requestJson fetch fallback sends plain request without cache option', async () => {
  const originalFetch = globalThis.fetch;
  let capturedInit: RequestInit | undefined;
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    capturedInit = init;
    return new Response(JSON.stringify({ ok: true }), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    });
  }) as typeof fetch;
  try {
    const result = await requestJson('/api/auth/config', { method: 'GET' }, { timeoutMs: 1000 });
    assert.equal(result.ok, true);
    assert.deepEqual(result.data, { ok: true });
    assert.equal(capturedInit?.cache, undefined);
    assert.equal((capturedInit?.headers as Record<string, string>).Accept, 'application/json');
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('requestJson fetch fallback maps timeout', async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = ((_input: RequestInfo | URL, init?: RequestInit) =>
    new Promise((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(new Error('aborted')), { once: true });
    })) as typeof fetch;
  try {
    await assert.rejects(
      () => requestJson('/api/auth/config', { method: 'GET' }, { timeoutMs: 10 }),
      (error: unknown) => error instanceof HttpJsonTimeoutError,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }
});
