import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AppShell } from '../components/AppShell';
import { IntelligenceCommandCenter } from '../components/IntelligenceCommandCenter';
import { MemoryWorkflowsView } from '../components/MemoryWorkflowsView';
import { RepositoryRepairView } from '../components/RepositoryRepairViews';
import type { IntelligenceWorkflowOverview, IntelligenceWorkflowRun } from '../types';

function makeSampleRun(overrides?: Partial<IntelligenceWorkflowRun>): IntelligenceWorkflowRun {
  return {
    id: 'run-test-12345678',
    command: 'Inspect python_core/intelligence_workflow.py and verify tests',
    mode: 'auto',
    permission_policy: 'approval_required',
    target_path: 'python_core/intelligence_workflow.py',
    workspace_name: 'default',
    status: 'PENDING_APPROVAL',
    active_stage: 'ACT',
    cycle: [
      { stage: 'UNDERSTAND', status: 'PASS', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Parsed intent code_repair', started_at: '2026-12-04T00:00:00Z', finished_at: '2026-12-04T00:00:01Z', evidence_hash: 'aaa111' },
      { stage: 'REASON', status: 'PASS', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Created 5-step plan', started_at: '2026-12-04T00:00:01Z', finished_at: '2026-12-04T00:00:02Z', evidence_hash: 'bbb222' },
      { stage: 'ACT', status: 'PENDING_APPROVAL', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Awaiting ApprovalGate', started_at: '2026-12-04T00:00:02Z', finished_at: '2026-12-04T00:00:03Z', evidence_hash: 'ccc333' },
      { stage: 'VERIFY', status: 'NOT RUN', intelligence_source: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', summary: 'Awaiting ACT', started_at: '2026-12-04T00:00:03Z', finished_at: '2026-12-04T00:00:03Z', evidence_hash: null },
      { stage: 'LEARN', status: 'BLOCKED', intelligence_source: 'ZYRQUEN Native Model', intelligence_class: 'Native Intelligence', summary: 'Blocked until verified', started_at: '2026-12-04T00:00:03Z', finished_at: '2026-12-04T00:00:03Z', evidence_hash: null },
    ],
    plan: {
      goal: 'Inspect & repair',
      intent: 'code_repair',
      decomposition: [
        { step_id: 'step_1', title: 'AST Inspection', depends_on: [], tool_id: 'development.code_analysis', mutating: false, rationale: 'Locate defects' },
      ],
      dependency_analysis: { nodes: ['step_1'], edges: [], acyclic: true, critical_path: ['step_1'] },
      error_detection: { count: 0, findings: [] },
      root_cause_analysis: [{ root_cause: 'off_by_one', target_file: 'calc.py', detail: 'Line 2 returns a - b', repairable: true }],
      capability_honesty_audit: {
        native_model_supports_verified: [],
        native_model_unverified: ['code_repair'],
        has_active_neural_checkpoint: false,
        rule: 'Do not claim unverified Native Model capabilities.',
      },
    },
    tool_activity: [
      {
        tool_id: 'development.code_patch_apply',
        status: 'PENDING_APPROVAL',
        permission_required: true,
        approved_by: null,
        latency_ms: 1.2,
        summary: 'Awaiting Admin ApprovalGate',
        evidence_sha256: 'ccc333',
        output: { diffs: { 'calc.py': '--- a/calc.py\n+++ b/calc.py\n- return a - b\n+ return a + b' } },
      },
    ],
    verification: {
      overall_status: 'UNVERIFIED',
      can_claim_success: false,
      syntax: { status: 'PASS' },
      ast: { status: 'PASS' },
      typecheck: { status: 'PASS' },
      unit_tests: { status: 'NOT RUN' },
      integration_tests: { status: 'NOT RUN' },
      regression: { status: 'UNVERIFIED' },
      runtime_results: { status: 'NOT RUN' },
      evidence_integrity: { status: 'PASS', verified_count: 1, total_count: 1 },
      blockers: ['PENDING_APPROVAL'],
    },
    evidence: [
      { id: 'ev-1', kind: 'diff_preview', label: 'Pending Diff Preview', source: 'Workflow Engine', sha256: 'deadbeef'.repeat(8), verified: true, payload: {}, created_at: '2026-12-04T00:00:02Z' },
    ],
    source_attribution: {
      native_model: { source_name: 'ZYRQUEN Native Model', intelligence_class: 'Native Intelligence', active_on_stage: ['LEARN'], status: 'UNVERIFIED' },
      workflow_engine: { source_name: 'Workflow Engine', intelligence_class: 'Orchestration and Execution', active_on_stage: ['UNDERSTAND', 'REASON', 'ACT', 'VERIFY'], status: 'ACTIVE' },
      verified_memory: { source_name: 'Verified Memory', intelligence_class: 'Validated Context and Knowledge', active_on_stage: ['UNDERSTAND', 'LEARN'], status: 'ACTIVE' },
      external_runtime: { source_name: 'Gemini External Runtime', intelligence_class: 'External Intelligence', active_on_stage: [], status: 'UNCONFIGURED', used: false },
    },
    pending_action: { kind: 'confined_workspace_patch' },
    created_by: 'u-1',
    approved_by: null,
    created_at: '2026-12-04T00:00:00Z',
    updated_at: '2026-12-04T00:00:03Z',
    ...overrides,
  };
}

function makeSampleOverview(runs: IntelligenceWorkflowRun[], extra?: Partial<IntelligenceWorkflowOverview>): IntelligenceWorkflowOverview {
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
    source_separation: (latest || makeSampleRun()).source_attribution,
    ...extra,
  };
}

describe('IntelligenceCommandCenter & RepositoryRepairView UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders 5-stage Intelligence Cycle, 4-source separation, and admin ApprovalGate actions', async () => {
    const pendingRun = makeSampleRun();
    const overview = makeSampleOverview([pendingRun]);

    const approveCalls: string[] = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/intelligence-workflow/overview')) {
        return new Response(JSON.stringify(overview), { status: 200 });
      }
      if (url.includes('/approve') && init?.method === 'POST') {
        approveCalls.push(url);
        return new Response(
          JSON.stringify({ ok: true, run: makeSampleRun({ status: 'PASS', approved_by: 'admin@zyrquen.local' }) }),
          { status: 200 }
        );
      }
      return new Response(JSON.stringify({ error: 'not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    render(
      <IntelligenceCommandCenter
        token="admin-tok"
        userRole="admin"
        nativeReady={true}
        onNavigate={vi.fn()}
      />
    );

    expect(await screen.findByText('Command Center')).toBeInTheDocument();
    expect(screen.getAllByText('ZYRQUEN Native Model').length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText('Primary Intelligence')).toBeInTheDocument();
    expect(screen.getAllByText('Workflow Engine').length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText('Verified Memory').length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText(/Gemini/i)).not.toBeInTheDocument();
    expect(screen.getByText('1. UNDERSTAND')).toBeInTheDocument();
    expect(screen.getByText('5. LEARN')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: /Tool Activity/i }));
    const approveBtn = await screen.findByRole('button', { name: 'Approve & Verify' });
    fireEvent.click(approveBtn);

    await waitFor(() => {
      expect(approveCalls).toHaveLength(1);
    });
  });

  it('RepositoryRepairView fails closed to NO EVIDENCE / BLOCKED when no workflow run exists, and renders diffs when present', async () => {
    globalThis.fetch = vi.fn(async () => new Response(JSON.stringify({ ok: true, runs: [], latest_run: null }), { status: 200 })) as unknown as typeof fetch;

    const emptyView = render(
      <RepositoryRepairView
        screen="inspect"
        nativeReady={true}
        token="tok"
        userRole="user"
        onNavigate={vi.fn()}
      />
    );
    expect(await screen.findByText(/NO EVIDENCE — ยังไม่มี Workflow Run/i)).toBeInTheDocument();
    emptyView.unmount();

    const runWithDiff = makeSampleRun();
    globalThis.fetch = vi.fn(async () =>
      new Response(JSON.stringify({ ok: true, runs: [runWithDiff], latest_run: runWithDiff }), { status: 200 })
    ) as unknown as typeof fetch;

    render(
      <RepositoryRepairView
        screen="diff"
        nativeReady={true}
        token="tok"
        userRole="admin"
        onNavigate={vi.fn()}
      />
    );
    expect(await screen.findByText(/Proposed \/ Applied Code Diffs \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/\+ return a \+ b/i)).toBeInTheDocument();
  });

  it('RepositoryRepairView renders real repository context, diff SHA-256, test telemetry, immutable manifest, and submits repo workflow', async () => {
    const repoRun = makeSampleRun({
      status: 'PASS',
      approved_by: 'admin@zyrquen.local',
      evidence_sealed: true,
      repo_context: {
        repo_path: '/tmp/sample_repo',
        repo_identity: 'ident-' + 'a'.repeat(58),
        has_git: true,
        branch: 'main',
        head: 'deadbeef1234567890',
        working_tree_status: 'CLEAN',
        dirty: false,
      },
      diff_summary: {
        changed_files: ['calc.py'],
        additions: 1,
        deletions: 1,
        diffs: { 'calc.py': '--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n- return a - b\n+ return a + b\n' },
        unified_diff: '--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n- return a - b\n+ return a + b\n',
        diff_sha256: 'c'.repeat(64),
        is_empty: false,
      },
      evidence_manifest: {
        workflow_id: 'run-test-12345678',
        repo_identity: 'ident-' + 'a'.repeat(58),
        original_head: 'deadbeef1234567890',
        changed_files: ['calc.py'],
        additions: 1,
        deletions: 1,
        diff_sha256: 'c'.repeat(64),
        test_results: {
          status: 'PASS',
          command: 'python3 stdlib-runner test_calc.py',
          stdout: 'ZYRQUEN_STDLIB_TESTS_RUN=1 FAILURES=0',
          stderr: '',
          exit_code: 0,
          timestamp: '2026-12-09T00:00:00Z',
          workspace: 'isolated_workspace',
        },
        timestamps: { started_at: '2026-12-09T00:00:00Z' },
        immutable: true,
        manifest_sha256: 'd'.repeat(64),
      },
      tier2_approval: {
        approval_id: 'ap-tier2-99',
        scope: 'repo_patch:run-test-12345678',
        status: 'consumed',
        hmac_protected: true,
      },
    });

    const repoRepairPosts: Array<Record<string, unknown>> = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/intelligence-workflow/overview')) {
        return new Response(JSON.stringify({ ok: true, runs: [repoRun], latest_run: repoRun }), { status: 200 });
      }
      if (url.endsWith('/api/intelligence-workflow/repo-repair') && init?.method === 'POST') {
        repoRepairPosts.push(JSON.parse(String(init.body || '{}')));
        return new Response(JSON.stringify({ ok: true, run: repoRun }), { status: 201 });
      }
      return new Response(JSON.stringify({ error: 'not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    const { unmount } = render(
      <RepositoryRepairView
        screen="diff"
        nativeReady={true}
        token="tok"
        userRole="admin"
        onNavigate={vi.fn()}
      />
    );
    expect(await screen.findByText(new RegExp(`diff_sha256: ${'c'.repeat(64)}`))).toBeInTheDocument();
    expect(screen.getByText(/\+1 additions/i)).toBeInTheDocument();
    expect(screen.getByText(/-1 deletions/i)).toBeInTheDocument();
    expect(screen.getByText('main')).toBeInTheDocument();
    expect(screen.getByText('CLEAN')).toBeInTheDocument();

    // Toggle Split Compare mode and verify before/after panes
    fireEvent.click(screen.getByRole('button', { name: 'Split Compare' }));
    expect(screen.getByText('Original (Before)')).toBeInTheDocument();
    expect(screen.getByText('Patched (Isolated Workspace)')).toBeInTheDocument();
    expect(screen.getByText(/- return a - b/)).toBeInTheDocument();
    expect(screen.getByText(/\+ return a \+ b/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Repository Path'), { target: { value: '/tmp/sample_repo' } });
    fireEvent.change(screen.getByLabelText('Repository Workflow Command'), { target: { value: 'Fix add bug' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run Workflow' }));

    await waitFor(() => {
      expect(repoRepairPosts).toHaveLength(1);
    });
    expect(repoRepairPosts[0].repoPath).toBe('/tmp/sample_repo');
    unmount();

    render(
      <RepositoryRepairView
        screen="evidence"
        nativeReady={true}
        token="tok"
        userRole="admin"
        onNavigate={vi.fn()}
      />
    );
    expect(await screen.findByText('IMMUTABLE SEALED')).toBeInTheDocument();
    expect(screen.getByText('d'.repeat(64))).toBeInTheDocument();
  });

  it('supports Orchestrator DAG, Evidence Claim/Audit probes, Tier-2 Governance queue, and AppShell 7 workspaces', async () => {
    const passRun = makeSampleRun({
      id: 'run-pass-001',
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
          command: 'python3 -m unittest',
          stdout: 'OK (3 tests)',
          exit_code: 0,
          workspace: 'isolated_workspace',
        },
        integration_tests: { status: 'PASS' },
        regression: { status: 'PASS' },
        runtime_results: { status: 'PASS' },
        evidence_integrity: { status: 'PASS', verified_count: 1, total_count: 1 },
      },
    });
    const pendingRun = makeSampleRun({
      id: 'run-pend-002',
      command: 'Pending Tier-2 repair patch',
      status: 'PENDING_APPROVAL',
    });

    const verifyCalls: string[] = [];
    const step10056Calls: string[] = [];
    const auditCalls: string[] = [];

    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/intelligence-workflow/overview')) {
        return new Response(JSON.stringify(makeSampleOverview([passRun, pendingRun])), { status: 200 });
      }
      if (url.includes('/verify') && init?.method === 'POST') {
        verifyCalls.push(url);
        return new Response(JSON.stringify({ ok: true, can_claim_success: true, blockers: [] }), { status: 200 });
      }
      if (url.includes('/api/admin/audit-logs')) {
        auditCalls.push(url);
        return new Response(
          JSON.stringify([
            { id: 'log-1', actor_id: 'u1', actor_email: 'admin@zyrquen.local', action: 'tier2.approve', target: 'run-pass-001', outcome: 'ALLOWED', created_at: '2026-12-09T00:00:00Z' },
          ]),
          { status: 200 }
        );
      }
      if (url.endsWith('/api/native/v2/step10056/status')) {
        step10056Calls.push(url);
        return new Response(JSON.stringify({ ok: true, status: 'STEP10056_HMAC_READY' }), { status: 200 });
      }
      return new Response(JSON.stringify({ error: 'not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    // 1. Workflow Orchestrator ('test' screen)
    const testView = render(
      <RepositoryRepairView screen="test" nativeReady={true} token="admin-tok" userRole="admin" onNavigate={vi.fn()} />
    );
    expect(await screen.findByText('DAG Orchestrator & Verification Runner')).toBeInTheDocument();
    expect(screen.getByText(/step_1 · development.code_analysis/)).toBeInTheDocument();
    expect(screen.getByText(/OK \(3 tests\)/)).toBeInTheDocument();
    testView.unmount();

    // 2. Evidence Center ('evidence' screen)
    const evView = render(
      <RepositoryRepairView screen="evidence" nativeReady={true} token="admin-tok" userRole="admin" onNavigate={vi.fn()} />
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Verify Claim Integrity' }));
    await waitFor(() => expect(verifyCalls).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: 'โหลด Audit Trail' }));
    expect(await screen.findByText('tier2.approve')).toBeInTheDocument();
    expect(auditCalls).toHaveLength(1);
    evView.unmount();

    // 3. Governance Console ('approval' screen)
    const govView = render(
      <RepositoryRepairView screen="approval" nativeReady={true} token="admin-tok" userRole="admin" onNavigate={vi.fn()} />
    );
    expect(await screen.findByText('Fail-Closed Tier-2 HMAC Governance Console')).toBeInTheDocument();
    expect(screen.getByText('Pending Approvals Queue (1)')).toBeInTheDocument();
    expect(screen.getByText('Edit Rights & Policy Boundaries')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Check Step-10056 Governance' }));
    expect(await screen.findByText(/Step-10056 Tier-2 Governance Status: STEP10056_HMAC_READY/)).toBeInTheDocument();
    expect(step10056Calls).toHaveLength(1);
    govView.unmount();

    // 4. AppShell exposes all 7 Engineering Platform workspaces
    render(
      <AppShell
        activeScreen="overview"
        activeSettingsTab="account"
        screenTitle="Web Command Center"
        user={{ id: 'u1', email: 'admin@zyrquen.local', display_name: 'Admin', role: 'admin', created_at: '2026-12-09T00:00:00Z' }}
        onNavigate={vi.fn()}
        onBack={vi.fn()}
        onOpenProfile={vi.fn()}
      >
        <div>Body</div>
      </AppShell>
    );
    const engNav = screen.getByRole('navigation', { name: 'Engineering Platform' });
    expect(Array.from(engNav.querySelectorAll('button')).map((b) => b.textContent?.trim())).toEqual([
      'Command Center',
      'Repository Workspace',
      'Code Diff Viewer',
      'Workflow Orchestrator',
      'Evidence Center',
      'Governance Console',
      'Verified Memory',
    ]);
  });

  it('MemoryWorkflowsView Verified Learning tab enforces fail-closed gate and curates PASS runs', async () => {
    const passRun = makeSampleRun({
      id: 'run-verified-pass',
      command: 'Repair division zero guard',
      status: 'PASS',
      verification: {
        overall_status: 'PASS',
        can_claim_success: true,
        syntax: { status: 'PASS' },
        ast: { status: 'PASS' },
        typecheck: { status: 'PASS' },
        unit_tests: { status: 'PASS' },
        integration_tests: { status: 'PASS' },
        regression: { status: 'PASS' },
        runtime_results: { status: 'PASS' },
        evidence_integrity: { status: 'PASS' },
      },
      diff_summary: {
        changed_files: ['calc.py'],
        additions: 1,
        deletions: 0,
        diffs: {},
        unified_diff: '',
        diff_sha256: 'e'.repeat(64),
        is_empty: false,
      },
    });
    const pendingRun = makeSampleRun({ id: 'run-unverified-pend', status: 'PENDING_APPROVAL' });
    const overview = makeSampleOverview([pendingRun, passRun], {
      learning_queue: {
        items: [
          {
            id: 'lq-1',
            run_id: 'run-verified-pass',
            record_kind: 'verified_example',
            input_text: 'Existing pattern',
            expected_output: 'Verified outcome',
            actual_output: 'PASS',
            root_cause: 'edge_case',
            verification_status: 'VERIFIED',
            source_origin: 'Workflow Engine',
            split_assignment: 'train',
            ohem_weight: 1.5,
            dedup_hash: 'h1',
            near_dup_score: 0.1,
            leakage_blocked: 0,
            evidence_sha256: 'e'.repeat(64),
            dataset_id: 'ds-1',
            created_by: 'u1',
            created_at: '2026-12-09T00:00:00Z',
          },
        ],
        verified_count: 1,
        failure_cases_count: 0,
        leakage_blocked_count: 0,
        split_counts: { train: 1, validation: 0, unseen_test: 0, blocked_quarantine: 0 },
      },
      dataset_manifests: [
        {
          id: 'mf-1',
          name: 'verified-ohem-manifest',
          manifest_hash: 'f'.repeat(64),
          total_records: 1,
          train_count: 1,
          val_count: 0,
          test_count: 0,
          leakage_detected: 0,
          status: 'VERIFIED',
          created_at: '2026-12-09T00:00:00Z',
        },
      ],
    });

    const curatePayloads: Array<Record<string, unknown>> = [];
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.endsWith('/api/knowledge')) return new Response(JSON.stringify({ triples: [] }), { status: 200 });
      if (url.endsWith('/api/workflows')) return new Response(JSON.stringify({ groups: [], runs: [], reasoning_traces: [] }), { status: 200 });
      if (url.endsWith('/api/autonomous/missions')) return new Response(JSON.stringify({ missions: [] }), { status: 200 });
      if (url.endsWith('/api/intelligence-workflow/overview')) return new Response(JSON.stringify(overview), { status: 200 });
      if (url.endsWith('/api/intelligence-workflow/learning/curate') && init?.method === 'POST') {
        curatePayloads.push(JSON.parse(String(init.body || '{}')));
        return new Response(JSON.stringify({ ok: true, item: { id: 'lq-new' } }), { status: 201 });
      }
      return new Response(JSON.stringify({ error: 'not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    render(
      <MemoryWorkflowsView
        token="admin-tok"
        user={{ id: 'u1', email: 'admin@zyrquen.local', display_name: 'Admin', role: 'admin', created_at: '2026-12-09T00:00:00Z' }}
      />
    );

    const verifiedTab = await screen.findByRole('button', { name: /Verified Learning \(1\)/i });
    fireEvent.click(verifiedTab);

    expect(await screen.findByText('Verified Memory — Learning Queue & Split Isolation')).toBeInTheDocument();
    expect(screen.getByText('verified-ohem-manifest')).toBeInTheDocument();

    // Selecting pending run shows fail-closed BLOCKED notice and disables submit
    const selectRun = screen.getByLabelText('เลือก Workflow Run เพื่อเรียนรู้');
    fireEvent.change(selectRun, { target: { value: 'run-unverified-pend' } });
    expect(screen.getByText(/BLOCKED — Run run-unverifi มีสถานะ PENDING_APPROVAL/i)).toBeInTheDocument();
    const curateBtn = screen.getByRole('button', { name: 'Curate to Verified Memory' });
    expect(curateBtn).toBeDisabled();

    // Selecting PASS run enables submit and posts verified curation
    fireEvent.change(selectRun, { target: { value: 'run-verified-pass' } });
    expect(curateBtn).toBeEnabled();
    fireEvent.click(curateBtn);

    await waitFor(() => expect(curatePayloads).toHaveLength(1));
    expect(curatePayloads[0].runId).toBe('run-verified-pass');
    expect(curatePayloads[0].verifiedByRunner).toBe(true);
    expect(curatePayloads[0].independentVerificationPassed).toBe(true);
  });
});
