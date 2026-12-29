export type CancellationResult =
  | 'CANCELLATION_REQUESTED'
  | 'NOT_FOUND'
  | 'FORBIDDEN'
  | 'ALREADY_STOPPING';

type ActiveProcess = {
  ownerSubject: string;
  stopping: boolean;
  cancel: () => void;
};

const activeProcesses = new Map<string, ActiveProcess>();

export function registerProcess(
  executionId: string,
  ownerSubject: string,
  cancel: () => void,
): void {
  if (activeProcesses.has(executionId)) {
    throw new Error('EXECUTION_ALREADY_RUNNING');
  }
  activeProcesses.set(executionId, { ownerSubject, stopping: false, cancel });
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

export function activeProcessCount(): number {
  return activeProcesses.size;
}

export function clearProcessRegistryForTests(): void {
  activeProcesses.clear();
}
