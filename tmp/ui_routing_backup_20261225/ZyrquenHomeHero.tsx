import React from 'react';
import {
  Bot,
  ChevronRight,
  Cpu,
  FolderKanban,
  ListTodo,
  ShieldCheck,
  Wrench,
} from 'lucide-react';
import type { AppScreen } from '../types';

export interface HomeSystemSnapshot {
  gpuLabel: string | null;
  gpuAvailable: boolean | null;
  modelLabel: string | null;
  agentStatusLabel: string;
}

interface Props {
  nativeReady: boolean;
  displayName?: string;
  systemSnapshot?: HomeSystemSnapshot;
  onNavigate: (screen: AppScreen) => void;
}

const QUICK_ACTIONS: Array<{
  screen: AppScreen;
  title: string;
  desc: string;
  icon: React.ComponentType<{ className?: string }>;
}> = [
  {
    screen: 'workspace',
    title: 'แชตเอเจนต์',
    desc: 'เริ่มสนทนาหรือสั่งงาน AI Agent',
    icon: Bot,
  },
  {
    screen: 'tasks',
    title: 'งานของฉัน',
    desc: 'ติดตามสถานะงานและประวัติล่าสุด',
    icon: ListTodo,
  },
  {
    screen: 'terminal',
    title: 'พื้นที่ทำงาน',
    desc: 'จัดการไฟล์โปรเจกต์และเครื่องมือ Sandbox',
    icon: FolderKanban,
  },
  {
    screen: 'inspect',
    title: 'ตรวจโค้ดและซ่อม',
    desc: 'ตรวจสอบ Diff ทดสอบ และเก็บหลักฐาน',
    icon: Wrench,
  },
  {
    screen: 'restoreproof',
    title: 'RestoreProof',
    desc: 'ตรวจสอบและพิสูจน์การกู้คืนข้อมูลสำรองจริง',
    icon: ShieldCheck,
  },
];

export function ZyrquenHomeHero({
  nativeReady,
  displayName,
  systemSnapshot,
  onNavigate,
}: Props) {
  const gpuText =
    systemSnapshot?.gpuLabel ??
    (systemSnapshot?.gpuAvailable === false ? 'ไม่พร้อมใช้งาน' : 'ยังไม่รายงาน');
  const modelText = systemSnapshot?.modelLabel ?? 'ยังไม่มี Checkpoint ที่ใช้งาน';
  const agentText = systemSnapshot?.agentStatusLabel ?? 'ว่าง';

  return (
    <section className="space-y-4">
      <div className="space-y-1 pt-1">
        <h2 className="text-xl font-semibold tracking-tight text-[var(--color-text)] sm:text-2xl">
          {displayName ? `สวัสดี, ${displayName}` : 'สวัสดีครับ'}
        </h2>
        <p className="text-sm text-[var(--color-text-secondary)]">
          วันนี้อยากให้ ZYRQUEN ช่วยงานอะไรดี?
        </p>
      </div>

      {/* Real-time System, GPU & Model Status Strip */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-[var(--color-border)] py-2.5 text-xs text-[var(--color-text-secondary)] tabular-nums">
        <span className="inline-flex items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
            }`}
          />
          <span className="font-medium text-[var(--color-text)]">
            {nativeReady ? 'เชื่อมต่อแล้ว' : 'ออฟไลน์'}
          </span>
        </span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="inline-flex items-center gap-1.5">
          <Cpu className="h-3.5 w-3.5 text-[var(--color-text-muted)]" aria-hidden="true" />
          <span>GPU: {gpuText}</span>
        </span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="truncate font-mono text-[11.5px]">โมเดล: {modelText}</span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-text-muted)]" aria-hidden="true" />
          <span>เอเจนต์: {agentText}</span>
        </span>
      </div>

      {/* Clean Minimal Quick Actions */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {QUICK_ACTIONS.map((action, idx) => {
          const Icon = action.icon;
          const isFullWidthLast = QUICK_ACTIONS.length % 2 === 1 && idx === QUICK_ACTIONS.length - 1;
          return (
            <button
              key={action.screen}
              type="button"
              onClick={() => onNavigate(action.screen)}
              className={`group flex min-h-[62px] items-center gap-3 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 py-2.5 text-left transition-colors hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-raised)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                isFullWidthLast ? 'sm:col-span-2' : ''
              }`}
            >
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-accent)]">
                <Icon className="h-4 w-4" aria-hidden="true" />
              </div>
              <div className="min-w-0 flex-1">
                <span className="block truncate text-[13.5px] font-medium text-[var(--color-text)]">
                  {action.title}
                </span>
                <span className="mt-0.5 block truncate text-xs text-[var(--color-text-secondary)]">
                  {action.desc}
                </span>
              </div>
              <ChevronRight
                className="h-4 w-4 shrink-0 text-[var(--color-text-muted)] transition-transform group-hover:translate-x-0.5"
                aria-hidden="true"
              />
            </button>
          );
        })}
      </div>
    </section>
  );
}
