import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SelfRepairPipelinePanel } from '../components/SelfRepairPipelinePanel';
import type { SelfRepairOverviewResponse } from '../types';

function makeOverview(): SelfRepairOverviewResponse {
  return {
    ok: true,
    lifecycle_filter: 'ALL',
    summary: {
      total_runs: 1,
      commits_seen: 14,
      candidate_commits: 5,
      filtered_test_only_commits: 3,
      test_before_total: 8,
      test_after_total: 8,
      verified_pairs_total: 1,
      pass_count: 1,
      fail_count: 0,
      blocked_count: 0,
      unverified_count: 0,
    },
    runs: [
      {
        id: 'srp_001',
        repo_path: '.',
        repo_name: 'click',
        lifecycle_stage: 'EVALUATION',
        commits_seen: 14,
        candidate_commits: 5,
        filtered_test_only_commits: 3,
        test_before_count: 8,
        test_after_count: 8,
        verified_pairs_count: 1,
        verification_status: 'PASS',
        backend: 'pure_python',
        cuda_available: false,
        manifest_sha256: 'abc123def456',
        checkpoint_sha256: null,
        environment: { src_detected: true },
        attempts: [
          {
            parent_commit: 'aaaa1111bbbb',
            child_commit: 'cccc2222dddd',
            changed_files: ['src/click/termui.py'],
            verification: {
              verified: true,
              status: 'PASS',
              reason: 'before_failed_and_after_passed_zero_regression',
              test_before_count: 8,
              test_after_count: 8,
              before_passed: false,
              after_passed: true,
              regression_detected: false,
            },
          },
        ],
        training: {},
        security: {
          status: 'AUTHORIZED',
          checks: {
            pr_merged: true,
            training_ticket_present: true,
            admin_approved: true,
            context_within_governance: true,
            gpu_available: false,
            manifest_sha256_verified: true,
            leakage_detected: false,
          },
          requested_context: 256,
          max_context: 256,
          gpu_detail: 'CUDA unavailable',
          read_only: true,
        },
        created_by: 'admin-1',
        created_at: '2026-12-11T12:00:00Z',
      },
    ],
    latest_run: null,
    workspace_environment: {
      ok: true,
      ready: true,
      repo_path: '/app/applet',
      src_detected: true,
      pythonpath_entries: ['src', '.'],
      venv_detected: false,
      venv_path: null,
      test_files_count: 42,
      impl_files_count: 68,
    },
    training_monitor: {
      active_backend: 'pure_python',
      fallback_to_cpu_allowed: false,
      cuda_probe: {
        torch_installed: false,
        cuda_available: false,
        device_count: 0,
        device_name: null,
        cuda_version: null,
        vram_total_mb: null,
        detail: 'PyTorch unavailable',
      },
      native_status: {
        total_checkpoints: 0,
        active_checkpoint: null,
        candidate_checkpoint: null,
        checkpoints: [],
        latest_evaluation: null,
        verified_capabilities: [],
        unverified_capabilities: [],
        has_active_neural_checkpoint: false,
        last_retention_eval: null,
        honesty_guard: 'strict',
      },
      checkpoints: [],
    },
    security_status: {
      status: 'AUTHORIZED',
      checks: {
        pr_merged: true,
        training_ticket_present: true,
        admin_approved: true,
        context_within_governance: true,
        gpu_available: false,
        manifest_sha256_verified: true,
        leakage_detected: false,
      },
      requested_context: 256,
      max_context: 256,
      gpu_detail: 'CUDA unavailable',
      tier2_secret_configured: false,
      read_only_web_governance: true,
    },
    audit_lifecycle: {
      counts: { TRAINING: 2, EVALUATION: 3, BACKUP: 0, RESTORE: 1 },
      restricted_to_admin: false,
      events_by_stage: {
        TRAINING: [
          {
            id: 'a1',
            actor_email: 'ad***@zyrquen.local',
            action: 'TIER2_TRAINING_BLOCKED_WAITING_FOR_CUDA',
            target: 'ds_1',
            outcome: 'WAITING_FOR_CUDA',
            lifecycle_stage: 'TRAINING',
            details: {},
            created_at: '2026-12-11T12:00:00Z',
          },
        ],
        EVALUATION: [],
        BACKUP: [],
        RESTORE: [],
      },
    },
  };
}

describe('SelfRepairPipelinePanel UI', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('switches across Mining, Verification, Environment, Training, and Security/Lifecycle views cleanly', async () => {
    const overview = makeOverview();
    overview.latest_run = overview.runs[0];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(overview), { status: 200 });
    });

    render(<SelfRepairPipelinePanel token="test-token" userRole="admin" />);

    await waitFor(() => {
      expect(screen.getByText('click')).toBeInTheDocument();
    });
    expect(screen.getByText(/3 commits skipped/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Repair Verification/i }));
    expect(screen.getByText(/aaaa1111 → cccc2222/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Environment Status/i }));
    expect(screen.getByText(/src, \./i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Probe Workspace Env/i })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Training Monitor/i }));
    expect(screen.getByText(/WAITING_FOR_CUDA/i)).toBeInTheDocument();
    expect(screen.getByText(/BLOCKED \(Explicit --cpu Only\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Security & Lifecycle/i }));
    expect(screen.getByText(/Read-Only Web Governance/i)).toBeInTheDocument();
    expect(screen.getByText(/TIER2_TRAINING_BLOCKED_WAITING_FOR_CUDA/i)).toBeInTheDocument();
  });

  it('filters verification run history by keyword and status, and triggers JSON export cleanly', async () => {
    const overview = makeOverview();
    overview.runs.push({
      ...overview.runs[0],
      id: 'srp_002',
      repo_name: 'flask-broken',
      lifecycle_stage: 'RESTORE',
      verification_status: 'FAIL',
      test_before_count: 4,
      test_after_count: 0,
      verified_pairs_count: 0,
    });
    overview.latest_run = {
      ...overview.runs[0],
      attempts: [
        ...overview.runs[0].attempts,
        {
          parent_commit: 'eeee3333ffff',
          child_commit: '999988887777',
          changed_files: ['src/flask/app.py'],
          verification: {
            verified: false,
            status: 'FAIL',
            reason: 'test_after_failed',
            test_before_count: 4,
            test_after_count: 4,
            before_passed: false,
            after_passed: false,
            regression_detected: false,
          },
        },
      ],
    };

    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(JSON.stringify(overview), { status: 200 });
    });

    render(<SelfRepairPipelinePanel token="test-token" userRole="admin" />);

    await waitFor(() => {
      expect(screen.getByText('click')).toBeInTheDocument();
      expect(screen.getByText('flask-broken')).toBeInTheDocument();
    });

    const searchInput = screen.getByLabelText(/ค้นหาประวัติ Self-Repair Verification Run/i);
    fireEvent.change(searchInput, { target: { value: 'flask' } });
    expect(screen.queryByText('click')).not.toBeInTheDocument();
    expect(screen.getByText('flask-broken')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /^PASS$/i }));
    expect(screen.getByText(/ไม่พบ Self-Repair Run ที่ตรงกับตัวกรองสถานะ PASS/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /ล้างคำค้นหา Self-Repair/i }));
    expect(screen.getByText('click')).toBeInTheDocument();
    expect(screen.queryByText('flask-broken')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Export JSON/i }));
    expect(screen.getByText(/ส่งออกรายงาน Self-Repair JSON/i)).toBeInTheDocument();
  });
});

