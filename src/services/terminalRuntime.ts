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
    supportsStreaming: true,
    supportsCancellation: true,
    processIsolation: true,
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

export const TERMINAL_RUNTIMES: Record<RuntimeTarget, ITerminalRuntime> = {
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
