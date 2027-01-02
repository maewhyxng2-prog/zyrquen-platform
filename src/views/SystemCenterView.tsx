import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  Lock,
  RefreshCw,
  Server,
  ShieldAlert,
  Workflow,
} from 'lucide-react';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import { fetchBackendTerminalStatus, type BackendTerminalStatus } from '../services/terminalRuntime';
import { fetchDatasetSummary, type DatasetSummaryResponse } from '../services/datasetApi';

type LoadState = 'loading' | 'ready' | 'partial' | 'error';

interface SystemCenterViewProps {
  onOpenDatasets?: () => void;
}

const PERSISTENCE_REASON_GUIDE: Record<string, { label: string; fix: string }> = {
  TLS_ERROR: {
    label: 'การเชื่อมต่อ TLS/SSL ไม่ผ่าน',
    fix: 'ตรวจสอบค่า DATABASE_SSL (รองรับ true หรือ require) และใบรับรองของเซิร์ฟเวอร์ PostgreSQL',
  },
  AUTH_FAILED: {
    label: 'ชื่อผู้ใช้หรือรหัสผ่านฐานข้อมูลไม่ถูกต้อง',
    fix: 'ตรวจสอบ SQL_USER/SQL_PASSWORD หรือข้อมูลยืนยันตัวตนใน DATABASE_URL',
  },
  CONNECTION_REFUSED: {
    label: 'เซิร์ฟเวอร์ปฏิเสธการเชื่อมต่อ',
    fix: 'ตรวจสอบว่า PostgreSQL หรือ Unix Socket ของ Cloud SQL เปิดทำงานอยู่และพอร์ตถูกต้อง',
  },
  CONNECTION_TIMEOUT: {
    label: 'หมดเวลาเชื่อมต่อฐานข้อมูล',
    fix: 'ตรวจสอบเครือข่าย ไฟร์วอลล์ หรือว่า Cloud SQL instance กำลังตื่นจากโหมดพักตัว',
  },
  NETWORK_UNREACHABLE: {
    label: 'ไม่สามารถเข้าถึงโฮสต์ฐานข้อมูลได้',
    fix: 'ใน AI Studio ไม่รองรับการเชื่อมต่อไปยังฐานข้อมูลภายนอกผ่าน TCP โดยตรง ให้ใช้ Cloud SQL (Unix Socket) แทน',
  },
  DATABASE_NOT_FOUND: {
    label: 'ไม่พบชื่อฐานข้อมูลที่ระบุ',
    fix: 'ตรวจสอบ SQL_DB_NAME หรือชื่อฐานข้อมูลท้าย DATABASE_URL ให้ตรงกับที่สร้างไว้',
  },
  PERMISSION_DENIED: {
    label: 'สิทธิ์ของบัญชีฐานข้อมูลไม่เพียงพอ',
    fix: 'ให้สิทธิ์อ่าน/เขียน (และ CREATE สำหรับตารางเริ่มต้น) กับบัญชีที่ใช้รันเซิร์ฟเวอร์',
  },
  INVALID_DATABASE_URL: {
    label: 'รูปแบบ DATABASE_URL ไม่ถูกต้อง',
    fix: 'ใช้รูปแบบ postgresql://user:pass@host:5432/db หรือใช้ตัวแปร SQL_HOST/SQL_USER/SQL_DB_NAME ของ Cloud SQL',
  },
  CONNECTION_FAILED: {
    label: 'เชื่อมต่อฐานข้อมูลไม่สำเร็จ',
    fix: 'ตรวจสอบ log ฝั่งเซิร์ฟเวอร์และยืนยันการตั้งค่า Cloud SQL หรือ DATABASE_URL',
  },
};

