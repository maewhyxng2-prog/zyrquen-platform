export type WorkflowTemplate = 'inspect_project' | 'parallel_project_scan' | 'conditional_project_scan' | 'agent_task' | 'repair_project' | 'create_workspace_file' | 'search_project' | 'patch_workspace_file' | 'scaffold_workspace_files' | 'validate_project' | 'build_static_site' | 'rollback_workspace_file' | 'delete_workspace_file' | 'restore_workspace_file' | 'rename_workspace_file' | 'replace_in_project' | 'copy_workspace_file' | 'move_workspace_file' | 'create_files_batch' | 'delete_files_batch' | 'snapshot_project' | 'verify_project_snapshot' | 'clone_project' | 'patch_files_batch' | 'export_project_bundle' | 'import_project_bundle' | 'archive_project' | 'restore_project' | 'update_project_metadata' | 'project_analytics' | 'verify_project_integrity' | 'diff_project_bundle' | 'restore_project_bundle' | 'append_file_content' | 'prepend_file_content' | 'insert_file_lines' | 'replace_file_lines' | 'delete_file_lines' | 'duplicate_file' | 'update_files_batch' | 'rename_files_batch' | 'execute_action_plan' | 'copy_files_batch' | 'append_files_batch' | 'prepend_files_batch' | 'move_files_batch' | 'copy_files_to_project' | 'replace_text_batch';
export type StepKind = 'tool' | 'approval';
export type StepState = 'pending' | 'running' | 'succeeded' | 'failed' | 'waiting_approval' | 'skipped';
export type RunState = 'queued' | 'running' | 'waiting_approval' | 'succeeded' | 'failed' | 'cancelled';

export interface StepCondition {
  stepKey: string;
  path: string;
  operator: 'equals' | 'not_equals' | 'truthy' | 'falsy' |
    'gt' | 'gte' | 'lt' | 'lte' | 'contains';
  value?: unknown;
}

export interface PlannedStep {
  key: string;
  title: string;
  kind: StepKind;
  toolName: string | null;
  input: Record<string, unknown>;
  dependsOn: string[];
  condition?: StepCondition | null;
}

export interface StepSnapshot {
  key: string;
  state: StepState;
  dependsOn: string[];
  output?: unknown;
  condition?: StepCondition | null;
}

export type ToolPermission = 'read' | 'write';
export type ToolIdempotencyClass = 'safe_replay' | 'ledger_required';

export interface ToolContract {
  readOnly: boolean;
  permission: ToolPermission;
  timeoutMs: number;
  idempotencyClass: ToolIdempotencyClass;
  approvalRequired: boolean;
}

export const TOOL_REGISTRY: Record<string, ToolContract> = {
  'workspace.list_files': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.analyze_files': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.write_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.read_file': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.search_files': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.patch_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.write_files': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.validate_files': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.repair_files': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.rollback_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.delete_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.restore_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.rename_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_replace': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.replace_in_project': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.copy_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.move_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_create_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.create_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_delete_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.delete_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.snapshot_project': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.verify_snapshot': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.preview_clone_project': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.clone_project': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_patch_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.patch_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.export_bundle': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.preview_import_bundle': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.import_bundle': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_project_status': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.set_project_status': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_update_project_metadata': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.update_project_metadata': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.project_analytics': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.verify_project_integrity': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.diff_project_bundle': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.preview_restore_bundle': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.restore_bundle': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_append_file': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.append_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_prepend_file': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.prepend_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_insert_lines': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.insert_lines': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_replace_lines': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.replace_lines': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_delete_lines': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.delete_lines': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_duplicate_file': { readOnly: true, permission: 'read', timeoutMs: 15000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.duplicate_file': { readOnly: false, permission: 'write', timeoutMs: 30000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_update_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.update_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_rename_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.rename_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_copy_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.copy_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_append_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.append_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_prepend_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.prepend_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_move_files_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.move_files_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_copy_files_to_project': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.copy_files_to_project': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
  'workspace.preview_replace_text_batch': { readOnly: true, permission: 'read', timeoutMs: 30000, idempotencyClass: 'safe_replay', approvalRequired: false },
  'workspace.replace_text_batch': { readOnly: false, permission: 'write', timeoutMs: 60000, idempotencyClass: 'ledger_required', approvalRequired: true },
};

export function getToolContract(toolName: string): ToolContract | null {
  return TOOL_REGISTRY[toolName] ?? null;
}

export function validateToolRegistry(
  registry: Record<string, ToolContract> = TOOL_REGISTRY,
): string[] {
  const errors: string[] = [];
  for (const [name, contract] of Object.entries(registry)) {
    if (!/^workspace\.[a-z_]+$/.test(name)) errors.push(name + ':INVALID_TOOL_NAME');
    if (/(terminal|shell|command|exec)/.test(name)) errors.push(name + ':FORBIDDEN_TOOL_CLASS');
    if (contract.permission !== (contract.readOnly ? 'read' : 'write')) {
      errors.push(name + ':PERMISSION_MISMATCH');
    }
    if (!Number.isInteger(contract.timeoutMs) || contract.timeoutMs < 1000 ||
        contract.timeoutMs > 120000) {
      errors.push(name + ':TIMEOUT_INVALID');
    }
    if (contract.idempotencyClass !== (contract.readOnly ? 'safe_replay' : 'ledger_required')) {
      errors.push(name + ':IDEMPOTENCY_MISMATCH');
    }
    if (contract.approvalRequired !== !contract.readOnly) {
      errors.push(name + ':APPROVAL_MISMATCH');
    }
    if (name.startsWith('workspace.preview_') && !contract.readOnly) {
      errors.push(name + ':PREVIEW_MUST_BE_READ_ONLY');
    }
  }
  return errors.sort();
}

export function workflowRunLockKeys(runId: string): [string, string] {
  return ['zyrquen:workflow-run', runId];
}

export function projectWriteLockKeys(subject: string, projectId: string): [string, string] {
  return ['zyrquen:project-write', subject + ':' + projectId];
}

export async function withToolTimeout<T>(
  operation: Promise<T>, timeoutMs: number, toolName: string,
): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      operation,
      new Promise<never>((_resolve, reject) => {
        timer = setTimeout(
          () => reject(new Error('TOOL_TIMEOUT:' + toolName)), timeoutMs);
        (timer as unknown as { unref?: () => void }).unref?.();
      }),
    ]);
  } finally {
    if (timer) clearTimeout(timer);
  }
}

const toolRegistryErrors = validateToolRegistry();
if (toolRegistryErrors.length) {
  throw new Error('TOOL_REGISTRY_INVALID:' + toolRegistryErrors.join(','));
}


