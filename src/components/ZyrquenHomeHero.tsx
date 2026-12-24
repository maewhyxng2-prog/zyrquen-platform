import React from 'react';
import { Activity, Brain, ChevronRight, Code2, FolderPlus, ShieldCheck, Wrench, Zap } from 'lucide-react';
import type { AppScreen } from '../types';

interface Props {
  nativeReady: boolean;
  onNavigate: (screen: AppScreen) => void;
}

const ACTIONS: Array<{ screen: AppScreen; title: string; desc: string; icon: React.ReactNode; cls: string }> = [
  { screen: 'workspace', title: 'เขียนโค้ด', desc: 'สร้างและแก้ไขโปรเจกต์', icon: <Code2 className="h-7 w-7 text-sky-400" />, cls: 'from-blue-950/80 to-[#071024]' },
  { screen: 'inspect', title: 'ซ่อมข้อผิดพลาด', desc: 'ตรวจและแก้ไข Bug', icon: <Wrench className="h-7 w-7 text-amber-400" />, cls: 'from-amber-950/50 to-[#071024]' },
  { screen: 'create', title: 'สร้างโปรเจกต์', desc: 'เริ่มงานใหม่', icon: <FolderPlus className="h-7 w-7 text-emerald-400" />, cls: 'from-emerald-950/50 to-[#071024]' },
  { screen: 'models', title: 'โมเดล AI', desc: 'ดูสถานะการฝึก', icon: <Brain className="h-7 w-7 text-violet-400" />, cls: 'from-violet-950/60 to-[#071024]' },
];

export function ZyrquenHomeHero({ nativeReady, onNavigate }: Props) {
  return (
    <section className="mt-4">
      <div className="relative overflow-hidden rounded-3xl border border-[var(--color-border)] bg-gradient-to-b from-[#0a1e4a] via-[#071024] to-[#040814] px-5 pb-5 pt-6">
        <div className="pointer-events-none absolute -top-24 left-1/2 h-48 w-[130%] -translate-x-1/2 rounded-[100%] border-t-2 border-sky-400/60 bg-sky-500/10 blur-[1px]" />
        <h2 className="relative text-3xl font-bold text-white">สวัสดีครับ!</h2>
        <p className="relative mt-1 text-sm text-[var(--color-text-secondary)]">วันนี้อยากให้ ZYRQUEN ช่วยอะไรดี?</p>
        <div className="relative mt-5 flex items-center gap-4 rounded-2xl border border-[var(--color-border)] bg-[#071024]/90 px-4 py-3">
          <Activity className="h-5 w-5 shrink-0 text-sky-400" />
          <span className="text-sm font-medium">สถานะระบบ</span>
          <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${nativeReady ? 'bg-emerald-500/20 text-emerald-300' : 'bg-red-500/20 text-red-300'}`}>
            {nativeReady ? 'ปกติ' : 'ออฟไลน์'}
          </span>
          <span className="ml-auto flex items-center gap-1.5 text-xs text-[var(--color-text-secondary)]">
            <ShieldCheck className="h-4 w-4 text-emerald-400" /> Sandbox ปลอดภัย
          </span>
        </div>
      </div>

      <h3 className="mt-5 flex items-center gap-2 text-base font-semibold">
        <Zap className="h-5 w-5 text-amber-400" /> งานด่วน
      </h3>
      <div className="mt-3 grid grid-cols-2 gap-3">
        {ACTIONS.map((a) => (
          <button
            key={a.screen}
            type="button"
            onClick={() => onNavigate(a.screen)}
            className={`relative rounded-2xl border border-[var(--color-border)] bg-gradient-to-br ${a.cls} p-4 text-left transition hover:border-sky-400/60 active:scale-[0.98]`}
          >
            {a.icon}
            <span className="mt-3 block font-semibold">{a.title}</span>
            <span className="mt-0.5 block text-xs text-[var(--color-text-secondary)]">{a.desc}</span>
            <ChevronRight className="absolute right-3 top-1/2 h-5 w-5 -translate-y-1/2 text-[var(--color-text-muted)]" />
          </button>
        ))}
      </div>
    </section>
  );
}
