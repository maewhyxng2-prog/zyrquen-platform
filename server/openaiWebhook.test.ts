import test from 'node:test';
import assert from 'node:assert/strict';
import { createHmac } from 'node:crypto';
import { verifyOpenAIWebhookSignature } from './openaiWebhook.ts';

const secret = 'whsec_' + Buffer.from('zyrquen-webhook-test-secret-32bytes').toString('base64');
function signed(body: Buffer, id: string, timestamp: number) {
  const ts = String(timestamp);
  const digest = createHmac('sha256', Buffer.from(secret.slice(6), 'base64'))
    .update(Buffer.concat([Buffer.from(id + '.' + ts + '.'), body])).digest('base64');
  return { 'webhook-id': id, 'webhook-timestamp': ts, 'webhook-signature': 'v1,' + digest };
}

test('accepts a valid signature over the exact raw request bytes', () => {
  const body = Buffer.from('{"id":"evt_1","type":"safety.warning_issued"}');
  const now = 1_800_000_000;
  assert.equal(verifyOpenAIWebhookSignature(body, signed(body, 'wh_1', now), secret, now), true);
});

test('rejects modified payload bytes', () => {
  const body = Buffer.from('{"id":"evt_1","type":"safety.warning_issued"}');
  const now = 1_800_000_000;
  assert.equal(verifyOpenAIWebhookSignature(Buffer.from(body.toString() + ' '), signed(body, 'wh_1', now), secret, now), false);
});

test('rejects stale timestamps, missing headers, and non-OpenAI secrets', () => {
  const body = Buffer.from('{}');
  const now = 1_800_000_000;
  assert.equal(verifyOpenAIWebhookSignature(body, signed(body, 'wh_1', now - 301), secret, now), false);
  assert.equal(verifyOpenAIWebhookSignature(body, {}, secret, now), false);
  assert.equal(verifyOpenAIWebhookSignature(body, signed(body, 'wh_1', now), 'wrong-secret', now), false);
});