function escapeHtml(value: string): string {
  return value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

export interface ApprovalGateStep {
  key: string;
  kind: string;
  state?: string;
  approvedBy?: string | null;
  dependsOn?: string[];
}

export function approvalDependencyKeys(
  steps: ApprovalGateStep[], stepKey: string,
): Set<string> {
  const byKey = new Map(steps.map((step) => [step.key, step]));
  const start = byKey.get(stepKey);
  const seen = new Set<string>();
  const stack = [...(start?.dependsOn ?? [])];
  while (stack.length > 0) {
    const key = stack.pop() as string;
    if (seen.has(key)) continue;
    seen.add(key);
    const dependency = byKey.get(key);
    if (dependency) stack.push(...(dependency.dependsOn ?? []));
  }
  return seen;
}

export function hasApprovalDependency(
  steps: ApprovalGateStep[], stepKey: string,
): boolean {
  const byKey = new Map(steps.map((step) => [step.key, step]));
  return [...approvalDependencyKeys(steps, stepKey)]
    .some((key) => byKey.get(key)?.kind === 'approval');
}

export function hasApprovedApprovalDependency(
  steps: ApprovalGateStep[], stepKey: string,
): boolean {
  const byKey = new Map(steps.map((step) => [step.key, step]));
  return [...approvalDependencyKeys(steps, stepKey)].some((key) => {
    const dependency = byKey.get(key);
    return dependency?.kind === 'approval' &&
      dependency.state === 'succeeded' &&
      typeof dependency.approvedBy === 'string' &&
      dependency.approvedBy.length > 0;
  });
}

export function validatePlannedApprovalCoverage(
  steps: PlannedStep[],
): string[] {
  const errors: string[] = [];
  for (const step of steps) {
    if (step.kind !== 'tool') continue;
    const contract = step.toolName
      ? TOOL_REGISTRY[step.toolName] : undefined;
    if (!contract) {
      errors.push(step.key + ':TOOL_NOT_REGISTERED');
      continue;
    }
    if (contract.approvalRequired &&
        !hasApprovalDependency(steps, step.key)) {
      errors.push(step.key + ':APPROVAL_COVERAGE_MISSING');
    }
  }
  return errors;
}

export function planWorkflow(
  template: string,
  input: Record<string, unknown> = {},
): PlannedStep[] {
  if (template === 'agent_task') {
    const agentTemplates = Array.isArray(input.agentTemplates)
      ? input.agentTemplates.filter(
          (t): t is string => typeof t === 'string' && t !== 'agent_task')
      : [];
    if (agentTemplates.length > 0) {
      const all: PlannedStep[] = [];
      let prevTerminal: string[] = [];
      const agentStepInputs = Array.isArray(input.agentStepInputs)
        ? input.agentStepInputs : [];
      const scopedKeys = ['name', 'content', 'sourceName', 'newName',
        'newFileId', 'fileId', 'find', 'replace', 'search', 'query',
        'targetProjectId', 'folder'];
      agentTemplates.forEach((tpl, idx) => {
        const rawStepInput = agentStepInputs[idx];
        const stepInput = rawStepInput && typeof rawStepInput === 'object' &&
          !Array.isArray(rawStepInput)
          ? rawStepInput as Record<string, unknown> : null;
        const subInput: Record<string, unknown> = {
          ...input, ...(stepInput ?? {}) };
        if (stepInput) {
          for (const key of scopedKeys) {
            if (!(key in stepInput)) delete subInput[key];
          }
        }
        delete subInput.agentStepInputs;
      const agentTemplate = typeof subInput.agentTemplate === 'string'
        ? subInput.agentTemplate : '';
      if (!['insert_file_lines', 'replace_file_lines',
        'delete_file_lines'].includes(agentTemplate)) {
        delete subInput.atLine;
        delete subInput.startLine;
        delete subInput.endLine;
      }
      if (!['create_files_batch', 'scaffold_workspace_files',
        'update_files_batch', 'rename_files_batch', 'copy_files_batch',
        'append_files_batch', 'prepend_files_batch', 'move_files_batch',
        'copy_files_to_project', 'delete_files_batch',
        'patch_files_batch'].includes(agentTemplate)) {
        delete subInput.files;
        delete subInput.fileIds;
        delete subInput.patches;
      }
        delete subInput.agentMissing;
        delete subInput.agentPlan;
        const sub = planWorkflow(tpl, subInput);
        const prefix = 's' + (idx + 1) + '_';
        const depended = new Set(sub.flatMap((s) => s.dependsOn));
        const mapped = sub.map((s) => ({
          ...s,
          key: prefix + s.key,
          title: '[' + tpl + '] ' + s.title,
          dependsOn: s.dependsOn.length > 0
            ? s.dependsOn.map((d) => prefix + d)
            : [...prevTerminal],
          condition: s.condition
            ? { ...s.condition, stepKey: prefix + s.condition.stepKey }
            : s.condition,
        }));
        prevTerminal = mapped
          .filter((s, i) => !depended.has(sub[i].key))
          .map((s) => s.key);
        all.push(...mapped);
      });
      return all;
    }
    const goalText = typeof input.goalText === 'string' ? input.goalText : '';
    const intents = detectAgentIntents(goalText, input);
    const query = typeof input.query === 'string' ? input.query : '';
    const steps: PlannedStep[] = [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'analyze_files', title: 'Analyze workspace files', kind: 'tool',
        toolName: 'workspace.analyze_files', input: {}, dependsOn: ['list_files'],
        condition: { stepKey: 'list_files', path: 'fileCount',
          operator: 'gt', value: 0 } },
      { key: 'validate_before', title: 'Validate project before agent actions',
        kind: 'tool', toolName: 'workspace.validate_files', input: {},
        dependsOn: ['list_files'] },
    ];
    const hasSearch = intents.search && Boolean(query);
    if (hasSearch) {
      steps.push({ key: 'search_files', title: 'Search workspace files',
        kind: 'tool', toolName: 'workspace.search_files', input: { query },
        dependsOn: ['list_files'] });
    }
    if (intents.write) {
      const files = agentWriteFiles(input);
      if (!files) throw new Error('AGENT_CREATE_INPUT_MISSING');
      steps.push({
        key: 'approval',
        title: 'Approve writing ' + files.map((f) => f.name).join(', '),
        kind: 'approval', toolName: null,
        input: { action: 'write_files', files: files.map((f) => f.name) },
        dependsOn: ['validate_before', ...(hasSearch ? ['search_files'] : [])],
      });
      steps.push({ key: 'write_files', title: 'Write agent files', kind: 'tool',
        toolName: 'workspace.write_files', input: { files },
        dependsOn: ['approval'] });
      steps.push({ key: 'validate_after',
        title: 'Validate project after agent write', kind: 'tool',
        toolName: 'workspace.validate_files', input: {},
        dependsOn: ['write_files'] });
    }
    return steps;
  }
  if (template === 'repair_project') {
    const hasIssues = {
      stepKey: 'validate_before', path: 'issueCount',
      operator: 'gt' as const, value: 0,
    };
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'validate_before', title: 'Validate project before repair',
        kind: 'tool', toolName: 'workspace.validate_files', input: {},
        dependsOn: ['list_files'] },
      { key: 'approval', title: 'Approve repairing project issues',
        kind: 'approval', toolName: null,
        input: { action: 'repair_files' },
        dependsOn: ['validate_before'], condition: hasIssues },
      { key: 'repair_files', title: 'Repair project issues', kind: 'tool',
        toolName: 'workspace.repair_files', input: {},
        dependsOn: ['approval'], condition: hasIssues },
      { key: 'validate_after', title: 'Validate project after repair',
        kind: 'tool', toolName: 'workspace.validate_files', input: {},
        dependsOn: ['repair_files'], condition: hasIssues },
    ];
  }
  if (template === 'conditional_project_scan') {
    const query = typeof input.query === 'string' && input.query ? input.query : 'base';
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'analyze_files', title: 'Analyze workspace files', kind: 'tool',
        toolName: 'workspace.analyze_files', input: {}, dependsOn: ['list_files'],
        condition: { stepKey: 'list_files', path: 'fileCount',
          operator: 'gt', value: 0 } },
      { key: 'search_files', title: 'Search workspace files', kind: 'tool',
        toolName: 'workspace.search_files', input: { query },
        dependsOn: ['list_files'],
        condition: { stepKey: 'list_files', path: 'fileCount',
          operator: 'equals', value: 0 } },
    ];
  }
  if (template === 'parallel_project_scan') {
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'search_files', title: 'Search workspace files', kind: 'tool',
        toolName: 'workspace.search_files',
        input: { query: typeof input.query === 'string' ? input.query : '' },
        dependsOn: [] },
      { key: 'analyze_files', title: 'Analyze workspace files', kind: 'tool',
        toolName: 'workspace.analyze_files', input: {},
        dependsOn: ['list_files', 'search_files'] },
    ];
  }
  if (template === 'inspect_project') {
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'analyze_files', title: 'Analyze workspace files', kind: 'tool',
        toolName: 'workspace.analyze_files', input: {}, dependsOn: ['list_files'] },
    ];
  }
  if (template === 'create_workspace_file') {
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file write', kind: 'approval',
        toolName: null, input: { fileName: input.name ?? null }, dependsOn: ['list_files'] },
      { key: 'write_file', title: 'Write workspace file', kind: 'tool',
        toolName: 'workspace.write_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'search_project') {
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'search_files', title: 'Search workspace files', kind: 'tool',
        toolName: 'workspace.search_files', input, dependsOn: ['list_files'] },
    ];
  }
  if (template === 'patch_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file patch', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: ['read_file'] },
      { key: 'patch_file', title: 'Patch workspace file', kind: 'tool',
        toolName: 'workspace.patch_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'scaffold_workspace_files') {
    const files = Array.isArray(input.files) ? input.files : [];
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file scaffold', kind: 'approval',
        toolName: null,
        input: { fileNames: files.map((f) => (f && typeof f === 'object' ? f.name ?? null : null)) },
        dependsOn: ['list_files'] },
      { key: 'write_files', title: 'Write workspace files', kind: 'tool',
        toolName: 'workspace.write_files', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'validate_project') {
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'validate_files', title: 'Validate workspace files', kind: 'tool',
        toolName: 'workspace.validate_files', input: {}, dependsOn: ['list_files'] },
    ];
  }
  if (template === 'build_static_site') {
    const title = typeof input.title === 'string' && input.title.trim()
      ? input.title.trim().slice(0, 120) : 'ZYRQUEN Site';
    const heading = typeof input.heading === 'string' && input.heading.trim()
      ? input.heading.trim().slice(0, 200) : title;
    const body = typeof input.body === 'string' && input.body.trim()
      ? input.body.trim().slice(0, 2000) : 'Built with ZYRQUEN.';
    const prefix = typeof input.filePrefix === 'string' &&
      /^[A-Za-z0-9._:-]{1,64}$/.test(input.filePrefix) ? input.filePrefix : 'site';
    const files = [
      { fileId: prefix + '-index', name: 'index.html', content: [
          '<!doctype html>',
          '<html lang="th">',
          '<head>',
          '<meta charset="utf-8">',
          '<meta name="viewport" content="width=device-width, initial-scale=1">',
          '<title>' + escapeHtml(title) + '</title>',
          '<link rel="stylesheet" href="style.css">',
          '</head>',
          '<body>',
          '<main>',
          '<h1>' + escapeHtml(heading) + '</h1>',
          '<p>' + escapeHtml(body) + '</p>',
          '</main>',
          '</body>',
          '</html>',
          '',
        ].join('\n') },
      { fileId: prefix + '-style', name: 'style.css', content: [
          'body{font-family:system-ui,sans-serif;margin:0;background:#0b1020;color:#f5f7ff}',
          'main{max-width:720px;margin:0 auto;padding:48px 20px}',
          'h1{font-size:40px;line-height:1.15}',
          'p{font-size:18px;line-height:1.6;color:#c7cede}',
          '',
        ].join('\n') },
      { fileId: prefix + '-readme', name: 'README.md',
        content: '# ' + title.replace(/\n/g, ' ') + '\n\n' + body + '\n' },
    ];
    return [
      { key: 'list_files', title: 'List workspace files', kind: 'tool',
        toolName: 'workspace.list_files', input: {}, dependsOn: [] },
      { key: 'approval', title: 'Approve static site build', kind: 'approval',
        toolName: null, input: { fileNames: files.map((f) => f.name) }, dependsOn: ['list_files'] },
      { key: 'write_files', title: 'Write static site files', kind: 'tool',
        toolName: 'workspace.write_files', input: { files }, dependsOn: ['approval'] },
      { key: 'validate_files', title: 'Validate static site files', kind: 'tool',
        toolName: 'workspace.validate_files', input: {}, dependsOn: ['write_files'] },
    ];
  }
  if (template === 'rollback_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file rollback', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: ['read_file'] },
      { key: 'rollback_file', title: 'Rollback workspace file', kind: 'tool',
        toolName: 'workspace.rollback_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'delete_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file delete', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: ['read_file'] },
      { key: 'delete_file', title: 'Delete workspace file', kind: 'tool',
        toolName: 'workspace.delete_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'restore_workspace_file') {
    return [
      { key: 'approval', title: 'Approve workspace file restore', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'restore_file', title: 'Restore workspace file', kind: 'tool',
        toolName: 'workspace.restore_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'rename_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file rename', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null, newName: input.newName ?? null },
        dependsOn: ['read_file'] },
      { key: 'rename_file', title: 'Rename workspace file', kind: 'tool',
        toolName: 'workspace.rename_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'replace_in_project') {
    return [
      { key: 'preview_replace', title: 'Preview project replace', kind: 'tool',
        toolName: 'workspace.preview_replace', input, dependsOn: [] },
      { key: 'approval', title: 'Approve project replace', kind: 'approval',
        toolName: null,
        input: { find: input.find ?? null, replace: input.replace ?? null,
          fileIds: input.fileIds ?? null,
          expectedTotalMatches: input.expectedTotalMatches ?? null },
        dependsOn: ['preview_replace'] },
      { key: 'replace_in_project', title: 'Replace in project', kind: 'tool',
        toolName: 'workspace.replace_in_project', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'copy_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file copy', kind: 'approval',
        toolName: null,
        input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null, newFileId: input.newFileId ?? null,
          newName: input.newName ?? null, targetProjectId: input.targetProjectId ?? null },
        dependsOn: ['read_file'] },
      { key: 'copy_file', title: 'Copy workspace file', kind: 'tool',
        toolName: 'workspace.copy_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'move_workspace_file') {
    return [
      { key: 'read_file', title: 'Read workspace file', kind: 'tool',
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file move', kind: 'approval',
        toolName: null,
        input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null,
          targetProjectId: input.targetProjectId ?? null, newName: input.newName ?? null },
        dependsOn: ['read_file'] },
      { key: 'move_file', title: 'Move workspace file', kind: 'tool',
        toolName: 'workspace.move_file', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'create_files_batch') {
    return [
      { key: 'preview_create_batch', title: 'Preview batch file create', kind: 'tool',
        toolName: 'workspace.preview_create_batch', input, dependsOn: [] },
      { key: 'approval', title: 'Approve batch file create', kind: 'approval',
        toolName: null, input: { files: input.files ?? null },
        dependsOn: ['preview_create_batch'] },
      { key: 'create_files_batch', title: 'Create files batch', kind: 'tool',
        toolName: 'workspace.create_files_batch', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'delete_files_batch') {
    return [
      { key: 'preview_delete_batch', title: 'Preview batch file delete', kind: 'tool',
        toolName: 'workspace.preview_delete_batch', input, dependsOn: [] },
      { key: 'approval', title: 'Approve batch file delete', kind: 'approval',
        toolName: null, input: { fileIds: input.fileIds ?? null },
        dependsOn: ['preview_delete_batch'] },
      { key: 'delete_files_batch', title: 'Delete files batch', kind: 'tool',
        toolName: 'workspace.delete_files_batch', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'snapshot_project') {
    return [
      { key: 'snapshot_project', title: 'Snapshot project', kind: 'tool',
        toolName: 'workspace.snapshot_project', input, dependsOn: [] },
    ];
  }
  if (template === 'verify_project_snapshot') {
    return [
      { key: 'verify_snapshot', title: 'Verify project snapshot', kind: 'tool',
        toolName: 'workspace.verify_snapshot', input, dependsOn: [] },
    ];
  }
  if (template === 'clone_project') {
    return [
      { key: 'preview_clone_project', title: 'Preview project clone', kind: 'tool',
        toolName: 'workspace.preview_clone_project', input, dependsOn: [] },
      { key: 'approval', title: 'Approve project clone', kind: 'approval',
        toolName: null,
        input: { targetProjectId: input.targetProjectId ?? null,
          targetName: input.targetName ?? null, fileIdPrefix: input.fileIdPrefix ?? null },
        dependsOn: ['preview_clone_project'] },
      { key: 'clone_project', title: 'Clone project', kind: 'tool',
        toolName: 'workspace.clone_project', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'patch_files_batch') {
    return [
      { key: 'preview_patch_batch', title: 'Preview batch file patch', kind: 'tool',
        toolName: 'workspace.preview_patch_batch', input, dependsOn: [] },
      { key: 'approval', title: 'Approve batch file patch', kind: 'approval',
        toolName: null, input: { patches: input.patches ?? null },
        dependsOn: ['preview_patch_batch'] },
      { key: 'patch_files_batch', title: 'Patch files batch', kind: 'tool',
        toolName: 'workspace.patch_files_batch', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'export_project_bundle') {
    return [
      { key: 'export_bundle', title: 'Export project bundle', kind: 'tool',
        toolName: 'workspace.export_bundle', input, dependsOn: [] },
    ];
  }
  if (template === 'import_project_bundle') {
    return [
      { key: 'preview_import_bundle', title: 'Preview bundle import', kind: 'tool',
        toolName: 'workspace.preview_import_bundle', input, dependsOn: [] },
      { key: 'approval', title: 'Approve bundle import', kind: 'approval',
        toolName: null, input: { fileIdPrefix: input.fileIdPrefix ?? null },
        dependsOn: ['preview_import_bundle'] },
      { key: 'import_bundle', title: 'Import project bundle', kind: 'tool',
        toolName: 'workspace.import_bundle', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'archive_project' || template === 'restore_project') {
    const targetStatus = template === 'archive_project' ? 'archived' : 'active';
    return [
      { key: 'preview_project_status', title: 'Preview project status change', kind: 'tool',
        toolName: 'workspace.preview_project_status', input: { targetStatus }, dependsOn: [] },
      { key: 'approval', title: 'Approve project status change', kind: 'approval',
        toolName: null, input: { targetStatus }, dependsOn: ['preview_project_status'] },
      { key: 'set_project_status', title: 'Set project status', kind: 'tool',
        toolName: 'workspace.set_project_status', input: { targetStatus },
        dependsOn: ['approval'] },
    ];
  }
  if (template === 'update_project_metadata') {
    return [
      { key: 'preview_update_project_metadata', title: 'Preview project metadata', kind: 'tool',
        toolName: 'workspace.preview_update_project_metadata', input, dependsOn: [] },
      { key: 'approval', title: 'Approve project metadata', kind: 'approval',
        toolName: null,
        input: { name: input.name ?? null, description: input.description ?? null,
          category: input.category ?? null },
        dependsOn: ['preview_update_project_metadata'] },
      { key: 'update_project_metadata', title: 'Update project metadata', kind: 'tool',
        toolName: 'workspace.update_project_metadata', input, dependsOn: ['approval'] },
    ];
  }
  if (template === 'project_analytics') {
    return [
      { key: 'project_analytics', title: 'Project analytics', kind: 'tool',
        toolName: 'workspace.project_analytics', input, dependsOn: [] },
    ];
  }
  if (template === 'verify_project_integrity') {
    return [
      { key: 'verify_project_integrity', title: 'Verify project integrity', kind: 'tool',
        toolName: 'workspace.verify_project_integrity', input, dependsOn: [] },
    ];
  }
  if (template === 'diff_project_bundle') {
    return [
      { key: 'diff_project_bundle', title: 'Diff project bundle', kind: 'tool',
        toolName: 'workspace.diff_project_bundle', input, dependsOn: [] },
    ];
  }
  if (template === 'restore_project_bundle') {
    return [
      { key: 'preview_restore_bundle', title: 'Preview bundle restore', kind: 'tool',
        toolName: 'workspace.preview_restore_bundle', input, dependsOn: [] },
      { key: 'approval', title: 'Approve bundle restore', kind: 'approval',
        toolName: null,
        input: { expectedCurrentSnapshotSha256: input.expectedCurrentSnapshotSha256 ?? null },
        dependsOn: ['preview_restore_bundle'] },
      { key: 'restore_bundle', title: 'Restore project bundle', kind: 'tool',
        toolName: 'workspace.restore_bundle', input, dependsOn: ['approval'] },
    ];
  }
  const editPlan = (previewKey: string, previewTool: string, writeKey: string,
      writeTool: string, operation: string) => [
    { key: previewKey, title: 'Preview ' + operation, kind: 'tool' as const,
      toolName: previewTool, input, dependsOn: [] as string[] },
    { key: 'approval', title: 'Approve ' + operation, kind: 'approval' as const,
      toolName: null, input: { fileId: input.fileId ?? null, sourceName: input.sourceName ?? null, operation },
      dependsOn: [previewKey] },
    { key: writeKey, title: operation, kind: 'tool' as const,
      toolName: writeTool, input, dependsOn: ['approval'] },
  ];
  if (template === 'append_file_content') {
    return editPlan('preview_append_file', 'workspace.preview_append_file',
      'append_file', 'workspace.append_file', 'append_file');
  }
  if (template === 'prepend_file_content') {
    return editPlan('preview_prepend_file', 'workspace.preview_prepend_file',
      'prepend_file', 'workspace.prepend_file', 'prepend_file');
  }
  if (template === 'insert_file_lines') {
    return editPlan('preview_insert_lines', 'workspace.preview_insert_lines',
      'insert_lines', 'workspace.insert_lines', 'insert_lines');
  }
  if (template === 'replace_file_lines') {
    return editPlan('preview_replace_lines', 'workspace.preview_replace_lines',
      'replace_lines', 'workspace.replace_lines', 'replace_lines');
  }
  if (template === 'delete_file_lines') {
    return editPlan('preview_delete_lines', 'workspace.preview_delete_lines',
      'delete_lines', 'workspace.delete_lines', 'delete_lines');
  }
  if (template === 'duplicate_file') {
    return editPlan('preview_duplicate_file', 'workspace.preview_duplicate_file',
      'duplicate_file', 'workspace.duplicate_file', 'duplicate_file');
  }
  if (template === 'update_files_batch') {
    return editPlan('preview_update_files_batch', 'workspace.preview_update_files_batch',
      'update_files_batch', 'workspace.update_files_batch', 'update_files_batch');
  }
  if (template === 'rename_files_batch') {
    return editPlan('preview_rename_files_batch', 'workspace.preview_rename_files_batch',
      'rename_files_batch', 'workspace.rename_files_batch', 'rename_files_batch');
  }
  if (template === 'copy_files_batch') {
    return editPlan('preview_copy_files_batch', 'workspace.preview_copy_files_batch',
      'copy_files_batch', 'workspace.copy_files_batch', 'copy_files_batch');
  }
  if (template === 'append_files_batch') {
    return editPlan('preview_append_files_batch', 'workspace.preview_append_files_batch',
      'append_files_batch', 'workspace.append_files_batch', 'append_files_batch');
  }
  if (template === 'prepend_files_batch') {
    return editPlan('preview_prepend_files_batch', 'workspace.preview_prepend_files_batch',
      'prepend_files_batch', 'workspace.prepend_files_batch', 'prepend_files_batch');
  }
  if (template === 'move_files_batch') {
    return editPlan('preview_move_files_batch', 'workspace.preview_move_files_batch',
      'move_files_batch', 'workspace.move_files_batch', 'move_files_batch');
  }
  if (template === 'copy_files_to_project') {
    return editPlan('preview_copy_files_to_project', 'workspace.preview_copy_files_to_project',
      'copy_files_to_project', 'workspace.copy_files_to_project', 'copy_files_to_project');
  }
  if (template === 'replace_text_batch') {
    return editPlan('preview_replace_text_batch', 'workspace.preview_replace_text_batch',
      'replace_text_batch', 'workspace.replace_text_batch', 'replace_text_batch');
  }
  if (template === 'execute_action_plan') {
    const ACTION_PLAN_OPERATIONS: Record<string, { previewTool: string; writeTool: string }> = {
      append_file: { previewTool: 'workspace.preview_append_file',
        writeTool: 'workspace.append_file' },
      prepend_file: { previewTool: 'workspace.preview_prepend_file',
        writeTool: 'workspace.prepend_file' },
      insert_lines: { previewTool: 'workspace.preview_insert_lines',
        writeTool: 'workspace.insert_lines' },
      replace_lines: { previewTool: 'workspace.preview_replace_lines',
        writeTool: 'workspace.replace_lines' },
      delete_lines: { previewTool: 'workspace.preview_delete_lines',
        writeTool: 'workspace.delete_lines' },
      duplicate_file: { previewTool: 'workspace.preview_duplicate_file',
        writeTool: 'workspace.duplicate_file' },
      update_files_batch: { previewTool: 'workspace.preview_update_files_batch',
        writeTool: 'workspace.update_files_batch' },
      rename_files_batch: { previewTool: 'workspace.preview_rename_files_batch',
        writeTool: 'workspace.rename_files_batch' },
      copy_files_batch: { previewTool: 'workspace.preview_copy_files_batch',
        writeTool: 'workspace.copy_files_batch' },
      append_files_batch: { previewTool: 'workspace.preview_append_files_batch',
        writeTool: 'workspace.append_files_batch' },
      prepend_files_batch: { previewTool: 'workspace.preview_prepend_files_batch',
        writeTool: 'workspace.prepend_files_batch' },
      move_files_batch: { previewTool: 'workspace.preview_move_files_batch',
        writeTool: 'workspace.move_files_batch' },
      copy_files_to_project: { previewTool: 'workspace.preview_copy_files_to_project',
        writeTool: 'workspace.copy_files_to_project' },
      replace_text_batch: { previewTool: 'workspace.preview_replace_text_batch',
        writeTool: 'workspace.replace_text_batch' },
    };
    const actionsRaw: unknown = input.actions;
    if (!Array.isArray(actionsRaw) || actionsRaw.length === 0 || actionsRaw.length > 20) {
      throw new Error('INVALID_ACTION_PLAN');
    }
    const actions = actionsRaw.map((raw: unknown) => {
      if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
        throw new Error('INVALID_ACTION_PLAN');
      }
      const action = raw as Record<string, unknown>;
      const operation: unknown = action.operation;
      const actionInput: unknown = action.input;
      if (typeof operation !== 'string' || !(operation in ACTION_PLAN_OPERATIONS) ||
          !actionInput || typeof actionInput !== 'object' || Array.isArray(actionInput)) {
        throw new Error('INVALID_ACTION_PLAN');
      }
      return { operation, input: actionInput as Record<string, unknown> };
    });
    const steps: Array<{ key: string; title: string; kind: 'tool' | 'approval';
      toolName: string | null; input: Record<string, unknown>; dependsOn: string[] }> = [];
    actions.forEach((action, index) => {
      steps.push({ key: 'preview_' + (index + 1),
        title: 'Preview ' + action.operation, kind: 'tool',
        toolName: ACTION_PLAN_OPERATIONS[action.operation].previewTool,
        input: action.input, dependsOn: [] });
    });
    steps.push({ key: 'approval', title: 'Approve action plan', kind: 'approval',
      toolName: null,
      input: { operations: actions.map((action) => action.operation),
        actionCount: actions.length },
      dependsOn: actions.map((_, index) => 'preview_' + (index + 1)) });
    actions.forEach((action, index) => {
      steps.push({ key: 'apply_' + (index + 1),
        title: action.operation, kind: 'tool',
        toolName: ACTION_PLAN_OPERATIONS[action.operation].writeTool,
        input: action.input,
        dependsOn: [index === 0 ? 'approval' : 'apply_' + index] });
    });
    return steps;
  }
  throw new Error('UNSUPPORTED_WORKFLOW_TEMPLATE');
}

export interface GoalRoute {
  template: WorkflowTemplate | null;
  reason: string;
  input: Record<string, unknown>;
}

export function routeGoal(
  goal: string,
  input: Record<string, unknown> = {},
): GoalRoute {
  const text = goal.trim();
  if (/ความสมบูรณ์|integrity|checksum/i.test(text)) {
    return { template: 'verify_project_integrity', reason: 'GOAL_VERIFY_INTEGRITY', input };
  }
  if (/snapshot|สำรอง|backup/i.test(text)) {
    return { template: 'snapshot_project', reason: 'GOAL_SNAPSHOT_PROJECT', input };
  }
  if (/export|ส่งออก|bundle/i.test(text)) {
    return { template: 'export_project_bundle', reason: 'GOAL_EXPORT_BUNDLE', input };
  }
  if (/archive|เก็บถาวร/i.test(text)) {
    return { template: 'archive_project', reason: 'GOAL_ARCHIVE_PROJECT', input };
  }
  if (/สถิติ|analytics|metrics|ตัวชี้วัด/i.test(text)) {
    return { template: 'project_analytics', reason: 'GOAL_PROJECT_ANALYTICS', input };
  }
  if (/โคลน|clone|สำเนาโครงการ/i.test(text)) {
    if (typeof input.targetProjectId !== 'string' || !input.targetProjectId) {
      return { template: null, reason: 'CLONE_TARGET_MISSING', input };
    }
    return { template: 'clone_project', reason: 'GOAL_CLONE_PROJECT', input };
  }
  if (/เว็บไซต์|เว็บ|website|landing|static site/i.test(text)) {
    return { template: 'build_static_site', reason: 'GOAL_BUILD_SITE', input };
  }
  if (/เติมท้าย|append/i.test(text)) {
    if (typeof input.fileId !== 'string' || !input.fileId ||
        typeof input.content !== 'string' || !input.content) {
      return { template: null, reason: 'APPEND_INPUT_MISSING', input };
    }
    return { template: 'append_file_content', reason: 'GOAL_APPEND_FILE', input };
  }
  if (/แทนที่|replace/i.test(text)) {
    if (typeof input.search !== 'string' || !input.search ||
        typeof input.replace !== 'string') {
      return { template: null, reason: 'REPLACE_INPUT_MISSING', input };
    }
    return { template: 'replace_text_batch', reason: 'GOAL_REPLACE_TEXT', input };
  }
  if (/สร้างไฟล์|create file/i.test(text)) {
    if (typeof input.name !== 'string' || !input.name) {
      return { template: null, reason: 'CREATE_FILE_INPUT_MISSING', input };
    }
    return { template: 'create_workspace_file', reason: 'GOAL_CREATE_FILE', input };
  }
  if (/แก้ปัญหา|ซ่อม|repair|fix issues/i.test(text)) {
    return { template: 'repair_project', reason: 'GOAL_REPAIR_PROJECT', input };
  }
  if (/ตรวจ|เช็ก|เช็ค|validate|validation|check project/i.test(text)) {
    return { template: 'validate_project', reason: 'GOAL_VALIDATE_PROJECT', input };
  }
  if (/ค้น|search|find/i.test(text)) {
    if (typeof input.query !== 'string' || !input.query) {
      return { template: null, reason: 'SEARCH_QUERY_MISSING', input };
    }
    return { template: 'search_project', reason: 'GOAL_SEARCH_PROJECT', input };
  }
  return { template: 'inspect_project', reason: 'GOAL_INSPECT_DEFAULT', input };
}

function detectAgentIntents(
  text: string,
  input: Record<string, unknown>,
) {
  const create = /สร้างไฟล์|เขียนไฟล์|create file|write file/i.test(text);
  const search = /ค้นหา|ค้น|search|find/i.test(text);
  const validate = /ตรวจ|เช็ก|เช็ค|validate|validation|check/i.test(text);
  const hasFiles = Array.isArray(input.files) && input.files.length > 0;
  const hasSingle = typeof input.name === 'string' && Boolean(input.name) &&
    typeof input.content === 'string' && Boolean(input.content);
  const write = create || hasFiles || hasSingle;
  const count = [write, search, validate].filter(Boolean).length;
  const agent = input.mode === 'agent' || count >= 2;
  return { create, search, validate, write, count, agent };
}

function agentWriteFiles(
  input: Record<string, unknown>,
): { fileId: string; name: string; content: string }[] | null {
  if (Array.isArray(input.files) && input.files.length > 0) {
    const files = [];
    for (const item of input.files) {
      if (!item || typeof item !== 'object') return null;
      const file = item as Record<string, unknown>;
      if (typeof file.fileId !== 'string' || !file.fileId ||
          typeof file.name !== 'string' || !file.name ||
          typeof file.content !== 'string') return null;
      files.push({ fileId: file.fileId, name: file.name, content: file.content });
    }
    return files;
  }
  if (typeof input.name === 'string' && input.name &&
      typeof input.content === 'string' && input.content) {
    const slug = input.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'file';
    const fileId = typeof input.fileId === 'string' && input.fileId
      ? input.fileId : `agent-${slug}`;
    return [{ fileId, name: input.name, content: input.content }];
  }
  return null;
}

export function extractAgentInput(
  goal: string,
  input: Record<string, unknown> = {},
): Record<string, unknown> {
  const source = input ?? {};
  const extracted: Record<string, unknown> = {};
  const set = (key: string, value: string | undefined) => {
    const v = value?.trim();
    if (v && (source[key] === undefined || source[key] === '')) {
      extracted[key] = v;
    }
  };
  const text = String(goal ?? '');
  set('query', text.match(
    /(?:ค้นหา|search(?: for)?)\s+["“]?(.+?)["”]?(?=\s+(?:แล้ว|จากนั้น|และ|then)|$)/i,
  )?.[1]);
  set('name', text.match(
    /(?:สร้างไฟล์|create file)\s+([\w.\-/]+)/i,
  )?.[1]);
  set('newName', text.match(
    /(?:เปลี่ยนชื่อไฟล์\s+[\w.\-/]+\s+เป็น|rename file\s+[\w.\-/]+\s+to)\s+([\w.\-/]+)/i,
  )?.[1] ?? text.match(
    /(?:เปลี่ยนชื่อ(?:ไฟล์)?เป็น|ชื่อใหม่เป็น|ชื่อเป็น|rename(?: file)? to)\s+([\w.\-/]+)/i,
  )?.[1]);
  set('sourceName', text.match(
    /(?:คัดลอกไฟล์|เปลี่ยนชื่อไฟล์|ลบไฟล์|กู้ไฟล์|ย้ายไฟล์|อ่านไฟล์|แก้ไขไฟล์|ย้อนไฟล์|เติมท้ายไฟล์|ต่อท้ายไฟล์|เติมหัวไฟล์|แทรกบรรทัดไฟล์|แทนที่บรรทัดไฟล์|ลบบรรทัดไฟล์|ทำซ้ำไฟล์|append file|prepend file|insert lines in file|replace lines in file|delete lines in file|duplicate file|copy file|rename file|delete file|restore file|move file|read file|patch file|rollback file)\s+([\w.\-/]+)/i,
  )?.[1]);
  const quotedReplace = text.match(
    /(?:แทนที่(?:ทั้งโครงการ)?|replace)\s+["“](.+?)["”]\s+(?:ด้วย|with)\s+["“](.+?)["”]/i,
  );
  if (quotedReplace) {
    set('find', quotedReplace[1]);
    set('search', quotedReplace[1]);
    set('replace', quotedReplace[2]);
  } else {
    const plainReplace = text.match(
      /(?:แทนที่(?:ทั้งโครงการ)?|replace)\s+(\S+)\s+(?:ด้วย|with)\s+(\S+)/i,
    );
    if (plainReplace) {
      set('find', plainReplace[1]);
      set('search', plainReplace[1]);
      set('replace', plainReplace[2]);
    }
  }
  set('newFileId', text.match(/\bnewFileId\b\s*[:=]?\s*([\w-]+)/i)?.[1]);
  set('fileId', text.match(/(?:\bfileId\b|ไฟล์ไอดี)\s*[:=]?\s*([\w-]+)/i)?.[1]);
  set('targetProjectId', text.match(
    /(?:\btargetProjectId\b|โครงการปลายทาง|ไปโครงการ)\s*[:=]?\s*([\w-]+)/i,
  )?.[1]);
  set('content', text.match(/(?:เนื้อหา|ข้อความ|content)\s*["“](.+?)["”]/s)?.[1]
    ?? text.match(/(?:เนื้อหา|ข้อความ|content)\s+([^\s"“”]+)/i)?.[1]);
  if (/หลายไฟล์|\bfiles\b/i.test(text)) {
    const nameText = text.replace(/["“][^"”]*["”]/g, ' ')
      .split(/(?:เนื้อหา|ข้อความ|\bcontent\b)/i)[0];
    const sourceNames = [...new Set([...nameText.matchAll(
      /[\w-]+(?:\.[\w-]+)*\.[A-Za-z0-9]{1,10}\b/g)].map((m) => m[0]))];
    if (sourceNames.length >= 1 && source.sourceNames === undefined) {
      extracted.sourceNames = sourceNames;
    }
  }
  set('folder', text.match(/(?:โฟลเดอร์|folder)\s+([\w.\-/]+)/i)?.[1]);
  const setNumber = (key: string, value: string | undefined) => {
    if (value && source[key] === undefined) extracted[key] = Number(value);
  };
  const atLineMatch = text.match(/(?:ที่บรรทัด|บรรทัดที่|at line)\s*(\d+)/i);
  setNumber('atLine', atLineMatch?.[1]);
  const rangeMatch = text.match(/(?:บรรทัด|lines?)\s*(\d+)\s*(?:ถึง|-|to)\s*(\d+)/i);
  if (rangeMatch) {
    setNumber('startLine', rangeMatch[1]);
    setNumber('endLine', rangeMatch[2]);
  } else if (atLineMatch && /ลบบรรทัด|แทนที่บรรทัด|delete lines|replace lines/i.test(text)) {
    setNumber('startLine', atLineMatch[1]);
    setNumber('endLine', atLineMatch[1]);
  }
  return { ...source, ...extracted, agentExtracted: Object.keys(extracted) };
}

export function detectAgentTemplates(text: string): string[] {
  const patterns: [string, RegExp][] = [
    ['verify_project_integrity', /ความสมบูรณ์|integrity|checksum/i],
    ['snapshot_project', /snapshot|สำรอง|backup/i],
    ['export_project_bundle', /export|ส่งออก|bundle/i],
    ['archive_project', /archive|เก็บถาวร/i],
    ['project_analytics', /สถิติ|analytics|metrics|ตัวชี้วัด/i],
    ['clone_project', /โคลน|clone|สำเนาโครงการ/i],
    ['build_static_site', /เว็บไซต์|เว็บ|website|landing|static site/i],
    ['copy_files_to_project', /คัดลอกหลายไฟล์ไปโครงการ|copy files to project/i],
    ['update_files_batch', /อัปเดตหลายไฟล์|update files/i],
    ['rename_files_batch', /เปลี่ยนชื่อหลายไฟล์|rename files/i],
    ['copy_files_batch', /คัดลอกหลายไฟล์|copy files/i],
    ['append_files_batch', /เติมท้ายหลายไฟล์|ต่อท้ายหลายไฟล์|append files/i],
    ['prepend_files_batch', /เติมหัวหลายไฟล์|prepend files/i],
    ['move_files_batch', /ย้ายหลายไฟล์|move files/i],
    ['insert_file_lines', /แทรกบรรทัด|insert lines/i],
    ['replace_file_lines', /แทนที่บรรทัด|replace lines/i],
    ['delete_file_lines', /ลบบรรทัด|delete lines/i],
    ['append_file_content', /เติมท้าย|ต่อท้าย|append/i],
    ['prepend_file_content', /เติมหัว|prepend/i],
    ['replace_text_batch', /แทนที่|replace/i],
    ['create_workspace_file', /สร้างไฟล์|create file/i],
    ['repair_project', /แก้ปัญหา|ซ่อม|repair|fix issues/i],
    ['patch_workspace_file', /แก้ไขไฟล์|patch file/i],
    ['rollback_workspace_file', /ย้อนไฟล์|rollback/i],
    ['delete_files_batch', /ลบหลายไฟล์|delete files/i],
    ['delete_workspace_file', /ลบไฟล์|delete file/i],
    ['restore_workspace_file', /กู้ไฟล์|restore file/i],
    ['rename_workspace_file', /เปลี่ยนชื่อไฟล์|rename file/i],
    ['replace_in_project', /แทนที่ทั้งโครงการ|replace in project/i],
    ['copy_workspace_file', /คัดลอกไฟล์|copy file/i],
    ['duplicate_file', /ทำซ้ำไฟล์|duplicate file/i],
    ['move_workspace_file', /ย้ายไฟล์|move file/i],
    ['create_files_batch', /สร้างหลายไฟล์|create files/i],
    ['scaffold_workspace_files', /สร้างโครงไฟล์|scaffold/i],
    ['patch_files_batch', /แก้หลายไฟล์|patch files/i],
    ['restore_project', /กู้โครงการ|restore project/i],
    ['update_project_metadata', /แก้ข้อมูลโครงการ|update project/i],
    ['verify_project_snapshot', /ตรวจ snapshot|verify snapshot/i],
    ['validate_project', /ตรวจ|เช็ก|เช็ค|validate|validation|check project/i],
    ['search_project', /ค้น|search|find/i],
  ];
  const found = patterns
    .map(([template, pattern]) => ({ template, index: text.search(pattern) }))
    .filter((x) => x.index >= 0)
    .sort((a, b) => a.index - b.index)
    .map((x) => x.template);
  let result = found;
  if (result.includes('replace_in_project') ||
      result.includes('patch_workspace_file')) {
    result = result.filter((t) => t !== 'replace_text_batch');
    }
  if (result.includes('copy_files_to_project')) {
      result = result.filter((t) => t !== 'copy_files_batch' && t !== 'copy_workspace_file');
    }
    if (result.includes('append_files_batch')) {
      result = result.filter((t) => t !== 'append_file_content');
    }
    if (result.includes('prepend_files_batch')) {
      result = result.filter((t) => t !== 'prepend_file_content');
    }
    if (result.includes('replace_file_lines')) {
      result = result.filter((t) => t !== 'replace_text_batch');
    }
    if (result.includes('verify_project_snapshot')) {
      result = result.filter((t) =>
      t !== 'snapshot_project' && t !== 'validate_project');
    }
  if (result.includes('patch_workspace_file') ||
      result.includes('replace_text_batch') ||
      result.includes('replace_in_project')) {
    result = result.filter((t) => t !== 'search_project');
    }
  return result;
}


export interface AgentSegment {
  template: string;
  text: string;
  input: Record<string, unknown>;
}

export function parseAgentSegments(goal: string): AgentSegment[] {
  const text = String(goal ?? '').trim();
  if (!text) return [];
  const parts: string[] = [];
  let current = '';
  let quote: string | null = null;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quote) {
      current += ch;
      if (ch === quote || (quote === '“' && ch === '”')) quote = null;
      continue;
    }
    if (ch === '"' || ch === '“') {
      quote = ch;
      current += ch;
      continue;
    }
    const sep = text.slice(i).match(
      /^\s*(?:แล้วก็|จากนั้นก็|แล้วต่อด้วย|ต่อด้วย|แล้ว|จากนั้น|;|then\s+)/i);
    if (sep && current.trim()) {
      parts.push(current.trim());
      current = '';
      i += sep[0].length - 1;
      continue;
    }
    current += ch;
  }
  if (current.trim()) parts.push(current.trim());
  const segments: AgentSegment[] = [];
  for (const part of parts) {
    for (const template of detectAgentTemplates(part)) {
      segments.push({ template, text: part, input: extractAgentInput(part, {}) });
    }
  }
  return segments;
}

export function agentMissingFields(
  templates: string[],
  input: Record<string, unknown>,
  stepInputs?: Record<string, unknown>[],
): { template: string; fields: string[] }[] {
  const required: Record<string, string[]> = {
    create_workspace_file: ['name'],
    search_project: ['query'],
    clone_project: ['targetProjectId'],
    append_file_content: ['fileId', 'content'],
    prepend_file_content: ['fileId', 'content'],
    replace_text_batch: ['search', 'replace'],
    patch_workspace_file: ['fileId', 'find', 'replace'],
    rollback_workspace_file: ['fileId'],
    delete_workspace_file: ['fileId'],
    restore_workspace_file: ['fileId'],
    rename_workspace_file: ['fileId', 'newName'],
    replace_in_project: ['find', 'replace'],
    copy_workspace_file: ['fileId', 'newFileId'],
    duplicate_file: ['fileId', 'newFileId', 'newName'],
    move_workspace_file: ['fileId', 'targetProjectId'],
    create_files_batch: ['files'],
    scaffold_workspace_files: ['files'],
    delete_files_batch: ['fileIds'],
    patch_files_batch: ['patches'],
    insert_file_lines: ['fileId', 'atLine', 'content'],
    replace_file_lines: ['fileId', 'startLine', 'endLine', 'content'],
    delete_file_lines: ['fileId', 'startLine', 'endLine'],
    update_files_batch: ['files'],
    rename_files_batch: ['files'],
    copy_files_batch: ['files'],
    append_files_batch: ['files', 'content'],
    prepend_files_batch: ['files', 'content'],
    move_files_batch: ['files', 'targetProjectId'],
    copy_files_to_project: ['files', 'targetProjectId'],
  };
  const createdNames = new Set<string>();
  const deletedNames = new Set<string>();
  const missing: { template: string; fields: string[] }[] = [];
  templates.forEach((template, idx) => {
    const effective = stepInputs?.[idx] ?? input;
    const has = (key: string) =>
      typeof effective[key] === 'string' && Boolean(effective[key]);
    const hasText = (key: string) => typeof effective[key] === 'string';
    const hasList = (key: string) =>
      Array.isArray(effective[key]) &&
      (effective[key] as unknown[]).length > 0;
    const sourceName = typeof effective.sourceName === 'string'
      ? effective.sourceName : '';
    const fieldOk: Record<string, boolean> = {
      name: has('name'), query: has('query'),
      fileId: has('fileId') ||
        Boolean(sourceName && createdNames.has(sourceName)) ||
        Boolean(template === 'restore_workspace_file' && sourceName &&
          deletedNames.has(sourceName)),
      newFileId: has('newFileId'), newName: has('newName'),
      targetProjectId: has('targetProjectId'), content: has('content') || (template === 'replace_file_lines' && hasText('content')),
      find: has('find'), search: has('search'), replace: hasText('replace'),
      files: hasList('files') || hasList('fileIds'),
      fileIds: hasList('fileIds') || hasList('files'),
      patches: hasList('patches'),
      atLine: typeof effective.atLine === 'number',
      startLine: typeof effective.startLine === 'number',
      endLine: typeof effective.endLine === 'number',
    };
    if (template === 'update_project_metadata') {
      if (!has('name') && !has('description') && !has('category')) {
        missing.push({ template, fields: ['name', 'description', 'category'] });
      }
    } else {
      const fields = (required[template] ?? []).filter((f) => !fieldOk[f]);
      if (fields.length) missing.push({ template, fields });
    }
    if (template === 'create_workspace_file' && has('name')) {
      createdNames.add(effective.name as string);
    }
    if ((template === 'scaffold_workspace_files' ||
         template === 'create_files_batch') && Array.isArray(effective.files)) {
      for (const file of effective.files as unknown[]) {
        if (file && typeof file === 'object' &&
            typeof (file as Record<string, unknown>).name === 'string') {
          createdNames.add((file as Record<string, unknown>).name as string);
        }
      }
    }
    if ((template === 'copy_workspace_file' ||
         template === 'duplicate_file') && has('newName')) {
      createdNames.add(effective.newName as string);
    }
    if (template === 'rename_workspace_file' && has('newName')) {
      if (sourceName) createdNames.delete(sourceName);
      createdNames.add(effective.newName as string);
    }
    if ((template === 'rename_files_batch' || template === 'copy_files_batch') &&
        Array.isArray(effective.files)) {
      for (const file of effective.files as unknown[]) {
        if (file && typeof file === 'object' &&
            typeof (file as Record<string, unknown>).newName === 'string') {
          createdNames.add((file as Record<string, unknown>).newName as string);
        }
      }
    }
    if (template === 'delete_workspace_file' && sourceName) {
      createdNames.delete(sourceName);
      deletedNames.add(sourceName);
    }
    if (template === 'move_workspace_file' && sourceName) {
      createdNames.delete(sourceName);
    }
    if (template === 'restore_workspace_file' && sourceName) {
      deletedNames.delete(sourceName);
      createdNames.add(sourceName);
    }
  });
  return missing;
}
export function planAgentGoal(
  goal: string,
  input: Record<string, unknown> = {},
): GoalRoute | null {
  const text = goal.trim();
  const intents = detectAgentIntents(text, input);
  input = extractAgentInput(text, input ?? {});
  const globalTemplates = detectAgentTemplates(text);
  const segments = parseAgentSegments(text);
  const useSegments = segments.length >= 2 ||
    (input.mode === 'agent' && segments.length >= 1);
  const templates = useSegments
    ? segments.map((s) => s.template) : globalTemplates;
  const singleBatch = templates.length === 1 &&
    templates[0].endsWith('_batch') &&
    (Array.isArray(input.sourceNames) ||
     Array.isArray(input.agentStepInputs));
  const agent = input.mode === 'agent' || templates.length >= 2 ||
    intents.agent || singleBatch;
  if (!agent) return null;
  if (templates.length >= 2 || singleBatch ||
      (input.mode === 'agent' && templates.length >= 1)) {
    if (templates.length > 8) {
      return { template: null, reason: 'AGENT_TOO_MANY_TEMPLATES', input };
    }
    const providedStepInputs = Array.isArray(input.agentStepInputs)
      ? input.agentStepInputs : [];
    const extractedKeys = new Set<string>(
      Array.isArray(input.agentExtracted)
        ? input.agentExtracted.filter(
            (k): k is string => typeof k === 'string')
        : []);
    const scopedKeys = ['name', 'content', 'sourceName', 'newName',
      'newFileId', 'fileId', 'find', 'replace', 'search', 'query',
      'targetProjectId', 'folder', 'files', 'fileIds', 'patches',
      'description', 'category', 'atLine', 'startLine', 'endLine'];
    const stepInputs = templates.map((template, idx) => {
      const segmentInput = useSegments
        ? segments[idx].input : extractAgentInput(text, {});
      const rawProvided = providedStepInputs[idx];
      const provided = rawProvided && typeof rawProvided === 'object' &&
        !Array.isArray(rawProvided)
        ? rawProvided as Record<string, unknown> : {};
      const effective: Record<string, unknown> = {
        ...segmentInput, ...provided, agentTemplate: template };
      for (const key of scopedKeys) {
        if (key === 'newFileId' && template !== 'copy_workspace_file' &&
            template !== 'duplicate_file') continue;
        if (key === 'fileId' && !['append_file_content',
            'prepend_file_content', 'patch_workspace_file',
            'rollback_workspace_file', 'delete_workspace_file',
            'restore_workspace_file', 'rename_workspace_file',
            'copy_workspace_file', 'duplicate_file',
            'move_workspace_file', 'insert_file_lines', 'replace_file_lines', 'delete_file_lines'].includes(template)) continue;
        if (effective[key] === undefined && input[key] !== undefined &&
            !extractedKeys.has(key)) {
          effective[key] = input[key];
        }
      }
      if (typeof segmentInput.sourceName === 'string' &&
          typeof input.sourceName === 'string' &&
          segmentInput.sourceName !== input.sourceName &&
          provided.fileId === undefined) {
        delete effective.fileId;
      }
      if (typeof segmentInput.newName === 'string' &&
          typeof input.newName === 'string' &&
          segmentInput.newName !== input.newName &&
          provided.newFileId === undefined) {
        delete effective.newFileId;
      }
      if (template === 'append_files_batch' ||
          template === 'prepend_files_batch' ||
          template === 'delete_files_batch') {
        if (!Array.isArray(effective.fileIds) &&
            Array.isArray(effective.files)) {
          effective.fileIds = [...new Set((effective.files as unknown[])
            .map((f) => f && typeof f === 'object'
              ? (f as Record<string, unknown>).fileId : f)
            .filter((v): v is string =>
              typeof v === 'string' && Boolean(v)))];
        }
        if (!Array.isArray(effective.files) &&
            Array.isArray(effective.fileIds)) {
          effective.files = [...new Set((effective.fileIds as unknown[])
            .filter((v): v is string =>
              typeof v === 'string' && Boolean(v)))]
            .map((fileId) => ({ fileId }));
        }
      }
      return effective;
    });
    const missing = agentMissingFields(templates, input, stepInputs);
    input = { ...input, agentTemplates: templates,
      agentStepInputs: stepInputs, agentMissing: missing };
    if (missing.length) {
      return {
        template: null,
        reason: 'AGENT_' + missing[0].template.toUpperCase() + '_INPUT_MISSING',
        input,
      };
    }
    const enriched = { ...input, goalText: text, agentTemplates: templates };
    const steps = planWorkflow('agent_task', enriched);
    if (steps.length > 40) {
      return { template: null, reason: 'AGENT_PLAN_TOO_LARGE', input };
    }
    const agentPlan = steps.map((s) => {
      const m = /^s(\d+)_/.exec(s.key);
      const readOnly = s.toolName
        ? TOOL_REGISTRY[s.toolName]?.readOnly ?? null : null;
      return {
        key: s.key, title: s.title, kind: s.kind, toolName: s.toolName,
        template: m ? templates[Number(m[1]) - 1] : 'agent_task',
        readOnly,
        risk: s.kind === 'approval' ? 'approval'
          : readOnly === true ? 'read'
          : readOnly === false ? 'write' : 'unknown',
      };
    });
    return {
      template: 'agent_task',
      reason: 'GOAL_AGENT_COMPOSITE',
      input: { ...enriched, agentPlan },
    };
  }
  if (intents.create && !agentWriteFiles(input)) {
    return { template: null, reason: 'AGENT_CREATE_INPUT_MISSING', input: { ...input, agentTemplates: templates, agentMissing: [{ template: 'create_workspace_file', fields: ['name'] }] } };
  }
  if (intents.search && !(typeof input.query === 'string' && input.query)) {
    return { template: null, reason: 'AGENT_SEARCH_QUERY_MISSING', input: { ...input, agentTemplates: templates, agentMissing: [{ template: 'search_project', fields: ['query'] }] } };
  }
  if (!intents.write && !intents.search && !intents.validate) {
    return { template: null, reason: 'AGENT_GOAL_UNSUPPORTED', input };
  }
  const enriched = { ...input, goalText: text };
  const steps = planWorkflow('agent_task', enriched);
  const agentPlan = steps.map((s) => {
    const readOnly = s.toolName
      ? TOOL_REGISTRY[s.toolName]?.readOnly ?? null : null;
    return {
      key: s.key, title: s.title, kind: s.kind, toolName: s.toolName,
      template: 'agent_task', readOnly,
      risk: s.kind === 'approval' ? 'approval'
        : readOnly === true ? 'read'
        : readOnly === false ? 'write' : 'unknown',
    };
  });
  return {
    template: 'agent_task',
    reason: 'GOAL_AGENT_TASK',
    input: { ...enriched, agentPlan },
  };
}
export interface AgentInputValidationError {
  invalidCode: string;
  invalidNames: string[];
}
function validAgentId(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Za-z0-9._:-]{1,128}$/.test(value);
}
export function validateAgentSourceNames(
  value: unknown): AgentInputValidationError | null {
  if (!Array.isArray(value)) {
    return { invalidCode: 'AGENT_BATCH_INVALID_NAME',
      invalidNames: ['sourceNames'] };
  }
  if (value.length === 0) {
    return { invalidCode: 'AGENT_BATCH_EMPTY', invalidNames: ['sourceNames'] };
  }
  if (value.length > 50) {
    return { invalidCode: 'AGENT_BATCH_LIMIT_EXCEEDED', invalidNames: [] };
  }
  const invalidNames = value
    .filter((name) => typeof name !== 'string' || !name.trim() ||
      name.length > 255 || name.includes('\0'))
    .map((name) => String(name));
  if (invalidNames.length > 0) {
    return { invalidCode: 'AGENT_BATCH_INVALID_NAME', invalidNames };
  }
  const seen = new Set<string>();
  const duplicates: string[] = [];
  for (const name of value as string[]) {
    if (seen.has(name) && !duplicates.includes(name)) duplicates.push(name);
    seen.add(name);
  }
  if (duplicates.length > 0) {
    return { invalidCode: 'AGENT_BATCH_DUPLICATE_NAME',
      invalidNames: duplicates };
  }
  return null;
}
export function validateAgentInputShape(
  input: Record<string, unknown>): AgentInputValidationError | null {
  if (input.sourceNames !== undefined) {
    const bad = validateAgentSourceNames(input.sourceNames);
    if (bad) return bad;
  }
  if (input.agentStepInputs !== undefined) {
    if (!Array.isArray(input.agentStepInputs)) {
      return { invalidCode: 'AGENT_STEP_INPUTS_INVALID',
        invalidNames: ['agentStepInputs'] };
    }
    if (input.agentStepInputs.length > 8) {
      return { invalidCode: 'AGENT_STEP_INPUTS_TOO_MANY',
        invalidNames: ['agentStepInputs'] };
    }
    if (input.agentStepInputs.some((item) =>
      !item || typeof item !== 'object' || Array.isArray(item))) {
      return { invalidCode: 'AGENT_STEP_INPUTS_INVALID',
        invalidNames: ['agentStepInputs'] };
    }
  }
  return null;
}
export function validateAgentStepShape(
  step: Record<string, unknown>,
  template: string): AgentInputValidationError | null {
  const batchLimit = ['import_project_bundle', 'restore_project_bundle',
    'export_project_bundle'].includes(template) ? 500
    : template === 'scaffold_workspace_files' ? 20 : 50;
  for (const field of ['sourceNames', 'files', 'fileIds']) {
    if (Array.isArray(step[field]) &&
        (step[field] as unknown[]).length > batchLimit) {
      return { invalidCode: 'AGENT_BATCH_LIMIT_EXCEEDED', invalidNames: [] };
    }
  }
  if (step.sourceNames !== undefined) {
    const bad = validateAgentSourceNames(step.sourceNames);
    if (bad) return bad;
  }
  if (step.files !== undefined && !Array.isArray(step.files)) {
    return { invalidCode: 'AGENT_BATCH_INVALID_FILE', invalidNames: ['files'] };
  }
  if (step.fileIds !== undefined && !Array.isArray(step.fileIds)) {
    return { invalidCode: 'AGENT_BATCH_INVALID_FILE_ID',
      invalidNames: ['fileIds'] };
  }
  if (step.patches !== undefined && !Array.isArray(step.patches)) {
    return { invalidCode: 'AGENT_PATCHES_INVALID', invalidNames: ['patches'] };
  }
  if (Array.isArray(step.files)) {
    if (step.files.length === 0) {
      return { invalidCode: 'AGENT_BATCH_EMPTY', invalidNames: ['files'] };
    }
    const hasInvalidFile = (step.files as unknown[]).some((item) => {
      if (typeof item === 'string') return !validAgentId(item);
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      const hasSourceName = typeof rec.sourceName === 'string' &&
        Boolean(rec.sourceName.trim()) && rec.sourceName.length <= 255;
      const hasName = typeof rec.name === 'string' &&
        Boolean(rec.name.trim()) && rec.name.length <= 255;
      if (rec.fileId !== undefined && !validAgentId(rec.fileId)) return true;
      if (rec.sourceName !== undefined && !hasSourceName) return true;
      if (rec.name !== undefined && !hasName) return true;
      if (rec.content !== undefined) {
        const maxContent = template === 'scaffold_workspace_files'
          ? 200000 : 1000000;
        if (typeof rec.content !== 'string' ||
            rec.content.length > maxContent) return true;
      }
      return !validAgentId(rec.fileId) && !hasSourceName && !hasName;
    });
    if (hasInvalidFile) {
      return { invalidCode: 'AGENT_BATCH_INVALID_FILE',
        invalidNames: ['files'] };
    }
  }
  if (Array.isArray(step.fileIds)) {
    if (step.fileIds.length === 0) {
      return { invalidCode: 'AGENT_BATCH_EMPTY', invalidNames: ['fileIds'] };
    }
    const invalidIds = (step.fileIds as unknown[])
      .filter((id) => !validAgentId(id)).map((id) => String(id));
    if (invalidIds.length > 0) {
      return { invalidCode: 'AGENT_BATCH_INVALID_FILE_ID',
        invalidNames: invalidIds };
    }
  }
  if (Array.isArray(step.patches)) {
    if (step.patches.length === 0 || step.patches.length > 50) {
      return { invalidCode: 'AGENT_PATCHES_INVALID',
        invalidNames: ['patches'] };
    }
    const hasInvalidPatch = (step.patches as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      return !validAgentId(rec.fileId) ||
        typeof rec.find !== 'string' || !rec.find || rec.find.length > 500 ||
        typeof rec.replace !== 'string' || rec.replace.length > 5000;
    });
    if (hasInvalidPatch) {
      return { invalidCode: 'AGENT_PATCHES_INVALID',
        invalidNames: ['patches'] };
    }
  }
  if ((template === 'append_files_batch' ||
      template === 'prepend_files_batch' ||
      template === 'append_file_content' ||
      template === 'prepend_file_content') &&
      step.content !== undefined) {
    if (typeof step.content !== 'string') {
      return { invalidCode: 'AGENT_CONTENT_INVALID',
        invalidNames: ['content'] };
    }
    if (step.content.length === 0) {
      return { invalidCode: 'AGENT_CONTENT_EMPTY', invalidNames: ['content'] };
    }
    if (step.content.length > 10000) {
      return { invalidCode: 'AGENT_CONTENT_TOO_LARGE',
        invalidNames: ['content'] };
    }
  }
  for (const field of ['name', 'sourceName', 'newName']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' || !value.trim() ||
        value.length > 255 || value.includes('\0'))) {
      return { invalidCode: 'AGENT_FILE_NAME_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['fileId', 'newFileId', 'targetProjectId']) {
    if (step[field] !== undefined && !validAgentId(step[field])) {
      return { invalidCode: 'AGENT_INVALID_ID', invalidNames: [field] };
    }
  }
  if (step.query !== undefined && (typeof step.query !== 'string' ||
      !step.query.trim() || step.query.length > 200)) {
    return { invalidCode: 'AGENT_QUERY_INVALID', invalidNames: ['query'] };
  }
  if (step.find !== undefined) {
    const maxFind = template === 'patch_workspace_file' ? 50000 : 500;
    if (typeof step.find !== 'string' || !step.find ||
        step.find.length > maxFind) {
      return { invalidCode: 'AGENT_FIND_INVALID', invalidNames: ['find'] };
    }
  }
  if (step.replace !== undefined) {
    const maxReplace = template === 'patch_workspace_file' ? 50000 : 5000;
    if (typeof step.replace !== 'string' ||
        step.replace.length > maxReplace) {
      return { invalidCode: 'AGENT_REPLACE_INVALID',
        invalidNames: ['replace'] };
    }
  }
  if (step.replacement !== undefined &&
      (typeof step.replacement !== 'string' ||
       step.replacement.length > 5000)) {
    return { invalidCode: 'AGENT_REPLACE_INVALID',
      invalidNames: ['replacement'] };
  }
  if (step.replacements !== undefined) {
    if (!Array.isArray(step.replacements) ||
        step.replacements.length === 0 || step.replacements.length > 100) {
      return { invalidCode: 'AGENT_REPLACEMENTS_INVALID',
        invalidNames: ['replacements'] };
    }
    const hasInvalid = (step.replacements as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      return typeof rec.find !== 'string' || !rec.find ||
        rec.find.length > 1000 || typeof rec.replace !== 'string' ||
        rec.replace.length > 10000;
    });
    if (hasInvalid) {
      return { invalidCode: 'AGENT_REPLACEMENTS_INVALID',
        invalidNames: ['replacements'] };
    }
  }
  for (const field of ['renames', 'copies']) {
    if (step[field] === undefined) continue;
    const code = field === 'renames'
      ? 'AGENT_RENAMES_INVALID' : 'AGENT_COPIES_INVALID';
    if (!Array.isArray(step[field]) ||
        (step[field] as unknown[]).length === 0 ||
        (step[field] as unknown[]).length > 50) {
      return { invalidCode: code, invalidNames: [field] };
    }
    const hasInvalid = (step[field] as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      return !validAgentId(rec.fileId) ||
        typeof rec.newName !== 'string' || !rec.newName.trim() ||
        rec.newName.length > 255 || rec.newName.includes('\0');
    });
    if (hasInvalid) return { invalidCode: code, invalidNames: [field] };
  }
  if (step.moves !== undefined) {
    if (!Array.isArray(step.moves) || step.moves.length === 0 ||
        step.moves.length > 50) {
      return { invalidCode: 'AGENT_MOVES_INVALID', invalidNames: ['moves'] };
    }
    const hasInvalid = (step.moves as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      return !validAgentId(rec.fileId) ||
        typeof rec.toName !== 'string' || !rec.toName.trim() ||
        rec.toName.length > 255 || rec.toName.includes('\0');
    });
    if (hasInvalid) {
      return { invalidCode: 'AGENT_MOVES_INVALID', invalidNames: ['moves'] };
    }
  }
  if (step.description !== undefined &&
      (typeof step.description !== 'string' ||
       step.description.length > 1000)) {
    return { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['description'] };
  }
  if (step.category !== undefined &&
      (typeof step.category !== 'string' || !step.category.trim() ||
       step.category.length > 60)) {
    return { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['category'] };
  }
  if (template === 'update_project_metadata' &&
      typeof step.name === 'string' && step.name.length > 120) {
    return { invalidCode: 'AGENT_PROJECT_METADATA_INVALID',
      invalidNames: ['name'] };
  }
  if (step.targetName !== undefined &&
      (typeof step.targetName !== 'string' || !step.targetName.trim() ||
       step.targetName.length > 120 || step.targetName.includes('\0'))) {
    return { invalidCode: 'AGENT_TARGET_NAME_INVALID',
      invalidNames: ['targetName'] };
  }
  if (step.manifest !== undefined) {
    if (!Array.isArray(step.manifest) || step.manifest.length > 500) {
      return { invalidCode: 'AGENT_MANIFEST_INVALID',
        invalidNames: ['manifest'] };
    }
    const hasInvalid = (step.manifest as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      if (!validAgentId(rec.fileId) || typeof rec.name !== 'string' ||
          !rec.name.trim() || rec.name.length > 255) return true;
      if (rec.bytes !== undefined &&
          (typeof rec.bytes !== 'number' || !Number.isInteger(rec.bytes) ||
           rec.bytes < 0)) return true;
      if (rec.sha256 !== undefined &&
          (typeof rec.sha256 !== 'string' ||
           !/^[a-f0-9]{64}$/i.test(rec.sha256))) return true;
      return false;
    });
    if (hasInvalid) {
      return { invalidCode: 'AGENT_MANIFEST_INVALID',
        invalidNames: ['manifest'] };
    }
  }
  for (const field of ['startLine', 'endLine', 'fromLine', 'toLine',
      'lineNumber']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'number' ||
        !Number.isInteger(value) || value < 1 || value > 1000000)) {
      return { invalidCode: 'AGENT_LINE_INVALID', invalidNames: [field] };
    }
  }
  if (typeof step.startLine === 'number' &&
      typeof step.endLine === 'number' && step.endLine < step.startLine) {
    return { invalidCode: 'AGENT_LINE_INVALID', invalidNames: ['endLine'] };
  }
  if (typeof step.fromLine === 'number' &&
      typeof step.toLine === 'number' && step.toLine < step.fromLine) {
    return { invalidCode: 'AGENT_LINE_INVALID', invalidNames: ['toLine'] };
  }
  if (step.actions !== undefined) {
    if (!Array.isArray(step.actions) || step.actions.length === 0 ||
        step.actions.length > 50) {
      return { invalidCode: 'AGENT_ACTIONS_INVALID',
        invalidNames: ['actions'] };
    }
    const hasInvalid = (step.actions as unknown[]).some((item) => {
      if (!item || typeof item !== 'object' || Array.isArray(item)) return true;
      const rec = item as Record<string, unknown>;
      if (rec.toolName !== undefined &&
          (typeof rec.toolName !== 'string' ||
           !/^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(rec.toolName) ||
           ['terminal', 'shell', 'exec', 'process', 'system']
             .includes(rec.toolName.split('.')[0]))) return true;
      if (rec.template !== undefined &&
          (typeof rec.template !== 'string' || !rec.template.trim() ||
           rec.template.length > 120)) return true;
      if (rec.input !== undefined &&
          (!rec.input || typeof rec.input !== 'object' ||
           Array.isArray(rec.input))) return true;
      return false;
    });
    if (hasInvalid) {
      return { invalidCode: 'AGENT_ACTIONS_INVALID',
        invalidNames: ['actions'] };
    }
  }
  for (const field of ['expectedSha', 'expectedSha256', 'sha256']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        !/^[a-f0-9]{64}$/i.test(value))) {
      return { invalidCode: 'AGENT_SHA_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['status', 'targetStatus', 'projectStatus']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        value.length > 32 || !/^[a-z][a-z0-9_]*$/.test(value))) {
      return { invalidCode: 'AGENT_STATUS_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['dryRun', 'force', 'overwrite', 'includeContent',
      'recursive', 'createIfMissing']) {
    if (step[field] !== undefined && typeof step[field] !== 'boolean') {
      return { invalidCode: 'AGENT_BOOLEAN_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['limit', 'maxFiles']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'number' ||
        !Number.isInteger(value) || value < 1 || value > 500)) {
      return { invalidCode: 'AGENT_NUMERIC_INVALID', invalidNames: [field] };
    }
  }
  if (step.maxBytes !== undefined && (typeof step.maxBytes !== 'number' ||
      !Number.isInteger(step.maxBytes) || step.maxBytes < 0 ||
      step.maxBytes > 100000000)) {
    return { invalidCode: 'AGENT_NUMERIC_INVALID',
      invalidNames: ['maxBytes'] };
  }
  if (step.timeoutMs !== undefined && (typeof step.timeoutMs !== 'number' ||
      !Number.isInteger(step.timeoutMs) || step.timeoutMs < 100 ||
      step.timeoutMs > 120000)) {
    return { invalidCode: 'AGENT_NUMERIC_INVALID',
      invalidNames: ['timeoutMs'] };
  }
  if (Object.keys(step).length > 50) {
    return { invalidCode: 'AGENT_STEP_INPUT_TOO_LARGE',
      invalidNames: ['agentStepInputs'] };
  }
  for (const field of ['path', 'targetPath', 'sourcePath',
      'destinationPath', 'folderPath']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        !value.trim() || value.length > 512 || value.includes('\0') ||
        value.startsWith('/') || value.split('/').includes('..'))) {
      return { invalidCode: 'AGENT_PATH_INVALID', invalidNames: [field] };
    }
  }
  if (step.language !== undefined &&
      (typeof step.language !== 'string' ||
       !/^[A-Za-z0-9_+.#-]{1,32}$/.test(step.language))) {
    return { invalidCode: 'AGENT_LANGUAGE_INVALID',
      invalidNames: ['language'] };
  }
  for (const field of ['mimeType', 'contentType']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        value.length > 128 ||
        !/^[A-Za-z0-9!#$&^_.+-]+\/[A-Za-z0-9!#$&^_.+-]+(?:;.*)?$/.test(value))) {
      return { invalidCode: 'AGENT_MIME_TYPE_INVALID',
        invalidNames: [field] };
    }
  }
  if (step.encoding !== undefined &&
      (typeof step.encoding !== 'string' ||
       !['utf8', 'utf-8', 'base64', 'hex', 'ascii', 'latin1']
         .includes(step.encoding.toLowerCase()))) {
    return { invalidCode: 'AGENT_ENCODING_INVALID',
      invalidNames: ['encoding'] };
  }
  for (const field of ['createdAt', 'updatedAt', 'expiresAt',
      'scheduledAt', 'deadlineAt']) {
    const value = step[field];
    if (value === undefined) continue;
    const isoLike = typeof value === 'string' && value.length <= 64 &&
      /^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,3})?)?(?:Z|[+-]\d{2}:?\d{2})?)?$/
        .test(value);
    if (!isoLike || Number.isNaN(Date.parse(value))) {
      return { invalidCode: 'AGENT_DATE_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['url', 'sourceUrl', 'callbackUrl', 'webhookUrl']) {
    const value = step[field];
    if (value === undefined) continue;
    let validUrl = false;
    if (typeof value === 'string' && value.length <= 2048) {
      try {
        const parsed = new URL(value);
        validUrl = parsed.protocol === 'http:' ||
          parsed.protocol === 'https:';
      } catch { validUrl = false; }
    }
    if (!validUrl) {
      return { invalidCode: 'AGENT_URL_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['projectId', 'sourceProjectId',
      'destinationProjectId', 'ownerId', 'userId', 'workspaceId']) {
    if (step[field] !== undefined && !validAgentId(step[field])) {
      return { invalidCode: 'AGENT_INVALID_ID', invalidNames: [field] };
    }
  }
  for (const field of ['tags', 'labels']) {
    const value = step[field];
    if (value === undefined) continue;
    const code = field === 'tags'
      ? 'AGENT_TAGS_INVALID' : 'AGENT_LABELS_INVALID';
    if (!Array.isArray(value) || value.length > 20) {
      return { invalidCode: code, invalidNames: [field] };
    }
    const seen = new Set();
    const hasInvalid = (value as unknown[]).some((item) => {
      if (typeof item !== 'string' || !item.trim() ||
          item.length > 64 || seen.has(item)) return true;
      seen.add(item);
      return false;
    });
    if (hasInvalid) return { invalidCode: code, invalidNames: [field] };
  }
  for (const field of ['metadata', 'attributes']) {
    const value = step[field];
    if (value === undefined) continue;
    if (!value || typeof value !== 'object' || Array.isArray(value) ||
        Object.keys(value).length > 20) {
      return { invalidCode: 'AGENT_METADATA_INVALID',
        invalidNames: [field] };
    }
    const hasInvalid = Object.entries(value).some(([key, item]) =>
      key.length > 64 ||
      (item !== null && typeof item !== 'string' &&
       typeof item !== 'number' && typeof item !== 'boolean') ||
      (typeof item === 'string' && item.length > 1000));
    if (hasInvalid) {
      return { invalidCode: 'AGENT_METADATA_INVALID',
        invalidNames: [field] };
    }
  }
  if (step.priority !== undefined) {
    const value = step.priority;
    const validPriority =
      (typeof value === 'number' && Number.isInteger(value) &&
       value >= 0 && value <= 10) ||
      (typeof value === 'string' &&
       ['low', 'normal', 'high', 'critical'].includes(value));
    if (!validPriority) {
      return { invalidCode: 'AGENT_PRIORITY_INVALID',
        invalidNames: ['priority'] };
    }
  }
  for (const field of ['maxRetries', 'retryLimit']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'number' ||
        !Number.isInteger(value) || value < 0 || value > 10)) {
      return { invalidCode: 'AGENT_RETRY_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['delayMs', 'backoffMs']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'number' ||
        !Number.isInteger(value) || value < 0 || value > 300000)) {
      return { invalidCode: 'AGENT_RETRY_INVALID', invalidNames: [field] };
    }
  }
  for (const field of ['toolName', 'tool']) {
    const value = step[field];
    if (value === undefined) continue;
    if (typeof value !== 'string' ||
        !/^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$/.test(value)) {
      return { invalidCode: 'AGENT_TOOL_INVALID', invalidNames: [field] };
    }
    if (['terminal', 'shell', 'exec', 'process', 'system']
        .includes(value.split('.')[0])) {
      return { invalidCode: 'AGENT_TOOL_BLOCKED', invalidNames: [field] };
    }
  }
  if (step.template !== undefined &&
      (typeof step.template !== 'string' ||
       !/^[a-z][a-z0-9_]{2,63}$/.test(step.template))) {
    return { invalidCode: 'AGENT_TEMPLATE_INVALID',
      invalidNames: ['template'] };
  }
  if (typeof step.template === 'string' &&
      /(^|_)(terminal|shell|exec|process)(_|$)/.test(step.template)) {
    return { invalidCode: 'AGENT_TOOL_BLOCKED',
      invalidNames: ['template'] };
  }
  for (const field of ['arguments', 'args', 'params', 'options',
      'toolInput', 'toolArgs']) {
    const value = step[field];
    if (value === undefined) continue;
    if (!value || typeof value !== 'object' || Array.isArray(value) ||
        Object.keys(value).length > 50) {
      return { invalidCode: 'AGENT_TOOL_INPUT_INVALID',
        invalidNames: [field] };
    }
    let totalKeys = 0;
    let tooDeep = false;
    const stack: Array<[unknown, number]> = [[value, 1]];
    while (stack.length > 0) {
      const [node, depth] = stack.pop() as [unknown, number];
      if (depth > 5) { tooDeep = true; break; }
      if (node && typeof node === 'object') {
        const entries = Array.isArray(node)
          ? node.map((item, index) => [String(index), item])
          : Object.entries(node);
        totalKeys += entries.length;
        if (totalKeys > 200) { tooDeep = true; break; }
        for (const [, item] of entries) {
          if (item && typeof item === 'object') {
            stack.push([item, depth + 1]);
          }
        }
      }
    }
    if (tooDeep) {
      return { invalidCode: 'AGENT_TOOL_INPUT_TOO_DEEP',
        invalidNames: [field] };
    }
  }
  for (const field of ['expectedVersion', 'version', 'revision']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'number' ||
        !Number.isInteger(value) || value < 0 || value > 1000000000)) {
      return { invalidCode: 'AGENT_VERSION_INVALID',
        invalidNames: [field] };
    }
  }
  for (const field of ['etag', 'ifMatch']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        value.length > 128 ||
        !/^[A-Za-z0-9._~+\/-]+$/.test(value))) {
      return { invalidCode: 'AGENT_VERSION_INVALID',
        invalidNames: [field] };
    }
  }
  for (const [field, length] of [['md5', 32], ['sha1', 40], ['sha512', 128]] as const) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        value.length !== length || !/^[a-f0-9]+$/i.test(value))) {
      return { invalidCode: 'AGENT_CHECKSUM_INVALID',
        invalidNames: [field] };
    }
  }
  for (const field of ['extension', 'fileExtension']) {
    const value = step[field];
    if (value !== undefined && (typeof value !== 'string' ||
        !/^\.?[a-z0-9]{1,16}$/i.test(value))) {
      return { invalidCode: 'AGENT_EXTENSION_INVALID',
        invalidNames: [field] };
    }
  }
  if (step.idempotencyKey !== undefined &&
      (typeof step.idempotencyKey !== 'string' ||
       step.idempotencyKey.length < 8 ||
       step.idempotencyKey.length > 128 ||
       !/^[A-Za-z0-9._:-]+$/.test(step.idempotencyKey))) {
    return { invalidCode: 'AGENT_IDEMPOTENCY_KEY_INVALID',
      invalidNames: ['idempotencyKey'] };
  }
  return null;
}
export function evaluateCondition(
  condition: StepCondition,
  steps: StepSnapshot[],
): boolean {
  const source = steps.find((s) => s.key === condition.stepKey);
  if (!source || source.state !== 'succeeded') return false;
  let value: unknown = source.output;
  for (const part of condition.path.split('.')) {
    if (!value || typeof value !== 'object') { value = undefined; break; }
    value = (value as Record<string, unknown>)[part];
  }
  switch (condition.operator) {
    case 'equals': return value === condition.value;
    case 'not_equals': return value !== condition.value;
    case 'truthy': return Boolean(value);
    case 'falsy': return !value;
    case 'gt': return typeof value === 'number' &&
      typeof condition.value === 'number' && value > condition.value;
    case 'gte': return typeof value === 'number' &&
      typeof condition.value === 'number' && value >= condition.value;
    case 'lt': return typeof value === 'number' &&
      typeof condition.value === 'number' && value < condition.value;
    case 'lte': return typeof value === 'number' &&
      typeof condition.value === 'number' && value <= condition.value;
    case 'contains': return typeof value === 'string' &&
      typeof condition.value === 'string' && value.includes(condition.value);
    default: return false;
  }
}

export function readyStepKeys(steps: StepSnapshot[]): string[] {
  const byKey = new Map(steps.map((s) => [s.key, s]));
  return steps
    .filter((s) => s.state === 'pending')
    .filter((s) => s.dependsOn.every((dep) => {
      const state = byKey.get(dep)?.state;
      return state === 'succeeded' || state === 'skipped';
    }))
    .map((s) => s.key);
}

export function deriveRunState(steps: StepSnapshot[]): RunState {
  if (steps.some((s) => s.state === 'waiting_approval')) return 'waiting_approval';
  if (steps.some((s) => s.state === 'failed')) return 'failed';
  if (steps.length > 0 && steps.every((s) =>
      s.state === 'succeeded' || s.state === 'skipped')) {
    return steps.some((s) => s.state === 'succeeded') ? 'succeeded' : 'cancelled';
  }
  if (steps.some((s) => s.state === 'running')) return 'running';
  return 'queued';
}