function getBlockerFixGuide(blocker: string, persistenceReason?: string): string {
  if (blocker === 'PERSISTENCE_NOT_CONNECTED' && persistenceReason) {
    return PERSISTENCE_REASON_GUIDE[persistenceReason]?.fix ?? PERSISTENCE_REASON_GUIDE.CONNECTION_FAILED.fix;
  }
  switch (blocker) {
    case 'AUTH_NOT_CONFIGURED':
      return 'ตั้งค่า ZYRQUEN_AUTH_ISSUER, ZYRQUEN_AUTH_JWKS_URL, ZYRQUEN_AUTH_AUDIENCE และ ZYRQUEN_AUTH_CLIENT_ID สำหรับ OIDC';
    case 'PERSISTENCE_NOT_CONFIGURED':
      return 'เชื่อมต่อ Cloud SQL (SQL_HOST, SQL_USER, SQL_DB_NAME) หรือกำหนด DATABASE_URL';
    case 'PERSISTENCE_NOT_CONNECTED':
      return 'ตรวจสอบสถานะ PostgreSQL และ log การเชื่อมต่อของเซิร์ฟเวอร์ก่อนลองใหม่';
    case 'WORKSPACE_ROOT_NOT_CONFIGURED':
      return 'กำหนด path สัมบูรณ์ให้ ZYRQUEN_WORKSPACE_ROOT บนเครื่อง Linux Worker ที่มีสิทธิ์ชัดเจน';
    case 'ISOLATION_NOT_READY':
    case 'BWRAP_NOT_AVAILABLE':
      return 'เปิดรันบนเครื่อง Linux Worker ที่ติดตั้ง bubblewrap (bwrap) และรองรับ user namespaces';
    case 'RESOURCE_LIMITS_NOT_READY':
    case 'PRLIMIT_NOT_AVAILABLE':
      return 'ติดตั้ง util-linux (prlimit) และทดสอบด้วย npx tsx server/resourceLimitsProbe.ts';
    default:
      return 'ตรวจสอบเอกสารตั้งค่าความปลอดภัยและผล probe ล่าสุดบนเซิร์ฟเวอร์ปลายทาง';
  }
}

