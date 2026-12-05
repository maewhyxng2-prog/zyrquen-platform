import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { IntelligenceCommandCenter } from '../components/IntelligenceCommandCenter';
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

describe('IntelligenceCommandCenter & RepositoryRepairView UI', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('renders 5-stage Intelligence Cycle, 4-source separation, and admin ApprovalGate actions', async () => {
    const pendingRun = makeSampleRun();
    const overview: IntelligenceWorkflowOverview = {
      ok: true,
      runs: [pendingRun],
      latest_run: pendingRun,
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
      source_separation: pendingRun.source_attribution,
    };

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
});
