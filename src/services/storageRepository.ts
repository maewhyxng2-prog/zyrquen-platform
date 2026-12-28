import { DEMO_SEED_SNAPSHOT } from '../data/demoSeed';
import type { ZyrquenSnapshot } from '../types/zyrquen';

const STORAGE_KEY = 'zyrquen.workspace.demo.v1';

/**
 * สัญญาการเชื่อมต่อชั้นข้อมูล (Repository Interface)
 * ออกแบบไว้เพื่อให้สลับเป็น REST / GraphQL API Client จริงในอนาคตได้
 * โดยไม่ต้องแก้ไขโครงสร้าง UI Components
 */
export interface IZyrquenRepository {
  readonly mode: 'local-demo';
  loadSnapshot(): ZyrquenSnapshot;
  saveSnapshot(snapshot: ZyrquenSnapshot): void;
  resetToDemoSeed(): ZyrquenSnapshot;
}

function cloneSeed(): ZyrquenSnapshot {
  return JSON.parse(JSON.stringify(DEMO_SEED_SNAPSHOT)) as ZyrquenSnapshot;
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

class LocalDemoRepository implements IZyrquenRepository {
  readonly mode = 'local-demo' as const;

  loadSnapshot(): ZyrquenSnapshot {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) {
        const seed = cloneSeed();
        this.saveSnapshot(seed);
        return seed;
      }
      const parsed: unknown = JSON.parse(raw);
      if (isValidSnapshot(parsed)) {
        return parsed;
      }
    } catch {
      // Fallback cleanly to in-memory seed when storage is unavailable
    }
    return cloneSeed();
  }

  saveSnapshot(snapshot: ZyrquenSnapshot): void {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot));
    } catch {
      // Storage quota or privacy mode fallback — UI continues working in memory
    }
  }

  resetToDemoSeed(): ZyrquenSnapshot {
    const seed = cloneSeed();
    this.saveSnapshot(seed);
    return seed;
  }
}

export const zyrquenRepository: IZyrquenRepository = new LocalDemoRepository();
