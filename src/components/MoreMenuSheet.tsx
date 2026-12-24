import { useEffect, useState } from 'react';
import {
  Activity,
  Bot,
  BrainCircuit,
  ChevronRight,
  Cpu,
  Github,
  HeartPulse,
  Info,
  RefreshCw,
  Settings,
  ShieldCheck,
  X,
} from 'lucide-react';
import { apiRequest } from '../lib/api';
import type { AppScreen, SettingsTab, User } from '../types';
import { MobileBottomSheet } from './MobileBottomSheet';
import { ZyrquenEmblem } from './ZyrquenEmblem';

interface MoreMenuSheetProps {
  open: boolean;
  token: string | null;
  user: User;
  nativeReady: boolean;
  onClose: () => void;
  onNavigate: (screen: AppScreen, settingsTab?: SettingsTab) => void;
}

interface HealthSnapshot {
  ok: boolean;
  nativeCore?: string;
  nativeTrainingReady?: boolean;
  pythonVersion?: string;
  timestamp?: string;
}

interface GpuSnapshot {
  ok?: boolean;
  available?: boolean;
  devices?: Array<{
    name?: string;
    temperature_c?: number | null;
    utilization_pct?: number | null;
    memory_used_mb?: number | null;
    memory_total_mb?: number | null;
  }>;
  reason?: string;
}

interface IdentitiesSnapshot {
  identities?: Array<{ provider?: string; email?: string; display_name?: string }>;
}

interface SandboxSnapshot {
  ok?: boolean;
  bubblewrap_installed?: boolean;
  default_isolation_mode?: string;
  hardened_mode_available?: boolean;
  arbitrary_shell_allowed?: boolean;
  registered_capabilities?: number;
}

interface Adapter800MSnapshot {
  ok?: boolean;
  adapter_status?: string;
  connected_to_orchestrator?: boolean;
  torch_available?: boolean;
  checkpoint_present?: boolean;
  blockers?: string[];
}

type SubPanel = 'menu' | 'health' | 'about';

