import type { UserPreferences, ZyrquenSnapshot } from '../types/zyrquen';
import type { WorkspaceSnapshot } from './workspaceApi';

export interface RemoteWorkspaceDeps {
  getAccessToken: () => string | null;
  fetchSnapshot: (token: string) => Promise<WorkspaceSnapshot>;
  savePreferences: (token: string, preferences: UserPreferences) => Promise<unknown>;
  adapt: (snapshot: WorkspaceSnapshot) => ZyrquenSnapshot;
}

export interface RemoteWorkspaceLoadResult {
  snapshot: ZyrquenSnapshot;
  initializedPreferences: boolean;
}

export class RemoteWorkspaceError extends Error {
  readonly code: string;

  constructor(code: string) {
    super(code);
    this.name = 'RemoteWorkspaceError';
    this.code = code;
  }
}

export async function loadRemoteWorkspace(
  deps: RemoteWorkspaceDeps,
  fallbackPreferences: UserPreferences,
): Promise<RemoteWorkspaceLoadResult> {
  const token = deps.getAccessToken()?.trim();
  if (!token) {
    throw new RemoteWorkspaceError('AUTH_SESSION_REQUIRED');
  }

  try {
    let remote = await deps.fetchSnapshot(token);
    let initializedPreferences = false;

    if (remote.preferences === null) {
      await deps.savePreferences(token, fallbackPreferences);
      initializedPreferences = true;
      remote = await deps.fetchSnapshot(token);
      if (remote.preferences === null) {
        throw new RemoteWorkspaceError('REMOTE_PREFERENCES_NOT_INITIALIZED');
      }
    }

    return {
      snapshot: deps.adapt(remote),
      initializedPreferences,
    };
  } catch (error) {
    if (error instanceof RemoteWorkspaceError) {
      throw error;
    }
    throw new RemoteWorkspaceError(
      error instanceof Error && error.message
        ? error.message
        : 'REMOTE_WORKSPACE_LOAD_FAILED',
    );
  }
}
