import { HttpJsonTimeoutError, requestJson as requestJsonTransport } from './httpJson';
import type {
  ResourceLimits,
  RuntimeConnectionState,
  RuntimeHostInfo,
  RuntimeTarget,
  TerminalExecutionState,
} from '../types/zyrquen';
import { DEFAULT_RESOURCE_LIMITS } from '../utils/commandPolicy';

export interface TerminalOutputChunk {
  stream: 'stdout' | 'stderr';
  text: string;
  timestamp: string;
}

export interface TerminalExecuteRequest {
  executionId: string;
  sessionId: string;
  command: string;
  cwd: string;
  workspaceProjectId: string;
  approvalToken?: string;
  limits: ResourceLimits;
  signal?: AbortSignal;
  onChunk?: (chunk: TerminalOutputChunk) => void;
}

export interface TerminalExecuteResult {
  executionState: TerminalExecutionState;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  startedAt: string | null;
  endedAt: string | null;
  durationMs: number | null;
}

export interface TerminalRuntimeCapabilities {
  supportsStreaming: boolean;
  supportsCancellation: boolean;
  processIsolation: boolean;
  backendAuthRequired: boolean;
}

/**
 * สัญญาการเชื่อมต่อ Shell Backend จริงสำหรับอนาคต
 * แยก Local Runtime และ Cloud Runtime ออกจาก Frontend อย่างชัดเจน
 * - ใช้ Session ID และ Execution ID ทุกรายการ
 * - รองรับ Streaming stdout/stderr แบบแยกช่องทาง
 * - รองรับ Timeout, Cancellation และ Resource Limits
 * - Backend ต้องตรวจสอบสิทธิ์และอนุมัติซ้ำทุกครั้ง (ห้ามเชื่อ Frontend อย่างเดียว)
 */
export interface ITerminalRuntime {
  readonly target: RuntimeTarget;
  readonly displayName: string;
  readonly description: string;
  readonly requiredBridgeNote: string;
  readonly capabilities: TerminalRuntimeCapabilities;
  readonly defaultLimits: ResourceLimits;
  getConnectionState(): RuntimeConnectionState;
  getHostInfo(): RuntimeHostInfo | null;
  execute(request: TerminalExecuteRequest): Promise<TerminalExecuteResult>;
  stop(sessionId: string, executionId: string): Promise<void>;
}

class DisconnectedRuntimeAdapter implements ITerminalRuntime {
  readonly capabilities: TerminalRuntimeCapabilities = {
    supportsStreaming: false,
    supportsCancellation: false,
    processIsolation: false,
    backendAuthRequired: true,
  };

  readonly defaultLimits: ResourceLimits = DEFAULT_RESOURCE_LIMITS;

  constructor(
    public readonly target: RuntimeTarget,
    public readonly displayName: string,
    public readonly description: string,
    public readonly requiredBridgeNote: string
  ) {}

  getConnectionState(): RuntimeConnectionState {
    return 'NOT_CONNECTED';
  }

  getHostInfo(): RuntimeHostInfo | null {
    return null;
  }

  async execute(request: TerminalExecuteRequest): Promise<TerminalExecuteResult> {
    if (request.signal?.aborted) {
      return {
        executionState: 'STOPPED',
        stdout: '',
        stderr: 'ยกเลิกคำสั่งก่อนส่งไปยัง Runtime',
        exitCode: null,
        startedAt: null,
        endedAt: null,
        durationMs: null,
      };
    }

    return {
      executionState: 'NOT CONNECTED',
      stdout: '',
      stderr:
        this.target === 'local'
          ? 'NOT CONNECTED: ยังไม่มี Local Shell Backend เชื่อมต่ออยู่ จึงปิดการ Execute และไม่จำลองผลลัพธ์คำสั่ง'
          : 'NOT CONNECTED: ยังไม่มี Cloud Execution Worker เชื่อมต่ออยู่ จึงปิดการ Execute และไม่จำลองผลลัพธ์คำสั่ง',
      exitCode: null,
      startedAt: null,
      endedAt: null,
      durationMs: null,
    };
  }

  async stop(_sessionId: string, _executionId: string): Promise<void> {
    // No backend process is active while runtime is NOT_CONNECTED
  }
}

class BackendRuntimeAdapter implements ITerminalRuntime {
  readonly target = 'backend' as const;
  readonly displayName = 'Backend Worker';
  readonly description =
    'Execute ผ่าน Isolated Worker ฝั่ง Backend หลัง session, preflight และ Admin Approval รายคำสั่ง';
  readonly requiredBridgeNote =
    'Execute ได้เฉพาะเมื่อ Backend status ยืนยัน gate ทุกตัวผ่านจริง และ Admin Approval รายคำสั่งถูก claim แล้วเท่านั้น';
  readonly capabilities: TerminalRuntimeCapabilities = {
    supportsStreaming: true,
    supportsCancellation: true,
    processIsolation: false,
    backendAuthRequired: true,
  };
  readonly defaultLimits: ResourceLimits = DEFAULT_RESOURCE_LIMITS;

  getConnectionState(): RuntimeConnectionState {
    // สถานะจริงมาจาก /api/terminal/status ที่ TerminalView ดึงเอง adapter ไม่เคลมว่า connected
    return 'NOT_CONNECTED';
  }

