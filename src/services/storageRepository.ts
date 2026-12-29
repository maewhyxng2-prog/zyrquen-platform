import type { ZyrquenSnapshot } from '../types/zyrquen';

const STORAGE_KEY = 'zyrquen.workspace.v3';
const PREVIOUS_STORAGE_KEY = 'zyrquen.workspace.v2';
const LEGACY_DEMO_STORAGE_KEY = 'zyrquen.workspace.demo.v1';

export interface IZyrquenRepository {
  readonly mode: 'local';
  loadSnapshot(): ZyrquenSnapshot;
  saveSnapshot(snapshot: ZyrquenSnapshot): void;
  clearSnapshot(): ZyrquenSnapshot;
}

function emptySnapshot(): ZyrquenSnapshot {
  return {
    projects: [],
    files: [],
    resources: [],
    activities: [],
    preferences: {
      displayName: '',
      roleLabel: '',
      defaultRoute: 'home',
      sidebarCollapsedByDefault: false,
      compactDensity: false,
      reduceMotion: false,
      storageQuotaBytes: 5 * 1024 * 1024 * 1024,
    },
  };
}

function sanitizeSnapshot(snapshot: ZyrquenSnapshot): ZyrquenSnapshot {
  const empty = emptySnapshot();
  const isDemoPreferences =
    snapshot.preferences.displayName === 'ผู้ใช้งานต้นแบบ';
  return {
    projects: snapshot.projects.filter((item) => !item.isDemoData),
    files: snapshot.files.filter((item) => !item.isDemoData),
    resources: snapshot.resources.filter((item) => !item.isDemoData),
    activities: snapshot.activities.filter((item) => !item.isDemoData),
    preferences: {
      ...empty.preferences,
      ...snapshot.preferences,
      displayName: isDemoPreferences ? '' : snapshot.preferences.displayName,
      roleLabel: isDemoPreferences ? '' : snapshot.preferences.roleLabel,
    },
  };
}

function isValidSnapshot(value: unknown): value is ZyrquenSnapshot {
  if (!value || typeof value !== 'object') return false;
  const candidate = value as Partial<ZyrquenSnapshot>;
  return (
    Array.isArray(candidate.projects) &&
    Array.isArray(candidate.files) &&
    Array.isArray(candidate.resources) &&
    Array.isArray(candidate.activities) &&
    Boolean(candidate.preferences && typeof candidate.preferences === 'object')
  );
}

function browserStorage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null;
  }
}

class LocalRepository implements IZyrquenRepository {
  readonly mode = 'local' as const;

  loadSnapshot(): ZyrquenSnapshot {
    const storage = browserStorage();
    if (!storage) return emptySnapshot();
    try {
      const raw = storage.getItem(STORAGE_KEY) ?? storage.getItem(PREVIOUS_STORAGE_KEY);
      storage.removeItem(PREVIOUS_STORAGE_KEY);
      const legacyRaw = storage.getItem(LEGACY_DEMO_STORAGE_KEY);
      if (legacyRaw !== null) storage.removeItem(LEGACY_DEMO_STORAGE_KEY);
      if (raw) {
        const parsed: unknown = JSON.parse(raw);
        if (isValidSnapshot(parsed)) {
          const clean = sanitizeSnapshot(parsed);
          this.saveSnapshot(clean);
          return clean;
        }
      }
      if (legacyRaw) {
        const parsed: unknown = JSON.parse(legacyRaw);
        if (isValidSnapshot(parsed)) {
          const migrated = sanitizeSnapshot(parsed);
          this.saveSnapshot(migrated);
          return migrated;
        }
      }
    } catch {
      return emptySnapshot();
    }
    const empty = emptySnapshot();
    this.saveSnapshot(empty);
    return empty;
  }

  saveSnapshot(snapshot: ZyrquenSnapshot): void {
    try {
      browserStorage()?.setItem(
        STORAGE_KEY, JSON.stringify(sanitizeSnapshot(snapshot)));
    } catch {
      // Storage unavailable: UI continues with in-memory state only.
    }
  }

  clearSnapshot(): ZyrquenSnapshot {
    const empty = emptySnapshot();
    try {
      browserStorage()?.removeItem(PREVIOUS_STORAGE_KEY);
      browserStorage()?.removeItem(LEGACY_DEMO_STORAGE_KEY);
    } catch {
      // Ignore storage cleanup failure.
    }
    this.saveSnapshot(empty);
    return empty;
  }
}

export const zyrquenRepository: IZyrquenRepository = new LocalRepository();
