import test from 'node:test';
import assert from 'node:assert/strict';
import { readWorkerConfig, workerHealth } from './workerClient.ts';

const baseEnv = {
  NODE_ENV: 'production',
  ZYRQUEN_WORKER_BASE_URL: 'https://worker.example.internal',
  ZYRQUEN_WORKER_TOKEN: 'x'.repeat(48),
};

test('worker config requires HTTPS and a long shared token', () => {
  assert.equal(readWorkerConfig({ ...baseEnv, ZYRQUEN_WORKER_BASE_URL: 'http://worker.example.internal' }), null);
  assert.equal(readWorkerConfig({ ...baseEnv, ZYRQUEN_WORKER_TOKEN: 'short' }), null);
  assert.equal(readWorkerConfig(baseEnv)?.baseUrl.hostname, 'worker.example.internal');
});

test('worker remains disconnected when authenticated health cannot be reached', async () => {
  const result = await workerHealth(baseEnv, async () => { throw new Error('offline'); });
  assert.equal(result.connected, false);
  assert.equal(result.state, 'NOT_CONNECTED');
  assert.equal(result.isolationVerified, false);
});

test('worker limits are not considered verified when any required limit is absent', async () => {
  const response = new Response(JSON.stringify({
    state: 'READY', runtime: 'runsc',
    resourceLimits: { cpu: true, memory: true, pids: true, disk: false, network: true, readOnlyRootFs: true },
  }), { status: 200, headers: { 'content-type': 'application/json' } });
  const result = await workerHealth(baseEnv, async () => response);
  assert.equal(result.connected, true);
  assert.equal(result.isolationVerified, false);
  assert.equal(result.state, 'LIMITS_INCOMPLETE');
  assert.ok(result.blockers.includes('WORKER_DISK_LIMIT_NOT_VERIFIED'));
});

test('worker isolation is accepted only with hardened runtime and every enforced limit', async () => {
  const response = new Response(JSON.stringify({
    state: 'READY', runtime: 'runsc',
    resourceLimits: { cpu: true, memory: true, pids: true, disk: true, network: true, readOnlyRootFs: true },
  }), { status: 200, headers: { 'content-type': 'application/json' } });
  const result = await workerHealth(baseEnv, async () => response);
  assert.equal(result.isolationVerified, true);
  assert.equal(result.state, 'CONNECTED');
});
