import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, RefreshCw, Server, ShieldAlert, Workflow } from 'lucide-react';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import { fetchBackendTerminalStatus, type BackendTerminalStatus } from '../services/terminalRuntime';

type LoadState = 'loading' | 'ready' | 'partial' | 'error';

function StatusCard({ title, value, detail, tone = 'neutral', icon: Icon }: {
  title: string; value: string; detail: string; tone?: 'good' | 'warning' | 'danger' | 'neutral';
  icon: typeof Activity;
}) {
  const tones = {
    good: 'border-emerald-500/25 bg-emerald-500/5 text-emerald-300',
    warning: 'border-amber-500/25 bg-amber-500/5 text-amber-200',
    danger: 'border-rose-500/25 bg-rose-500/5 text-rose-200',
    neutral: 'border-slate-700 bg-slate-900/60 text-slate-200',
  };
  return <section className={`rounded-xl border p-4 ${tones[tone]}`}>
    <div className="flex items-center justify-between gap-3">
      <p className="text-sm text-slate-400">{title}</p><Icon className="h-4 w-4 opacity-80" />
    </div>
    <p className="mt-3 text-lg font-semibold">{value}</p>
    <p className="mt-1 text-xs leading-5 text-slate-400">{detail}</p>
  </section>;
}

export function SystemCenterView() {
  const [workspace, setWorkspace] = useState<WorkspaceStatus | null>(null);
  const [terminal, setTerminal] = useState<BackendTerminalStatus | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [terminalError, setTerminalError] = useState<string | null>(null);
  const [state, setState] = useState<LoadState>('loading');
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const requestController = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    requestController.current?.abort();
    const controller = new AbortController();
    requestController.current = controller;
    setState((current) => current === 'ready' || current === 'partial' ? current : 'loading');

    const results = await Promise.allSettled([
      fetchWorkspaceStatus({ signal: controller.signal }),
      fetchBackendTerminalStatus(controller.signal),
    ]);
    if (controller.signal.aborted) return;

    const workspaceResult = results[0];
    const terminalResult = results[1];

    if (workspaceResult.status === 'fulfilled') {
      setWorkspace(workspaceResult.value);
      setWorkspaceError(null);
    } else {
      setWorkspace(null);
      setWorkspaceError(workspaceResult.reason instanceof Error ? workspaceResult.reason.message : 'WORKSPACE_STATUS_UNAVAILABLE');
    }

    if (terminalResult.status === 'fulfilled') {
      setTerminal(terminalResult.value);
      setTerminalError(null);
    } else {
      setTerminal(null);
      setTerminalError(terminalResult.reason instanceof Error ? terminalResult.reason.message : 'TERMINAL_STATUS_UNAVAILABLE');
    }

    setUpdatedAt(new Date().toISOString());
    setState(results.every((result) => result.status === 'fulfilled')
      ? 'ready'
      : results.some((result) => result.status === 'fulfilled') ? 'partial' : 'error');
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    return () => {
      window.clearInterval(timer);
      requestController.current?.abort();
    };
  }, [refresh]);

  const blockers = [...new Set([...(workspace?.blockers ?? []), ...(terminal?.blockers ?? [])])];
  const allSourcesChecked = workspace !== null && terminal !== null;
  const persistenceReady = Boolean(terminal?.persistence.connected);
  const executionSafe = Boolean(
    terminal?.executionAllowed === true &&
    terminal.approved === true &&
    terminal.worker === 'CONNECTED' &&
    terminal.resourceLimitsEnforced === true &&
    terminal.persistence.connected === true
  );
  const formatTime = (value: string | null) => value ? new Date(value).toLocaleString('th-TH') : 'ยังไม่มีข้อมูล';

  return <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <p className="text-xs font-medium tracking-[0.16em] text-sky-300">ZYRQUEN / SYSTEM</p>
        <h1 className="mt-2 text-2xl font-semibold text-slate-100">ศูนย์สถานะระบบ</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-400">ข้อมูลจาก Backend API จริง แสดงสถานะที่ตรวจพบเท่านั้น ไม่ใช้ข้อมูลจำลอง</p>
      </div>
      <button type="button" onClick={() => void refresh()} className="inline-flex h-10 items-center gap-2 rounded-lg border border-slate-700 px-3 text-sm text-slate-200 hover:bg-slate-800">
        <RefreshCw className="h-4 w-4" /> รีเฟรช
      </button>
    </div>

    {state === 'error' && <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/5 p-4 text-sm text-rose-200">เชื่อมต่อ API สถานะทั้งสองรายการไม่สำเร็จ กรุณาตรวจสอบ Backend และการเชื่อมต่อ</div>}
    {state === 'partial' && <div role="status" className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-4 text-sm text-amber-100">ตรวจสอบได้เพียงบาง API สถานะที่แสดงอาจไม่ครบ ระบบจะไม่ถือว่าการตรวจสอบผ่าน</div>}

    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <StatusCard title="Workspace API" value={workspace?.state ?? (state === 'loading' ? 'กำลังตรวจสอบ' : 'ตรวจสอบไม่สำเร็จ')} detail={workspace?.dataSource ? `แหล่งข้อมูล: ${workspace.dataSource}` : workspaceError ?? 'ยังไม่ได้รับข้อมูลแหล่งจัดเก็บ'} tone={workspace ? (workspace.ok ? 'good' : 'danger') : 'warning'} icon={Server} />
      <StatusCard title="PostgreSQL" value={terminal?.persistence.connected ? 'เชื่อมต่อแล้ว' : terminal ? terminal.persistence.configured ? 'ยังเชื่อมต่อไม่ได้' : 'ยังไม่ตั้งค่า' : 'ตรวจสอบไม่สำเร็จ'} detail={terminal ? 'สถานะ Persistence จาก Terminal API' : terminalError ?? 'ยังไม่ได้รับข้อมูล'} tone={persistenceReady ? 'good' : 'warning'} icon={Activity} />
      <StatusCard title="Worker" value={terminal?.worker ?? (state === 'loading' ? 'กำลังตรวจสอบ' : 'ตรวจสอบไม่สำเร็จ')} detail="ต้องเชื่อมต่อ Isolated Worker จริงก่อน Execute" tone={terminal?.worker === 'CONNECTED' ? 'good' : 'warning'} icon={Workflow} />
      <StatusCard title="การ Execute" value={executionSafe ? 'ผ่านเงื่อนไข Backend' : 'ปิดใช้งาน'} detail={executionSafe ? 'Backend รายงานเงื่อนไขที่จำเป็นครบ' : 'ต้องมีการอนุมัติ Worker และ Resource Limits ที่พิสูจน์แล้ว'} tone={executionSafe ? 'good' : 'danger'} icon={ShieldAlert} />
    </div>

    <section className="rounded-xl border border-slate-800 bg-slate-950/40 p-4 sm:p-5">
      <div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-amber-300" /><h2 className="font-semibold text-slate-100">รายการที่ยังต้องแก้ไข</h2></div>
      {blockers.length ? <ul className="mt-4 grid gap-2 sm:grid-cols-2">
        {blockers.map((blocker) => <li key={blocker} className="rounded-lg border border-amber-500/15 bg-amber-500/5 px-3 py-2 text-sm text-amber-100">{blocker.replaceAll('_', ' ')}</li>)}
      </ul> : allSourcesChecked ? <p className="mt-3 flex items-center gap-2 text-sm text-emerald-300"><CheckCircle2 className="h-4 w-4" /> API ทั้งสองรายการไม่รายงาน Blocker</p> : <p className="mt-3 text-sm text-amber-200">ยังสรุปรายการ Blocker ไม่ได้ เพราะตรวจสอบ API ไม่ครบ</p>}
      <p className="mt-3 text-xs text-slate-500">การไม่พบ Blocker จาก API ไม่ได้หมายความว่า Worker ผ่านการทดสอบความปลอดภัยครบถ้วน</p>
    </section>

    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
      <span>อัปเดตล่าสุด: {formatTime(updatedAt)}</span>
      <span>ตรวจอัตโนมัติทุก 15 วินาที</span>
    </div>
  </main>;
}
