import { useCallback, useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, RefreshCw, Server, ShieldAlert, Workflow } from 'lucide-react';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import { fetchBackendTerminalStatus, type BackendTerminalStatus } from '../services/terminalRuntime';

type LoadState = 'loading' | 'ready' | 'error';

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
  const [state, setState] = useState<LoadState>('loading');
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setState((current) => current === 'ready' ? 'ready' : 'loading');
    const results = await Promise.allSettled([fetchWorkspaceStatus(), fetchBackendTerminalStatus()]);
    const workspaceResult = results[0];
    const terminalResult = results[1];
    if (workspaceResult.status === 'fulfilled') setWorkspace(workspaceResult.value);
    if (terminalResult.status === 'fulfilled') setTerminal(terminalResult.value);
    setUpdatedAt(new Date().toISOString());
    setState(results.some((result) => result.status === 'fulfilled') ? 'ready' : 'error');
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 15000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const blockers = [...new Set([...(workspace?.blockers ?? []), ...(terminal?.blockers ?? [])])];
  const persistenceReady = Boolean(terminal?.persistence.connected);
  const executionSafe = Boolean(terminal?.executionAllowed && terminal?.approved);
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

    {state === 'error' && <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/5 p-4 text-sm text-rose-200">เชื่อมต่อสถานะ Backend ไม่สำเร็จ กรุณาตรวจสอบ API และการเชื่อมต่อ</div>}

    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <StatusCard title="Workspace API" value={workspace?.state ?? (state === 'loading' ? 'กำลังตรวจสอบ' : 'ไม่ทราบสถานะ')} detail={workspace?.dataSource ? `แหล่งข้อมูล: ${workspace.dataSource}` : 'ยังไม่ได้รับข้อมูลแหล่งจัดเก็บ'} tone={workspace?.ok ? 'good' : 'danger'} icon={Server} />
      <StatusCard title="PostgreSQL" value={terminal?.persistence.connected ? 'เชื่อมต่อแล้ว' : terminal?.persistence.configured ? 'ยังเชื่อมต่อไม่ได้' : 'ยังไม่ตั้งค่า'} detail="สถานะ Persistence จาก Terminal API" tone={persistenceReady ? 'good' : 'danger'} icon={Activity} />
      <StatusCard title="Worker" value={terminal?.worker ?? 'ยังไม่ทราบสถานะ'} detail="ต้องเชื่อมต่อ Isolated Worker จริงก่อน Execute" tone={terminal?.worker === 'CONNECTED' ? 'good' : 'warning'} icon={Workflow} />
      <StatusCard title="การ Execute" value={executionSafe ? 'อนุญาตโดย Backend' : 'ปิดใช้งาน'} detail={terminal?.approved ? 'มีสถานะอนุมัติจาก Backend' : 'ยังไม่มีการอนุมัติและสิทธิ์ Execute'} tone={executionSafe ? 'good' : 'danger'} icon={ShieldAlert} />
    </div>

    <section className="rounded-xl border border-slate-800 bg-slate-950/40 p-4 sm:p-5">
      <div className="flex items-center gap-2"><AlertTriangle className="h-4 w-4 text-amber-300" /><h2 className="font-semibold text-slate-100">รายการที่ยังต้องแก้ไข</h2></div>
      {blockers.length ? <ul className="mt-4 grid gap-2 sm:grid-cols-2">
        {blockers.map((blocker) => <li key={blocker} className="rounded-lg border border-amber-500/15 bg-amber-500/5 px-3 py-2 text-sm text-amber-100">{blocker.replaceAll('_', ' ')}</li>)}
      </ul> : <p className="mt-3 flex items-center gap-2 text-sm text-emerald-300"><CheckCircle2 className="h-4 w-4" /> API ที่ตรวจสอบไม่รายงาน Blocker</p>}
      <p className="mt-3 text-xs text-slate-500">การไม่พบ Blocker จาก API ไม่ได้หมายความว่า Worker ผ่านการทดสอบความปลอดภัยครบถ้วน</p>
    </section>

    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
      <span>อัปเดตล่าสุด: {formatTime(updatedAt)}</span>
      <span>ตรวจอัตโนมัติทุก 15 วินาที</span>
    </div>
  </main>;
}