  getHostInfo(): RuntimeHostInfo | null {
    return null;
  }

  async execute(): Promise<TerminalExecuteResult> {
    return {
      executionState: 'BLOCKED',
      stdout: '',
      stderr: 'Backend Worker ต้องผ่าน session, preflight และ Admin Approval รายคำสั่งก่อน Execute',
      exitCode: null,
      startedAt: null,
      endedAt: null,
      durationMs: null,
    };
  }

  async stop(): Promise<void> {
    // Backend ยังไม่มี endpoint ยกเลิกงานที่กำลังรัน
  }
}

export const TERMINAL_RUNTIMES: Record<RuntimeTarget, ITerminalRuntime> = {
  backend: new BackendRuntimeAdapter(),
  local: new DisconnectedRuntimeAdapter(
    'local',
    'Local Runtime',
    'เชื่อมต่อกับ Shell Backend จริงบนเครื่องที่ได้รับอนุญาต พร้อมตรวจสอบ Session และสิทธิ์ฝั่ง Backend',
    'ต้องติดตั้งและเปิดใช้งาน Local Runtime Bridge พร้อมระบบยืนยันตัวตน (Signed Session Token) ก่อนเปิดการ Execute'
  ),
  cloud: new DisconnectedRuntimeAdapter(
    'cloud',
    'Cloud Runtime',
    'เชื่อมต่อกับ Isolated Cloud Execution Worker แยก Session/Execution และจำกัด CPU, RAM, เวลา, Disk',
    'ต้องตั้งค่า Cloud Execution Backend Endpoint (HTTPS/WSS) และ Process Sandbox Isolation ก่อนเปิดการ Execute'
  ),
};

export interface BackendTerminalStatus {
  ok: boolean;
  controlPlane: string;
  authentication: string;
  worker: string;
  execution: string;
  executionAllowed: boolean;
  approved: boolean;
  resourceLimitsEnforced: boolean;
  capabilities: Record<string, boolean>;
  blockers: string[];
  persistence: { configured: boolean; connected: boolean; reason?: string };
}

const BACKEND_STATUS_CACHE_TTL_MS = 1_000;
let backendStatusCache: { value: BackendTerminalStatus; expiresAt: number } | null = null;
let backendStatusRequest: Promise<BackendTerminalStatus> | null = null;

function abortError(): Error {
  const error = new Error('AbortError');
  error.name = 'AbortError';
  return error;
}

function withAbort<T>(promise: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return promise;
  if (signal.aborted) return Promise.reject(abortError());
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(abortError());
    signal.addEventListener('abort', onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener('abort', onAbort);
        resolve(value);
      },
      (error) => {
        signal.removeEventListener('abort', onAbort);
        reject(error);
      },
    );
  });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export async function fetchBackendTerminalStatus(
  signal?: AbortSignal
): Promise<BackendTerminalStatus> {
  const now = Date.now();
  if (backendStatusCache && backendStatusCache.expiresAt > now) {
    return withAbort(Promise.resolve(backendStatusCache.value), signal);
  }

  if (!backendStatusRequest) {
    backendStatusRequest = (async () => {
      try {
        const result = await requestJsonTransport('/api/terminal/status', { method: 'GET' }, { timeoutMs: 5000 });
        if (!result.ok) {
          throw new Error(`BACKEND_STATUS_HTTP_${result.status}`);
        }
        const status = parseBackendTerminalStatus(result.data);
        backendStatusCache = { value: status, expiresAt: Date.now() + BACKEND_STATUS_CACHE_TTL_MS };
        return status;
      } catch (error) {
        if (error instanceof HttpJsonTimeoutError) throw new Error('BACKEND_STATUS_TIMEOUT');
        throw error;
      } finally {
        backendStatusRequest = null;
      }
    })();
  }

  return withAbort(backendStatusRequest, signal);
}

/** Reset only for deterministic unit tests; production callers should not use this. */
export function clearBackendTerminalStatusCacheForTests(): void {
  backendStatusCache = null;
  backendStatusRequest = null;
}

export function parseBackendTerminalStatus(data: unknown): BackendTerminalStatus {
  if (!isRecord(data)) throw new Error('BACKEND_STATUS_INVALID');
  for (const key of ['controlPlane', 'authentication', 'worker', 'execution'] as const) {
    if (typeof data[key] !== 'string') throw new Error('BACKEND_STATUS_INVALID');
  }
  for (const key of ['ok', 'executionAllowed', 'approved', 'resourceLimitsEnforced'] as const) {
    if (typeof data[key] !== 'boolean') throw new Error('BACKEND_STATUS_INVALID');
  }
  if (!Array.isArray(data.blockers) || !data.blockers.every((b) => typeof b === 'string')) {
    throw new Error('BACKEND_STATUS_INVALID');
  }
  if (!isRecord(data.capabilities) || !Object.values(data.capabilities).every((v) => typeof v === 'boolean')) {
    throw new Error('BACKEND_STATUS_INVALID');
  }
  if (
    !isRecord(data.persistence) ||
    typeof data.persistence.configured !== 'boolean' ||
    typeof data.persistence.connected !== 'boolean'
  ) {
    throw new Error('BACKEND_STATUS_INVALID');
  }
  return data as unknown as BackendTerminalStatus;
}
