import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Folder,
  FolderKanban,
  Info,
  Maximize2,
  MessageSquareMore,
  ShieldCheck,
  TerminalSquare,
  Trash2,
  Wrench,
  Zap,
  FileText,
  Database,
  Settings,
} from 'lucide-react';
import { fetchWorkspaceStatus, type WorkspaceStatus } from '../services/workspaceApi';
import { fetchDatasetSummary, type DatasetSummaryResponse } from '../services/datasetApi';
import type {
  ActivityEntry,
  Project,
  ResourceItem,
  RouteKey,
  UserPreferences,
  WorkspaceFile,
} from '../types/zyrquen';
import { formatThaiDateTime } from '../utils/formatters';
import heroBannerImage from '../assets/images/zyrquen_hero_banner_1798555003247.jpg';
import { CashflowSummaryChart } from '../components/dashboard/CashflowSummaryChart';

interface TerminalStatusSnapshot {
  controlPlane?: string;
  execution?: string;
  executionAllowed?: boolean;
  persistence?: { configured?: boolean; connected?: boolean };
  isolation?: { isolationReady?: boolean };
  resourceLimits?: { resourceLimitsReady?: boolean };
  blockers?: string[];
}

interface HomeDashboardProps {
  preferences: UserPreferences;
  projects: Project[];
  files: WorkspaceFile[];
  resources: ResourceItem[];
  activities: ActivityEntry[];
  onCreateProject: () => void;
  onOpenWorkspace: (projectId?: string) => void;
  onNavigate: (route: RouteKey) => void;
  onQuickImportResource: () => void;
}

interface ConsoleLine {
  id: string;
  kind: 'command' | 'heading' | 'ok' | 'warn' | 'muted' | 'sample';
  text: string;
  commandToRun?: string;
}

const HERO_IMAGE = heroBannerImage;

