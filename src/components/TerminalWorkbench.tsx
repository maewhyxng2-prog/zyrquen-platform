import { useMemo, useState } from 'react';
import { Activity, CheckCircle2, ChevronDown, CircleAlert, FileCode2, FolderOpen, GitBranch, Play, RefreshCw, ShieldCheck, TerminalSquare } from 'lucide-react';
import { apiRequest, ApiError } from '../lib/api';

type TerminalAction =
  | 'git'
  | 'analyze'
  | 'files'
  | 'read'
  | 'write'
  | 'build';

type ToolResult = {
  ok?: boolean;
  status?: string;
  error?: string;
  output?: unknown;
  [key: string]: unknown;
};

const ACTIONS: Array<{
  id: TerminalAction;
  label: string;
  description: string;
  capability: string;
  risk: 'READ ONLY' | 'SANDBOX WRITE' | 'SANDBOX EXECUTION';
}> = [
  { id: 'git', label: 'Git status', description: 'ตรวจ Branch, working tree และ commit ล่าสุดแบบอ่านอย่างเดียว', capability: 'development.git_inspect', risk: 'READ ONLY' },
  { id: 'analyze', label: 'Inspect architecture', description: 'วิเคราะห์โครงสร้าง Repository ผ่านตัวตรวจของ Tool Center', capability: 'development.code_analysis', risk: 'READ ONLY' },
  { id: 'files', label: 'List sandbox files', description: 'แสดงไฟล์ในพื้นที่ Workspace Sandbox', capability: 'development.workspace_file', risk: 'READ ONLY' },
  { id: 'read', label: 'Read sandbox file', description: 'อ่านไฟล์จาก Workspace Sandbox ที่กำหนด', capability: 'development.workspace_file', risk: 'READ ONLY' },
  { id: 'write', label: 'Write sandbox file', description: 'เขียนไฟล์ภายใน Workspace Sandbox เท่านั้น', capability: 'development.workspace_file', risk: 'SANDBOX WRITE' },
  { id: 'build', label: 'Build · Lint · Tests', description: 'เรียก Real Build Runner ใน Sandbox ของ Workspace', capability: 'development.real_build_runner', risk: 'SANDBOX EXECUTION' },
];

