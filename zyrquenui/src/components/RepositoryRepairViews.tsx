import React from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock3,
  Code2,
  FileCheck2,
  GitBranch,
  History,
  Search,
  ShieldAlert,
  TestTube2,
  Wrench,
  XCircle,
} from 'lucide-react';
import type { AppScreen } from '../types';

export type VerificationStatus =
  | 'PASS'
  | 'FAIL'
  | 'BLOCKED'
  | 'PENDING'
  | 'NOT RUN'
  | 'NO EVIDENCE'
  | 'UNVERIFIED';

interface RepositoryRepairViewProps {
  screen: Extract<AppScreen, 'inspect' | 'diff' | 'test' | 'evidence' | 'approval'>;
  nativeReady: boolean;
  onNavigate: (screen: AppScreen) => void;
}

const STATUS_META: Record<VerificationStatus, { icon: typeof CheckCircle2; className: string }> = {
  PASS: { icon: CheckCircle2, className: 'text-[var(--color-success)] bg-[var(--color-success-bg)] border-[var(--color-success)]/30' },
  FAIL: { icon: XCircle, className: 'text-[var(--color-danger)] bg-[var(--color-danger-bg)] border-[var(--color-danger)]/30' },
  BLOCKED: { icon: ShieldAlert, className: 'text-[var(--color-danger)] bg-[var(--color-danger-bg)] border-[var(--color-danger)]/30' },
  PENDING: { icon: Clock3, className: 'text-[var(--color-warning)] bg-[var(--color-warning-bg)] border-[var(--color-warning)]/30' },
  'NOT RUN': { icon: Clock3, className: 'text-[var(--color-text-secondary)] bg-[var(--color-surface)] border-[var(--color-border)]' },
  'NO EVIDENCE': { icon: AlertTriangle, className: 'text-[var(--color-warning)] bg-[var(--color-warning-bg)] border-[var(--color-warning)]/30' },
  UNVERIFIED: { icon: AlertTriangle, className: 'text-[var(--color-text-secondary)] bg-[var(--color-surface)] border-[var(--color-border)]' },
};

