import { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, LockKeyhole, Orbit, ShieldCheck, XCircle } from 'lucide-react';
import { apiRequest } from '../lib/api';
import { ZyrquenInfinityMark } from './ZyrquenEmblem';

type PublicRuntimeState = 'CHECKING' | 'READY' | 'BLOCKED' | 'OFFLINE';

interface PublicWebsiteProps {
  theme: 'dark' | 'light';
}

export function PublicWebsite({ theme }: PublicWebsiteProps) {
  const [runtimeState, setRuntimeState] = useState<PublicRuntimeState>('CHECKING');
  const [authInitialized, setAuthInitialized] = useState<boolean | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function checkPublicStatus() {
      try {
        const [health, auth] = await Promise.all([
          apiRequest<{ ok: boolean; nativeCore?: string }>('/api/health'),
          apiRequest<{ initialized: boolean }>('/api/auth/status'),
        ]);
        if (cancelled) return;
        setAuthInitialized(Boolean(auth.initialized));
        setRuntimeState(health.ok && health.nativeCore === 'ready' ? 'READY' : 'BLOCKED');
      } catch {
        if (!cancelled) {
          setAuthInitialized(null);
          setRuntimeState(navigator.onLine ? 'BLOCKED' : 'OFFLINE');
        }
      }
    }
    void checkPublicStatus();
    return () => {
      cancelled = true;
    };
  }, []);

  const statusLabel =
    runtimeState === 'READY'
      ? 'NATIVE CORE READY'
      : runtimeState === 'CHECKING'
        ? 'CHECKING RUNTIME'
        : runtimeState === 'OFFLINE'
          ? 'OFFLINE'
          : 'RUNTIME BLOCKED';

  return (
    <main className="zyrq-orbital-shell min-h-[100dvh] overflow-x-hidden text-[var(--color-text)]">
      <header className="mx-auto flex w-full max-w-7xl items-center justify-between px-5 py-5 sm:px-8 lg:px-12">
        <a href="/site" className="flex items-center gap-3 rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)]" aria-label="ZYRQUEN public website">
          <ZyrquenInfinityMark size={42} glow={theme === 'dark'} />
          <span className="font-display text-sm font-bold tracking-[0.18em]">ZYRQUEN Ω∞</span>
        </a>
        <nav className="flex items-center gap-2" aria-label="Public website navigation">
          <a href="#capabilities" className="hidden rounded-xl px-3 py-2 text-sm text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] sm:inline-flex">ความสามารถ</a>
          <a href="/login" className="inline-flex min-h-[42px] items-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 text-sm font-semibold text-[var(--color-text)] shadow-sm hover:border-[var(--color-accent)]">
            เข้าสู่ระบบ <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </a>
        </nav>
      </header>

      <section className="mx-auto grid w-full max-w-7xl items-center gap-12 px-5 pb-20 pt-10 sm:px-8 sm:pt-16 lg:grid-cols-[1.05fr_0.95fr] lg:px-12 lg:pb-28 lg:pt-24">
        <div>
          <p className="zyrq-section-kicker">ORBITAL INTELLIGENCE PLATFORM</p>
          <h1 className="mt-4 max-w-3xl text-4xl font-bold leading-[1.08] tracking-tight sm:text-6xl lg:text-7xl">Native intelligence for real engineering work.</h1>
          <p className="mt-6 max-w-2xl text-base leading-8 text-[var(--color-text-secondary)] sm:text-lg">ZYRQUEN Ω∞ รวมการคิด การเรียนรู้ ความจำ และการลงมือทำไว้ในพื้นที่ควบคุมเดียว โดยแสดงหลักฐานตามผลที่ runtime และ API ตรวจสอบได้จริง</p>
          <div className="mt-8 flex flex-col gap-3 sm:flex-row">
            <a href="/login" className="inline-flex min-h-[48px] items-center justify-center gap-2 rounded-xl bg-[var(--color-primary)] px-5 text-sm font-bold text-[var(--color-bg)] shadow-[var(--shadow-glow)] hover:bg-[var(--color-primary-hover)]">เปิด Intelligence Command Center <ArrowRight className="h-4 w-4" aria-hidden="true" /></a>
            <a href="#capabilities" className="inline-flex min-h-[48px] items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-5 text-sm font-semibold text-[var(--color-text)] hover:bg-[var(--color-surface-hover)]">ดูระบบทำอะไรได้บ้าง</a>
          </div>
          <div className="mt-8 flex flex-wrap items-center gap-2 text-[11px] font-semibold">
            <span className={`inline-flex items-center gap-2 rounded-full border px-3 py-1.5 ${runtimeState === 'READY' ? 'border-[var(--color-success)]/35 bg-[var(--color-success-bg)] text-[var(--color-success)]' : 'border-[var(--color-warning)]/35 bg-[var(--color-warning-bg)] text-[var(--color-warning)]'}`}>
              {runtimeState === 'READY' ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
              {statusLabel}
            </span>
            <span className="rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1.5 text-[var(--color-text-muted)]">{authInitialized === true ? 'AUTH READY' : authInitialized === false ? 'FIRST-USER SETUP' : 'AUTH UNVERIFIED'}</span>
          </div>
        </div>

        <div className="relative mx-auto flex w-full max-w-md items-center justify-center">
          <div className="absolute h-72 w-72 rounded-full bg-[var(--color-primary)]/10 blur-3xl" aria-hidden="true" />
          <div className="zyrq-surface-card relative w-full rounded-[var(--radius-xl)] border p-6 sm:p-8">
            <div className="flex items-center justify-between border-b border-[var(--color-border)] pb-5">
              <div><p className="zyrq-section-kicker">COMMAND FABRIC</p><h2 className="mt-1 text-xl font-bold">One verified control plane</h2></div>
              <Orbit className="h-7 w-7 text-[var(--color-accent)]" aria-hidden="true" />
            </div>
            <div className="mt-6 space-y-3">
              {['Command Center', 'Repository Repair', 'Evidence & Approval'].map((item, index) => (
                <div key={item} className="flex items-center gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-3.5">
                  <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[var(--color-violet-bg)] font-mono text-xs font-bold text-[var(--color-accent)]">0{index + 1}</span>
                  <span className="text-sm font-semibold">{item}</span>
                  <ShieldCheck className="ml-auto h-4 w-4 text-[var(--color-success)]" aria-hidden="true" />
                </div>
              ))}
            </div>
            <div className="mt-6 rounded-xl border border-[var(--color-border)] bg-[var(--color-bg)]/70 p-4 text-sm leading-6 text-[var(--color-text-secondary)]"><LockKeyhole className="mb-2 h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />คำสั่งและผลลัพธ์จะเข้าสู่ authenticated workspace ก่อนใช้งาน runtime จริง</div>
          </div>
        </div>
      </section>

      <section id="capabilities" className="mx-auto w-full max-w-7xl scroll-mt-6 px-5 pb-20 sm:px-8 lg:px-12">
        <div className="mb-8 max-w-2xl"><p className="zyrq-section-kicker">NATIVE GENERAL INTELLIGENCE</p><h2 className="mt-2 text-3xl font-bold tracking-tight sm:text-4xl">คิดเป็นระบบ ลงมืออย่างตรวจสอบได้</h2><p className="mt-3 text-[var(--color-text-secondary)]">Public Website เป็นประตูเข้าสู่ระบบ ส่วน Command Center จะเปิดใช้งานหลัง authentication และใช้ข้อมูลจาก runtime/API เดิม</p></div>
        <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
          {[['Reasoning', 'วางแผนและอธิบายเส้นทางการทำงานตามโหมดที่ runtime รองรับ'], ['Learning', 'จัดการ model/training controls ภายใต้ approval และสถานะจริง'], ['Memory', 'เชื่อม conversation, knowledge และ workspace context'], ['Execution', 'ตรวจ repository, repair, test และ evidence แบบ fail-closed']].map(([title, detail]) => <article key={title} className="zyrq-surface-card rounded-2xl border p-5"><p className="text-sm font-bold text-[var(--color-accent)]">{title}</p><p className="mt-2 text-sm leading-6 text-[var(--color-text-secondary)]">{detail}</p></article>)}
        </div>
      </section>

      <footer className="border-t border-[var(--color-border)] px-5 py-7 text-center text-xs text-[var(--color-text-muted)] sm:px-8">ZYRQUEN Ω∞ · Native Intelligence Engineering Platform · สถานะทั้งหมดอ้างอิงจากระบบจริง</footer>
    </main>
  );
}
