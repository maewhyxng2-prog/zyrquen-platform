export interface WorkflowMissingField {
  template?: string;
  fields?: string[];
}

export interface WorkflowCandidate {
  id: string;
  name: string;
}

export interface WorkflowErrorDetails {
  needsInput?: boolean;
  missing?: WorkflowMissingField[];
  missingNames?: string[];
  invalidNames?: string[];
  candidates?: WorkflowCandidate[];
  extracted?: unknown[];
  templates?: string[];
  approved?: boolean;
  executionAllowed?: boolean;
}

export class WorkflowApiError extends Error {
  status: number;
  details: WorkflowErrorDetails;
  constructor(code: string, status: number, details: WorkflowErrorDetails = {}) {
    super(code);
    this.name = 'WorkflowApiError';
    this.status = status;
    this.details = details;
  }
}

export type WorkflowDisplayStatus =
  | 'RUNNING'
  | 'QUEUED'
  | 'BLOCKED'
  | 'COMPLETED'
  | 'FAILED'
  | 'CANCELLED'
  | 'UNKNOWN';

export function mapRunStateToDisplay(state: string): WorkflowDisplayStatus {
  switch (state) {
    case 'running':
      return 'RUNNING';
    case 'queued':
      return 'QUEUED';
    case 'waiting_approval':
      return 'BLOCKED';
    case 'succeeded':
      return 'COMPLETED';
    case 'failed':
      return 'FAILED';
    case 'cancelled':
      return 'CANCELLED';
    default:
      return 'UNKNOWN';
  }
}

export interface WorkflowRunStepCounts {
  total: number;
  succeeded: number;
  failed: number;
  waitingApproval: number;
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
  steps?: WorkflowRunStepCounts;
}

export interface WorkflowRunStep {
  key: string;
  title: string;
  kind: string;
  toolName: string | null;
  input: Record<string, unknown>;
  dependsOn: string[];
  state: string;
  attempts: number;
  output: unknown;
  error: string | null;
  approvedBy: string | null;
  decidedAt: string | null;
  condition: unknown;
}

export interface WorkflowRunDetail {
  id: string;
  projectId: string;
  goal: string;
  template: string;
  state: string;
  result: unknown;
  error: string | null;
  cancelRequested: boolean;
  createdAt?: string;
  updatedAt?: string;
  steps: WorkflowRunStep[];
  approved: boolean;
  executionAllowed: boolean;
}

export interface WorkflowApproval {
  runId: string;
  stepKey: string;
  projectId?: string;
  goal?: string;
  template?: string;
  title?: string;
  toolName?: string;
  input?: unknown;
  createdAt?: string;
}

export interface WorkflowEvent {
  type: string;
  stepKey?: string | null;
  actor?: string | null;
  createdAt?: string;
  detail?: unknown;
}

export interface WorkflowProjectStatus {
  project: { id: string; name: string | null };
  fileCount: number;
  pendingApprovals: number;
  activeRuns: number;
  latestRun: {
    id: string;
    goal: string;
    template: string;
    state: string;
    createdAt?: string;
    updatedAt?: string;
  } | null;
  blockers: Array<{ type: string; count?: number; runId?: string }>;
  approved: boolean;
  executionAllowed: boolean;
}

export interface WorkflowFileVersion {
  id: string;
  projectId: string;
  fileId: string;
  contentSha256: string;
  sourceTool: string;
  runId: string | null;
  createdAt?: string;
}

export interface WorkflowToolInfo {
  name: string;
  readOnly: boolean;
  permission: 'read' | 'write';
  timeoutMs: number;
  idempotencyClass: 'safe_replay' | 'ledger_required';
  approvalRequired: boolean;
}

export interface WorkflowToolsResponse {
  summary: {
    total: number;
    readOnly: number;
    writeApprovalRequired: number;
  };
  tools: WorkflowToolInfo[];
  approved: boolean;
  executionAllowed: boolean;
}

export interface AuthMeResponse {
  subject: string;
  isAdmin: boolean;
}

type JsonRecord = Record<string, unknown>;

function isRecord(value: unknown): value is JsonRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function stringList(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.filter((item): item is string => typeof item === 'string');
}

