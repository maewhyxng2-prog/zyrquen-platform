import { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CircleDot,
  Clock,
  Hammer,
  ListChecks,
  Loader2,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react';
import type { IntelligenceWorkflowRun } from '../types';

export type AgentLifecycleStage =
  | 'thinking'
  | 'planning'
  | 'working'
  | 'testing'
  | 'waiting_for_approval'
  | 'completed'
  | 'failed';

export const AGENT_LIFECYCLE_STEPS: Array<{
  id: AgentLifecycleStage;
  label: string;
  description: string;
}> = [
  { id: 'thinking', label: 'กำลังคิด', description: 'ทำความเข้าใจคำสั่งและบริบท' },
  { id: 'planning', label: 'กำลังวางแผน', description: 'วิเคราะห์ความเชื่อมโยงและลำดับขั้นตอน' },
  { id: 'working', label: 'กำลังทำงาน', description: 'ดำเนินการในพื้นที่ Workspace Sandbox' },
  { id: 'testing', label: 'กำลังทดสอบ', description: 'ตรวจสอบไวยากรณ์ กฎ และการทดสอบ' },
  { id: 'waiting_for_approval', label: 'รอการอนุมัติ', description: 'หยุดรอการยืนยันจากผู้ใช้งาน' },
  { id: 'completed', label: 'เสร็จสมบูรณ์', description: 'ทำงานเสร็จและตรวจสอบผ่านแล้ว' },
  { id: 'failed', label: 'ผิดพลาด / ถูกระงับ', description: 'หยุดทำงานเนื่องจากข้อผิดพลาดหรือนโยบายป้องกัน' },
];

export function deriveLifecycleStage(
  run: IntelligenceWorkflowRun | null | undefined,
  isStreaming = false,
): AgentLifecycleStage | null {
  if (isStreaming && (!run || run.status === 'PASS' || run.status === 'COMPLETED')) {
    return 'thinking';
  }
  if (!run) return null;

  const up = String(run.status || '').toUpperCase();
  if (up === 'PENDING_APPROVAL' || up === 'AWAITING_APPROVAL') {
    return 'waiting_for_approval';
  }
  if (up === 'PASS' || up === 'COMPLETED' || up === 'VERIFIED') {
    return 'completed';
  }
  if (up === 'FAIL' || up === 'FAILED' || up === 'BLOCKED' || up === 'REJECTED') {
    return 'failed';
  }

  const stage = String(run.active_stage || '').toUpperCase();
  if (stage === 'UNDERSTAND') return 'thinking';
  if (stage === 'REASON' || stage === 'PLAN') return 'planning';
  if (stage === 'ACT') return 'working';
  if (stage === 'VERIFY') return 'testing';
  if (up === 'RUNNING' || up === 'IN_PROGRESS') return 'working';
  return 'thinking';
}

function StageIcon({ stage }: { stage: AgentLifecycleStage }) {
  switch (stage) {
    case 'thinking':
      return <Sparkles className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />;
    case 'planning':
      return <ListChecks className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />;
    case 'working':
      return <Hammer className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />;
    case 'testing':
      return <Loader2 className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />;
    case 'waiting_for_approval':
      return <ShieldAlert className="h-4 w-4 text-[var(--color-warning)]" aria-hidden="true" />;
    case 'completed':
      return <CheckCircle2 className="h-4 w-4 text-[var(--color-success)]" aria-hidden="true" />;
    case 'failed':
      return <XCircle className="h-4 w-4 text-[var(--color-danger)]" aria-hidden="true" />;
  }
}

interface AgentLifecycleBarProps {
  run: IntelligenceWorkflowRun | null;
  isStreaming?: boolean;
  onOpenApprovals?: () => void;
}

export function AgentLifecycleBar({
  run,
  isStreaming = false,
  onOpenApprovals,
}: AgentLifecycleBarProps) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const stage = deriveLifecycleStage(run, isStreaming);

  if (!stage) {
    return null;
  }

  const meta = AGENT_LIFECYCLE_STEPS.find((s) => s.id === stage) || AGENT_LIFECYCLE_STEPS[0];
  const toneClass =
    stage === 'completed'
      ? 'text-[var(--color-success)]'
      : stage === 'failed'
        ? 'text-[var(--color-danger)]'
        : stage === 'waiting_for_approval'
          ? 'text-[var(--color-warning)]'
          : 'text-[var(--color-text)]';

  const currentIdx = AGENT_LIFECYCLE_STEPS.findIndex((s) => s.id === stage);

  return (
    <section
      aria-label="ลำดับขั้นตอนการทำงานของเอเจนต์"
      className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 py-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-2.5">
          <StageIcon stage={stage} />
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className={`text-sm font-semibold ${toneClass}`}>{meta.label}</span>
              {run?.target_path && (
                <span className="truncate text-xs text-[var(--color-text-muted)]">
                  · {run.target_path}
                </span>
              )}
            </div>
            <p className="truncate text-xs text-[var(--color-text-secondary)]">
              {run?.command ? run.command : meta.description}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {stage === 'waiting_for_approval' && onOpenApprovals && (
            <button
              type="button"
              onClick={onOpenApprovals}
              className="min-h-[34px] rounded-lg bg-[var(--color-warning)] px-3 text-xs font-semibold text-neutral-950 transition-opacity hover:opacity-90 whitespace-nowrap"
            >
              ตรวจสอบการอนุมัติ
            </button>
          )}
          {run && (
            <button
              type="button"
              onClick={() => setDetailsOpen((prev) => !prev)}
              aria-expanded={detailsOpen}
              className="inline-flex min-h-[34px] items-center gap-1 rounded-lg border border-[var(--color-border)] px-2.5 text-xs font-medium text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] whitespace-nowrap"
            >
              <span>รายละเอียด</span>
              {detailsOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          )}
        </div>
      </div>

      {/* Expandable technical lifecycle timeline (hidden by default) */}
      {detailsOpen && run && (
        <div className="mt-3 space-y-2 border-t border-[var(--color-border)] pt-3 text-xs">
          <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
            {AGENT_LIFECYCLE_STEPS.slice(0, 6).map((step, idx) => {
              const reached = stage === 'failed' ? false : idx < currentIdx;
              const isCurrent = step.id === stage;
              return (
                <div
                  key={step.id}
                  className="flex items-center gap-2 py-0.5 text-[var(--color-text-secondary)]"
                >
                  {reached ? (
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--color-success)]" />
                  ) : isCurrent ? (
                    <CircleDot className="h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" />
                  ) : (
                    <Clock className="h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)]" />
                  )}
                  <span className={isCurrent ? 'font-medium text-[var(--color-text)]' : ''}>
                    {step.label}
                  </span>
                </div>
              );
            })}
          </div>

          {run.verification?.blockers && run.verification.blockers.length > 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-[var(--color-warning)]/30 bg-[var(--color-warning-bg)] px-3 py-2 text-[var(--color-warning)]">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span className="break-words">{run.verification.blockers.join(' · ')}</span>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 font-mono text-[11px] text-[var(--color-text-muted)]">
            <span>รอบงาน: {run.id}</span>
            <span>สถานะ: {run.status}</span>
            <span>นโยบาย: {run.permission_policy}</span>
          </div>
        </div>
      )}
    </section>
  );
}