export function HomeDashboard({
  projects,
  files,
  resources,
  activities,
  onCreateProject,
  onOpenWorkspace,
  onNavigate,
}: HomeDashboardProps) {
  const [backendStatus, setBackendStatus] = useState<WorkspaceStatus | null>(null);
  const [terminalInfo, setTerminalInfo] = useState<TerminalStatusSnapshot | null>(null);
  const [datasetSummary, setDatasetSummary] = useState<DatasetSummaryResponse | null>(null);
  const [statusLoading, setStatusLoading] = useState(true);
  const [apiError, setApiError] = useState(false);

  const [agentMode, setAgentMode] = useState(true);
  const [cmdInput, setCmdInput] = useState('');
  const [extraLines, setExtraLines] = useState<ConsoleLine[]>([]);
  const [clearedDefault, setClearedDefault] = useState(false);
  const consoleEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let cancelled = false;

    const refresh = async () => {
      if (document.hidden) return;
      try {
        const [wsStatus, termRes, dsRes] = await Promise.all([
          fetchWorkspaceStatus({ timeoutMs: 5000 }),
          fetch('/api/terminal/status').then(async (r) =>
            r.ok ? ((await r.json()) as TerminalStatusSnapshot) : null
          ),
          fetchDatasetSummary().catch(() => null),
        ]);
        if (!cancelled) {
          setBackendStatus(wsStatus);
          setTerminalInfo(termRes);
          if (dsRes) setDatasetSummary(dsRes);
          setApiError(false);
        }
      } catch {
        if (!cancelled) {
          setApiError(true);
        }
      } finally {
        if (!cancelled) setStatusLoading(false);
      }
    };

    void refresh();
    const timer = window.setInterval(() => void refresh(), 20000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  const dbConnected = terminalInfo?.persistence?.connected === true;
  const authConfigured =
    typeof backendStatus?.authentication === 'object' &&
    backendStatus.authentication !== null &&
    (backendStatus.authentication as { configured?: boolean }).configured === true;
  const isolationReady = terminalInfo?.isolation?.isolationReady === true;
  const executionAllowed =
    backendStatus?.executionAllowed === true || terminalInfo?.executionAllowed === true;

  const blockerCount = useMemo(() => {
    const wsBlockers = Array.isArray(backendStatus?.blockers) ? backendStatus.blockers.length : 0;
    const termBlockers = Array.isArray(terminalInfo?.blockers) ? terminalInfo.blockers.length : 0;
    return Math.max(wsBlockers, termBlockers);
  }, [backendStatus, terminalInfo]);

  const defaultLines = useMemo<ConsoleLine[]>(() => {
    if (clearedDefault) return [];
    const dbText = dbConnected
      ? 'เชื่อมต่อฐานข้อมูล PostgreSQL เรียบร้อย'
      : 'โหมดในเครื่อง (Local Workspace) · รอเชื่อมต่อ PostgreSQL';
    return [
      { id: 'd-1', kind: 'command', text: 'zyrquen --status' },
      { id: 'd-2', kind: 'heading', text: 'ZYRQUEN Platform' },
      {
        id: 'd-3',
        kind: apiError ? 'warn' : dbConnected ? 'ok' : 'warn',
        text: apiError
          ? '⚠ ยังติดต่อ API Server ไม่ได้'
          : `✓ API Server พร้อมทำงาน | ${dbText}`,
      },
      { id: 'd-4', kind: 'muted', text: `โปรเจกต์ ${projects.length} รายการ · ไฟล์ ${files.length} รายการ · คลังข้อมูล ${resources.length} รายการ` },
      { id: 'd-5', kind: 'heading', text: '> ตัวอย่างคำสั่ง:' },
      {
        id: 'd-6',
        kind: 'sample',
        text: '  - สร้างโปรเจกต์ใหม่:   zyrquen create my-app',
        commandToRun: 'zyrquen create my-app',
      },
      {
        id: 'd-7',
        kind: 'sample',
        text: '  - ดูรายชื่อโปรเจกต์:   zyrquen projects',
        commandToRun: 'zyrquen projects',
      },
      {
        id: 'd-8',
        kind: 'sample',
        text: '  - ตรวจสอบสถานะระบบ:  zyrquen status',
        commandToRun: 'zyrquen status',
      },
      {
        id: 'd-9',
        kind: 'sample',
        text: '  - เปิดคลังวิจัย M6.8: zyrquen datasets',
        commandToRun: 'zyrquen datasets',
      },
    ];
  }, [clearedDefault, apiError, dbConnected, projects.length, files.length, resources.length]);

  const allLines = [...defaultLines, ...extraLines];

  const runConsoleCommand = (rawCommand: string) => {
    const trimmed = rawCommand.trim();
    if (!trimmed) return;
    const stamp = `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;

    if (trimmed === 'clear' || trimmed === 'cls') {
      setClearedDefault(true);
      setExtraLines([]);
      setCmdInput('');
      return;
    }

    const appended: ConsoleLine[] = [{ id: `${stamp}-c`, kind: 'command', text: trimmed }];

    if (trimmed === 'help') {
      appended.push(
        { id: `${stamp}-1`, kind: 'muted', text: 'คำสั่งที่รองรับ: zyrquen status, zyrquen projects, zyrquen create <name>, zyrquen run --task "...", clear' }
      );
    } else if (trimmed === 'zyrquen status' || trimmed === 'zyrquen --status') {
      appended.push(
        {
          id: `${stamp}-1`,
          kind: apiError ? 'warn' : 'ok',
          text: apiError
            ? 'API: ออฟไลน์'
            : `API: ปกติ | Database: ${dbConnected ? 'เชื่อมต่อแล้ว' : 'ยังไม่ตั้งค่า'} | Auth: ${authConfigured ? 'ตั้งค่าแล้ว' : 'ยังไม่ตั้งค่า'} | Worker: ${isolationReady ? 'พร้อม' : 'Fail-closed'}`,
        },
        {
          id: `${stamp}-2`,
          kind: 'muted',
          text: `Execute: ${executionAllowed ? 'พร้อมเมื่อมี Approval' : 'ปิดอยู่เพื่อความปลอดภัย'} · โปรเจกต์ทั้งหมด ${projects.length} รายการ`,
        }
      );
    } else if (trimmed === 'zyrquen projects') {
      if (projects.length === 0) {
        appended.push({ id: `${stamp}-1`, kind: 'muted', text: 'ยังไม่มีโปรเจกต์ในพื้นที่ทำงาน' });
      } else {
        projects.slice(0, 6).forEach((proj, idx) => {
          appended.push({
            id: `${stamp}-p-${idx}`,
            kind: 'muted',
            text: `  • ${proj.name} (${proj.status})`,
          });
        });
      }
    } else if (trimmed === 'zyrquen datasets') {
      appended.push({
        id: `${stamp}-1`,
        kind: 'ok',
        text: datasetSummary
          ? `เปิด Dataset Explorer · ${datasetSummary.milestone} VERIFIED ${datasetSummary.buckets.verified.toLocaleString('en-US')} รายการ`
          : 'เปิด Dataset Explorer...',
      });
      onNavigate('datasets');
    } else if (trimmed.startsWith('zyrquen create')) {
      appended.push({
        id: `${stamp}-1`,
        kind: 'ok',
        text: 'เปิดหน้าต่างสร้างโปรเจกต์ใหม่...',
      });
      onCreateProject();
    } else if (trimmed.startsWith('zyrquen run') || agentMode) {
      appended.push({
        id: `${stamp}-1`,
        kind: 'ok',
        text: agentMode
          ? 'โหมด Agent เปิดอยู่ — กำลังพาไปหน้าเวิร์กโฟลว์ Agent เพื่อวางแผนและตรวจสอบก่อนรันจริง'
          : 'เปิดหน้า Terminal เต็มรูปแบบเพื่อส่ง Preflight และ ApprovalGate',
      });
      onNavigate(agentMode ? 'agent' : 'terminal');
    } else {
      appended.push({
        id: `${stamp}-1`,
        kind: 'warn',
        text: `ไม่พบคำสั่งใน Quick Console: "${trimmed}" — พิมพ์ help หรือกด "ขยาย" เพื่อเปิด Terminal`,
      });
    }

    setExtraLines((prev) => [...prev, ...appended]);
    setCmdInput('');
    window.setTimeout(() => {
      consoleEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }, 30);
  };

  const quickActions = [
    {
      id: 'qa-agent',
      title: 'เริ่มแชทกับ ZYRQUEN',
      desc: 'ถาม · สั่งงาน · ทำงานร่วมกัน',
      icon: MessageSquareMore,
      bg: 'bg-gradient-to-br from-[#2563eb] via-[#1d4ed8] to-[#0f3a8a]',
      border: 'border-[#60a5fa]/35 hover:border-[#93c5fd]/65',
      onClick: () => onNavigate('agent'),
    },
    {
      id: 'qa-terminal',
      title: 'เปิดเทอร์มินัล',
      desc: 'รันคำสั่งและทดสอบ',
      icon: TerminalSquare,
      bg: 'bg-gradient-to-br from-[#059669] via-[#047857] to-[#064e3b]',
      border: 'border-[#34d399]/35 hover:border-[#6ee7b7]/65',
      onClick: () => onNavigate('terminal'),
    },
    {
      id: 'qa-projects',
      title: 'จัดการโปรเจกต์',
      desc: 'สร้าง · แก้ไข · ทดสอบ',
      icon: Folder,
      bg: 'bg-gradient-to-br from-[#7c3aed] via-[#6d28d9] to-[#4c1d95]',
      border: 'border-[#a78bfa]/35 hover:border-[#c4b5fd]/65',
      onClick: () => onNavigate('projects'),
    },
    {
      id: 'qa-security',
      title: 'ตรวจสอบความปลอดภัย',
      desc: 'ดูบันทึกและหลักฐาน',
      icon: ShieldCheck,
      bg: 'bg-gradient-to-br from-[#ea580c] via-[#c2410c] to-[#7c2d12]',
      border: 'border-[#fb923c]/35 hover:border-[#fdba74]/65',
      onClick: () => onNavigate('system'),
    },
  ];

  const getActivityIcon = (category: ActivityEntry['category']) => {
    switch (category) {
      case 'project':
        return { Icon: CheckCircle2, color: 'text-[#22c55e]' };
      case 'file':
        return { Icon: FileText, color: 'text-[#a78bfa]' };
      case 'resource':
        return { Icon: Database, color: 'text-[#60a5fa]' };
      case 'tool':
        return { Icon: Wrench, color: 'text-[#f59e0b]' };
      case 'settings':
        return { Icon: Settings, color: 'text-[#38bdf8]' };
      default:
        return { Icon: Info, color: 'text-[#60a5fa]' };
    }
  };

  return (
    <div className="max-w-[1440px] mx-auto px-4 sm:px-6 py-5">
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        {/* LEFT MAIN COLUMN */}
        <div className="xl:col-span-8 space-y-5 min-w-0">
          {/* Hero Banner */}
          <section className="relative overflow-hidden rounded-2xl border border-[rgba(124,92,255,0.28)] bg-[#0a0e1f] min-h-[212px] sm:min-h-[228px] flex items-center">
            <img
              src={HERO_IMAGE}
              alt="ZYRQUEN Agent Platform"
              referrerPolicy="no-referrer"
              className="absolute inset-0 w-full h-full object-cover object-right"
            />
            <div className="absolute inset-0 bg-gradient-to-r from-[#070b1a]/95 via-[#070b1a]/72 to-transparent" />
            <div className="relative z-10 px-6 sm:px-9 py-7 max-w-xl">
              <h1
                className="text-4xl sm:text-5xl font-bold tracking-tight leading-none"
                style={{ fontFamily: 'var(--font-display)' }}
              >
                <span className="italic text-white">ZYR</span>
                <span className="italic bg-gradient-to-r from-[#a78bfa] via-[#8b5cf6] to-[#6366f1] bg-clip-text text-transparent">
                  QUEN
                </span>
              </h1>
              <p className="mt-3 text-base sm:text-xl font-semibold text-white leading-snug text-balance">
                Agent Platform สำหรับนักพัฒนาและผู้ใช้งานทุกคน
              </p>
              <p className="mt-3 text-sm sm:text-[15px] font-medium text-[#d8e0fa] tracking-wide">
                &ldquo;ทำงานได้จริง &nbsp; ปลอดภัย &nbsp; โปร่งใส&rdquo;
              </p>
            </div>
          </section>

          {/* Quick Launch Section */}
          <section aria-label="เริ่มใช้งานด่วน" className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <h2 className="flex items-center gap-2 text-[17px] font-semibold text-white">
                <Zap className="w-5 h-5 text-[#facc15] fill-[#facc15]" aria-hidden="true" />
                <span>เริ่มใช้งานด่วน</span>
              </h2>
              {projects.length > 0 && (
                <button
                  type="button"
                  onClick={() => onOpenWorkspace(projects[0]?.id)}
                  className="text-xs font-medium text-[#a5b4fc] hover:text-white inline-flex items-center gap-1 transition-colors cursor-pointer"
                >
                  <FolderKanban className="w-3.5 h-3.5" />
                  <span>เปิด {projects[0].name}</span>
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
              {quickActions.map((card) => {
                const Icon = card.icon;
                return (
                  <button
                    key={card.id}
                    type="button"
                    onClick={card.onClick}
                    className={`group relative text-left rounded-2xl p-4 min-h-[126px] flex flex-col justify-between border transition-all duration-150 cursor-pointer shadow-[0_8px_24px_rgba(2,6,23,0.3)] hover:-translate-y-0.5 ${card.bg} ${card.border}`}
                  >
                    <div className="w-10 h-10 rounded-xl bg-white/18 backdrop-blur-sm flex items-center justify-center text-white">
                      <Icon className="w-5 h-5" />
                    </div>
                    <div className="mt-4 pr-6">
                      <p className="text-[14px] font-semibold text-white leading-snug">
                        {card.title}
                      </p>
                      <p className="text-[11px] text-white/80 mt-1 leading-snug">
                        {card.desc}
                      </p>
                    </div>
                    <span className="absolute right-3.5 bottom-3.5 w-6 h-6 rounded-full bg-white/22 group-hover:bg-white/32 flex items-center justify-center text-white transition-colors">
                      <ArrowRight className="w-3.5 h-3.5" />
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Income & Expense Category Chart */}
          <CashflowSummaryChart />

          {/* Interactive Terminal Preview Card */}
          <section className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0b1021] overflow-hidden shadow-[0_12px_32px_rgba(2,6,23,0.35)]">
            <div className="px-4 py-3 border-b border-[rgba(148,163,214,0.12)] bg-[#10162b] flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span className="w-7 h-7 rounded-lg bg-[#1d2544] flex items-center justify-center text-[#c4d0ff]">
                  <TerminalSquare className="w-4 h-4" />
                </span>
                <h2 className="text-sm sm:text-[15px] font-semibold text-white">
                  เทอร์มินัล (Terminal)
                </h2>
              </div>

              <div className="flex items-center gap-2 sm:gap-3">
                <button
                  type="button"
                  role="switch"
                  aria-checked={agentMode}
                  onClick={() => setAgentMode((prev) => !prev)}
                  className="inline-flex items-center gap-2 text-xs font-medium text-[#d4dcf7] cursor-pointer"
                >
                  <span>โหมด Agent</span>
                  <span
                    className={`w-10 h-5 rounded-full transition-colors p-0.5 flex items-center ${
                      agentMode ? 'bg-gradient-to-r from-[#7c3aed] to-[#a855f7] justify-end' : 'bg-[#2a3352] justify-start'
                    }`}
                  >
                    <span className="w-4 h-4 rounded-full bg-white shadow-sm" />
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => onNavigate('terminal')}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#161e38] hover:bg-[#1e2747] text-xs font-medium text-[#e2e8ff] transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Maximize2 className="w-3.5 h-3.5" />
                  <span>ขยาย</span>
                </button>

                <button
                  type="button"
                  onClick={() => {
                    setClearedDefault(true);
                    setExtraLines([]);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[rgba(148,163,214,0.2)] bg-[#161e38] hover:bg-[#1e2747] text-xs font-medium text-[#e2e8ff] transition-colors cursor-pointer whitespace-nowrap"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>เคลียร์</span>
                </button>
              </div>
            </div>

            <div
              className="p-4 sm:p-5 bg-[#070b16] text-[13px] leading-relaxed min-h-[215px] max-h-[300px] overflow-y-auto space-y-1"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              {allLines.length === 0 ? (
                <p className="text-[#6f7c9e]">
                  ล้างหน้าจอแล้ว — พิมพ์ <span className="text-[#38bdf8]">zyrquen --status</span> หรือ <span className="text-[#38bdf8]">help</span>
                </p>
              ) : (
                allLines.map((line) => {
                  if (line.kind === 'command') {
                    return (
                      <p key={line.id} className="text-[#d7e2ff]">
                        <span className="text-[#818cf8] mr-2">$</span>
                        <span className="text-[#38bdf8]">{line.text}</span>
                      </p>
                    );
                  }
                  if (line.kind === 'heading') {
                    return (
                      <p key={line.id} className="text-[#fbbf24] font-medium pt-0.5">
                        {line.text}
                      </p>
                    );
                  }
                  if (line.kind === 'ok') {
                    return (
                      <p key={line.id} className="text-[#4ade80]">
                        {line.text}
                      </p>
                    );
                  }
                  if (line.kind === 'warn') {
                    return (
                      <p key={line.id} className="text-[#fbbf24]">
                        {line.text}
                      </p>
                    );
                  }
                  if (line.kind === 'sample') {
                    return (
                      <button
                        key={line.id}
                        type="button"
                        onClick={() => line.commandToRun && runConsoleCommand(line.commandToRun)}
                        className="block text-left text-[#cbd5e1] hover:text-[#67e8f9] transition-colors cursor-pointer"
                      >
                        {line.text}
                      </button>
                    );
                  }
                  return (
                    <p key={line.id} className="text-[#8f9bc2]">
                      {line.text}
                    </p>
                  );
                })
              )}
              <div ref={consoleEndRef} />
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                runConsoleCommand(cmdInput);
              }}
              className="px-4 py-2.5 bg-[#090e1c] border-t border-[rgba(148,163,214,0.12)] flex items-center gap-2"
              style={{ fontFamily: 'var(--font-mono)' }}
            >
              <span className="text-[#818cf8] text-sm font-semibold">$</span>
              <input
                type="text"
                value={cmdInput}
                onChange={(e) => setCmdInput(e.target.value)}
                placeholder={
                  agentMode
                    ? 'พิมพ์คำสั่ง เช่น zyrquen status หรือเปิดโหมด Agent...'
                    : 'พิมพ์คำสั่ง zyrquen...'
                }
                aria-label="ป้อนคำสั่งเทอร์มินัล"
                className="flex-1 bg-transparent text-[13px] text-[#eef2ff] placeholder:text-[#5d6a8c] focus:outline-none"
              />
              <button
                type="submit"
                className="px-2.5 py-1 rounded-md bg-[#1e2645] hover:bg-[#2a345c] text-[11px] text-[#c7d2fe] font-medium transition-colors cursor-pointer"
              >
                ส่งคำสั่ง
              </button>
            </form>
          </section>
        </div>

        {/* RIGHT STATUS COLUMN */}
        <div className="xl:col-span-4 space-y-5 min-w-0">
          {/* System Status Card */}
          <section className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
            <div className="flex items-center gap-3">
              <span
                className={`w-9 h-9 rounded-full flex items-center justify-center shrink-0 ${
                  apiError
                    ? 'bg-[#ef4444]/18 text-[#ef4444]'
                    : dbConnected
                      ? 'bg-[#22c55e] text-[#052e16]'
                      : 'bg-[#f59e0b]/20 text-[#fbbf24]'
                }`}
              >
                <CheckCircle2 className="w-5 h-5" />
              </span>
              <h2 className="text-[17px] font-semibold text-white">สถานะระบบ</h2>
            </div>

            <div className="space-y-3 text-sm tabular-nums">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[#c7d0ee]">API Server</span>
                <span className={`inline-flex items-center gap-2 font-medium ${apiError ? 'text-[#f87171]' : 'text-[#4ade80]'}`}>
                  <span className={`w-2.5 h-2.5 rounded-full ${apiError ? 'bg-[#ef4444]' : 'bg-[#22c55e]'}`} aria-hidden="true" />
                  {statusLoading ? 'กำลังตรวจ' : apiError ? 'ไม่ตอบสนอง' : 'ปกติ'}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#c7d0ee]">Database</span>
                <span className={`inline-flex items-center gap-2 font-medium ${dbConnected ? 'text-[#4ade80]' : 'text-[#fbbf24]'}`}>
                  <span className={`w-2.5 h-2.5 rounded-full ${dbConnected ? 'bg-[#22c55e]' : 'bg-[#f59e0b]'}`} aria-hidden="true" />
                  {statusLoading ? 'กำลังตรวจ' : dbConnected ? 'เชื่อมต่อแล้ว' : 'โหมด Local'}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#c7d0ee]">Worker</span>
                <span className={`inline-flex items-center gap-2 font-medium ${isolationReady ? 'text-[#4ade80]' : 'text-[#fbbf24]'}`}>
                  <span className={`w-2.5 h-2.5 rounded-full ${isolationReady ? 'bg-[#22c55e]' : 'bg-[#f59e0b]'}`} aria-hidden="true" />
                  {statusLoading ? 'กำลังตรวจ' : isolationReady ? 'ปกติ' : 'จำกัด (Safe)'}
                </span>
              </div>
            </div>

            <button
              type="button"
              onClick={() => onNavigate('system')}
              className={`w-full py-2.5 px-4 rounded-xl border flex items-center justify-center gap-2 text-sm font-semibold transition-colors cursor-pointer ${
                apiError
                  ? 'bg-[#7f1d1d]/30 border-[#ef4444]/40 text-[#fca5a5] hover:bg-[#7f1d1d]/45'
                  : dbConnected
                    ? 'bg-[#064e3b]/55 border-[#22c55e]/45 text-[#4ade80] hover:bg-[#065f46]/65'
                    : 'bg-[#17213f] border-[#7c5cff]/40 text-[#c4b5fd] hover:bg-[#1f2c52]'
              }`}
            >
              <CheckCircle2 className="w-4 h-4" />
              <span>
                {apiError
                  ? 'ตรวจสอบการเชื่อมต่อ'
                  : dbConnected
                    ? 'พร้อมใช้งาน'
                    : 'ดูรายละเอียดระบบ'}
              </span>
            </button>
          </section>

          {/* Security Review Card */}
          <section className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-3.5">
            <div className="flex items-center gap-2.5">
              <ShieldCheck className="w-5 h-5 text-[#c7d0ee]" />
              <h2 className="text-[16px] font-semibold text-white">ตรวจสอบความปลอดภัย</h2>
            </div>

            <div className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-2 pb-2 border-b border-[rgba(148,163,214,0.1)]">
                <span className="font-medium text-[#4ade80]">ApprovalGate</span>
                <span className="text-[#4ade80] font-medium">เปิดใช้งาน</span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#a1abc7]">Execution</span>
                <span className={`font-medium ${executionAllowed ? 'text-[#4ade80]' : 'text-[#fbbf24]'}`}>
                  {executionAllowed ? 'รอ Approval รายคำสั่ง' : 'Fail-closed'}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#a1abc7]">Auth (OIDC)</span>
                <span className={`font-medium ${authConfigured ? 'text-[#4ade80]' : 'text-[#cbd5e1]'}`}>
                  {authConfigured ? 'ตั้งค่าแล้ว' : 'ยังไม่ตั้งค่า'}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#a1abc7]">เงื่อนไขที่รอตั้งค่า</span>
                <span className="text-[#eef2ff] font-medium tabular-nums">
                  {blockerCount} รายการ
                </span>
              </div>
            </div>
          </section>

          {/* Dataset Research Summary Card */}
          <section className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Database className="w-5 h-5 text-[#8b7cff]" />
                <h2 className="text-[16px] font-semibold text-white">ชุดข้อมูลวิจัย</h2>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('datasets')}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#9b8aff] hover:text-white transition-colors cursor-pointer"
              >
                <span>สำรวจ</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
            {datasetSummary ? (
              <div className="space-y-2 text-sm tabular-nums">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="text-[#a1abc7] text-xs">VERIFIED ({datasetSummary.milestone})</span>
                  <span className="text-xl font-semibold text-white font-mono">
                    {datasetSummary.buckets.verified.toLocaleString('en-US')}
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2 text-xs text-[#9aa7cc]">
                  <span>SHA-256 Manifests</span>
                  <span className="font-mono text-emerald-300">
                    {datasetSummary.checksumSummary.passed}/{datasetSummary.checksumSummary.totalManifests} PASS
                  </span>
                </div>
                <div className="flex items-center justify-between gap-2 text-xs text-[#9aa7cc]">
                  <span>Training Readiness</span>
                  <span className="font-mono text-amber-200">{datasetSummary.trainingReadiness}</span>
                </div>
              </div>
            ) : (
              <p className="text-xs text-[#7f8cb0]">กำลังอ่านสรุปชุดข้อมูลจากเซิร์ฟเวอร์...</p>
            )}
          </section>

          {/* Recent Activity Card */}
          <section className="rounded-2xl border border-[rgba(148,163,214,0.16)] bg-[#0f1428] p-5 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Clock className="w-5 h-5 text-[#c7d0ee]" />
                <h2 className="text-[16px] font-semibold text-white">กิจกรรมล่าสุด</h2>
              </div>
              <button
                type="button"
                onClick={() => onNavigate('activity')}
                className="inline-flex items-center gap-1 text-xs font-medium text-[#60a5fa] hover:text-[#93c5fd] transition-colors cursor-pointer"
              >
                <span>ดูทั้งหมด</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>

            {activities.length === 0 ? (
              <p className="py-5 text-center text-xs text-[#7f8cb0]">
                ยังไม่มีกิจกรรมที่บันทึกไว้
              </p>
            ) : (
              <div className="space-y-3.5">
                {activities.slice(0, 4).map((entry) => {
                  const { Icon, color } = getActivityIcon(entry.category);
                  return (
                    <div key={entry.id} className="flex items-start gap-3">
                      <span className={`mt-0.5 shrink-0 ${color}`}>
                        <Icon className="w-5 h-5" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <p className="text-[13.5px] font-medium text-[#eef2ff] leading-snug truncate">
                          {entry.title}
                        </p>
                        <p className="text-[11.5px] text-[#7f8cb0] mt-0.5 tabular-nums">
                          {formatThaiDateTime(entry.timestamp)}
                        </p>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
