import { createHash } from 'node:crypto';
import { probeAndroidToolchain, probeSandboxStorage } from './appBuilder.ts';
import { authConfigurationStatus } from './auth.ts';
import { persistenceHealth } from './persistence.ts';
import { activeProcessCount, PROCESS_CONCURRENCY_LIMITS } from './processRegistry.ts';
import { probeResourceLimits } from './resourceLimits.ts';
import { probeIsolation } from './workerIsolation.ts';
import { getWorkerRuntimeMetrics } from './workerRunner.ts';

export interface AuditChainEvent {
  previousHash: string;
  eventHash: string;
  hashPayload: string;
}

export interface HashChainVerificationResult {
  valid: boolean;
  checkedCount: number;
  brokenAtIndex: number | null;
  reason: 'OK' | 'EMPTY_CHAIN' | 'GENESIS_HASH_INVALID' | 'LINK_MISMATCH' | 'EVENT_HASH_MISMATCH';
}

export interface MilestoneReadinessEntry {
  milestone: 'M4.6.1' | 'M4.7' | 'M4.8' | 'M4.9' | 'M5.0' | 'M5.1';
  codeStatus: 'IMPLEMENTED' | 'PREPARED';
  runtimeStatus: 'PASS' | 'BLOCKED' | 'DEFERRED';
  blockers: string[];
}

export interface ReliabilitySnapshot {
  generatedAt: string;
  productionReady: boolean;
  executionProofReady: boolean;
  gates: {
    authConfigured: boolean;
    persistenceConfigured: boolean;
    persistenceConnected: boolean;
    workspaceRootConfigured: boolean;
    isolationReady: boolean;
    resourceLimitsReady: boolean;
    androidReady: boolean;
  };
  workerMetrics: ReturnType<typeof getWorkerRuntimeMetrics> & {
    cacheHitRate: number;
    globalConcurrencyPct: number;
  };
  blockers: string[];
  milestones: MilestoneReadinessEntry[];
}

const GENESIS_HASH = '0'.repeat(64);

/**
 * Pure tamper-evident hash chain verifier matching the SHA-256 chaining contract
 * used by terminal_audit in server/persistence.ts.
 */
export function verifyAuditHashChain(events: AuditChainEvent[]): HashChainVerificationResult {
  if (events.length === 0) {
    return { valid: true, checkedCount: 0, brokenAtIndex: null, reason: 'EMPTY_CHAIN' };
  }
  let expectedPrev = GENESIS_HASH;
  for (let i = 0; i < events.length; i += 1) {
    const ev = events[i];
    if (ev.previousHash !== expectedPrev) {
      return {
        valid: false,
        checkedCount: i,
        brokenAtIndex: i,
        reason: i === 0 ? 'GENESIS_HASH_INVALID' : 'LINK_MISMATCH',
      };
    }
    const computed = createHash('sha256')
      .update(`${ev.previousHash}:${ev.hashPayload}`, 'utf8')
      .digest('hex');
    if (ev.eventHash !== computed) {
      return {
        valid: false,
        checkedCount: i,
        brokenAtIndex: i,
        reason: 'EVENT_HASH_MISMATCH',
      };
    }
    expectedPrev = ev.eventHash;
  }
  return { valid: true, checkedCount: events.length, brokenAtIndex: null, reason: 'OK' };
}

export async function buildReliabilitySnapshot(): Promise<ReliabilitySnapshot> {
  const [persistence, isolation, resourceLimits] = await Promise.all([
    persistenceHealth(),
    probeIsolation(),
    probeResourceLimits(),
  ]);
  const auth = authConfigurationStatus();
  const storage = probeSandboxStorage();
  const android = probeAndroidToolchain();
  const runtime = getWorkerRuntimeMetrics();

  const totalLookups = runtime.readinessCache.hits + runtime.readinessCache.misses;
  const cacheHitRate = totalLookups > 0
    ? Number((runtime.readinessCache.hits / totalLookups).toFixed(4))
    : 0;
  const globalConcurrencyPct = Number(
    ((activeProcessCount() / PROCESS_CONCURRENCY_LIMITS.maxGlobal) * 100).toFixed(2),
  );

  const blockers: string[] = [
    ...(!auth.configured ? ['AUTH_NOT_CONFIGURED'] : []),
    ...(!persistence.configured ? ['PERSISTENCE_NOT_CONFIGURED'] : !persistence.connected ? ['PERSISTENCE_NOT_CONNECTED'] : []),
    ...(!storage.workspaceRootConfigured ? ['WORKSPACE_ROOT_NOT_CONFIGURED'] : []),
    ...isolation.blockers,
    ...resourceLimits.blockers,
  ];

  const executionProofReady = blockers.length === 0;
  const productionReady = executionProofReady;

  const milestones: MilestoneReadinessEntry[] = [
    {
      milestone: 'M4.6.1',
      codeStatus: 'IMPLEMENTED',
      runtimeStatus: blockers.length === 0 ? 'PASS' : 'BLOCKED',
      blockers: [...blockers],
    },
    {
      milestone: 'M4.7',
      codeStatus: 'PREPARED',
      runtimeStatus: executionProofReady ? 'PASS' : 'BLOCKED',
      blockers: [...blockers],
    },
    {
      milestone: 'M4.8',
      codeStatus: 'PREPARED',
      runtimeStatus: executionProofReady ? 'PASS' : 'BLOCKED',
      blockers: [...blockers],
    },
    {
      milestone: 'M4.9',
      codeStatus: 'PREPARED',
      runtimeStatus: executionProofReady && android.ready ? 'PASS' : 'DEFERRED',
      blockers: [...new Set([...blockers, ...android.blockers])],
    },
    {
      milestone: 'M5.0',
      codeStatus: 'PREPARED',
      runtimeStatus: executionProofReady ? 'PASS' : 'BLOCKED',
      blockers: [...blockers],
    },
    {
      milestone: 'M5.1',
      codeStatus: 'PREPARED',
      runtimeStatus: productionReady ? 'PASS' : 'BLOCKED',
      blockers: [...blockers],
    },
  ];

  return {
    generatedAt: new Date().toISOString(),
    productionReady,
    executionProofReady,
    gates: {
      authConfigured: auth.configured,
      persistenceConfigured: persistence.configured,
      persistenceConnected: persistence.connected,
      workspaceRootConfigured: storage.workspaceRootConfigured,
      isolationReady: isolation.isolationReady,
      resourceLimitsReady: resourceLimits.resourceLimitsReady,
      androidReady: android.ready,
    },
    workerMetrics: {
      ...runtime,
      cacheHitRate,
      globalConcurrencyPct,
    },
    blockers,
    milestones,
  };
}
