export type WorkflowTemplate = 'inspect_project' | 'create_workspace_file' | 'search_project' | 'patch_workspace_file' | 'scaffold_workspace_files' | 'validate_project';
export type StepKind = 'tool' | 'approval';
export type StepState = 'pending' | 'running' | 'succeeded' | 'failed' | 'waiting_approval';
export type RunState = 'queued' | 'running' | 'waiting_approval' | 'succeeded' | 'failed';

export interface PlannedStep {
  key: string;
  title: string;
  kind: StepKind;
  toolName: string | null;
  input: Record<string, unknown>;
  dependsOn: string[];
}

export interface StepSnapshot {
  key: string;
  state: StepState;
  dependsOn: string[];
}

export const TOOL_REGISTRY: Record<string, { readOnly: boolean }> = {
  'workspace.list_files': { readOnly: true },
  'workspace.analyze_files': { readOnly: true },
  'workspace.write_file': { readOnly: false },
  'workspace.read_file': { readOnly: true },
  'workspace.search_files': { readOnly: true },
  'workspace.patch_file': { readOnly: false },
  'workspace.write_files': { readOnly: false },
  'workspace.validate_files': { readOnly: true },
};

export function planWorkflow(
  template: string,
  input: Record<string, unknown> = {},
): PlannedStep[] {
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
        toolName: 'workspace.read_file', input: { fileId: input.fileId ?? null }, dependsOn: [] },
      { key: 'approval', title: 'Approve workspace file patch', kind: 'approval',
        toolName: null, input: { fileId: input.fileId ?? null }, dependsOn: ['read_file'] },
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
  throw new Error('UNSUPPORTED_WORKFLOW_TEMPLATE');
}

export function readyStepKeys(steps: StepSnapshot[]): string[] {
  const byKey = new Map(steps.map((s) => [s.key, s]));
  return steps
    .filter((s) => s.state === 'pending')
    .filter((s) => s.dependsOn.every((dep) => byKey.get(dep)?.state === 'succeeded'))
    .map((s) => s.key);
}

export function deriveRunState(steps: StepSnapshot[]): RunState {
  if (steps.some((s) => s.state === 'waiting_approval')) return 'waiting_approval';
  if (steps.some((s) => s.state === 'failed')) return 'failed';
  if (steps.length > 0 && steps.every((s) => s.state === 'succeeded')) return 'succeeded';
  if (steps.some((s) => s.state === 'running')) return 'running';
  return 'queued';
}
