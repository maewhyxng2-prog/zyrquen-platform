import type { AppScreen } from '../types';

export interface SubNavTab {
  screen: AppScreen;
  label: string;
}

export const WORKSPACE_SUB_TABS: SubNavTab[] = [
  { screen: 'terminal', label: 'ไฟล์และเครื่องมือ' },
  { screen: 'projects', label: 'โปรเจกต์' },
  { screen: 'inspect', label: 'ตรวจสอบโค้ด' },
  { screen: 'diff', label: 'เปรียบเทียบ (Diff)' },
  { screen: 'evidence', label: 'หลักฐานและทดสอบ' },
  { screen: 'artifacts', label: 'คลังผลงาน' },
  { screen: 'restoreproof', label: 'RestoreProof' },
  { screen: 'drive', label: 'Google Drive' },
];

export const AGENT_SUB_TABS: SubNavTab[] = [
  { screen: 'workspace', label: 'แชตเอเจนต์' },
  { screen: 'models', label: 'โมเดล' },
  { screen: 'datasets', label: 'ชุดข้อมูล' },
  { screen: 'training', label: 'การฝึก' },
  { screen: 'evaluation', label: 'ประเมินผล' },
  { screen: 'research', label: 'งานวิจัย' },
  { screen: 'memory', label: 'ความจำ' },
  { screen: 'approval', label: 'การอนุมัติ' },
];

const WORKSPACE_SCREENS = new Set<AppScreen>([
  'terminal',
  'projects',
  'inspect',
  'diff',
  'test',
  'evidence',
  'artifacts',
  'create',
  'drive',
  'restoreproof',
  'analysis',
]);

const AGENT_SCREENS = new Set<AppScreen>([
  'workspace',
  'models',
  'datasets',
  'training',
  'evaluation',
  'research',
  'memory',
  'approval',
]);

export function resolvePrimaryGroup(screen: AppScreen): 'home' | 'tasks' | 'workspace' | 'agent' | 'account' {
  if (screen === 'overview') return 'home';
  if (screen === 'tasks' || screen === 'activity') return 'tasks';
  if (screen === 'settings') return 'account';
  if (WORKSPACE_SCREENS.has(screen)) return 'workspace';
  if (AGENT_SCREENS.has(screen)) return 'agent';
  return 'home';
}

interface AgentHubBarProps {
  activeScreen: AppScreen;
  onNavigate: (screen: AppScreen) => void;
}

export function AgentHubBar({ activeScreen, onNavigate }: AgentHubBarProps) {
  const group = resolvePrimaryGroup(activeScreen);
  if (group !== 'workspace' && group !== 'agent') return null;

  const tabs = group === 'workspace' ? WORKSPACE_SUB_TABS : AGENT_SUB_TABS;
  const label = group === 'workspace' ? 'หมวดหมู่พื้นที่ทำงาน' : 'หมวดหมู่เอเจนต์';

  return (
    <nav
      aria-label={label}
      className="shrink-0 border-b border-[var(--color-border)] bg-[var(--color-surface)]/60 px-3 sm:px-5"
    >
      <div className="flex items-center gap-1 overflow-x-auto py-1.5 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
        {tabs.map((tab) => {
          const active =
            activeScreen === tab.screen ||
            (tab.screen === 'evidence' && activeScreen === 'test') ||
            (tab.screen === 'projects' && (activeScreen === 'create' || activeScreen === 'analysis'));
          return (
            <button
              key={tab.screen}
              type="button"
              onClick={() => onNavigate(tab.screen)}
              aria-current={active ? 'page' : undefined}
              className={`min-h-[34px] shrink-0 rounded-md px-3 text-xs font-medium whitespace-nowrap transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] ${
                active
                  ? 'bg-[var(--color-surface-raised)] text-[var(--color-text)] ring-1 ring-[var(--color-border)]'
                  : 'text-[var(--color-text-muted)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text-secondary)]'
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