function StatusCard({
  title,
  value,
  detail,
  tone = 'neutral',
  icon: Icon,
}: {
  title: string;
  value: string;
  detail: string;
  tone?: 'good' | 'warning' | 'danger' | 'neutral';
  icon: typeof Activity;
}) {
  const valueTone = {
    good: 'text-emerald-300',
    warning: 'text-amber-200',
    danger: 'text-rose-300',
    neutral: 'text-[#eef2ff]',
  };
  return (
    <section className="rounded-xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-4 flex flex-col justify-between gap-2">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-medium text-[#9aa7cc]">{title}</p>
        <Icon className="h-4 w-4 text-[#7f8cb0] shrink-0" />
      </div>
      <p className={`text-lg font-semibold tabular-nums ${valueTone[tone]}`}>{value}</p>
      <p className="text-xs leading-relaxed text-[#8f9bc2]">{detail}</p>
    </section>
  );
}

export function SystemCenterView({ onOpenDatasets }: SystemCenterViewProps) {
  const [workspace, setWorkspace] = useState<WorkspaceStatus | null>(null);
  const [terminal, setTerminal] = useState<BackendTerminalStatus | null>(null);
  const [dataset, setDataset] = useState<DatasetSummaryResponse | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [terminalError, setTerminalError] = useState<string | null>(null);
  const [state, setState] = useState<LoadState>('loading');
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const requestController = useRef<AbortController | null>(null);
  const requestInFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (document.hidden || requestInFlight.current) return;

    requestInFlight.current = true;
    const controller = new AbortController();
    requestController.current = controller;
    try {
    setState((current) => (current === 'ready' || current === 'partial' ? current : 'loading'));

    const results = await Promise.allSettled([
      fetchWorkspaceStatus({ signal: controller.signal }),
      fetchBackendTerminalStatus(controller.signal),
      fetchDatasetSummary(controller.signal),
    ]);
    if (controller.signal.aborted) return;

    const [workspaceResult, terminalResult, datasetResult] = results;

    if (workspaceResult.status === 'fulfilled') {
      setWorkspace(workspaceResult.value);
      setWorkspaceError(null);
    } else {
      setWorkspace(null);
      setWorkspaceError(
        workspaceResult.reason instanceof Error
          ? workspaceResult.reason.message
          : 'WORKSPACE_STATUS_UNAVAILABLE',
      );
    }

    if (terminalResult.status === 'fulfilled') {
      setTerminal(terminalResult.value);
      setTerminalError(null);
    } else {
      setTerminal(null);
      setTerminalError(
        terminalResult.reason instanceof Error
          ? terminalResult.reason.message
          : 'TERMINAL_STATUS_UNAVAILABLE',
      );
    }

    if (datasetResult.status === 'fulfilled') {
      setDataset(datasetResult.value);
    }

    setUpdatedAt(new Date().toISOString());
    const coreResults = [workspaceResult, terminalResult];
    setState(
      coreResults.every((result) => result.status === 'fulfilled')
        ? 'ready'
        : coreResults.some((result) => result.status === 'fulfilled')
          ? 'partial'
          : 'error',
    );
    } finally {
      if (requestController.current === controller) {
        requestController.current = null;
        requestInFlight.current = false;
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    let timer: number | null = null;

    const startPolling = () => {
      if (!active || timer !== null || document.hidden) return;
      timer = window.setInterval(() => void refresh(), 20000);
    };

    const stopPolling = () => {
      if (timer !== null) {
        window.clearInterval(timer);
        timer = null;
      }
    };

    const handleVisibilityChange = () => {
      if (document.hidden) {
        stopPolling();
        return;
      }
      void refresh();
      startPolling();
    };

    if (!document.hidden) {
      void refresh();
      startPolling();
    }

    document.addEventListener('visibilitychange', handleVisibilityChange);

    return () => {
      active = false;
      stopPolling();
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      requestController.current?.abort();
    };
  }, [refresh]);

  const blockers = [...new Set([...(workspace?.blockers ?? []), ...(terminal?.blockers ?? [])])];
  const allSourcesChecked = workspace !== null && terminal !== null;
  const persistenceReady = Boolean(terminal?.persistence.connected);
  const persistenceReason = terminal?.persistence.reason ?? workspace?.persistence?.reason;
  const persistenceReasonInfo = persistenceReason
    ? PERSISTENCE_REASON_GUIDE[persistenceReason] ?? PERSISTENCE_REASON_GUIDE.CONNECTION_FAILED
    : null;
  const executionSafe = Boolean(
    terminal?.executionAllowed === true &&
      terminal.worker === 'READY' &&
      terminal.resourceLimitsEnforced === true &&
      terminal.persistence.connected === true,
  );
  const formatTime = (value: string | null) =>
    value ? new Date(value).toLocaleString('th-TH') : 'ยังไม่มีข้อมูล';

  return (
    <main className="mx-auto w-full max-w-[1440px] space-y-6 px-4 py-6 sm:px-6 text-[#eef2ff]">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[rgba(148,163,214,0.12)] pb-5">
        <div className="space-y-1.5">
          <p className="text-xs text-[#8f9bc2]">ZYRQUEN System · Live Control Plane</p>
          <h1
            className="text-2xl sm:text-3xl font-semibold tracking-tight text-white"
            style={{ fontFamily: 'var(--font-display)' }}
          >
            ศูนย์สถานะระบบ (RestoreProof)
          </h1>
          <p className="max-w-2xl text-sm leading-relaxed text-[#a1abc7]">
            แสดงเฉพาะสถานะที่ตรวจพบจริงจาก Backend API และ SHA-256 Read-back ไม่ใช้ข้อมูลจำลอง
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refresh()}
          className="inline-flex h-9 items-center gap-2 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#13192f] px-3.5 text-xs font-medium text-[#e2e8ff] hover:bg-[#1c2544] transition-colors cursor-pointer whitespace-nowrap"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${state === 'loading' ? 'animate-spin' : ''}`} />
          <span>รีเฟรช</span>
        </button>
      </header>

      {state === 'error' && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/35 bg-rose-950/30 p-4 text-sm text-rose-200"
        >
          เชื่อมต่อ API สถานะทั้งสองรายการไม่สำเร็จ กรุณาตรวจสอบ Backend และการเชื่อมต่อ
        </div>
      )}
      {state === 'partial' && (
        <div
          role="status"
          className="rounded-xl border border-amber-500/30 bg-amber-950/25 p-4 text-sm text-amber-100"
        >
          ตรวจสอบได้เพียงบาง API สถานะที่แสดงอาจไม่ครบ ระบบจะไม่ถือว่าการตรวจสอบผ่าน
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatusCard
          title="Workspace API"
          value={workspace?.state ?? (state === 'loading' ? 'กำลังตรวจ' : 'ไม่พร้อม')}
          detail={
            workspace?.dataSource
              ? `แหล่งข้อมูล: ${workspace.dataSource}`
              : workspaceError ?? 'ยังไม่ได้รับข้อมูลแหล่งจัดเก็บ'
          }
          tone={workspace ? (workspace.ok ? 'good' : 'danger') : 'warning'}
          icon={Server}
        />
        <StatusCard
          title="PostgreSQL"
          value={
            terminal?.persistence.connected
              ? 'เชื่อมต่อแล้ว'
              : terminal
                ? terminal.persistence.configured
                  ? 'ยังเชื่อมต่อไม่ได้'
                  : 'ยังไม่ตั้งค่า'
                : 'ไม่พร้อม'
          }
          detail={
            persistenceReady
              ? workspace?.dataSource === 'cloudsql-postgresql'
                ? 'เชื่อมต่อ Cloud SQL PostgreSQL สำเร็จ'
                : 'เชื่อมต่อ PostgreSQL สำเร็จ'
              : persistenceReason && persistenceReasonInfo
                ? `สาเหตุ: ${persistenceReason} — ${persistenceReasonInfo.label}`
                : terminal
                  ? 'สถานะ Persistence จาก Terminal API'
                  : terminalError ?? 'ยังไม่ได้รับข้อมูล'
          }
          tone={persistenceReady ? 'good' : persistenceReason ? 'danger' : 'warning'}
          icon={Activity}
        />
        <StatusCard
          title="Worker Isolation"
          value={terminal?.worker ?? (state === 'loading' ? 'กำลังตรวจ' : 'ไม่พร้อม')}
          detail="พร้อมเมื่อ Isolation และ Resource Limits ผ่านการ probe จริง"
          tone={terminal?.worker === 'READY' ? 'good' : 'warning'}
          icon={Workflow}
        />
        <StatusCard
          title="Execution Gate"
          value={executionSafe ? 'พร้อม (ต้องมี Approval)' : 'Fail-closed (ปิดอยู่)'}
          detail={
            executionSafe
              ? 'Backend รายงานเงื่อนไขที่จำเป็นครบ'
              : 'ต้องผ่าน Auth, Worker และ Resource Limits จริงก่อนเปิดใช้งาน'
          }
          tone={executionSafe ? 'good' : 'danger'}
          icon={ShieldAlert}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-12 items-start">
        <section className="lg:col-span-7 rounded-xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 text-amber-300 shrink-0" />
            <h2 className="text-[15px] font-semibold text-white">
              รายการที่ยังต้องตั้งค่า ({blockers.length})
            </h2>
          </div>
          {blockers.length ? (
            <ul className="space-y-2.5">
              {blockers.map((blocker) => (
                <li
                  key={blocker}
                  className="rounded-lg border border-amber-500/20 bg-[#090d1b] px-3.5 py-2.5 space-y-1"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-mono font-medium text-amber-200">{blocker}</span>
                    {blocker === 'PERSISTENCE_NOT_CONNECTED' && persistenceReason && (
                      <span className="rounded border border-rose-500/35 bg-rose-950/40 px-2 py-0.5 text-[11px] font-mono text-rose-200">
                        {persistenceReason}
                      </span>
                    )}
                  </div>
                  <p className="text-xs leading-relaxed text-[#9aa7cc]">
                    แนวทางแก้ไข: {getBlockerFixGuide(blocker, persistenceReason)}
                  </p>
                </li>
              ))}
            </ul>
          ) : allSourcesChecked ? (
            <p className="flex items-center gap-2 text-sm text-emerald-300">
              <CheckCircle2 className="h-4 w-4" />
              <span>API ทั้งสองรายการไม่รายงาน Blocker</span>
            </p>
          ) : (
            <p className="text-sm text-amber-200">
              ยังสรุปรายการ Blocker ไม่ได้ เพราะตรวจสอบ API ไม่ครบ
            </p>
          )}
          <p className="text-xs text-[#7f8cb0]">
            หมายเหตุ: การไม่พบ Blocker จาก API ไม่ได้หมายความว่า Worker ผ่านการทดสอบความปลอดภัยครบถ้วน
          </p>
        </section>

        {/* Dataset Integrity Summary Card */}
        <section className="lg:col-span-5 rounded-xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Database className="h-4 w-4 text-[#8b7cff] shrink-0" />
              <h2 className="text-[15px] font-semibold text-white">Dataset Integrity</h2>
            </div>
            {onOpenDatasets && (
              <button
                type="button"
                onClick={onOpenDatasets}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#9b8aff] hover:text-white cursor-pointer"
              >
                <span>เปิด Explorer</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {!dataset ? (
            <p className="text-xs text-[#8f9bc2]">กำลังตรวจสอบข้อมูลชุดวิจัย...</p>
          ) : (
            <div className="space-y-2.5 text-xs tabular-nums">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[#9aa7cc]">Verified สะสม ({dataset.milestone})</span>
                <span className="font-mono font-semibold text-white">
                  {dataset.buckets.verified.toLocaleString('en-US')}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[#9aa7cc]">SHA-256 Manifests</span>
                <span className="font-mono text-emerald-300">
                  {dataset.checksumSummary.passed}/{dataset.checksumSummary.totalManifests} PASS
                  {dataset.checksumSummary.incompleteMissingLogs > 0
                    ? ` (ขาด .log ${dataset.checksumSummary.incompleteMissingLogs})`
                    : ''}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-[#9aa7cc]">Split Integrity</span>
                <span className="font-mono text-emerald-300">
                  {dataset.splitIntegrity?.status ?? '—'}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 pt-2 border-t border-[rgba(148,163,214,0.1)]">
                <span className="inline-flex items-center gap-1.5 text-[#9aa7cc]">
                  <Lock className="w-3.5 h-3.5 text-amber-300" />
                  <span>Model Training</span>
                </span>
                <span className="font-mono text-amber-200">
                  {dataset.trainingReadiness} ({dataset.modelTraining})
                </span>
              </div>
            </div>
          )}
        </section>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[#7f8cb0] tabular-nums">
        <span>อัปเดตล่าสุด: {formatTime(updatedAt)}</span>
        <span>ตรวจอัตโนมัติทุก 20 วินาที · Read-only Control Plane</span>
      </div>
    </main>
  );
}
