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
    title: 'Agent Chat',
    desc: 'เริ่มสนทนาหรือสั่งงาน AI Agent',
    icon: Bot,
  },
  {
    screen: 'tasks',
    title: 'My Tasks',
    desc: 'ดูงานที่กำลังทำและประวัติล่าสุด',
    icon: ListTodo,
  },
  {
    screen: 'terminal',
    title: 'Workspace',
    desc: 'ไฟล์โปรเจกต์และเครื่องมือ Sandbox',
    icon: FolderKanban,
  },
  {
    screen: 'inspect',
    title: 'Inspect & Repair',
    desc: 'ตรวจสอบโค้ดและดู Diff อย่างปลอดภัย',
    icon: Wrench,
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
    (systemSnapshot?.gpuAvailable === false ? 'Unavailable' : 'Not reported');
  const modelText = systemSnapshot?.modelLabel ?? 'No active checkpoint';
  const agentText = systemSnapshot?.agentStatusLabel ?? 'Idle';

  return (
    <section className="space-y-5">
      <div className="space-y-1.5 pt-1">
        <h2 className="text-2xl font-semibold tracking-tight text-[var(--color-text)] sm:text-3xl">
          {displayName ? `สวัสดี, ${displayName}` : 'สวัสดีครับ'}
        </h2>
        <p className="text-sm text-[var(--color-text-secondary)] sm:text-[15px]">
          วันนี้อยากให้ ZYRQUEN ช่วยงานอะไรดี?
        </p>
      </div>

      {/* Honest System, GPU & Model Status Strip (real API data only) */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-[var(--color-border)] py-3 text-xs text-[var(--color-text-secondary)]">
        <span className="inline-flex items-center gap-1.5">
          <span
            className={`h-1.5 w-1.5 rounded-full ${
              nativeReady ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
            }`}
          />
          <span className="font-medium text-[var(--color-text)]">
            {nativeReady ? 'Connected' : 'Offline'}
          </span>
        </span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="inline-flex items-center gap-1.5">
          <Cpu className="h-3.5 w-3.5 text-[var(--color-text-muted)]" aria-hidden="true" />
          <span>GPU: {gpuText}</span>
        </span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="truncate">Model: {modelText}</span>
        <span aria-hidden="true" className="text-[var(--color-border)]">·</span>
        <span className="inline-flex items-center gap-1.5">
          <ShieldCheck className="h-3.5 w-3.5 text-[var(--color-text-muted)]" aria-hidden="true" />
          <span>Agent: {agentText}</span>
        </span>
      </div>

      {/* Clean Minimal Quick Actions */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {QUICK_ACTIONS.map((action) => {
          const Icon = action.icon;
          return (
            <button
              key={action.screen}
              type="button"
              onClick={() => onNavigate(action.screen)}
              className="group flex min-h-[68px] items-center gap-3.5 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-left transition-colors hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-raised)] active:scale-[0.99] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]"
            >
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-accent)]">
                <Icon className="h-4.5 w-4.5" aria-hidden="true" />
              </div>
              <div className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium text-[var(--color-text)]">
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
