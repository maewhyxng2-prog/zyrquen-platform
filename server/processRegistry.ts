export type CancellationResult =
  | 'CANCELLATION_REQUESTED'
  | 'NOT_FOUND'
  | 'FORBIDDEN'
  | 'ALREADY_STOPPING';

export const PROCESS_CONCURRENCY_LIMITS = {
  maxGlobal: 16,
  maxPerWorkspace: 4,
} as const;

type ActiveProcess = {
  executionId: string;
  ownerSubject: string;
  workspaceProjectId: string | null;
  startedAt: string;
  stopping: boolean;
  cancel: () => void;
};

export interface ActiveProcessSummary {
  executionId: string;
  ownerSubject: string;
  workspaceProjectId: string | null;
  startedAt: string;
  stopping: boolean;
}

const activeProcesses = new Map<string, ActiveProcess>();

export function activeProcessCountForWorkspace(workspaceProjectId: string): number {
  let count = 0;
  for (const active of activeProcesses.values()) {
    if (active.workspaceProjectId === workspaceProjectId) count += 1;
  }
  return count;
}

export function registerProcess(
  executionId: string,
  ownerSubject: string,
  cancel: () => void,
  workspaceProjectId?: string | null,
): void {
  if (activeProcesses.has(executionId)) {
    throw new Error('EXECUTION_ALREADY_RUNNING');
  }
  if (activeProcesses.size >= PROCESS_CONCURRENCY_LIMITS.maxGlobal) {
    throw new Error('CONCURRENCY_LIMIT_GLOBAL');
  }
  const normalizedWorkspace =
    typeof workspaceProjectId === 'string' && workspaceProjectId.trim()
      ? workspaceProjectId.trim()
      : null;
  if (
    normalizedWorkspace &&
    activeProcessCountForWorkspace(normalizedWorkspace) >= PROCESS_CONCURRENCY_LIMITS.maxPerWorkspace
  ) {
    throw new Error('CONCURRENCY_LIMIT_WORKSPACE');
  }
  activeProcesses.set(executionId, {
    executionId,
    ownerSubject,
    workspaceProjectId: normalizedWorkspace,
    startedAt: new Date().toISOString(),
    stopping: false,
    cancel,
  });
}

export function unregisterProcess(executionId: string): void {
  activeProcesses.delete(executionId);
}

export function cancelProcess(
  executionId: string,
  requesterSubject: string,
  isAdmin: boolean,
): CancellationResult {
  const active = activeProcesses.get(executionId);
  if (!active) return 'NOT_FOUND';
  if (!isAdmin && active.ownerSubject !== requesterSubject) return 'FORBIDDEN';
  if (active.stopping) return 'ALREADY_STOPPING';
  active.stopping = true;
  active.cancel();
  return 'CANCELLATION_REQUESTED';
}

export function signalLocalProcess(executionId: string): boolean {
  const active = activeProcesses.get(executionId);
  if (!active) return false;
  if (!active.stopping) {
    active.stopping = true;
    active.cancel();
  }
  return true;
}

export function listActiveProcesses(
  requesterSubject: string,
  isAdmin: boolean,
): ActiveProcessSummary[] {
  const items: ActiveProcessSummary[] = [];
  for (const active of activeProcesses.values()) {
    if (!isAdmin && active.ownerSubject !== requesterSubject) continue;
    items.push({
      executionId: active.executionId,
      ownerSubject: active.ownerSubject,
      workspaceProjectId: active.workspaceProjectId,
      startedAt: active.startedAt,
      stopping: active.stopping,
    });
  }
  return items;
}

export function activeProcessCount(): number {
  return activeProcesses.size;
}

export function clearProcessRegistryForTests(): void {
  activeProcesses.clear();
}

