import type {
  ActivityEntry,
  Project,
  ResourceItem,
  UserPreferences,
  WorkspaceFile,
  ZyrquenSnapshot,
} from '../types/zyrquen';
import {
  createWorkspaceActivity,
  createWorkspaceProject,
  deleteWorkspaceFile,
  deleteWorkspaceProject,
  deleteWorkspaceResource,
  saveWorkspaceFile,
  saveWorkspacePreferences,
  saveWorkspaceResource,
  updateWorkspaceProject,
} from './workspaceApi';

export type WorkspaceSyncOperation =
  | { type: 'createProject'; project: Project }
  | { type: 'updateProject'; projectId: string; project: Project }
  | { type: 'deleteProject'; projectId: string }
  | { type: 'saveFile'; file: WorkspaceFile }
  | { type: 'deleteFile'; fileId: string }
  | { type: 'saveResource'; resource: ResourceItem }
  | { type: 'deleteResource'; resourceId: string }
  | { type: 'savePreferences'; preferences: UserPreferences }
  | { type: 'createActivity'; activity: ActivityEntry };

export interface WorkspaceSyncDeps {
  createProject: (project: Project) => Promise<unknown>;
  updateProject: (projectId: string, project: Project) => Promise<unknown>;
  deleteProject: (projectId: string) => Promise<unknown>;
  saveFile: (file: WorkspaceFile) => Promise<unknown>;
  deleteFile: (fileId: string) => Promise<unknown>;
  saveResource: (resource: ResourceItem) => Promise<unknown>;
  deleteResource: (resourceId: string) => Promise<unknown>;
  savePreferences: (preferences: UserPreferences) => Promise<unknown>;
  createActivity: (activity: ActivityEntry) => Promise<unknown>;
}

export class WorkspaceSyncError extends Error {
  readonly code: string;
  readonly completedOperations: number;
  readonly operationType: WorkspaceSyncOperation['type'];

  constructor(
    code: string,
    completedOperations: number,
    operationType: WorkspaceSyncOperation['type'],
  ) {
    super(code);
    this.name = 'WorkspaceSyncError';
    this.code = code;
    this.completedOperations = completedOperations;
    this.operationType = operationType;
  }
}

function indexById<T extends { id: string }>(items: T[]): Map<string, T> {
  return new Map(items.map((item) => [item.id, item]));
}

function changed<T>(before: T, after: T): boolean {
  return JSON.stringify(before) !== JSON.stringify(after);
}

export function planSnapshotSync(
  previous: ZyrquenSnapshot,
  next: ZyrquenSnapshot,
): WorkspaceSyncOperation[] {
  const operations: WorkspaceSyncOperation[] = [];

  const prevProjects = indexById(previous.projects);
  const nextProjects = indexById(next.projects);
  const prevFiles = indexById(previous.files);
  const nextFiles = indexById(next.files);
  const prevResources = indexById(previous.resources);
  const nextResources = indexById(next.resources);
  const prevActivities = indexById(previous.activities);

  for (const project of next.projects) {
    const before = prevProjects.get(project.id);
    if (!before) operations.push({ type: 'createProject', project });
    else if (changed(before, project)) {
      operations.push({ type: 'updateProject', projectId: project.id, project });
    }
  }

  for (const file of next.files) {
    const before = prevFiles.get(file.id);
    if (!before || changed(before, file)) operations.push({ type: 'saveFile', file });
  }

  for (const resource of next.resources) {
    const before = prevResources.get(resource.id);
    if (!before || changed(before, resource)) {
      operations.push({ type: 'saveResource', resource });
    }
  }

  if (changed(previous.preferences, next.preferences)) {
    operations.push({ type: 'savePreferences', preferences: next.preferences });
  }

  for (const activity of next.activities) {
    if (!prevActivities.has(activity.id)) {
      operations.push({ type: 'createActivity', activity });
    }
  }

  for (const file of previous.files) {
    if (!nextFiles.has(file.id)) operations.push({ type: 'deleteFile', fileId: file.id });
  }
  for (const resource of previous.resources) {
    if (!nextResources.has(resource.id)) {
      operations.push({ type: 'deleteResource', resourceId: resource.id });
    }
  }
  for (const project of previous.projects) {
    if (!nextProjects.has(project.id)) {
      operations.push({ type: 'deleteProject', projectId: project.id });
    }
  }

  return operations;
}

