import { performance } from 'node:perf_hooks';
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { probeIsolation } from '../server/workerIsolation.ts';
import { probeResourceLimits } from '../server/resourceLimits.ts';
import { validateWorkerJob } from '../server/workerPolicy.ts';
import {
  clearWorkerSecurityReadinessCacheForTests,
  getWorkerRuntimeMetrics,
  runWorkerJob,
} from '../server/workerRunner.ts';
import { inspectWorkspaceEvidence } from '../server/terminalEvidence.ts';
import {
  clearProcessRegistryForTests,
  registerProcess,
  unregisterProcess,
} from '../server/processRegistry.ts';

const summarize = (values) => {
  const sorted = [...values].sort((a, b) => a - b);
  return {
    n: values.length,
    minMs: +sorted[0].toFixed(3),
    medianMs: +sorted[Math.floor(sorted.length / 2)].toFixed(3),
    meanMs: +(values.reduce((a, b) => a + b, 0) / values.length).toFixed(3),
    maxMs: +sorted[sorted.length - 1].toFixed(3),
  };
};

async function timed(fn) {
  const t = performance.now();
  const value = await fn();
  return { value, ms: performance.now() - t };
}

const tmp = await mkdtemp(path.join(os.tmpdir(), 'zyrquen-m45-bench-'));
const ws = path.join(tmp, 'projects', 'bench');
try {
  await mkdir(ws, { recursive: true });
  const payload = Buffer.alloc(64 * 1024, 'a');
  for (let i = 0; i < 40; i += 1) {
    await writeFile(path.join(ws, `file-${String(i).padStart(2, '0')}.txt`), payload);
  }

  const memStart = process.memoryUsage();
  const isoTimes = [];
  for (let i = 0; i < 10; i += 1) {
    isoTimes.push((await timed(() => probeIsolation())).ms);
  }
  const resTimes = [];
  for (let i = 0; i < 10; i += 1) {
    resTimes.push((await timed(() => probeResourceLimits())).ms);
  }

  clearWorkerSecurityReadinessCacheForTests();
  const job = validateWorkerJob({ command: 'echo m45', cwd: '.', workspaceRoot: ws });
  if (!job.valid) throw new Error(job.reason);
  const workerSamples = [];
  for (let i = 0; i < 10; i += 1) {
    const r = await timed(() => runWorkerJob(job.value));
    workerSamples.push({
      ms: +r.ms.toFixed(3),
      status: r.value.status,
      reason: r.value.reason ?? null,
      outputBytes: r.value.outputBytes,
      truncated: r.value.truncated,
    });
  }
  const workerMetrics = getWorkerRuntimeMetrics();

  const evTimes = [];
  let evFiles = 0;
  for (let i = 0; i < 5; i += 1) {
    const r = await timed(() => inspectWorkspaceEvidence(tmp, 'bench', 'projects/bench'));
    evTimes.push(r.ms);
    evFiles = r.value.ok ? r.value.files.length : 0;
  }

  clearProcessRegistryForTests();
  const regStart = performance.now();
  for (let i = 0; i < 100; i += 1) {
    const id = `bench-exec-${i}`;
    registerProcess(id, 'user-bench', () => {}, `ws-${i % 4}`);
    unregisterProcess(id);
  }
  const regMs = +(performance.now() - regStart).toFixed(3);
  clearProcessRegistryForTests();

  const memEnd = process.memoryUsage();
  const totalBytes = evFiles * 65536;
  const evMedianMs = summarize(evTimes).medianMs;

  console.log(
    JSON.stringify(
      {
        phase: 'post',
        generatedAt: new Date().toISOString(),
        node: process.version,
        uid: typeof process.getuid === 'function' ? process.getuid() : null,
        isolation: summarize(isoTimes),
        resources: summarize(resTimes),
        workerFailClosed: {
          status: workerSamples[0].status,
          reason: workerSamples[0].reason,
          outputBytes: workerSamples[0].outputBytes,
          coldMs: workerSamples[0].ms,
          warmMedianMs: summarize(workerSamples.slice(1).map((x) => x.ms)).medianMs,
          latency: summarize(workerSamples.map((x) => x.ms)),
          readinessCache: workerMetrics.readinessCache,
        },
        evidenceIo: {
          files: evFiles,
          bytesPerFile: 65536,
          totalBytes,
          throughputMBps: evMedianMs > 0 ? +((totalBytes / 1048576) / (evMedianMs / 1000)).toFixed(2) : null,
          latency: summarize(evTimes),
        },
        processRegistry: {
          ops: 100,
          totalMs: regMs,
          avgUsPerCycle: +((regMs * 1000) / 100).toFixed(2),
        },
        memory: {
          rssStartMB: +(memStart.rss / 1048576).toFixed(2),
          rssEndMB: +(memEnd.rss / 1048576).toFixed(2),
          heapDeltaMB: +((memEnd.heapUsed - memStart.heapUsed) / 1048576).toFixed(2),
        },
      },
      null,
      2,
    ),
  );
} finally {
  await rm(tmp, { recursive: true, force: true });
}
