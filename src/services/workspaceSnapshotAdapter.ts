import { WorkspaceApiError, type WorkspaceSnapshot } from './workspaceApi';
import type {
  ActivityCategory,
  ActivityEntry,
  ChecklistItem,
  FileFolder,
  FileFormat,
  Project,
  ProjectStatus,
  ResourceCategory,
  ResourceItem,
  RouteKey,
  UserPreferences,
  WorkspaceFile,
  ZyrquenSnapshot,
} from '../types/zyrquen';

type JsonRecord = Record<string, unknown>;

function invalid(context: string): never {
  throw new WorkspaceApiError(
    'WORKSPACE_SNAPSHOT_INVALID',
    0,
    'WORKSPACE_SNAPSHOT_INVALID: ' + context,
  );
}

function reqString(
  record: JsonRecord,
  key: string,
  context: string,
  nonEmpty = false,
): string {
  const value = record[key];
  if (typeof value !== 'string') invalid(context + '.' + key);
  if (nonEmpty && !value.trim()) invalid(context + '.' + key);
  return value;
}

function reqBoolean(record: JsonRecord, key: string, context: string): boolean {
  const value = record[key];
  if (typeof value !== 'boolean') invalid(context + '.' + key);
  return value;
}

function reqNumber(record: JsonRecord, key: string, context: string): number {
  const value = record[key];
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) {
    invalid(context + '.' + key);
  }
  return value;
}

function reqEnum<T extends string>(
  record: JsonRecord,
  key: string,
  allowed: readonly T[],
  context: string,
): T {
  const value = record[key];
  if (typeof value !== 'string' || !allowed.includes(value as T)) {
    invalid(context + '.' + key);
  }
  return value as T;
}

function reqRealData(record: JsonRecord, context: string): false {
  const isDemoData = reqBoolean(record, 'isDemoData', context);
  if (isDemoData) {
    throw new WorkspaceApiError(
      'WORKSPACE_DEMO_DATA_REJECTED',
      0,
      'WORKSPACE_DEMO_DATA_REJECTED: ' + context,
    );
  }
  return false;
}

function parseProject(record: JsonRecord, index: number): Project {
  const context = 'projects[' + index + ']';
  return {
    id: reqString(record, 'id', context, true),
    name: reqString(record, 'name', context, true),
    description: reqString(record, 'description', context),
    category: reqString(record, 'category', context),
    status: reqEnum<ProjectStatus>(
      record,
      'status',
      ['draft', 'active', 'paused', 'completed'],
      context,
    ),
    owner: reqString(record, 'owner', context),
    createdAt: reqString(record, 'createdAt', context, true),
    updatedAt: reqString(record, 'updatedAt', context, true),
    isDemoData: reqRealData(record, context),
  };
}

function parseFile(record: JsonRecord, index: number): WorkspaceFile {
  const context = 'files[' + index + ']';
  let checklist: ChecklistItem[] | undefined;
  if (record.checklist !== undefined) {
    if (!Array.isArray(record.checklist)) invalid(context + '.checklist');
    checklist = record.checklist.map((item, itemIndex) => {
      const itemContext = context + '.checklist[' + itemIndex + ']';
      if (!item || typeof item !== 'object' || Array.isArray(item)) {
        invalid(itemContext);
      }
      const itemRecord = item as JsonRecord;
      return {
        id: reqString(itemRecord, 'id', itemContext, true),
        text: reqString(itemRecord, 'text', itemContext),
        done: reqBoolean(itemRecord, 'done', itemContext),
      };
    });
  }
  return {
    id: reqString(record, 'id', context, true),
    projectId: reqString(record, 'projectId', context, true),
    name: reqString(record, 'name', context, true),
    folder: reqEnum<FileFolder>(
      record,
      'folder',
      ['documents', 'datasets', 'templates', 'notes'],
      context,
    ),
    format: reqEnum<FileFormat>(
      record,
      'format',
      ['markdown', 'csv', 'json', 'checklist', 'text'],
      context,
    ),
    sizeBytes: reqNumber(record, 'sizeBytes', context),
    content: reqString(record, 'content', context),
    ...(checklist !== undefined ? { checklist } : {}),
    updatedAt: reqString(record, 'updatedAt', context, true),
    createdAt: reqString(record, 'createdAt', context, true),
    isDemoData: reqRealData(record, context),
  };
}

function parseResource(record: JsonRecord, index: number): ResourceItem {
  const context = 'resources[' + index + ']';
  const projectId = record.projectId;
  if (projectId !== null && (typeof projectId !== 'string' || !projectId.trim())) {
    invalid(context + '.projectId');
  }
  return {
    id: reqString(record, 'id', context, true),
    name: reqString(record, 'name', context, true),
    category: reqEnum<ResourceCategory>(
      record,
      'category',
      ['document', 'dataset', 'template', 'reference'],
      context,
    ),
    format: reqString(record, 'format', context, true),
    sizeBytes: reqNumber(record, 'sizeBytes', context),
    description: reqString(record, 'description', context),
    projectId: projectId as string | null,
    contentPreview: reqString(record, 'contentPreview', context),
    addedAt: reqString(record, 'addedAt', context, true),
    isDemoData: reqRealData(record, context),
  };
}

function parseActivity(record: JsonRecord, index: number): ActivityEntry {
  const context = 'activities[' + index + ']';
  return {
    id: reqString(record, 'id', context, true),
    title: reqString(record, 'title', context, true),
    detail: reqString(record, 'detail', context),
    category: reqEnum<ActivityCategory>(
      record,
      'category',
      ['project', 'file', 'resource', 'tool', 'settings'],
      context,
    ),
    ...(record.projectId !== undefined
      ? { projectId: reqString(record, 'projectId', context, true) }
      : {}),
    timestamp: reqString(record, 'timestamp', context, true),
    isDemoData: reqRealData(record, context),
  };
}

function parsePreferences(record: JsonRecord | null): UserPreferences {
  if (record === null) {
    throw new WorkspaceApiError(
      'WORKSPACE_PREFERENCES_NOT_INITIALIZED',
      0,
      'WORKSPACE_PREFERENCES_NOT_INITIALIZED: ยังไม่มี preferences ของผู้ใช้ใน Workspace',
    );
  }
  const context = 'preferences';
  const storageQuotaBytes = reqNumber(record, 'storageQuotaBytes', context);
  if (storageQuotaBytes <= 0) invalid(context + '.storageQuotaBytes');
  return {
    displayName: reqString(record, 'displayName', context, true),
    roleLabel: reqString(record, 'roleLabel', context),
    defaultRoute: reqEnum<RouteKey>(
      record,
      'defaultRoute',
      ['home', 'projects', 'workspace', 'terminal', 'resources', 'tools', 'activity', 'settings'],
      context,
    ),
    sidebarCollapsedByDefault: reqBoolean(record, 'sidebarCollapsedByDefault', context),
    compactDensity: reqBoolean(record, 'compactDensity', context),
    reduceMotion: reqBoolean(record, 'reduceMotion', context),
    storageQuotaBytes,
  };
}

export function toZyrquenSnapshot(snapshot: WorkspaceSnapshot): ZyrquenSnapshot {
  return {
    projects: snapshot.projects.map(parseProject),
    files: snapshot.files.map(parseFile),
    resources: snapshot.resources.map(parseResource),
    activities: snapshot.activities.map(parseActivity),
    preferences: parsePreferences(snapshot.preferences),
  };
}