export function TerminalWorkbench() {
  const [action, setAction] = useState<TerminalAction>('git');
  const [workspace, setWorkspace] = useState('zyrquen-workspace');
  const [filename, setFilename] = useState('');
  const [content, setContent] = useState('');
  const [token, setToken] = useState('');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<ToolResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [history, setHistory] = useState<Array<{ label: string; status: string; at: string }>>([]);
  const [confirmWrite, setConfirmWrite] = useState(false);

  const selected = useMemo(() => ACTIONS.find((item) => item.id === action)!, [action]);

  async function execute() {
    if (running) return;
    if ((action === 'read' || action === 'write') && !filename.trim()) {
      setError('กรุณาระบุชื่อไฟล์ก่อนดำเนินการ');
      return;
    }
    if (action === 'write' && !confirmWrite) {
      setConfirmWrite(true);
      return;
    }
    setRunning(true);
    setError(null);
    setResult(null);
    try {
      let input: Record<string, unknown> = {};
      if (action === 'git') input = { limit: 8 };
      if (action === 'analyze') input = { repository: 'current_project', task: 'inspect_architecture' };
      if (action === 'files') input = { action: 'list' };
      if (action === 'read') input = { action: 'read', filename: filename.trim() };
      if (action === 'write') input = { action: 'write', filename: filename.trim(), content };
      if (action === 'build') input = { workspace: workspace.trim(), run_lint: true, run_tests: true, timeout_s: 180 };
      const response = await apiRequest<ToolResult>('/api/tool-center/execute', {
        method: 'POST',
        token: token.trim() || null,
        body: { capabilityId: selected.capability, input },
      });
      setResult(response);
      const status = String(response.status || (response.ok ? 'COMPLETED' : 'UNKNOWN'));
      setHistory((items) => [{ label: selected.label, status, at: new Date().toLocaleTimeString() }, ...items].slice(0, 8));
      setConfirmWrite(false);
    } catch (err) {
      const message = err instanceof ApiError ? err.message : err instanceof Error ? err.message : 'Tool execution failed';
      setError(message);
      setHistory((items) => [{ label: selected.label, status: 'FAILED', at: new Date().toLocaleTimeString() }, ...items].slice(0, 8));
    } finally {
      setRunning(false);
    }
  }

  return (
    <section className="flex min-h-0 flex-1 flex-col gap-4 p-3 pb-24 sm:p-5 md:pb-5" aria-label="Terminal Workbench">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="zyrq-section-kicker">ZYRQUEN / TOOL CENTER</div>
          <h1 className="mt-1 flex items-center gap-2 text-xl font-semibold"><TerminalSquare className="h-5 w-5 text-[var(--color-accent)]" /> Terminal</h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--color-text-secondary)]">เรียกใช้เครื่องมือพัฒนาที่ลงทะเบียนไว้ ผ่าน Backend, Permission Control และ Sandbox</p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--color-success)]/30 bg-[var(--color-success)]/10 px-3 py-1.5 text-[11px] font-mono text-[var(--color-success)]"><ShieldCheck className="h-3.5 w-3.5" /> POLICY ENFORCED</span>
      </div>

      <div className="grid min-h-0 gap-4 lg:grid-cols-[minmax(0,1.35fr)_minmax(260px,0.65fr)]">
        <div className="zyrq-surface-card min-w-0 rounded-2xl border p-3 sm:p-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold"><Activity className="h-4 w-4 text-[var(--color-accent)]" /> TOOL SESSION</div>
            <span className="font-mono text-[10px] text-[var(--color-text-muted)]">AUTHENTICATED API</span>
          </div>
          <label className="mb-1.5 block text-xs text-[var(--color-text-secondary)]" htmlFor="terminal-action">เลือกคำสั่ง</label>
          <div className="relative">
            <select id="terminal-action" value={action} onChange={(event) => { setAction(event.target.value as TerminalAction); setResult(null); setError(null); setConfirmWrite(false); }} className="h-11 w-full appearance-none rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 pr-9 text-sm text-[var(--color-text)]">
              {ACTIONS.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select>
            <ChevronDown className="pointer-events-none absolute right-3 top-3.5 h-4 w-4 text-[var(--color-text-muted)]" />
          </div>
          <p className="mt-2 text-xs text-[var(--color-text-secondary)]">{selected.description}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="rounded-md border border-[var(--color-border)] px-2 py-1 font-mono text-[10px] text-[var(--color-text-muted)]">{selected.capability}</span>
            <span className="rounded-md border border-[var(--color-border)] px-2 py-1 font-mono text-[10px] text-[var(--color-text-muted)]">{selected.risk}</span>
          </div>

          {action === 'build' && (
            <div className="mt-4">
              <label htmlFor="terminal-workspace" className="mb-1.5 block text-xs text-[var(--color-text-secondary)]">Sandbox workspace</label>
              <input id="terminal-workspace" value={workspace} onChange={(event) => setWorkspace(event.target.value)} className="h-11 w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-sm text-[var(--color-text)]" placeholder="workspace name" />
            </div>
          )}
          {(action === 'read' || action === 'write') && (
            <div className="mt-4 space-y-3">
              <div>
                <label htmlFor="terminal-filename" className="mb-1.5 block text-xs text-[var(--color-text-secondary)]">ชื่อไฟล์ใน Sandbox</label>
                <input id="terminal-filename" value={filename} onChange={(event) => setFilename(event.target.value)} className="h-11 w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] px-3 text-sm text-[var(--color-text)]" placeholder="src/example.py" />
              </div>
              {action === 'write' && <div><label htmlFor="terminal-content" className="mb-1.5 block text-xs text-[var(--color-text-secondary)]">เนื้อหาไฟล์</label><textarea id="terminal-content" value={content} onChange={(event) => setContent(event.target.value)} rows={7} className="w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)] p-3 font-mono text-xs text-[var(--color-text)]" placeholder="วางเนื้อหาที่ต้องการเขียนลง Sandbox" /></div>}
            </div>
          )}
          <details className="mt-4 rounded-xl border border-[var(--color-border)] p-3">
            <summary className="cursor-pointer text-xs text-[var(--color-text-secondary)]">Advanced · API token (optional)</summary>
            <input aria-label="Terminal API token" type="password" autoComplete="off" value={token} onChange={(event) => setToken(event.target.value)} className="mt-3 h-10 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-bg)] px-3 font-mono text-xs text-[var(--color-text)]" placeholder="ใช้ cookie session ได้โดยไม่ต้องกรอก" />
            <p className="mt-1 text-[10px] text-[var(--color-text-muted)]">ไม่บันทึก Token ลงประวัติหรือแสดงในผลลัพธ์</p>
          </details>

          {confirmWrite && action === 'write' && (
            <div role="alert" className="mt-4 rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-xs">
              <p className="font-semibold text-amber-300">ยืนยันการเขียนไฟล์ใน Sandbox</p>
              <p className="mt-1 text-[var(--color-text-secondary)]">จะส่งไฟล์ไปยัง Tool Center เท่านั้น และยังอยู่ภายใต้ Permission/Path checks ของ Backend</p>
              <div className="mt-2 flex gap-2"><button type="button" onClick={() => setConfirmWrite(false)} className="min-h-9 rounded-lg border border-[var(--color-border)] px-3">ยกเลิก</button><button type="button" onClick={() => void execute()} className="min-h-9 rounded-lg bg-amber-500 px-3 font-semibold text-black">ยืนยันเขียนไฟล์</button></div>
            </div>
          )}
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button type="button" onClick={() => void execute()} disabled={running || (action === 'build' && !workspace.trim()) || (action === 'write' && confirmWrite)} className="inline-flex min-h-11 items-center justify-center gap-2 rounded-xl bg-[var(--color-accent)] px-4 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:opacity-50">
              {running ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}{running ? 'กำลังเรียก Tool…' : 'Run through Tool Center'}
            </button>
            <button type="button" onClick={() => { setResult(null); setError(null); }} className="min-h-11 rounded-xl border border-[var(--color-border)] px-3 text-xs text-[var(--color-text-secondary)]">Clear output</button>
          </div>
          <div className="mt-4 overflow-hidden rounded-xl border border-[var(--color-border)] bg-[#080d18]">
            <div className="flex items-center gap-2 border-b border-white/10 px-3 py-2 text-[10px] font-mono text-slate-400"><span className="h-2 w-2 rounded-full bg-rose-400" /><span className="h-2 w-2 rounded-full bg-amber-400" /><span className="h-2 w-2 rounded-full bg-emerald-400" /><span className="ml-2">zyrquen-tool-center — output</span></div>
            <div className="zyrq-log-scroll max-h-[420px] min-h-[160px] p-3">
              {running ? <p className="font-mono text-xs text-cyan-300">Executing registered capability…</p> : error ? <p role="alert" className="font-mono text-xs text-rose-300">{error}</p> : result ? <pre className="whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-emerald-200">{JSON.stringify(result, null, 2)}</pre> : <p className="font-mono text-xs text-slate-500">$ เลือก Tool ที่ลงทะเบียน แล้วกด Run — ยังไม่มีการเรียกคำสั่ง</p>}
            </div>
          </div>
        </div>

        <aside className="space-y-4">
          <div className="zyrq-surface-card rounded-2xl border p-4">
            <div className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck className="h-4 w-4 text-[var(--color-success)]" /> Execution boundary</div>
            <ul className="mt-3 space-y-2 text-xs leading-5 text-[var(--color-text-secondary)]">
              <li>• ทุกคำขอผ่าน <code>/api/tool-center/execute</code></li>
              <li>• Backend ตรวจ Authentication, Role, Tool Permission และ Approval</li>
              <li>• File operations จำกัดอยู่ใน Sandbox Workspace</li>
              <li>• ไม่มี arbitrary shell หรือคำสั่ง host OS</li>
              <li>• ผลลัพธ์ BLOCKED / PENDING_APPROVAL จะแสดงตามที่ Backend ส่งกลับ</li>
            </ul>
          </div>
          <div className="zyrq-surface-card rounded-2xl border p-4">
            <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold">Recent tool calls</h2><span className="text-[10px] text-[var(--color-text-muted)]">THIS SESSION</span></div>
            {history.length ? <ul className="space-y-3">{history.map((item, index) => <li key={index} className="flex items-start justify-between gap-2 text-xs"><span className="min-w-0"><span className="block truncate text-[var(--color-text)]">{item.label}</span><span className="font-mono text-[10px] text-[var(--color-text-muted)]">{item.at}</span></span><span className="shrink-0 rounded-md border border-[var(--color-border)] px-2 py-1 font-mono text-[10px]">{item.status}</span></li>)}</ul> : <p className="text-xs text-[var(--color-text-muted)]">ยังไม่มีการเรียก Tool ใน Session นี้</p>}
          </div>
          <div className="rounded-xl border border-[var(--color-border)] p-3 text-[11px] leading-5 text-[var(--color-text-muted)]"><FileCode2 className="mb-1 h-4 w-4" /> Terminal นี้เป็น Tool Workbench ไม่ใช่ Shell ทั่วไป หาก Backend หรือ Tool Center ไม่พร้อม ระบบจะแสดง Error/503 ตามจริง</div>
        </aside>
      </div>
    </section>
  );
}
