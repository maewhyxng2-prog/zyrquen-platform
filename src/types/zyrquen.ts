export type RouteKey =
  | 'home'
  | 'projects'
  | 'workspace'
  | 'agent'
  | 'terminal'
  | 'datasets'
  | 'resources'
  | 'tools'
  | 'activity'
  | 'settings'
  | 'system';

export type ProjectStatus = 'draft' | 'active' | 'paused' | 'completed';

export type FileFolder = 'documents' | 'datasets' | 'templates' | 'notes';

export type FileFormat = 'markdown' | 'csv' | 'json' | 'checklist' | 'text';

export type ResourceCategory = 'document' | 'dataset' | 'template' | 'reference';

export type ActivityCategory = 'project' | 'file' | 'resource' | 'tool' | 'settings';

export interface ChecklistItem {
  id: string;
  text: string;
  done: boolean;
}

export interface WorkspaceFile {
  id: string;
  projectId: string;
  name: string;
  folder: FileFolder;
  format: FileFormat;
  sizeBytes: number;
  content: string;
  checklist?: ChecklistItem[];
  updatedAt: string;
  createdAt: string;
  isDemoData: boolean;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  category: string;
  status: ProjectStatus;
  owner: string;
  createdAt: string;
  updatedAt: string;
  isDemoData: boolean;
}

export interface ResourceItem {
  id: string;
  name: string;
  category: ResourceCategory;
  format: string;
  sizeBytes: number;
  description: string;
  projectId: string | null;
  contentPreview: string;
  addedAt: string;
  isDemoData: boolean;
}

export interface ActivityEntry {
  id: string;
  title: string;
  detail: string;
  category: ActivityCategory;
  projectId?: string;
  timestamp: string;
  isDemoData: boolean;
}

export interface UserPreferences {
  displayName: string;
  roleLabel: string;
  defaultRoute: RouteKey;
  sidebarCollapsedByDefault: boolean;
  compactDensity: boolean;
  reduceMotion: boolean;
  storageQuotaBytes: number;
}

export interface ZyrquenSnapshot {
  projects: Project[];
  files: WorkspaceFile[];
  resources: ResourceItem[];
  activities: ActivityEntry[];
  preferences: UserPreferences;
}

export interface ToolCalculationSnapshot {
  label: string;
  baseValue: number;
  ratePercent: number;
  extraCost: number;
  timestamp: string;
}

export type RuntimeTarget = 'backend' | 'local' | 'cloud';

export type RuntimeConnectionState =
  | 'NOT_CONNECTED'
  | 'CONNECTING'
  | 'CONNECTED'
  | 'ERROR';

export type TerminalUIState = 'READY' | 'INPUT_FOCUSED' | 'AWAITING_DECISION' | 'REVIEWING_HISTORY';

export type TerminalExecutionState =
  | 'IDLE'
  | 'QUEUED'
  | 'RUNNING'
  | 'COMPLETED'
  | 'FAILED'
  | 'STOPPING'
  | 'STOPPED'
  | 'BLOCKED'
  | 'NOT CONNECTED';

export type PermissionMode = 'ask-risky' | 'ask-all' | 'read-only';

export type CommandRiskLevel = 'low' | 'medium' | 'high';

export type ApprovalDecision =
  | 'NOT_REQUIRED'
  | 'PENDING'
  | 'REJECTED'
  | 'APPROVED'
  | 'APPROVED_PENDING_BACKEND_AUTH';

export interface ResourceLimits {
  timeoutMs: number;
  maxCpuPercent: number;
  maxMemoryMb: number;
  maxDiskMb: number;
}

export interface CommandRiskAssessment {
  level: CommandRiskLevel;
  requiresApproval: boolean;
  blockedInReadOnly: boolean;
  hasInjectionRisk: boolean;
  hasPathTraversalRisk: boolean;
  reasons: string[];
}

export interface PendingCommandApproval {
  id: string;
  executionId: string;
  sessionId: string;
  command: string;
  sanitizedCommand: string;
  containsSecret: boolean;
  cwd: string;
  runtime: RuntimeTarget;
  risk: CommandRiskAssessment;
  decision: ApprovalDecision;
  requestedAt: string;
  /** มีเฉพาะรายการที่ผูกกับ Backend จริง: session/preflight แล้ว รอ Admin Approval รายคำสั่ง */
  workspaceProjectId?: string;
  relativeCwd?: string;
  commandSha256?: string;
}

export interface RuntimeHostInfo {
  hostname?: string;
  os?: string;
  shell?: string;
  cpuCount?: number;
  memoryMb?: number;
}

export interface TerminalEntry {
  id: string;
  executionId: string;
  sessionId: string;
  command: string;
  wasRedacted: boolean;
  cwd: string;
  runtime: RuntimeTarget;
  riskLevel: CommandRiskLevel;
  approvalDecision: ApprovalDecision;
  executionState: TerminalExecutionState;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  startedAt: string | null;
  endedAt: string | null;
  durationMs: number | null;
  timestamp: string;
}

export interface CommandHistoryItem {
  id: string;
  command: string;
  wasRedacted: boolean;
  cwd: string;
  runtime: RuntimeTarget;
  riskLevel: CommandRiskLevel;
  executionState: TerminalExecutionState;
  timestamp: string;
}

export interface WorkingDirectoryState {
  projectId: string | null;
  folder: FileFolder | null;
  selectedFileId: string | null;
  path: string;
}


