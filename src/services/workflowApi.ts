export class WorkflowApiError extends Error {
  status: number;
  constructor(code: string, status: number) {
    super(code);
    this.name = 'WorkflowApiError';
    this.status = status;
  }
}

export interface WorkflowRunSummary {
  id: string;
  state: string;
  projectId?: string;
  goal?: string;
  template?: string;
  createdAt?: string;
  updatedAt?: string;
  error?: string | null;
}

export interface WorkflowApproval {
  runId: string;
  stepKey: string;
  projectId?: string;
  title?: string;
  toolName?: string;
}

export interface WorkflowEvent {
  type: string;
  stepKey?: string | null;
  createdAt?: string;
  detail?: unknown;
}

type JsonRecord = Record<string, unknown>;

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

async function workflowRequest(
  path: string,
  accessToken: string,
  init: { method?: string; body?: unknown } = {},
): Promise<JsonRecord> {
  if (!accessToken.trim()) throw new WorkflowApiError('AUTH_NOT_CONFIGURED', 0);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 20000);
  try {
    const response = await fetch(path, {
      method: init.method ?? 'GET',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        Accept: 'application/json',
        ...(init.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      signal: controller.signal,
    });
    const data: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const code = isRecord(data) && typeof data.error === 'string'
        ? data.error : 'WORKFLOW_REQUEST_FAILED';
      throw new WorkflowApiError(code, response.status);
    }
    return isRecord(data) ? data : {};
  } finally {
    clearTimeout(timer);
  }
}

function recordList(data: JsonRecord, key: string): JsonRecord[] {
  const value = data[key];
  return Array.isArray(value) ? value.filter(isRecord) : [];
}

export async function listWorkflowRuns(accessToken: string): Promise<WorkflowRunSummary[]> {
  const data = await workflowRequest('/api/workflow/runs', accessToken);
  return recordList(data, 'runs').map((run) => ({
    id: String(run.id ?? ''),
    state: String(run.state ?? run.status ?? 'unknown'),
    projectId: typeof run.projectId === 'string' ? run.projectId : undefined,
    goal: typeof run.goal === 'string' ? run.goal : undefined,
    template: typeof run.template === 'string' ? run.template : undefined,
    createdAt: typeof run.createdAt === 'string' ? run.createdAt : undefined,
    updatedAt: typeof run.updatedAt === 'string' ? run.updatedAt : undefined,
    error: typeof run.error === 'string' ? run.error : null,
  })).filter((run) => run.id);
}

export async function listWorkflowApprovals(accessToken: string): Promise<WorkflowApproval[]> {
  const data = await workflowRequest('/api/workflow/approvals', accessToken);
  return recordList(data, 'approvals').map((item) => ({
    runId: String(item.runId ?? ''),
    stepKey: String(item.stepKey ?? ''),
    projectId: typeof item.projectId === 'string' ? item.projectId : undefined,
    title: typeof item.title === 'string' ? item.title : undefined,
    toolName: typeof item.toolName === 'string' ? item.toolName : undefined,
  })).filter((item) => item.runId && item.stepKey);
}

export function decideWorkflowApproval(
  accessToken: string, runId: string, stepKey: string,
  decision: 'approved' | 'rejected',
): Promise<JsonRecord> {
  return workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepKey)}/decision`,
    accessToken, { method: 'POST', body: { decision } });
}

export function cancelWorkflowRun(accessToken: string, runId: string): Promise<JsonRecord> {
  return workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}/cancel`,
    accessToken, { method: 'POST', body: {} });
}

export function resumeWorkflowRun(accessToken: string, runId: string): Promise<JsonRecord> {
  return workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}/resume`,
    accessToken, { method: 'POST', body: {} });
}

export interface WorkflowGoalInput {
  projectId: string;
  goal: string;
  input: JsonRecord;
  idempotencyKey: string;
}

export function submitWorkflowGoal(
  accessToken: string, goalInput: WorkflowGoalInput,
): Promise<JsonRecord> {
  return workflowRequest('/api/workflow/goal', accessToken,
    { method: 'POST', body: goalInput });
}

export function planWorkflowGoal(
  accessToken: string, goalInput: Omit<WorkflowGoalInput, 'idempotencyKey'>,
): Promise<JsonRecord> {
  return workflowRequest('/api/workflow/agent/plan', accessToken,
    { method: 'POST', body: goalInput });
}

export async function listWorkflowRunEvents(
  accessToken: string, runId: string,
): Promise<WorkflowEvent[]> {
  const data = await workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}/events`, accessToken);
  return recordList(data, 'events').map((event) => ({
    type: String(event.type ?? 'event'),
    stepKey: typeof event.stepKey === 'string' ? event.stepKey : null,
    createdAt: typeof event.createdAt === 'string' ? event.createdAt : undefined,
    detail: event.detail ?? event.data ?? null,
  }));
}
