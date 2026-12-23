import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AppShell } from '../components/AppShell';
import { HomeView } from '../components/HomeView';
import { ArtifactsView, MyTasksView } from '../components/IntelligenceWorkspaceViews';
import { MultiFileAppBuilder } from '../components/MultiFileAppBuilder';
import { ProjectDashboard } from '../components/ProjectDashboard';
import { SettingsView } from '../components/SettingsView';
import { WorkspaceView } from '../components/WorkspaceView';
import type { ConversationSummary, ModelVariantId, ReasoningMode, User } from '../types';

type VisualViewportListener = () => void;

interface MockVisualViewport {
  width: number;
  height: number;
  offsetTop: number;
  offsetLeft: number;
  pageTop: number;
  pageLeft: number;
  scale: number;
  addEventListener: (type: string, listener: VisualViewportListener) => void;
  removeEventListener: (type: string, listener: VisualViewportListener) => void;
  dispatch: (type: 'resize' | 'scroll') => void;
}

const originalInnerWidthDescriptor = Object.getOwnPropertyDescriptor(window, 'innerWidth');
const originalInnerHeightDescriptor = Object.getOwnPropertyDescriptor(window, 'innerHeight');
const originalVisualViewportDescriptor = Object.getOwnPropertyDescriptor(window, 'visualViewport');
const originalFetch = globalThis.fetch;

function setupMockViewport(width: number, height: number): MockVisualViewport {
  const listeners: Record<string, Set<VisualViewportListener>> = {
    resize: new Set(),
    scroll: new Set(),
  };

  Object.defineProperty(window, 'innerWidth', {
    configurable: true,
    writable: true,
    value: width,
  });
  Object.defineProperty(window, 'innerHeight', {
    configurable: true,
    writable: true,
    value: height,
  });

  const vv: MockVisualViewport = {
    width,
    height,
    offsetTop: 0,
    offsetLeft: 0,
    pageTop: 0,
    pageLeft: 0,
    scale: 1,
    addEventListener: (type, listener) => {
      if (!listeners[type]) listeners[type] = new Set();
      listeners[type].add(listener);
    },
    removeEventListener: (type, listener) => {
      listeners[type]?.delete(listener);
    },
    dispatch: (type) => {
      listeners[type]?.forEach((fn) => fn());
    },
  };

  Object.defineProperty(window, 'visualViewport', {
    configurable: true,
    writable: true,
    value: vv,
  });

  return vv;
}

function restoreWindowViewport() {
  if (originalInnerWidthDescriptor) {
    Object.defineProperty(window, 'innerWidth', originalInnerWidthDescriptor);
  }
  if (originalInnerHeightDescriptor) {
    Object.defineProperty(window, 'innerHeight', originalInnerHeightDescriptor);
  }
  if (originalVisualViewportDescriptor) {
    Object.defineProperty(window, 'visualViewport', originalVisualViewportDescriptor);
  } else {
    delete (window as unknown as { visualViewport?: unknown }).visualViewport;
  }
}

const DEMO_USER: User = {
  id: 'u-mobile-1',
  email: 'researcher@zyrquen.local',
  display_name: 'นักวิจัยมือถือ',
  role: 'user',
  created_at: '2026-11-30T00:00:00Z',
  email_verified: true,
  has_password: true,
};

function mockFetchHandlers(
  handlers: Record<string, (init?: RequestInit) => Response | Promise<Response>>
) {
  globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    const pathname = url.split('?')[0];
    const method = (init?.method || 'GET').toUpperCase();
    const handler = handlers[`${method} ${pathname}`] || handlers[pathname];
    if (!handler) {
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    }
    return handler(init);
  }) as unknown as typeof fetch;
}

