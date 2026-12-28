export type WorkflowTemplate = 'inspect_project' | 'create_workspace_file';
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