function parseErrorDetails(data: JsonRecord): WorkflowErrorDetails {
  const details: WorkflowErrorDetails = {};
  if (typeof data.needsInput === 'boolean') details.needsInput = data.needsInput;
  if (Array.isArray(data.missing)) {
    details.missing = data.missing.filter(isRecord).map((item) => ({
      template: typeof item.template === 'string' ? item.template : undefined,
      fields: stringList(item.fields),
    }));
  }
  const missingNames = stringList(data.missingNames);
  if (missingNames) details.missingNames = missingNames;
  const invalidNames = stringList(data.invalidNames);
  if (invalidNames) details.invalidNames = invalidNames;
  if (Array.isArray(data.candidates)) {
    details.candidates = data.candidates.filter(isRecord).map((item) => ({
      id: typeof item.id === 'string' ? item.id : '',
      name: typeof item.name === 'string' ? item.name : '',
    }));
  }
  if (Array.isArray(data.extracted)) details.extracted = data.extracted;
  const templates = stringList(data.templates);
  if (templates) details.templates = templates;
  if (typeof data.approved === 'boolean') details.approved = data.approved;
  if (typeof data.executionAllowed === 'boolean') {
    details.executionAllowed = data.executionAllowed;
  }
  return details;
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
        ? data.error
        : isRecord(data) && typeof data.code === 'string'
          ? data.code
          : 'WORKFLOW_REQUEST_FAILED';
      const details = isRecord(data) ? parseErrorDetails(data) : {};
      throw new WorkflowApiError(code, response.status, details);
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

function parseStepCounts(value: unknown): WorkflowRunStepCounts | undefined {
  if (!isRecord(value)) return undefined;
  return {
    total: typeof value.total === 'number' ? value.total : 0,
    succeeded: typeof value.succeeded === 'number' ? value.succeeded : 0,
    failed: typeof value.failed === 'number' ? value.failed : 0,
    waitingApproval: typeof value.waitingApproval === 'number' ? value.waitingApproval : 0,
  };
}

function parseRunDetail(data: JsonRecord): WorkflowRunDetail {
  const run = isRecord(data.run) ? data.run : data;
  const stepsRaw = Array.isArray(run.steps) ? run.steps.filter(isRecord) : [];
  return {
    id: String(run.id ?? ''),
    projectId: String(run.projectId ?? ''),
    goal: String(run.goal ?? ''),
    template: String(run.template ?? ''),
    state: String(run.state ?? 'unknown'),
    result: run.result ?? null,
    error: typeof run.error === 'string' ? run.error : null,
    cancelRequested: run.cancelRequested === true,
    createdAt: typeof run.createdAt === 'string' ? run.createdAt : undefined,
    updatedAt: typeof run.updatedAt === 'string' ? run.updatedAt : undefined,
    steps: stepsRaw.map((step) => ({
      key: String(step.key ?? ''),
      title: String(step.title ?? step.key ?? ''),
      kind: String(step.kind ?? 'tool'),
      toolName: typeof step.toolName === 'string' ? step.toolName : null,
      input: isRecord(step.input) ? step.input : {},
      dependsOn: stringList(step.dependsOn) ?? [],
      state: String(step.state ?? 'pending'),
      attempts: typeof step.attempts === 'number' ? step.attempts : 0,
      output: step.output ?? null,
      error: typeof step.error === 'string' ? step.error : null,
      approvedBy: typeof step.approvedBy === 'string' ? step.approvedBy : null,
      decidedAt: typeof step.decidedAt === 'string' ? step.decidedAt : null,
      condition: step.condition ?? null,
    })),
    approved: data.approved === true,
    executionAllowed: data.executionAllowed === true,
  };
}

export async function listWorkflowRuns(
  accessToken: string,
  filters: { projectId?: string; state?: string; limit?: number } = {},
): Promise<WorkflowRunSummary[]> {
  const params = new URLSearchParams();
  if (filters.projectId) params.set('projectId', filters.projectId);
  if (filters.state) params.set('state', filters.state);
  if (filters.limit) params.set('limit', String(filters.limit));
  const query = params.toString();
  const data = await workflowRequest(
    query ? `/api/workflow/runs?${query}` : '/api/workflow/runs',
    accessToken,
  );
  return recordList(data, 'runs').map((run) => ({
    id: String(run.id ?? ''),
    state: String(run.state ?? run.status ?? 'unknown'),
    projectId: typeof run.projectId === 'string' ? run.projectId : undefined,
    goal: typeof run.goal === 'string' ? run.goal : undefined,
    template: typeof run.template === 'string' ? run.template : undefined,
    createdAt: typeof run.createdAt === 'string' ? run.createdAt : undefined,
    updatedAt: typeof run.updatedAt === 'string' ? run.updatedAt : undefined,
    error: typeof run.error === 'string' ? run.error : null,
    steps: parseStepCounts(run.steps),
  })).filter((run) => run.id);
}

export async function getWorkflowRun(
  accessToken: string,
  runId: string,
): Promise<WorkflowRunDetail> {
  const data = await workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}`,
    accessToken,
  );
  return parseRunDetail(data);
}

export async function listWorkflowApprovals(accessToken: string): Promise<WorkflowApproval[]> {
  const data = await workflowRequest('/api/workflow/approvals', accessToken);
  return recordList(data, 'approvals').map((item) => ({
    runId: String(item.runId ?? ''),
    stepKey: String(item.stepKey ?? ''),
    projectId: typeof item.projectId === 'string' ? item.projectId : undefined,
    goal: typeof item.goal === 'string' ? item.goal : undefined,
    template: typeof item.template === 'string' ? item.template : undefined,
    title: typeof item.title === 'string' ? item.title : undefined,
    toolName: typeof item.toolName === 'string' ? item.toolName : undefined,
    input: item.input,
    createdAt: typeof item.createdAt === 'string' ? item.createdAt : undefined,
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

export function retryWorkflowStep(
  accessToken: string,
  runId: string,
  stepKey: string,
): Promise<JsonRecord> {
  return workflowRequest(
    `/api/workflow/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepKey)}/retry`,
    accessToken,
    { method: 'POST', body: {} },
  );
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
    actor: typeof event.actor === 'string' ? event.actor : null,
    createdAt: typeof event.createdAt === 'string' ? event.createdAt : undefined,
    detail: event.detail ?? event.data ?? null,
  }));
}

export async function getWorkflowProjectStatus(
  accessToken: string,
  projectId: string,
): Promise<WorkflowProjectStatus> {
  const data = await workflowRequest(
    `/api/workflow/projects/${encodeURIComponent(projectId)}/status`,
    accessToken,
  );
  const project = isRecord(data.project) ? data.project : {};
  const latestRaw = isRecord(data.latestRun) ? data.latestRun : null;
  const blockersRaw = Array.isArray(data.blockers) ? data.blockers.filter(isRecord) : [];
  return {
    project: {
      id: typeof project.id === 'string' ? project.id : projectId,
      name: typeof project.name === 'string' ? project.name : null,
    },
    fileCount: typeof data.fileCount === 'number' ? data.fileCount : 0,
    pendingApprovals: typeof data.pendingApprovals === 'number' ? data.pendingApprovals : 0,
    activeRuns: typeof data.activeRuns === 'number' ? data.activeRuns : 0,
    latestRun: latestRaw
      ? {
          id: String(latestRaw.id ?? ''),
          goal: String(latestRaw.goal ?? ''),
          template: String(latestRaw.template ?? ''),
          state: String(latestRaw.state ?? 'unknown'),
          createdAt: typeof latestRaw.createdAt === 'string' ? latestRaw.createdAt : undefined,
          updatedAt: typeof latestRaw.updatedAt === 'string' ? latestRaw.updatedAt : undefined,
        }
      : null,
    blockers: blockersRaw.map((b) => ({
      type: String(b.type ?? 'unknown'),
      count: typeof b.count === 'number' ? b.count : undefined,
      runId: typeof b.runId === 'string' ? b.runId : undefined,
    })),
    approved: data.approved === true,
    executionAllowed: data.executionAllowed === true,
  };
}

export async function listWorkflowFileVersions(
  accessToken: string,
  fileId: string,
): Promise<WorkflowFileVersion[]> {
  const data = await workflowRequest(
    `/api/workflow/file-versions/${encodeURIComponent(fileId)}`,
    accessToken,
  );
  return recordList(data, 'versions').map((item) => ({
    id: String(item.id ?? ''),
    projectId: String(item.projectId ?? ''),
    fileId: String(item.fileId ?? fileId),
    contentSha256: String(item.contentSha256 ?? ''),
    sourceTool: String(item.sourceTool ?? ''),
    runId: typeof item.runId === 'string' ? item.runId : null,
    createdAt: typeof item.createdAt === 'string' ? item.createdAt : undefined,
  })).filter((item) => item.id);
}

export async function listWorkflowTools(accessToken: string): Promise<WorkflowToolsResponse> {
  const data = await workflowRequest('/api/workflow/tools', accessToken);
  const summaryRaw = isRecord(data.summary) ? data.summary : {};
  const tools = recordList(data, 'tools').map((item) => ({
    name: String(item.name ?? ''),
    readOnly: item.readOnly === true,
    permission: item.permission === 'write' ? ('write' as const) : ('read' as const),
    timeoutMs: typeof item.timeoutMs === 'number' ? item.timeoutMs : 0,
    idempotencyClass:
      item.idempotencyClass === 'ledger_required'
        ? ('ledger_required' as const)
        : ('safe_replay' as const),
    approvalRequired: item.approvalRequired === true,
  })).filter((item) => item.name);
  return {
    summary: {
      total: typeof summaryRaw.total === 'number' ? summaryRaw.total : tools.length,
      readOnly:
        typeof summaryRaw.readOnly === 'number'
          ? summaryRaw.readOnly
          : tools.filter((t) => t.readOnly).length,
      writeApprovalRequired:
        typeof summaryRaw.writeApprovalRequired === 'number'
          ? summaryRaw.writeApprovalRequired
          : tools.filter((t) => !t.readOnly).length,
    },
    tools,
    approved: data.approved === true,
    executionAllowed: data.executionAllowed === true,
  };
}

export async function fetchAuthMe(accessToken: string): Promise<AuthMeResponse> {
  const data = await workflowRequest('/api/auth/me', accessToken);
  return {
    subject: typeof data.subject === 'string' ? data.subject : '',
    isAdmin: data.isAdmin === true,
  };
}