export function MoreMenuSheet({
  open,
  token,
  user,
  nativeReady,
  onClose,
  onNavigate,
}: MoreMenuSheetProps) {
  const [subPanel, setSubPanel] = useState<SubPanel>('menu');
  const [health, setHealth] = useState<HealthSnapshot | null>(null);
  const [gpu, setGpu] = useState<GpuSnapshot | null>(null);
  const [sandbox, setSandbox] = useState<SandboxSnapshot | null>(null);
  const [adapter800m, setAdapter800m] = useState<Adapter800MSnapshot | null>(null);
  const [githubConnected, setGithubConnected] = useState<boolean | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(false);

  const closeSheet = () => {
    setSubPanel('menu');
    onClose();
  };

  useEffect(() => {
    if (!open) return undefined;
    const controller = new AbortController();
    let active = true;
    setLoadingStatus(true);

    const reqs: Array<Promise<void>> = [
      apiRequest<HealthSnapshot>('/api/health', { signal: controller.signal })
        .then((res) => {
          if (active) setHealth(res);
        })
        .catch(() => {
          if (active) setHealth({ ok: false, nativeCore: 'offline' });
        }),
    ];

    if (token) {
      reqs.push(
        apiRequest<GpuSnapshot>('/api/developer/gpu-thermal', { token, signal: controller.signal })
          .then((res) => {
            if (active) setGpu(res);
          })
          .catch(() => {
            if (active) setGpu(null);
          }),
        apiRequest<SandboxSnapshot>('/api/sandbox/status', { token, signal: controller.signal })
          .then((res) => {
            if (active && res?.ok) setSandbox(res);
          })
          .catch(() => {
            if (active) setSandbox(null);
          }),
        apiRequest<Adapter800MSnapshot>('/api/models/800m/status', { token, signal: controller.signal })
          .then((res) => {
            if (active && res?.ok) setAdapter800m(res);
          })
          .catch(() => {
            if (active) setAdapter800m(null);
          }),
        apiRequest<IdentitiesSnapshot>('/api/auth/identities', { token, signal: controller.signal })
          .then((res) => {
            if (!active) return;
            const list = res?.identities || [];
            setGithubConnected(list.some((item) => String(item.provider || '').toLowerCase() === 'github'));
          })
          .catch(() => {
            if (active) setGithubConnected(null);
          })
      );
    }

    void Promise.allSettled(reqs).finally(() => {
      if (active) setLoadingStatus(false);
    });

    return () => {
      active = false;
      controller.abort();
    };
  }, [open, token]);

  const menuItems: Array<{
    id: string;
    label: string;
    subtitle: string;
    icon: typeof Bot;
    iconTone: string;
    badge?: string;
    onSelect: () => void;
  }> = [
    {
      id: 'more-activity',
      label: 'Agent และกิจกรรม',
      subtitle: 'ติดตามขั้นตอน DAG และประวัติการทำงานจริง',
      icon: Bot,
      iconTone: 'text-sky-400 bg-sky-500/15 border-sky-400/25',
      onSelect: () => {
        closeSheet();
        onNavigate('activity');
      },
    },
    {
      id: 'more-models-800m',
      label: 'โมเดล ZYRQUEN 800M',
      subtitle: 'สถานะสถาปัตยกรรม 800M และ Model Registry',
      icon: BrainCircuit,
      iconTone: 'text-violet-400 bg-violet-500/15 border-violet-400/25',
      badge: 'Registry',
      onSelect: () => {
        closeSheet();
        onNavigate('models');
      },
    },
    {
      id: 'more-training',
      label: 'Training Status',
      subtitle: 'คิวการฝึก Checkpoints และการอนุมัติ',
      icon: Activity,
      iconTone: 'text-blue-400 bg-blue-500/15 border-blue-400/25',
      onSelect: () => {
        closeSheet();
        onNavigate('training');
      },
    },
    {
      id: 'more-security',
      label: 'Sandbox & Security',
      subtitle: 'หลักฐาน QA, สิทธิ์ และความปลอดภัยของ Sandbox',
      icon: ShieldCheck,
      iconTone: 'text-emerald-400 bg-emerald-500/15 border-emerald-400/25',
      onSelect: () => {
        closeSheet();
        onNavigate('evidence');
      },
    },
    {
      id: 'more-github',
      label: 'GitHub Connection',
      subtitle:
        githubConnected === true
          ? 'เชื่อมต่อบัญชี GitHub แล้ว'
          : githubConnected === false
            ? 'ยังไม่ได้เชื่อมต่อบัญชี GitHub'
            : 'ตรวจสอบสถานะการเชื่อมต่อในตั้งค่าบัญชี',
      icon: Github,
      iconTone: 'text-slate-200 bg-slate-500/15 border-slate-400/25',
      badge:
        githubConnected === true
          ? 'Connected'
          : githubConnected === false
            ? 'Not Connected'
            : 'Unknown',
      onSelect: () => {
        closeSheet();
        onNavigate('settings', 'account');
      },
    },
    {
      id: 'more-health',
      label: 'System Health',
      subtitle: nativeReady ? 'Core พร้อมทำงาน · ดูรายละเอียดจริง' : 'Core Offline · ตรวจสอบระบบ',
      icon: HeartPulse,
      iconTone: nativeReady
        ? 'text-emerald-400 bg-emerald-500/15 border-emerald-400/25'
        : 'text-rose-400 bg-rose-500/15 border-rose-400/25',
      badge: nativeReady ? 'Online' : 'Offline',
      onSelect: () => setSubPanel('health'),
    },
    {
      id: 'more-settings',
      label: 'Settings',
      subtitle: 'บัญชี ผู้พัฒนา ธีม และภาษา',
      icon: Settings,
      iconTone: 'text-sky-300 bg-blue-500/15 border-blue-400/25',
      onSelect: () => {
        closeSheet();
        onNavigate('settings', 'account');
      },
    },
    {
      id: 'more-about',
      label: 'About ZYRQUEN',
      subtitle: 'รายละเอียดสถาปัตยกรรมและสถานะการเชื่อมต่อจริง',
      icon: Info,
      iconTone: 'text-indigo-300 bg-indigo-500/15 border-indigo-400/25',
      onSelect: () => setSubPanel('about'),
    },
  ];

  const primaryGpu = gpu?.available && gpu.devices && gpu.devices.length > 0 ? gpu.devices[0] : null;

  return (
    <MobileBottomSheet
      open={open}
      title={
        subPanel === 'health'
          ? 'System Health'
          : subPanel === 'about'
            ? 'About ZYRQUEN'
            : 'เมนูเพิ่มเติม'
      }
      subtitle={
        subPanel === 'health'
          ? 'ข้อมูลสถานะจริงจาก Backend และ Hardware Probe'
          : subPanel === 'about'
            ? 'AI Agent for Developer & Repair'
            : `${user.display_name} · ${user.role}`
      }
      ariaLabel="เมนูเพิ่มเติม ZYRQUEN"
      closeLabel="ปิดเมนูเพิ่มเติม"
      onClose={closeSheet}
    >
      {subPanel === 'menu' && (
        <div className="space-y-1.5 pb-2">
          {menuItems.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                onClick={item.onSelect}
                className="flex min-h-[54px] w-full items-center gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)]/80 px-3 py-2.5 text-left transition-colors hover:border-[var(--color-border-strong)] hover:bg-[var(--color-surface-hover)]"
              >
                <span
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border ${item.iconTone}`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-semibold text-[var(--color-text)]">
                      {item.label}
                    </span>
                    {item.badge && (
                      <span className="shrink-0 rounded-full border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2 py-0.5 font-mono text-[10px] text-[var(--color-text-secondary)]">
                        {item.badge}
                      </span>
                    )}
                  </div>
                  <p className="truncate text-[11px] text-[var(--color-text-secondary)]">
                    {item.subtitle}
                  </p>
                </div>
                <ChevronRight className="h-4 w-4 shrink-0 text-[var(--color-text-muted)]" aria-hidden="true" />
              </button>
            );
          })}
        </div>
      )}

      {subPanel === 'health' && (
        <div className="space-y-3 pb-2">
          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)]/85 p-3.5 text-xs space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[var(--color-text-secondary)]">Python Native Core</span>
              <span className="inline-flex items-center gap-1.5 font-mono font-semibold text-[var(--color-text)]">
                <span
                  className={`h-2 w-2 rounded-full ${
                    health?.ok ? 'bg-[var(--color-success)]' : 'bg-[var(--color-danger)]'
                  }`}
                />
                {loadingStatus
                  ? 'กำลังตรวจสอบ...'
                  : health?.nativeCore === 'ready'
                    ? 'Online (Ready)'
                    : health?.ok
                      ? health.nativeCore || 'Degraded'
                      : 'Offline / Not Connected'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2">
              <span className="text-[var(--color-text-secondary)]">Python Runtime</span>
              <span className="font-mono text-[var(--color-text)]">
                {health?.pythonVersion || 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2">
              <span className="text-[var(--color-text-secondary)]">Training Engine</span>
              <span className="font-mono text-[var(--color-text)]">
                {health?.nativeTrainingReady === true
                  ? 'Ready'
                  : health?.nativeTrainingReady === false
                    ? 'Not Ready'
                    : 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2">
              <span className="inline-flex items-center gap-1.5 text-[var(--color-text-secondary)]">
                <Cpu className="h-3.5 w-3.5" aria-hidden="true" />
                GPU Probe
              </span>
              <span className="max-w-[60%] truncate text-right font-mono text-[var(--color-text)]">
                {primaryGpu
                  ? `${primaryGpu.name || 'NVIDIA GPU'}${
                      primaryGpu.memory_total_mb
                        ? ` (${(primaryGpu.memory_total_mb / 1024).toFixed(1)} GB)`
                        : ''
                    }`
                  : gpu?.available === false
                    ? 'ไม่พบ GPU'
                    : 'Unknown'}
              </span>
            </div>
            {primaryGpu && (
              <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2 text-[11px] text-[var(--color-text-secondary)]">
                <span>อุณหภูมิ / การใช้งาน</span>
                <span className="font-mono tabular-nums text-[var(--color-text)]">
                  {primaryGpu.temperature_c ?? '—'}°C · {primaryGpu.utilization_pct ?? '—'}%
                </span>
              </div>
            )}
            <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2">
              <span className="text-[var(--color-text-secondary)]">Sandbox Mode</span>
              <span className="font-mono text-[var(--color-text)]">
                {sandbox
                  ? `${sandbox.default_isolation_mode || 'restricted'} · bwrap=${sandbox.bubblewrap_installed ? 'yes' : 'no'}`
                  : 'Unknown'}
              </span>
            </div>
            <div className="flex items-center justify-between gap-2 border-t border-[var(--color-border)]/70 pt-2">
              <span className="text-[var(--color-text-secondary)]">800M Adapter</span>
              <span className="font-mono text-[var(--color-text)]">
                {adapter800m
                  ? `${adapter800m.adapter_status || 'NOT_READY'}${
                      adapter800m.connected_to_orchestrator ? ' (Connected)' : ' (Unlinked)'
                    }`
                  : 'Unknown'}
              </span>
            </div>
            {!primaryGpu && gpu?.reason && (
              <p className="border-t border-[var(--color-border)]/70 pt-2 text-[11px] text-[var(--color-text-muted)]">
                {gpu.reason}
              </p>
            )}
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setSubPanel('menu')}
              className="flex min-h-[44px] flex-1 items-center justify-center rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)]"
            >
              กลับเมนู
            </button>
            <button
              type="button"
              onClick={() => {
                closeSheet();
                onNavigate('settings', user.role === 'admin' ? 'admin' : 'developer');
              }}
              className="zyrq-btn-gradient flex min-h-[44px] flex-1 items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-semibold"
            >
              <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
              <span>เปิดหน้าตรวจสอบ</span>
            </button>
          </div>
        </div>
      )}

      {subPanel === 'about' && (
        <div className="space-y-3 pb-2">
          <div className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)]/85 p-4">
            <div className="flex items-center gap-3">
              <ZyrquenEmblem size={36} active={nativeReady} />
              <div className="min-w-0">
                <p className="font-display text-base font-bold text-[var(--color-text)]">
                  ZYRQUEN Ω∞
                </p>
                <p className="text-xs text-[var(--color-text-secondary)]">
                  AI Agent for Developer &amp; Repair
                </p>
              </div>
            </div>
            <div className="mt-3 space-y-2 border-t border-[var(--color-border)]/70 pt-3 text-xs text-[var(--color-text-secondary)]">
              <p>
                <strong className="text-[var(--color-text)]">สถาปัตยกรรมที่ทำงานจริง:</strong>{' '}
                Chat API → Python Worker → Orchestrator → Tool Registry → Sandbox / Workspace → Build Runner → Tests
              </p>
              <p>
                <strong className="text-[var(--color-text)]">สถานะ ZYRQUEN 800M:</strong>{' '}
                เป็นสถาปัตยกรรมแยกอิสระ ยังไม่เชื่อมกับ Orchestrator หลักจนกว่าจะผ่านการทดสอบเชื่อมต่อจริง
              </p>
              <p>
                <strong className="text-[var(--color-text)]">ความปลอดภัย:</strong>{' '}
                ไม่เปิด Shell อิสระ, ผ่าน Permission Gate และ Sandbox Isolation ตามนโยบาย Fail-Closed
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setSubPanel('menu')}
            className="flex min-h-[44px] w-full items-center justify-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-text)]"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            <span>กลับเมนูเพิ่มเติม</span>
          </button>
        </div>
      )}
    </MobileBottomSheet>
  );
}