afterEach(() => {
  restoreWindowViewport();
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe('ZYRQUEN Ω∞ Mobile-First UI (P0–P3 Regression)', () => {
  it('P0: AppShell และ useVisualViewport ปรับความสูงและ data-keyboard-open ตาม visualViewport เมื่อคีย์บอร์ดเปิด/ปิด', async () => {
    const vv = setupMockViewport(390, 844);

    const { container } = render(
      <AppShell
        activeScreen="workspace"
        screenTitle="พื้นที่ทำงาน"
        user={DEMO_USER}
        onNavigate={vi.fn()}
        onBack={vi.fn()}
        onOpenProfile={vi.fn()}
      >
        <div>Workspace Content</div>
      </AppShell>
    );

    const shellRoot = container.firstElementChild as HTMLElement;
    expect(shellRoot.getAttribute('data-keyboard-open')).toBe('false');
    expect(screen.getByRole('navigation', { name: 'แถบนำทางมือถือ' })).toBeInTheDocument();

    // Simulate soft keyboard opening on Android Chrome (visualViewport shrinks + offsetTop shifts)
    act(() => {
      vv.height = 490;
      vv.offsetTop = 24;
      vv.dispatch('resize');
      vv.dispatch('scroll');
    });

    await waitFor(() => {
      expect(shellRoot.getAttribute('data-keyboard-open')).toBe('true');
      expect(shellRoot.style.height).toBe('490px');
      expect(shellRoot.style.transform).toBe('translateY(24px)');
    });

    // Simulate keyboard closing
    act(() => {
      vv.height = 844;
      vv.offsetTop = 0;
      vv.dispatch('resize');
      vv.dispatch('scroll');
    });

    await waitFor(() => {
      expect(shellRoot.getAttribute('data-keyboard-open')).toBe('false');
      expect(shellRoot.style.height).toBe('');
      expect(shellRoot.style.transform).toBe('');
    });
  });

  it('P2: HomeView บนจอมือถือ (360px) เปิดตัวเลือกโหมด/รุ่นโมเดลใน Bottom Sheet และปิดได้ทั้งปุ่มปิด, Escape, และการเลือก', () => {
    setupMockViewport(360, 800);
    const onChangeMode = vi.fn();
    const onChangeModelVariant = vi.fn();

    render(
      <HomeView
        user={DEMO_USER}
        homeSummary={null}
        nativeReady
        loading={false}
        error={null}
        defaultMode="auto"
        selectedModelVariant="zyrquen-omega-v1"
        onChangeMode={onChangeMode}
        onChangeModelVariant={onChangeModelVariant}
        onStartPrompt={vi.fn()}
        onOpenConversation={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
      />
    );

    const modeButton = screen.getByRole('button', { name: 'เลือกโหมดการทำงาน' });
    fireEvent.click(modeButton);

    const sheet = screen.getByRole('dialog', { name: 'โหมดการให้เหตุผล' });
    expect(sheet).toBeInTheDocument();

    // Close via Escape
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'โหมดการให้เหตุผล' })).toBeNull();

    // Re-open and close via Close button
    fireEvent.click(modeButton);
    expect(screen.getByRole('dialog', { name: 'โหมดการให้เหตุผล' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'ปิดตัวเลือกโหมดและโมเดล' }));
    expect(screen.queryByRole('dialog', { name: 'โหมดการให้เหตุผล' })).toBeNull();

    // Re-open and choose a mode & model variant
    fireEvent.click(modeButton);
    fireEvent.click(screen.getByRole('button', { name: /วางแผนและลงมือทำ \(Plan\)/i }));
    expect(onChangeMode).toHaveBeenCalledWith('plan');
    expect(screen.queryByRole('dialog', { name: 'โหมดการให้เหตุผล' })).toBeNull();

    fireEvent.click(modeButton);
    fireEvent.click(screen.getByRole('button', { name: /ZYRQUEN AST Pro/i }));
    expect(onChangeModelVariant).toHaveBeenCalledWith('zyrquen-ast-pro');
    expect(screen.queryByRole('dialog', { name: 'โหมดการให้เหตุผล' })).toBeNull();
  });

  it('P0+P2: WorkspaceView บนมือถือ (390px) เปิด Bottom Sheet เลือกรุ่นโมเดลและโหมด ส่งคำสั่งพร้อมค่าที่เลือกได้ และย่อ empty-state เมื่อคีย์บอร์ดเปิด', async () => {
    const vv = setupMockViewport(390, 844);
    const onSendMessage = vi.fn().mockResolvedValue(undefined);
    const onChangeModeSpy = vi.fn();
    const onChangeVariantSpy = vi.fn();

    function ControlledWorkspaceHarness() {
      const [mode, setMode] = useState<ReasoningMode>('auto');
      const [variant, setVariant] = useState<ModelVariantId>('zyrquen-omega-v1');
      return (
        <WorkspaceView
          token="tok-mobile"
          conversations={[]}
          activeConversationId={null}
          activeTitle="งานทดสอบมือถือ"
          messages={[]}
          loadingThread={false}
          sending={false}
          error={null}
          defaultMode={mode}
          defaultModelVariant={variant}
          onChangeMode={(next) => {
            setMode(next);
            onChangeModeSpy(next);
          }}
          onChangeModelVariant={(next) => {
            setVariant(next);
            onChangeVariantSpy(next);
          }}
          onSelectConversation={vi.fn()}
          onNewConversation={vi.fn()}
          onDeleteConversation={vi.fn()}
          onSendMessage={onSendMessage}
        />
      );
    }

    render(<ControlledWorkspaceHarness />);

    // Ensure no legacy unrequested settings button exists
    expect(screen.queryByRole('button', { name: 'ตั้งค่าโมเดลและพื้นที่ทำงาน' })).toBeNull();

    // Open Bottom Sheet for Model Variant & Mode
    const pickerTrigger = screen.getByRole('button', { name: 'เลือกรุ่นโมเดลและโหมด' });
    fireEvent.click(pickerTrigger);

    const dialog = screen.getByRole('dialog', { name: 'เลือกรุ่นโมเดลและโหมด' });
    expect(dialog).toBeInTheDocument();

    // Select AST Pro variant -> closes sheet
    fireEvent.click(screen.getByRole('button', { name: /ZYRQUEN AST Pro/i }));
    expect(onChangeVariantSpy).toHaveBeenCalledWith('zyrquen-ast-pro');
    expect(screen.queryByRole('dialog', { name: 'เลือกรุ่นโมเดลและโหมด' })).toBeNull();

    // Re-open, select Plan mode, then verify single accessible close button works
    fireEvent.click(pickerTrigger);
    fireEvent.click(screen.getByRole('button', { name: /วางแผนและลงมือทำ \(Plan\)/i }));
    expect(onChangeModeSpy).toHaveBeenCalledWith('plan');

    fireEvent.click(pickerTrigger);
    fireEvent.click(screen.getByRole('button', { name: 'ปิดตัวเลือกโมเดล' }));
    expect(screen.queryByRole('dialog', { name: 'เลือกรุ่นโมเดลและโหมด' })).toBeNull();

    // Simulate keyboard opening and verify composer still sends with selected variant & mode
    act(() => {
      vv.height = 470;
      vv.dispatch('resize');
    });

    await waitFor(() => {
      expect(screen.getByLabelText('ช่องพิมพ์คำสั่งงาน')).toBeInTheDocument();
    });

    const textarea = screen.getByLabelText('ช่องพิมพ์คำสั่งงาน');
    fireEvent.change(textarea, { target: { value: 'ช่วยตรวจสอบเลย์เอาต์มือถือ' } });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));

    await waitFor(() => {
      expect(onSendMessage).toHaveBeenCalledWith(
        'ช่วยตรวจสอบเลย์เอาต์มือถือ',
        'plan',
        undefined,
        'zyrquen-ast-pro'
      );
    });
  });

  it('P1: ArtifactsView และ MyTasksView สลับ Tab ระหว่างรายการและตัวอย่างบนมือถือโดยไม่สูญเสียสถานะที่เลือก', async () => {
    setupMockViewport(360, 800);
    mockFetchHandlers({
      'GET /api/developer/tools': () =>
        new Response(
          JSON.stringify({
            workspace_files: [{ name: 'mobile_report.md', size_bytes: 128, modified_at: '2026-12-01T00:00:00Z' }],
          }),
          { status: 200 }
        ),
      'POST /api/developer/tools/workspace_file_read/invoke': () =>
        new Response(
          JSON.stringify({
            ok: true,
            output: { content: '# Mobile Report\nVerified layout zero overflow.' },
          }),
          { status: 200 }
        ),
      'GET /api/autonomous/missions': () =>
        new Response(
          JSON.stringify({
            missions: [
              {
                id: 'm1',
                goal: 'ตรวจสอบความเข้ากันได้ของหน้าจอ 360px และ 390px',
                status: 'COMPLETED',
                created_at: '2026-12-01T00:00:00Z',
                report_markdown: 'ผ่านทุกกรณีทดสอบ',
              },
            ],
          }),
          { status: 200 }
        ),
      'GET /api/autonomous/missions/m1': () =>
        new Response(
          JSON.stringify({
            mission: {
              id: 'm1',
              goal: 'ตรวจสอบความเข้ากันได้ของหน้าจอ 360px และ 390px',
              status: 'COMPLETED',
              created_at: '2026-12-01T00:00:00Z',
              report_markdown: 'ผ่านทุกกรณีทดสอบ',
            },
            nodes: [],
            evidence: [],
          }),
          { status: 200 }
        ),
      'GET /api/workflows/reasoning-traces': () =>
        new Response(JSON.stringify({ reasoning_traces: [] }), { status: 200 }),
      'GET /api/workflows': () =>
        new Response(JSON.stringify({ groups: [], runs: [] }), { status: 200 }),
    });

    const { unmount } = render(
      <ArtifactsView token="tok-mobile" onOpenConversation={vi.fn()} onNavigate={vi.fn()} />
    );

    const fileButton = await screen.findByRole('button', { name: /mobile_report\.md/i });
    fireEvent.click(fileButton);

    await waitFor(() => {
      expect(screen.getByText(/Verified layout zero overflow\./i)).toBeInTheDocument();
    });

    // Switch back to list tab, then back to preview tab -> selected artifact stays preserved
    fireEvent.click(screen.getByRole('tab', { name: /รายการผลงาน/i }));
    fireEvent.click(screen.getByRole('tab', { name: 'ตัวอย่างและส่งออก' }));
    expect(screen.getByText(/Verified layout zero overflow\./i)).toBeInTheDocument();
    unmount();

    render(
      <MyTasksView
        token="tok-mobile"
        user={DEMO_USER}
        conversations={[]}
        onOpenConversation={vi.fn()}
        onNavigate={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(
        screen.getAllByText('ตรวจสอบความเข้ากันได้ของหน้าจอ 360px และ 390px').length
      ).toBeGreaterThan(0);
    });

    fireEvent.click(screen.getByRole('tab', { name: 'รายละเอียดและขั้นตอน' }));
    expect(screen.getByText('ผ่านทุกกรณีทดสอบ')).toBeInTheDocument();
  });

  it('P1: MultiFileAppBuilder รักษา Draft โค้ดเมื่อสลับแท็บไฟล์และตัวแก้ไขโค้ดบนมือถือ', async () => {
    setupMockViewport(360, 800);
    mockFetchHandlers({
      'GET /api/app-builder/workspaces': () =>
        new Response(
          JSON.stringify({
            ok: true,
            output: {
              workspaces: [
                {
                  workspace: 'my_native_app',
                  file_count: 1,
                  files: ['main.py'],
                  snapshot_count: 0,
                  last_snapshot_id: null,
                  last_verified_snapshot_id: null,
                  updated_at: null,
                },
              ],
            },
          }),
          { status: 200 }
        ),
      'POST /api/app-builder/history': (init) => {
        const body = init?.body ? (JSON.parse(String(init.body)) as { action?: string }) : {};
        if (body.action === 'read_file') {
          return new Response(JSON.stringify({ ok: true, output: { content: 'print("hello")' } }), {
            status: 200,
          });
        }
        return new Response(
          JSON.stringify({
            ok: true,
            output: { current_files: ['main.py'], snapshots: [] },
          }),
          { status: 200 }
        );
      },
    });

    render(<MultiFileAppBuilder token="tok-mobile" />);

    const customModeBtn = await screen.findByRole('button', {
      name: /แก้ไข\/เพิ่มหลายไฟล์โดยตรง/i,
    });
    fireEvent.click(customModeBtn);

    const fileItem = await screen.findByRole('button', { name: 'main.py' });
    fireEvent.click(fileItem);

    const editorTextarea = await screen.findByLabelText('แก้ไขเนื้อหา main.py');
    await waitFor(() => {
      expect((editorTextarea as HTMLTextAreaElement).value).toBe('print("hello")');
    });

    fireEvent.change(editorTextarea, { target: { value: 'print("mobile preserved")' } });

    // Toggle between Files pane tab and Editor pane tab
    fireEvent.click(screen.getByRole('tab', { name: /ไฟล์ใน Workspace/i }));
    fireEvent.click(screen.getByRole('tab', { name: /ตัวแก้ไขโค้ด/i }));

    expect((screen.getByLabelText('แก้ไขเนื้อหา main.py') as HTMLTextAreaElement).value).toBe(
      'print("mobile preserved")'
    );
  });

  it('P3: ProjectDashboard และ SettingsView Account Tab จัดกลุ่มชัดเจนและรองรับ Bottom Sheet บนมือถือพร้อมคง select บน Desktop', async () => {
    const projects: ConversationSummary[] = [
      {
        id: 'p1',
        title: 'โปรเจกต์ชื่อยาวมากเพื่อทดสอบการตัดคำในหน้าจอมือถือขนาด 360px โดยไม่หาย',
        mode: 'auto',
        created_at: '2026-12-01T00:00:00Z',
        updated_at: '2026-12-01T00:00:00Z',
        message_count: 2,
        project_status: 'NEEDS_INPUT',
        completion_pct: 50,
        completed_units: 1,
        total_units: 2,
        pending_actions: [
          {
            id: 'pa-1',
            title: 'ยืนยันรายละเอียดขั้นถัดไปของเวิร์กสเปซ',
            status: 'PENDING',
            category: 'task',
          },
        ],
      },
    ];

    setupMockViewport(360, 800);
    const { unmount: unmountDash } = render(
      <ProjectDashboard projects={projects} variant="overview" onOpenProject={vi.fn()} />
    );

    expect(
      screen.getByText('โปรเจกต์ชื่อยาวมากเพื่อทดสอบการตัดคำในหน้าจอมือถือขนาด 360px โดยไม่หาย')
    ).toBeInTheDocument();
    expect(screen.getByText('ยืนยันรายละเอียดขั้นถัดไปของเวิร์กสเปซ')).toBeInTheDocument();
    unmountDash();

    mockFetchHandlers({
      'GET /api/auth/providers': () =>
        new Response(JSON.stringify({ providers: [] }), { status: 200 }),
      'GET /api/auth/identities': () =>
        new Response(JSON.stringify({ identities: [] }), { status: 200 }),
    });

    const onUpdatePreferences = vi.fn();
    const { unmount: unmountMobileSettings } = render(
      <SettingsView
        token="tok-mobile"
        user={DEMO_USER}
        activeTab="account"
        autoExpandTrace={false}
        defaultMode="auto"
        selectedModelVariant="zyrquen-omega-v1"
        onChangeTab={vi.fn()}
        onUpdatePreferences={onUpdatePreferences}
        onLogout={vi.fn()}
      />
    );

    expect(screen.getByRole('region', { name: 'กลุ่มบัญชีผู้ใช้' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'กลุ่มความปลอดภัย' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'กลุ่มรูปแบบและการแสดงผล' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'กลุ่มโมเดลและการประมวลผล' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'กลุ่มการเชื่อมต่อภายนอก' })).toBeInTheDocument();

    // Mobile Settings uses Bottom Sheet trigger for Model Variant
    fireEvent.click(screen.getByRole('button', { name: 'เลือกรุ่นโมเดล (Model Variant)' }));
    const modelDialog = screen.getByRole('dialog', { name: 'เลือกรุ่นโมเดล (Model Variant)' });
    expect(modelDialog).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /ZYRQUEN AST Pro/i }));
    expect(onUpdatePreferences).toHaveBeenCalledWith({ modelVariant: 'zyrquen-ast-pro' });
    unmountMobileSettings();

    // Desktop (>= 768px) preserves native <select> contract
    setupMockViewport(1024, 768);
    render(
      <SettingsView
        token="tok-desktop"
        user={DEMO_USER}
        activeTab="account"
        autoExpandTrace={false}
        defaultMode="auto"
        selectedModelVariant="zyrquen-omega-v1"
        onChangeTab={vi.fn()}
        onUpdatePreferences={onUpdatePreferences}
        onLogout={vi.fn()}
      />
    );

    const selectEl = screen.getByLabelText('เลือกรุ่นโมเดล (Model Variant)') as HTMLSelectElement;
    expect(selectEl.tagName).toBe('SELECT');
    fireEvent.change(selectEl, { target: { value: 'zyrquen-neural-v1' } });
    expect(onUpdatePreferences).toHaveBeenCalledWith({ modelVariant: 'zyrquen-neural-v1' });
  });
});