function StatusChip({ status }: { status: VerificationStatus }) {
  const meta = STATUS_META[status];
  const Icon = meta.icon;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-semibold tracking-wide ${meta.className}`}>
      <Icon className="h-3.5 w-3.5" aria-hidden="true" />
      {status}
    </span>
  );
}

const SCREEN_COPY: Record<RepositoryRepairViewProps['screen'], {
  eyebrow: string;
  title: string;
  description: string;
  icon: typeof Search;
}> = {
  inspect: {
    eyebrow: 'REPOSITORY / INSPECT',
    title: 'Inspect Repository',
    description: 'ตรวจโครงสร้างและสถานะ repository จากแหล่งข้อมูลที่เชื่อมต่อจริง ก่อนเสนอการซ่อม',
    icon: Search,
  },
  diff: {
    eyebrow: 'REPAIR / REVIEW DIFF',
    title: 'Code Diff Viewer',
    description: 'ตรวจ diff ที่มาจากการเปลี่ยนแปลงจริงเท่านั้น ก่อนอนุมัติการนำไปใช้',
    icon: Code2,
  },
  test: {
    eyebrow: 'REPAIR / TEST CENTER',
    title: 'Test Center',
    description: 'แสดงผลการทดสอบที่ backend รันจริง พร้อมแยก NOT RUN และ BLOCKED ให้ชัดเจน',
    icon: TestTube2,
  },
  evidence: {
    eyebrow: 'REPAIR / EVIDENCE',
    title: 'Evidence Center',
    description: 'รวมหลักฐาน checksum, test output และ trace ที่ตรวจสอบย้อนกลับได้',
    icon: FileCheck2,
  },
  approval: {
    eyebrow: 'REPAIR / APPROVAL',
    title: 'Approval Center',
    description: 'การอนุมัติต้องอ้างอิง diff และ evidence จริง ไม่อนุมัติจากสถานะที่ไม่มีหลักฐาน',
    icon: ShieldAlert,
  },
};

const WORKFLOW_STEPS: Array<{ label: string; screen?: AppScreen; status: VerificationStatus }> = [
  { label: 'Repository', status: 'BLOCKED' },
  { label: 'Inspect', screen: 'inspect', status: 'BLOCKED' },
  { label: 'Analyze', status: 'PENDING' },
  { label: 'Repair', screen: 'workspace', status: 'PENDING' },
  { label: 'Review Diff', screen: 'diff', status: 'NO EVIDENCE' },
  { label: 'Test', screen: 'test', status: 'NOT RUN' },
  { label: 'Evidence', screen: 'evidence', status: 'NO EVIDENCE' },
  { label: 'Approval', screen: 'approval', status: 'PENDING' },
];

export function WorkflowStatusRail({ onNavigate }: { onNavigate: (screen: AppScreen) => void }) {
  return (
    <section aria-labelledby="repair-workflow-title" className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--color-accent)]">Verified workflow</p>
          <h2 id="repair-workflow-title" className="mt-1 text-base font-semibold text-[var(--color-text)]">Repository → Approval</h2>
        </div>
        <span className="font-mono text-[10px] text-[var(--color-text-muted)]">fail-closed</span>
      </div>
      <div className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {WORKFLOW_STEPS.map((step, index) => (
          <React.Fragment key={step.label}>
            <button
              type="button"
              disabled={!step.screen}
              onClick={() => step.screen && onNavigate(step.screen)}
              className="group flex min-h-[68px] min-w-0 items-start gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3 text-left transition-colors enabled:hover:border-[var(--color-accent)]/50 enabled:hover:bg-[var(--color-surface-hover)] disabled:cursor-default"
            >
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[var(--color-surface-raised)] font-mono text-[10px] text-[var(--color-text-muted)]">{index + 1}</span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-xs font-semibold text-[var(--color-text)]">{step.label}</span>
                <span className="mt-1 block"><StatusChip status={step.status} /></span>
              </span>
              {step.screen && <ArrowRight className="mt-1 h-3.5 w-3.5 shrink-0 text-[var(--color-text-muted)] transition-transform group-hover:translate-x-0.5" aria-hidden="true" />}
            </button>
          </React.Fragment>
        ))}
      </div>
    </section>
  );
}

export function RepositoryRepairView({ screen, nativeReady, onNavigate }: RepositoryRepairViewProps) {
  const copy = SCREEN_COPY[screen];
  const Icon = copy.icon;

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-col gap-5 px-4 py-5 pb-24 sm:px-6 sm:py-7 md:pb-8 lg:px-8">
      <header className="flex flex-col gap-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="min-w-0">
          <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-[var(--color-accent)]">{copy.eyebrow}</p>
          <div className="mt-2 flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-accent)]">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
            <div className="min-w-0">
              <h1 className="text-xl font-bold tracking-tight text-[var(--color-text)] sm:text-2xl">{copy.title}</h1>
              <p className="mt-1 max-w-2xl text-sm leading-6 text-[var(--color-text-secondary)]">{copy.description}</p>
            </div>
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <StatusChip status={nativeReady ? 'PASS' : 'BLOCKED'} />
          <span className="text-[11px] text-[var(--color-text-muted)]">ZYRQUEN Cloud Core</span>
        </div>
      </header>

      <WorkflowStatusRail onNavigate={onNavigate} />

      <section className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-2xl border border-[var(--color-danger)]/30 bg-[var(--color-danger-bg)] p-4 sm:p-5 lg:col-span-2">
          <div className="flex items-start gap-3">
            <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-[var(--color-danger)]" aria-hidden="true" />
            <div className="min-w-0">
              <h2 className="text-sm font-semibold text-[var(--color-text)]">ยังดำเนินการต่อไม่ได้จากข้อมูลที่มี</h2>
              <p className="mt-2 text-sm leading-6 text-[var(--color-text-secondary)]">
                Frontend contract ปัจจุบันยังไม่มี endpoint สำหรับ repository, branch, commit, diff, test run, evidence หรือ approval ของงานซ่อม repository โดยตรง จึงไม่แสดงผลลัพธ์จำลองและไม่เปลี่ยนสถานะเป็น PASS เอง
              </p>
            </div>
          </div>
        </div>
        <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4 sm:p-5">
          <div className="flex items-center gap-2 text-[var(--color-text)]">
            <GitBranch className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
            <h2 className="text-sm font-semibold">Repository context</h2>
          </div>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between gap-3"><dt className="text-[var(--color-text-muted)]">Source</dt><dd className="font-mono text-[var(--color-warning)]">UNVERIFIED</dd></div>
            <div className="flex items-center justify-between gap-3"><dt className="text-[var(--color-text-muted)]">Branch</dt><dd className="font-mono text-[var(--color-text-secondary)]">NO EVIDENCE</dd></div>
            <div className="flex items-center justify-between gap-3"><dt className="text-[var(--color-text-muted)]">Commit</dt><dd className="font-mono text-[var(--color-text-secondary)]">NO EVIDENCE</dd></div>
          </dl>
        </div>
      </section>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" aria-label="สถานะการตรวจสอบ">
        {[
          { label: 'Inspect output', status: 'BLOCKED' as VerificationStatus, icon: Search },
          { label: 'Patch / diff', status: 'NO EVIDENCE' as VerificationStatus, icon: Wrench },
          { label: 'Test execution', status: 'NOT RUN' as VerificationStatus, icon: TestTube2 },
          { label: 'Audit trail', status: 'PENDING' as VerificationStatus, icon: History },
        ].map((item) => {
          const ItemIcon = item.icon;
          return (
            <div key={item.label} className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-4">
              <ItemIcon className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
              <p className="mt-3 text-xs font-medium text-[var(--color-text-secondary)]">{item.label}</p>
              <div className="mt-2"><StatusChip status={item.status} /></div>
            </div>
          );
        })}
      </section>
    </div>
  );
}
