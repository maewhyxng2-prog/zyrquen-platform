import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  cancelWorkflowRun,
  decideWorkflowApproval,
  listWorkflowApprovals,
  listWorkflowRunEvents,
  listWorkflowRuns,
  planWorkflowGoal,
  resumeWorkflowRun,
  submitWorkflowGoal,
  type WorkflowApproval,
  type WorkflowEvent,
  type WorkflowRunSummary,
} from '../services/workflowApi';

interface AgentProject { id: string; name: string; isDemoData?: boolean }
interface AgentFile { id: string; projectId: string; name: string; isDemoData?: boolean }

interface AgentWorkflowViewProps {
  projects: AgentProject[];
  files: AgentFile[];
  dataMode: 'local' | 'remote';
  getAccessToken: () => string | null;
  onNotify: (message: string) => void;
}

const inputClass = 'w-full rounded-md border border-[rgba(148,163,184,0.25)] bg-[#0b1220] px-3 py-2 text-sm text-[#edf2f7]';
const buttonClass = 'rounded-md border border-[rgba(148,163,184,0.3)] px-3 py-1.5 text-sm text-[#edf2f7] hover:bg-[#131c2c] disabled:opacity-50';

export function AgentWorkflowView({
  projects, files, dataMode, getAccessToken, onNotify,
}: AgentWorkflowViewProps) {
  const realProjects = useMemo(
    () => projects.filter((project) => !project.isDemoData), [projects]);
  const [projectId, setProjectId] = useState('');
  const [fileId, setFileId] = useState('');
  const [goal, setGoal] = useState('append files');
  const [content, setContent] = useState('');
  const [runs, setRuns] = useState<WorkflowRunSummary[]>([]);
  const [approvals, setApprovals] = useState<WorkflowApproval[]>([]);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [selectedRunId, setSelectedRunId] = useState('');
  const [planText, setPlanText] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const projectFiles = useMemo(
    () => files.filter((file) => file.projectId === projectId && !file.isDemoData),
    [files, projectId]);

  const refresh = useCallback(async () => {
    if (dataMode !== 'remote') return;
    const token = getAccessToken();
    if (!token) { setError('AUTH_NOT_CONFIGURED: กรุณาเข้าสู่ระบบก่อนใช้ เวิร์กโฟลว์ Agent'); return; }
    try {
      const [nextRuns, nextApprovals] = await Promise.all([
        listWorkflowRuns(token), listWorkflowApprovals(token),
      ]);
      setRuns(nextRuns);
      setApprovals(nextApprovals);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'WORKFLOW_LOAD_FAILED');
    }
  }, [dataMode, getAccessToken]);

  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!projectId && realProjects.length > 0) setProjectId(realProjects[0].id);
  }, [projectId, realProjects]);

  function goalInput() {
    const input: Record<string, unknown> = {};
    if (fileId) input.files = [{ fileId }];
    if (content) input.content = content;
    return { projectId, goal: goal.trim(), input };
  }

  async function runAction(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
      await refresh();
    } catch (err) {
      const message = err instanceof Error ? err.message : 'WORKFLOW_ACTION_FAILED';
      setError(message);
      onNotify(message);
    } finally {
      setBusy(false);
    }
  }

  function requireToken(): string {
    const token = getAccessToken();
    if (!token) throw new Error('AUTH_NOT_CONFIGURED');
    return token;
  }

  if (dataMode !== 'remote') {
    return (
      <section className="p-6 text-[#edf2f7]">
        <h1 className="text-xl font-semibold">Agent Workflow</h1>
        <p className="mt-3 max-w-2xl text-sm text-[#9aa7b8]">
          ยังไม่ได้เชื่อม Workspace จริง Agent ทำงานกับข้อมูลใน Backend
          และฐานข้อมูลจริงเท่านั้น กรุณาเข้าสู่ระบบและโหลด Workspace จริง
          ใน Settings ก่อน ตอนนี้แอปไม่มีข้อมูลตัวอย่างให้ส่งแทนแล้ว
        </p>
      </section>
    );
  }

  return (
    <section className="space-y-6 p-6 text-[#edf2f7]">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Agent Workflow</h1>
          <p className="text-sm text-[#9aa7b8]">
            กำหนดเป้าหมาย ตรวจแผน และติดตามงาน โดยการเปลี่ยนแปลงที่ต้องอนุมัติจะรอผู้ดูแลเสมอ
          </p>
        </div>
        <button type="button" className={buttonClass} disabled={busy}
          onClick={() => void refresh()}>รีเฟรช</button>
      </div>
      {error && (
        <div className="rounded-md border border-red-400/40 bg-red-950/40 px-3 py-2 text-sm">
          {error}
        </div>
      )}

      <div className="grid gap-3 rounded-lg border border-[rgba(148,163,184,0.18)] p-4 md:grid-cols-2">
        <label className="text-sm">โปรเจกต์จริง
          <select className={inputClass} value={projectId}
            onChange={(event) => { setProjectId(event.target.value); setFileId(''); }}>
            {realProjects.map((project) => (
              <option key={project.id} value={project.id}>{project.name}</option>
            ))}
          </select>
        </label>
        <label className="text-sm">ไฟล์เป้าหมาย (ถ้ามี)
          <select className={inputClass} value={fileId}
            onChange={(event) => setFileId(event.target.value)}>
            <option value="">ไม่ระบุไฟล์</option>
            {projectFiles.map((file) => (
              <option key={file.id} value={file.id}>{file.name}</option>
            ))}
          </select>
        </label>
        <label className="text-sm">เป้าหมาย
          <input className={inputClass} value={goal}
            onChange={(event) => setGoal(event.target.value)} />
        </label>
        <label className="text-sm">เนื้อหาที่จะเขียน (ถ้ามี)
          <input className={inputClass} value={content}
            onChange={(event) => setContent(event.target.value)} />
        </label>
        <div className="flex gap-2 md:col-span-2">
          <button type="button" className={buttonClass} disabled={busy || !projectId || !goal.trim()}
            onClick={() => void runAction(async () => {
              const plan = await planWorkflowGoal(requireToken(), goalInput());
              setPlanText(JSON.stringify(plan, null, 2));
            })}>ดูแผนก่อน</button>
          <button type="button" className={buttonClass} disabled={busy || !projectId || !goal.trim()}
            onClick={() => void runAction(async () => {
              const key = typeof crypto !== 'undefined' && 'randomUUID' in crypto
                ? crypto.randomUUID() : String(Date.now());
              await submitWorkflowGoal(requireToken(),
                { ...goalInput(), idempotencyKey: 'ui-' + key });
              onNotify('ส่งเป้าหมายให้ Agent แล้ว');
            })}>ส่งเป้าหมาย</button>
        </div>
        {planText && (
          <pre className="max-h-64 overflow-auto rounded-md bg-[#0b1220] p-3 text-xs md:col-span-2">
            {planText}
          </pre>
        )}
      </div>

      <div className="rounded-lg border border-[rgba(148,163,184,0.18)] p-4">
        <h2 className="font-semibold">รอการอนุมัติ ({approvals.length})</h2>
        {approvals.length === 0 && (
          <p className="mt-2 text-sm text-[#9aa7b8]">ไม่มีงานรอการอนุมัติ</p>
        )}
        <ul className="mt-3 space-y-2">
          {approvals.map((approval) => (
            <li key={approval.runId + ':' + approval.stepKey}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-[#0b1220] px-3 py-2 text-sm">
              <span>{approval.title ?? approval.toolName ?? approval.stepKey}
                {' · '}{approval.runId.slice(0, 8)}</span>
              <span className="flex gap-2">
                <button type="button" className={buttonClass} disabled={busy}
                  onClick={() => void runAction(async () => {
                    await decideWorkflowApproval(requireToken(),
                      approval.runId, approval.stepKey, 'approved');
                    onNotify('อนุมัติแล้ว');
                  })}>อนุมัติ</button>
                <button type="button" className={buttonClass} disabled={busy}
                  onClick={() => void runAction(async () => {
                    await decideWorkflowApproval(requireToken(),
                      approval.runId, approval.stepKey, 'rejected');
                    onNotify('ปฏิเสธแล้ว');
                  })}>ปฏิเสธ</button>
              </span>
            </li>
          ))}
        </ul>
      </div>

      <div className="rounded-lg border border-[rgba(148,163,184,0.18)] p-4">
        <h2 className="font-semibold">งานล่าสุด ({runs.length})</h2>
        <ul className="mt-3 space-y-2">
          {runs.map((run) => (
            <li key={run.id}
              className="flex flex-wrap items-center justify-between gap-2 rounded-md bg-[#0b1220] px-3 py-2 text-sm">
              <button type="button" className="text-left"
                onClick={() => void runAction(async () => {
                  setSelectedRunId(run.id);
                  setEvents(await listWorkflowRunEvents(requireToken(), run.id));
                })}>
                {run.id.slice(0, 8)} · {run.state}
                {run.goal ? ' · ' + run.goal : ''}
                {run.error ? ' · ' + run.error : ''}
              </button>
              <span className="flex gap-2">
                <button type="button" className={buttonClass} disabled={busy}
                  onClick={() => void runAction(async () => {
                    await resumeWorkflowRun(requireToken(), run.id);
                  })}>Resume</button>
                <button type="button" className={buttonClass} disabled={busy}
                  onClick={() => void runAction(async () => {
                    await cancelWorkflowRun(requireToken(), run.id);
                  })}>ยกเลิก</button>
              </span>
            </li>
          ))}
        </ul>
        {selectedRunId && (
          <div className="mt-4">
            <h3 className="text-sm font-semibold">
              เหตุการณ์ของงาน {selectedRunId.slice(0, 8)}
            </h3>
            <ul className="mt-2 space-y-1 text-xs text-[#9aa7b8]">
              {events.map((event, index) => (
                <li key={index}>{event.createdAt ?? ''} {event.type}
                  {event.stepKey ? ' · ' + event.stepKey : ''}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
