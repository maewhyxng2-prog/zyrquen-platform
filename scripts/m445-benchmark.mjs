import { performance } from 'node:perf_hooks';
import { mkdir } from 'node:fs/promises';
import { probeIsolation } from '../server/workerIsolation.ts';
import { probeResourceLimits } from '../server/resourceLimits.ts';
import { validateWorkerJob } from '../server/workerPolicy.ts';
import { runWorkerJob } from '../server/workerRunner.ts';

const root = process.env.M445_WORKSPACE ?? '/tmp/m445-workspace';
await mkdir(root, { recursive: true });
const summarize = (values) => ({
  n: values.length,
  minMs: Math.min(...values),
  medianMs: [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)],
  meanMs: values.reduce((a, b) => a + b, 0) / values.length,
  maxMs: Math.max(...values),
});
async function timed(fn) { const t = performance.now(); const value = await fn(); return { value, ms: performance.now() - t }; }
const isolation = [], resources = [];
for (let i = 0; i < 5; i += 1) { isolation.push((await timed(probeIsolation)).ms); resources.push((await timed(probeResourceLimits)).ms); }
const job = validateWorkerJob({ command: 'echo m445', cwd: '.', workspaceRoot: root });
if (!job.valid) throw new Error(job.reason);
const worker = [];
for (let i = 0; i < 5; i += 1) {
  const result = await timed(() => runWorkerJob(job.value));
  worker.push({ latencyMs: result.ms, status: result.value.status, reason: result.value.reason ?? null, outputBytes: result.value.outputBytes, truncated: result.value.truncated });
}
console.log(JSON.stringify({ generatedAt: new Date().toISOString(), node: process.version, workspace: root, isolation: summarize(isolation), resources: summarize(resources), worker: { samples: worker, latency: summarize(worker.map((x) => x.latencyMs)) } }, null, 2));
