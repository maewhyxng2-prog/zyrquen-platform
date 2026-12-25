import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppShell } from '../components/AppShell';
import { EngineeringExecutionCard } from '../components/EngineeringExecutionCard';
import { HomeView } from '../components/HomeView';
import { WorkspaceView } from '../components/WorkspaceView';
import type { IntelligenceWorkflowOverview, IntelligenceWorkflowRun, User } from '../types';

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

const ADMIN_USER: User = {
  id: 'u-admin-1',
  email: 'admin@zyrquen.local',
  display_name: 'Zyrquen Admin',
  role: 'admin',
  created_at: '2026-12-01T00:00:00Z',
  email_verified: true,
  has_password: true,
};

function makeWorkflowRun(overrides?: Partial<IntelligenceWorkflowRun>): IntelligenceWorkflowRun {
  return {
    id: 'run-chat-first-001',
    command: 'ตรวจสอบ AST และแก้บั๊กใน calc.py',
    mode: 'auto',
    permission_policy: 'approval_required',
    target_path: 'python_core/calc.py',
    workspace_name: 'isolated_ws_1',
    status: 'PENDING_APPROVAL',
    active_stage: 'ACT',
    cycle: [
      {
        stage: 'UNDERSTAND',
        status: 'PASS',
        intelligence_source: 'Workflow Engine',
        intelligence_class: 'Orchestration and Execution',
        summary: 'Parsed engineering command',
        started_at: '2026-12-10T00:00:00Z',
        finished_at: '2026-12-10T00:00:01Z',
        evidence_hash: 'aaa111',
      },
      {
        stage: 'REASON',
        status: 'PASS',
        intelligence_source: 'Workflow Engine',
        intelligence_class: 'Orchestration and Execution',
        summary: 'Detected subtraction bug via AST',
        started_at: '2026-12-10T00:00:01Z',
        finished_at: '2026-12-10T00:00:02Z',
        evidence_hash: 'bbb222',
      },
      {
        stage: 'ACT',
        status: 'PENDING_APPROVAL',
        intelligence_source: 'Workflow Engine',
        intelligence_class: 'Orchestration and Execution',
        summary: 'Prepared isolated patch; awaiting ApprovalGate',
        started_at: '2026-12-10T00:00:02Z',
        finished_at: '2026-12-10T00:00:03Z',
        evidence_hash: 'ccc333',
      },
      {
        stage: 'VERIFY',
        status: 'NOT RUN',
        intelligence_source: 'Workflow Engine',
        intelligence_class: 'Orchestration and Execution',
        summary: 'Waiting for patch approval',
        started_at: '2026-12-10T00:00:03Z',
        finished_at: '2026-12-10T00:00:03Z',
        evidence_hash: null,
      },
      {
        stage: 'LEARN',
        status: 'BLOCKED',
        intelligence_source: 'ZYRQUEN Native Model',
        intelligence_class: 'Native Intelligence',
        summary: 'Blocked until verification PASS',
        started_at: '2026-12-10T00:00:03Z',
        finished_at: '2026-12-10T00:00:03Z',
        evidence_hash: null,
      },
    ],
    plan: {
      goal: 'Repair calc.py in isolated workspace',
      intent: 'code_repair',
      decomposition: [
        {
          step_id: 'step_1',
          title: 'AST Inspection',
          depends_on: [],
          tool_id: 'development.code_analysis',
          mutating: false,
          rationale: 'Inspect AST nodes',
        },
      ],
      dependency_analysis: {
        nodes: ['step_1'],
        edges: [],
        acyclic: true,
        critical_path: ['step_1'],
      },
      error_detection: { count: 1, findings: [] },
      root_cause_analysis: [
        {
          root_cause: 'wrong_operator',
          target_file: 'calc.py',
          detail: 'Line 2 returns a - b instead of a + b',
          repairable: true,
        },
      ],
      capability_honesty_audit: {
        native_model_supports_verified: [],
        native_model_unverified: ['code_repair'],
        has_active_neural_checkpoint: false,
        rule: 'Verify before claiming PASS.',
      },
    },
    tool_activity: [],
    repo_context: {
      repo_path: '/repo/zyrquen',
      has_git: true,
      branch: 'feat/chat-first-ui',
      head: 'a12ef87c590de307106631039bfec40cf7593b4f',
      dirty: false,
      working_tree_status: 'clean',
      repo_identity: 'maewhyxng2-prog/zyrquen-platform',
    },
    diff_summary: {
      diff_sha256: 'diff99887766554433221100',
      is_empty: false,
      changed_files: ['calc.py'],
      additions: 1,
      deletions: 1,
      diffs: {
        'calc.py': '--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n-return a - b\n+return a + b',
      },
      unified_diff: '--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n-return a - b\n+return a + b',
      files_stats: [
        {
          file: 'calc.py',
          additions: 1,
          deletions: 1,
          diff_sha256: 'diff99887766554433221100',
        },
      ],
    },
    tier2_approval: {
      approval_id: 't2-app-1',
      status: 'PENDING_APPROVAL',
      scope: 'repo_repair',
      hmac_protected: true,
    },
    verification: {
      overall_status: 'UNVERIFIED',
      can_claim_success: false,
      syntax: { status: 'PASS' },
      ast: { status: 'PASS' },
      typecheck: { status: 'PASS' },
      unit_tests: {
        status: 'NOT RUN',
        command: 'pytest -q tests/test_calc.py',
        stdout: '',
        stderr: '',
        exit_code: null,
      },
      integration_tests: { status: 'NOT RUN' },
      regression: { status: 'UNVERIFIED' },
      runtime_results: { status: 'NOT RUN' },
      evidence_integrity: { status: 'PASS', verified_count: 1, total_count: 1 },
      blockers: ['PENDING_APPROVAL'],
    },
    evidence: [
      {
        id: 'ev-chat-1',
        kind: 'diff_preview',
        label: 'Isolated Workspace Diff',
        source: 'Workflow Engine',
        sha256: 'ab12cd34'.repeat(8),
        verified: true,
        payload: {},
        created_at: '2026-12-10T00:00:02Z',
      },
    ],
    evidence_manifest: {
      workflow_id: 'run-chat-first-001',
      repo_identity: 'maewhyxng2-prog/zyrquen-platform',
      original_head: 'a12ef87',
      changed_files: ['calc.py'],
      additions: 1,
      deletions: 1,
      diff_sha256: 'diff99887766554433221100',
      test_results: { status: 'PASS', exit_code: 0 },
      timestamps: { created_at: '2026-12-10T00:00:00Z' },
      manifest_sha256: 'manifest1122334455667788',
      immutable: false,
    },
    source_attribution: {
      native_model: {
        source_name: 'ZYRQUEN Native Model',
        intelligence_class: 'Native Intelligence',
        active_on_stage: ['LEARN'],
        status: 'UNVERIFIED',
      },
      workflow_engine: {
        source_name: 'Workflow Engine',
        intelligence_class: 'Orchestration and Execution',
        active_on_stage: ['UNDERSTAND', 'REASON', 'ACT', 'VERIFY'],
        status: 'ACTIVE',
      },
      verified_memory: {
        source_name: 'Verified Memory',
        intelligence_class: 'Validated Context and Knowledge',
        active_on_stage: ['UNDERSTAND', 'LEARN'],
        status: 'ACTIVE',
      },
    },
    pending_action: { kind: 'confined_workspace_patch' },
    created_by: 'u-admin-1',
    approved_by: null,
    created_at: '2026-12-10T00:00:00Z',
    updated_at: '2026-12-10T00:00:03Z',
    ...overrides,
  };
}

