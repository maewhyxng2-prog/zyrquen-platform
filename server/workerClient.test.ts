import { createHmac } from 'node:crypto';
import test from 'node:test';
import assert from 'node:assert/strict';
import { dispatchWorkerExecution, readWorkerConfig, trustedWorkspaceSnapshot, workerHealth } from './workerClient.ts';

const baseEnv = {
  NODE_ENV: 'production',
  ZYRQUEN_WORKER_BASE_URL: 'https://worker.example.internal',
  ZYRQUEN_WORKER_TOKEN: 'x'.repeat(48),
  ZYRQUEN_WORKER_GRANT_SECRET: 'g'.repeat(48),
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

test('trusted workspace snapshot requires a valid worker HMAC attestation', async () => {
 const env={...baseEnv,ZYRQUEN_WORKER_GRANT_SECRET:'g'.repeat(48)};
 const project='workspace-01', hash='a'.repeat(64), issuedAt=Math.floor(Date.now()/1000);
 const message=`zyrquen-worker-snapshot-v1|${project}|${hash}|${issuedAt}`;
 const signature=createHmac('sha256',env.ZYRQUEN_WORKER_GRANT_SECRET).update(message).digest('hex');
 const fetcher:typeof fetch=async()=>new Response(JSON.stringify({workspaceProjectId:project,snapshotSha256:hash,issuedAt,signature}),{status:200,headers:{'content-type':'application/json'}});
 const result=await trustedWorkspaceSnapshot(project,env,fetcher);
 assert.equal(result?.snapshotSha256,hash);
 const invalid:typeof fetch=async()=>new Response(JSON.stringify({workspaceProjectId:project,snapshotSha256:hash,issuedAt,signature:'0'.repeat(64)}),{status:200,headers:{'content-type':'application/json'}});
 assert.equal(await trustedWorkspaceSnapshot(project,env,invalid),null);
});

test('worker dispatch validates bounded structured execution results', async () => {
 const resultBody={executionId:'00000000-0000-4000-8000-000000000001',state:'COMPLETED',exitCode:0,outputBytes:12,outputSha256:'a'.repeat(64),outputIncluded:false};
 const fetcher:typeof fetch=async()=>new Response(JSON.stringify(resultBody),{status:200,headers:{'content-type':'application/json'}});
 const result=await dispatchWorkerExecution({executionId:resultBody.executionId,workspaceProjectId:'workspace-01',profile:'node-test',grant:'grant.token'},baseEnv,fetcher);
 assert.equal(result.state,'COMPLETED');
 assert.equal(result.outputIncluded,false);
});