async function runOperation(
  operation: WorkspaceSyncOperation,
  deps: WorkspaceSyncDeps,
): Promise<void> {
  switch (operation.type) {
    case 'createProject':
      await deps.createProject(operation.project);
      return;
    case 'updateProject':
      await deps.updateProject(operation.projectId, operation.project);
      return;
    case 'deleteProject':
      await deps.deleteProject(operation.projectId);
      return;
    case 'saveFile':
      await deps.saveFile(operation.file);
      return;
    case 'deleteFile':
      await deps.deleteFile(operation.fileId);
      return;
    case 'saveResource':
      await deps.saveResource(operation.resource);
      return;
    case 'deleteResource':
      await deps.deleteResource(operation.resourceId);
      return;
    case 'savePreferences':
      await deps.savePreferences(operation.preferences);
      return;
    case 'createActivity':
      await deps.createActivity(operation.activity);
      return;
  }
}

export async function applySnapshotSync(
  operations: WorkspaceSyncOperation[],
  deps: WorkspaceSyncDeps,
): Promise<{ completedOperations: number }> {
  let completed = 0;
  for (const operation of operations) {
    try {
      await runOperation(operation, deps);
      completed += 1;
    } catch (error) {
      throw new WorkspaceSyncError(
        error instanceof Error && error.message ? error.message : 'WORKSPACE_SYNC_FAILED',
        completed,
        operation.type,
      );
    }
  }
  return { completedOperations: completed };
}

export interface WorkspaceSyncApi {
  createProject: typeof createWorkspaceProject;
  updateProject: typeof updateWorkspaceProject;
  deleteProject: typeof deleteWorkspaceProject;
  saveFile: typeof saveWorkspaceFile;
  deleteFile: typeof deleteWorkspaceFile;
  saveResource: typeof saveWorkspaceResource;
  deleteResource: typeof deleteWorkspaceResource;
  savePreferences: typeof saveWorkspacePreferences;
  createActivity: typeof createWorkspaceActivity;
}

const defaultWorkspaceSyncApi: WorkspaceSyncApi = {
  createProject: createWorkspaceProject,
  updateProject: updateWorkspaceProject,
  deleteProject: deleteWorkspaceProject,
  saveFile: saveWorkspaceFile,
  deleteFile: deleteWorkspaceFile,
  saveResource: saveWorkspaceResource,
  deleteResource: deleteWorkspaceResource,
  savePreferences: saveWorkspacePreferences,
  createActivity: createWorkspaceActivity,
};

function asRecord(value: unknown): Record<string, unknown> {
  return value as Record<string, unknown>;
}

export function createWorkspaceSyncDeps(
  getAccessToken: () => string | null,
  api: WorkspaceSyncApi = defaultWorkspaceSyncApi,
): WorkspaceSyncDeps {
  const token = (): string => {
    const value = getAccessToken()?.trim();
    if (!value) {
      throw new Error('AUTH_SESSION_REQUIRED');
    }
    return value;
  };

  return {
    createProject: async (project) => api.createProject(token(), asRecord(project)),
    updateProject: async (projectId, project) =>
      api.updateProject(token(), projectId, asRecord(project)),
    deleteProject: async (projectId) => api.deleteProject(token(), projectId),
    saveFile: async (file) => api.saveFile(token(), file.id, asRecord(file)),
    deleteFile: async (fileId) => api.deleteFile(token(), fileId),
    saveResource: async (resource) =>
      api.saveResource(token(), resource.id, asRecord(resource)),
    deleteResource: async (resourceId) => api.deleteResource(token(), resourceId),
    savePreferences: async (preferences) =>
      api.savePreferences(token(), asRecord(preferences)),
    createActivity: async (activity) => api.createActivity(token(), asRecord(activity)),
  };
}