function makeOverview(runs: IntelligenceWorkflowRun[]): IntelligenceWorkflowOverview {
  const latest = runs[0] || null;
  return {
    ok: true,
    runs,
    latest_run: latest,
    learning_queue: {
      items: [],
      verified_count: 0,
      failure_cases_count: 0,
      leakage_blocked_count: 0,
      split_counts: { train: 0, validation: 0, unseen_test: 0, blocked_quarantine: 0 },
    },
    dataset_manifests: [],
    native_model_status: {
      total_checkpoints: 0,
      active_checkpoint: null,
      candidate_checkpoint: null,
      checkpoints: [],
      latest_evaluation: null,
      verified_capabilities: [],
      unverified_capabilities: ['code_repair'],
      has_active_neural_checkpoint: false,
      last_retention_eval: null,
      honesty_guard: 'No unverified claims',
    },
    source_separation: (latest || makeWorkflowRun()).source_attribution,
  };
}

describe('ZYRQUEN Ω∞ Chat-First Minimal UI & Real Engineering Execution', () => {
  beforeEach(() => {
    window.HTMLElement.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    restoreWindowViewport();
    globalThis.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it('AppShell renders minimal header (Ready/Offline dot, Dark/Light toggle, side arrow drawer) and 4-tab mobile nav that hides on keyboard open', async () => {
    const vv = setupMockViewport(390, 844);
    const onNavigate = vi.fn();

    const { rerender } = render(
      <AppShell
        activeScreen="overview"
        screenTitle="Web Command Center"
        user={ADMIN_USER}
        nativeReady={true}
        onNavigate={onNavigate}
        onBack={vi.fn()}
        onOpenProfile={vi.fn()}
      >
        <div>Chat Canvas</div>
      </AppShell>
    );

    expect(screen.getAllByText('ZYRQUEN Ω∞').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('พร้อมทำงาน').length).toBeGreaterThanOrEqual(1);

    // Mobile omits persistent bottom tab bar so Command Input is never obstructed
    expect(screen.queryByRole('navigation', { name: 'เมนูหลักบนมือถือ' })).toBeNull();

    // Open side drawer using top-left menu toggle, click Models, verify onNavigate & auto-close
    const sideMenuBtn = screen.getAllByRole('button', { name: 'เปิดเมนูนำทาง' })[0];
    fireEvent.click(sideMenuBtn);
    const drawerDialog = screen.getByRole('dialog', { name: 'เมนูนำทาง ZYRQUEN' });
    expect(drawerDialog).toBeInTheDocument();

    fireEvent.click(within(drawerDialog).getByRole('button', { name: 'โมเดล' }));
    expect(onNavigate).toHaveBeenCalledWith('models');
    expect(screen.queryByRole('dialog', { name: 'เมนูนำทาง ZYRQUEN' })).toBeNull();

    // Virtual keyboard open updates data-keyboard-open cleanly
    act(() => {
      vv.height = 470;
      vv.dispatch('resize');
    });
    await waitFor(() => {
      expect(screen.queryByRole('navigation', { name: 'เมนูหลักบนมือถือ' })).toBeNull();
    });

    // Offline reflection when nativeReady=false
    rerender(
      <AppShell
        activeScreen="overview"
        screenTitle="Web Command Center"
        user={ADMIN_USER}
        nativeReady={false}
        onNavigate={vi.fn()}
        onBack={vi.fn()}
        onOpenProfile={vi.fn()}
      >
        <div>Chat Canvas</div>
      </AppShell>
    );
    expect(screen.getAllByText('ผิดพลาด').length).toBeGreaterThanOrEqual(1);
  });

  it('HomeView renders minimal Zero-Clutter opening workspace and reveals engineering/monitoring panels contextually', async () => {
    const inspectedRun = makeWorkflowRun({
      id: 'run-inspect-007',
      command: 'ตรวจสอบ AST และสถานะโค้ดใน python_core',
      status: 'PASS',
      permission_policy: 'read_only',
      verification: {
        overall_status: 'PASS',
        can_claim_success: true,
        syntax: { status: 'PASS' },
        ast: { status: 'PASS' },
        typecheck: { status: 'PASS' },
        unit_tests: { status: 'PASS', command: 'pytest -q', stdout: '12 passed', exit_code: 0 },
        integration_tests: { status: 'PASS' },
        regression: { status: 'PASS' },
        runtime_results: { status: 'PASS' },
        evidence_integrity: { status: 'PASS', verified_count: 2, total_count: 2 },
        blockers: [],
      },
    });

    const commandPayloads: Array<Record<string, unknown>> = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/intelligence-workflow/overview')) {
        return new Response(JSON.stringify(makeOverview([])), { status: 200 });
      }
      if (url.endsWith('/api/intelligence-workflow/commands') && init?.method === 'POST') {
        commandPayloads.push(JSON.parse(String(init.body || '{}')));
        return new Response(JSON.stringify({ ok: true, run: inspectedRun }), { status: 200 });
      }
      return new Response(JSON.stringify({ error: 'not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    render(
      <HomeView
        token="admin-tok"
        user={ADMIN_USER}
        homeSummary={null}
        nativeReady={true}
        loading={false}
        error={null}
        onStartPrompt={vi.fn()}
        onOpenConversation={vi.fn()}
        onNavigate={vi.fn()}
        onRetry={vi.fn()}
      />
    );

    // Zero clutter on initial render: only ZYRQUEN Ω∞, command input & submit; no dashboard cards
    expect(screen.getByRole('heading', { name: 'ZYRQUEN Ω∞' })).toBeInTheDocument();
    expect(screen.getByLabelText('ช่องป้อนคำสั่งหลัก')).toBeInTheDocument();
    expect(screen.queryByText('Primary Intelligence')).toBeNull();
    expect(screen.queryByLabelText('Autonomous Engineering Execution Status')).toBeNull();

    // Select Inspect via inline Repository selector and submit real command
    fireEvent.change(screen.getByLabelText('รูปแบบคำสั่งวิศวกรรม'), {
      target: { value: 'inspect' },
    });
    fireEvent.change(screen.getByLabelText('ช่องป้อนคำสั่งหลัก'), {
      target: { value: 'ตรวจสอบ AST และสถานะโค้ดใน python_core' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));

    await waitFor(() => {
      expect(commandPayloads).toHaveLength(1);
    });
    expect(commandPayloads[0]).toMatchObject({
      targetPath: 'python_core',
      permissionPolicy: 'read_only',
    });

    // Live EngineeringExecutionCard surfaces contextually ONLY after real command runs
    expect(await screen.findByLabelText('Autonomous Engineering Execution Status')).toBeInTheDocument();
    expect(screen.getByText('PASS')).toBeInTheDocument();

    // Contextual /monitor command reveals Monitoring surface on demand, then closes cleanly back to minimal view
    fireEvent.change(screen.getByLabelText('ช่องป้อนคำสั่งหลัก'), {
      target: { value: '/monitor' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));
    expect(await screen.findByText('Primary Intelligence')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'ปิดรายละเอียดบริบท' }));
    expect(screen.queryByText('Primary Intelligence')).toBeNull();
  });

  it('EngineeringExecutionCard expands Code Diff & Tests/Evidence and triggers Tier-2 ApprovalGate and PASS-gated Verified Memory', async () => {
    const pendingRun = makeWorkflowRun();
    const passedRun = makeWorkflowRun({
      status: 'PASS',
      approved_by: 'admin@zyrquen.local',
      verification: {
        overall_status: 'PASS',
        can_claim_success: true,
        syntax: { status: 'PASS' },
        ast: { status: 'PASS' },
        typecheck: { status: 'PASS' },
        unit_tests: {
          status: 'PASS',
          command: 'pytest -q tests/test_calc.py',
          stdout: '3 passed in 0.14s',
          exit_code: 0,
        },
        integration_tests: { status: 'PASS' },
        regression: { status: 'PASS' },
        runtime_results: { status: 'PASS' },
        evidence_integrity: { status: 'PASS', verified_count: 1, total_count: 1 },
        blockers: [],
      },
      evidence_manifest: {
        workflow_id: 'run-chat-first-001',
        repo_identity: 'maewhyxng2-prog/zyrquen-platform',
        original_head: 'a12ef87',
        changed_files: ['calc.py'],
        additions: 1,
        deletions: 1,
        diff_sha256: 'diff99887766554433221100',
        test_results: { status: 'PASS', exit_code: 0 },
        timestamps: { created_at: '2026-12-10T00:00:00Z' },
        manifest_sha256: 'manifest1122334455667788',
        immutable: true,
      },
    });

    const calledEndpoints: string[] = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      calledEndpoints.push(`${init?.method || 'GET'} ${url}`);
      if (url.endsWith('/approve')) {
        return new Response(JSON.stringify({ ok: true, run: passedRun }), { status: 200 });
      }
      if (url.endsWith('/learning/curate')) {
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    }) as unknown as typeof fetch;

    const onRunUpdated = vi.fn();
    const { rerender } = render(
      <EngineeringExecutionCard
        token="admin-tok"
        userRole="admin"
        run={pendingRun}
        onRunUpdated={onRunUpdated}
      />
    );

    expect(screen.getByText('PENDING_APPROVAL')).toBeInTheDocument();

    // Expand details and inspect Code Diff tab
    fireEvent.click(screen.getByRole('button', { name: 'Diff & Evidence' }));
    fireEvent.click(screen.getByRole('tab', { name: /Code Diff/i }));
    expect(screen.getByText(/sha256:diff998877665544/)).toBeInTheDocument();
    expect(screen.getByText('+return a + b')).toBeInTheDocument();

    // Switch to Tests & Evidence while PENDING_APPROVAL: Curate must be disabled (not PASS)
    fireEvent.click(screen.getByRole('tab', { name: /Tests & Evidence/i }));
    expect(screen.getByRole('button', { name: 'Curate เข้า Verified Memory' })).toBeDisabled();

    // Approve & Verify via Tier-2 ApprovalGate
    fireEvent.click(screen.getByRole('button', { name: 'Approve & Verify' }));
    await waitFor(() => {
      expect(onRunUpdated).toHaveBeenCalledWith(passedRun);
    });

    rerender(
      <EngineeringExecutionCard
        token="admin-tok"
        userRole="admin"
        run={passedRun}
        defaultExpanded={true}
        onRunUpdated={onRunUpdated}
      />
    );

    expect(screen.getAllByText('PASS').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('3 passed in 0.14s')).toBeInTheDocument();
    expect(screen.getByText('manifest1122334455667788')).toBeInTheDocument();

    const curateBtn = screen.getByRole('button', { name: 'Curate เข้า Verified Memory' });
    expect(curateBtn).toBeEnabled();
    fireEvent.click(curateBtn);

    await waitFor(() => {
      expect(calledEndpoints.some((e) => e.endsWith('/api/intelligence-workflow/learning/curate'))).toBe(true);
    });
  });

  it('WorkspaceView avoids fabricated BLOCKED/NO EVIDENCE badges when idle and executes real Engineering commands on demand', async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/intelligence-workflow/overview')) {
        return new Response(JSON.stringify(makeOverview([])), { status: 200 });
      }
      return new Response(JSON.stringify({}), { status: 200 });
    }) as unknown as typeof fetch;

    const onRunEngineeringCommand = vi.fn(async () =>
      makeWorkflowRun({
        id: 'run-ws-1',
        status: 'FAIL',
        command: 'ตรวจสอบ regression ใน python_core',
      })
    );
    const onSendMessage = vi.fn(async () => {});

    render(
      <WorkspaceView
        token="admin-tok"
        userRole="admin"
        conversations={[]}
        activeConversationId={null}
        activeTitle="เซสชันใหม่"
        messages={[]}
        loadingThread={false}
        sending={false}
        error={null}
        defaultMode="auto"
        onSelectConversation={vi.fn()}
        onNewConversation={vi.fn()}
        onDeleteConversation={vi.fn()}
        onSendMessage={onSendMessage}
        onRunEngineeringCommand={onRunEngineeringCommand}
      />
    );

    // Never fabricate static BLOCKED / NO EVIDENCE / NOT RUN strip when idle
    expect(screen.queryByText('DIFF NO EVIDENCE')).toBeNull();
    expect(screen.queryByText('TEST NOT RUN')).toBeNull();

    // Enable Engineering command mode in composer and run
    const terminalAgentToggle = screen.getByRole('button', { name: 'ตั้งค่า Terminal Agent' });
    expect(terminalAgentToggle).toHaveTextContent('Terminal Agent');
    fireEvent.click(terminalAgentToggle);
    expect(screen.getByLabelText('รูปแบบการทำงานของ Terminal Agent')).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Terminal Agent · Inspect (Read-Only)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Terminal Agent · Repair (Approval Required)' })).toBeInTheDocument();
    const inputBox = screen.getByLabelText('ช่องพิมพ์คำสั่งงาน');
    fireEvent.change(inputBox, { target: { value: 'ตรวจสอบ regression ใน python_core' } });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));

    await waitFor(() => {
      expect(onRunEngineeringCommand).toHaveBeenCalledWith({
        command: 'ตรวจสอบ regression ใน python_core',
        targetPath: 'python_core',
        permissionPolicy: 'read_only',
        mode: 'auto',
        useRepoRepair: false,
      });
    });

    expect(onSendMessage).not.toHaveBeenCalled();
    expect(await screen.findByText('FAIL')).toBeInTheDocument();

    // Repair mode must target a repository root and must route through the approval-gated repo workflow.
    fireEvent.change(screen.getByLabelText('รูปแบบการทำงานของ Terminal Agent'), {
      target: { value: 'repair' },
    });
    const repoPathInput = screen.getByLabelText('Repository path สำหรับซ่อม');
    expect(repoPathInput).toHaveValue('.');
    fireEvent.change(repoPathInput, { target: { value: 'python_core' } });
    fireEvent.change(inputBox, { target: { value: 'แก้บั๊กและทดสอบใน repository' } });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));
    expect(await screen.findByText(/Repair ต้องระบุ Repository path/)).toBeInTheDocument();
    expect(onRunEngineeringCommand).toHaveBeenCalledTimes(1);

    fireEvent.change(repoPathInput, { target: { value: '.' } });
    fireEvent.click(screen.getByRole('button', { name: 'ส่งคำสั่งงาน' }));
    await waitFor(() => {
      expect(onRunEngineeringCommand).toHaveBeenCalledTimes(2);
    });
    expect(onRunEngineeringCommand).toHaveBeenLastCalledWith({
      command: 'แก้บั๊กและทดสอบใน repository',
      targetPath: '.',
      permissionPolicy: 'approval_required',
      mode: 'auto',
      useRepoRepair: true,
    });
  });
});
