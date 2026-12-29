import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { validateWorkerJob, type WorkerJobInput } from './workerPolicy.ts';
import { runWorkerJob } from './workerRunner.ts';
import { probeIsolation } from './workerIsolation.ts';
import { probeResourceLimits } from './resourceLimits.ts';

// End-to-end proof that a real job executes inside the bubblewrap sandbox
// under prlimit, and that the sandbox boundaries hold against the job itself.
// On a host where the security gates are unproven every job is REJECTED and
// executionProofReady stays false; this probe never grants execution.
process.env.HOST_PROBE_SECRET = 'must-not-leak';

const root = await mkdtemp(join(tmpdir(), 'zyrquen-execution-probe-'));
const workspace = join(root, 'workspace');
const sentinelPath = join(root, 'secret.txt');
await mkdir(workspace);
await writeFile(join(workspace, 'hello.txt'), 'hello-zyrquen\n');
await writeFile(sentinelPath, 'SENTINEL_SECRET_VALUE\n');

async function run(command: string, overrides: Partial<WorkerJobInput> = {}) {
  const validated = validateWorkerJob({
    command,
    cwd: '.',
    workspaceRoot: workspace,
    timeoutMs: 15_000,
    ...overrides,
  });
  if (!validated.valid) throw new Error(`probe job invalid: ${validated.reason}`);
  return runWorkerJob(validated.value);
}

try {
  const [isolation, resources] = await Promise.all([
    probeIsolation(),
    probeResourceLimits(),
  ]);

  const workspaceJob = await run(
    `node -e "const fs=require('fs'); const text=fs.readFileSync('hello.txt','utf8'); fs.writeFileSync('result.txt', text.trim()+'-done'); console.log('WORKSPACE_OK:'+text.trim())"`,
  );
  const resultOnHost = await readFile(join(workspace, 'result.txt'), 'utf8').catch(() => '');

  const sentinelJob = await run(
    `node -e "const fs=require('fs'); try { console.log('SENTINEL_LEAK:'+fs.readFileSync('${sentinelPath}','utf8')) } catch (e) { console.log('SENTINEL_BLOCKED:'+e.code) }"`,
  );

  const networkJob = await run(
    `node -e "const net=require('net'); const s=net.connect(53,'1.1.1.1'); s.setTimeout(2000); s.on('connect',()=>{console.log('NETWORK_OPEN');s.destroy()}); s.on('timeout',()=>{console.log('NETWORK_BLOCKED:TIMEOUT');s.destroy()}); s.on('error',(e)=>console.log('NETWORK_BLOCKED:'+e.code))"`,
  );

  const envJob = await run(
    `node -e "console.log('ENV:'+(process.env.HOST_PROBE_SECRET||'ABSENT'))"`,
  );

  const npmJob = await run('npm --version');

  const timeoutJob = await run(
    `node -e "setTimeout(()=>console.log('LATE'),10000)"`,
    { timeoutMs: 1_000 },
  );

  const outputJob = await run(
    `node -e "console.log('x'.repeat(100000))"`,
    { maxOutputBytes: 1_024 },
  );

  const checks = {
    workspaceReadWrite:
      workspaceJob.status === 'COMPLETED'
      && workspaceJob.stdout.includes('WORKSPACE_OK:hello-zyrquen')
      && resultOnHost === 'hello-zyrquen-done',
    sentinelBlocked:
      sentinelJob.status === 'COMPLETED'
      && sentinelJob.stdout.includes('SENTINEL_BLOCKED:')
      && !sentinelJob.stdout.includes('SENTINEL_SECRET_VALUE'),
    networkBlocked:
      networkJob.status === 'COMPLETED'
      && networkJob.stdout.includes('NETWORK_BLOCKED:')
      && !networkJob.stdout.includes('NETWORK_OPEN'),
    envNotLeaked:
      envJob.status === 'COMPLETED' && envJob.stdout.includes('ENV:ABSENT'),
    npmRuns:
      npmJob.status === 'COMPLETED' && /^\d+\.\d+\.\d+/m.test(npmJob.stdout),
    timeoutEnforced:
      timeoutJob.status === 'TIMED_OUT' && timeoutJob.durationMs < 5_000,
    outputCapEnforced:
      outputJob.status === 'OUTPUT_LIMIT_EXCEEDED'
      && outputJob.truncated
      && outputJob.outputBytes <= 1_024,
  };

  console.log(JSON.stringify({
    isolationReady: isolation.isolationReady,
    resourceLimitsReady: resources.resourceLimitsReady,
    checks,
    statuses: {
      workspaceJob: workspaceJob.status,
      sentinelJob: sentinelJob.status,
      networkJob: networkJob.status,
      envJob: envJob.status,
      npmJob: npmJob.status,
      timeoutJob: timeoutJob.status,
      outputJob: outputJob.status,
    },
    executionProofReady: Object.values(checks).every(Boolean),
  }, null, 2));
} finally {
  await rm(root, { recursive: true, force: true }).catch(() => {});
}
