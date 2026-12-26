import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { EvidenceTierBadge, SandboxStatusBadge } from '../components/EvidenceTierBadge';
import {
  AdminMinerPreflightConsole,
  MinerV8RepairSummaryCard,
} from '../components/MinerV8StatusCard';

const mockFetch = vi.fn();

beforeEach(() => {
  mockFetch.mockReset();
  vi.stubGlobal('fetch', mockFetch);
});

describe('Miner v8 & Sandbox Preflight Dashboard', () => {
  it('renders distinct badges for Docker-verified, Host-executed, Unverified, and Blocked', () => {
    render(
      <div>
        <EvidenceTierBadge tier="DOCKER_VERIFIED" />
        <EvidenceTierBadge tier="HOST_EXECUTED" />
        <EvidenceTierBadge tier="UNVERIFIED" />
        <EvidenceTierBadge tier="BLOCKED" />
        <SandboxStatusBadge status="BLOCKED" />
      </div>
    );
    expect(screen.getByTestId('evidence-badge-docker-verified')).toHaveTextContent('Docker-verified');
    expect(screen.getByTestId('evidence-badge-host-executed')).toHaveTextContent('Host-executed');
    expect(screen.getByTestId('evidence-badge-unverified')).toHaveTextContent('Unverified');
    expect(screen.getByTestId('evidence-badge-blocked')).toHaveTextContent('Blocked');
    expect(screen.getByText('BLOCKED')).toBeInTheDocument();
  });

  it('loads read-only /api/miner/summary in Repository Repair card and separates tier counts', async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          ok: true,
          schema: 'zyrquen.autonomous_miner.v8',
          checked_at: '2026-12-26T06:00:00Z',
          sandbox: {
            status: 'BLOCKED',
            reason: 'docker_cli_not_found',
            isolation_tier: null,
            fallback_used: false,
            unsandboxed_host_fallback_allowed: false,
            network: 'none',
          },
          queue_counts: { PENDING: 2 },
          evidence_tiers: {
            docker_verified: 0,
            host_executed: 1,
            unverified: 2,
            blocked: 1,
            note: 'strict',
          },
          verification_policy: {
            docker_required_for_mining: true,
            unsandboxed_host_fallback_allowed: false,
            training_allowed: false,
            push_allowed: false,
            approval_gate_mutated: false,
          },
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    );

    const onNavigate = vi.fn();
    render(
      <MinerV8RepairSummaryCard token="tok" isAdmin onNavigate={onNavigate} />
    );

    await waitFor(() => {
      expect(screen.getByTestId('miner-v8-repair-card')).toHaveTextContent('docker_cli_not_found');
    });
    expect(screen.getByTestId('miner-v8-repair-card')).toHaveTextContent('PENDING=2');
    expect(screen.getByTestId('evidence-badge-docker-verified')).toBeInTheDocument();
    expect(screen.getByTestId('evidence-badge-host-executed')).toBeInTheDocument();
    expect(screen.getByTestId('evidence-badge-unverified')).toBeInTheDocument();
    expect(screen.getByTestId('evidence-badge-blocked')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Preflight & SHA-256/i }));
    expect(onNavigate).toHaveBeenCalledWith('settings', 'admin');
  });

  it('fails closed to BLOCKED when /api/miner/summary fails', async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(JSON.stringify({ error: 'Offline' }), {
        status: 503,
        headers: { 'Content-Type': 'application/json' },
      })
    );

    render(<MinerV8RepairSummaryCard token="tok" />);
    await waitFor(() => {
      expect(screen.getByTestId('miner-v8-repair-card')).toHaveTextContent('BLOCKED');
    });
  });

  it('runs on-demand preflight and SHA-256 verification without exposing training or benchmark triggers', async () => {
    mockFetch
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            schema: 'zyrquen.autonomous_miner.v8',
            checked_at: '2026-12-26T06:00:00Z',
            sandbox: {
              ok: false,
              status: 'BLOCKED',
              reason: 'docker_cli_not_found',
              network: 'none',
              unsandboxed_host_fallback_allowed: false,
              attempts: [
                { tier: 'docker_sandbox', status: 'BLOCKED', reason: 'docker_cli_not_found' },
              ],
              remediation: ['Install Docker'],
            },
            evidence_records: [
              {
                id: 'evidence_update_20261224.md',
                label: 'Immutable Baseline Record (Appendix A)',
                provenance: 'immutable_record',
                exists: true,
                byte_size: 15499,
                computed_sha256: '5f51360ebfc60a5693dee6b4b42513c667eedd6b2f647da40525e9480398c789',
                expected_sha256: '5f51360ebfc60a5693dee6b4b42513c667eedd6b2f647da40525e9480398c789',
                sidecar_sha256: null,
                sidecar_present: false,
                sidecar_match: null,
                expected_match: true,
                status: 'VERIFIED',
                tier: 'UNVERIFIED',
                checked_at: '2026-12-26T06:00:00Z',
              },
            ],
            checkpoints: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            checked_at: '2026-12-26T06:01:00Z',
            read_only: true,
            miner_started: false,
            preflight_exit_code: 2,
            sandbox: {
              ok: false,
              status: 'BLOCKED',
              reason: 'no_sandbox_available(docker=docker_cli_not_found,bwrap=bwrap_not_found)',
              image_ref_warning: 'image_ref_placeholder_detected',
              network: 'none',
              unsandboxed_host_fallback_allowed: false,
              attempts: [
                { tier: 'docker_sandbox', status: 'BLOCKED', reason: 'docker_cli_not_found' },
                { tier: 'bubblewrap_namespace', status: 'BLOCKED', reason: 'bwrap_not_found' },
              ],
              remediation: ['Replace placeholder <repo>/<image>@sha256:<digest>'],
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            checked_at: '2026-12-26T06:02:00Z',
            read_only: true,
            records: [
              {
                id: 'evidence_update_20261224.md',
                label: 'Immutable Baseline Record (Appendix A)',
                provenance: 'immutable_record',
                exists: true,
                byte_size: 15499,
                computed_sha256: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                expected_sha256: '5f51360ebfc60a5693dee6b4b42513c667eedd6b2f647da40525e9480398c789',
                sidecar_sha256: null,
                sidecar_present: false,
                sidecar_match: null,
                expected_match: false,
                status: 'MISMATCH',
                tier: 'BLOCKED',
                reason: 'sha256_mismatch',
                checked_at: '2026-12-26T06:02:00Z',
              },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      );

    render(<AdminMinerPreflightConsole token="admin-tok" />);

    await waitFor(() => {
      expect(screen.getByTestId('admin-miner-preflight-console')).toHaveTextContent(
        'evidence_update_20261224.md'
      );
    });

    // No training or benchmark trigger buttons exist
    expect(screen.queryByRole('button', { name: /Start Training/i })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Run Benchmark/i })).not.toBeInTheDocument();

    // Run preflight with placeholder image + bwrap fallback checked
    fireEvent.change(screen.getByLabelText('Docker image digest for preflight'), {
      target: { value: '<repo>/<image>@sha256:<digest>' },
    });
    fireEvent.click(screen.getByText(/Opt-in Bubblewrap probe/i));
    fireEvent.click(screen.getByTestId('run-sandbox-preflight-btn'));

    await waitFor(() => {
      expect(screen.getByTestId('admin-miner-preflight-console')).toHaveTextContent(
        'image_ref_placeholder_detected'
      );
    });
    expect(screen.getByTestId('admin-miner-preflight-console')).toHaveTextContent(
      'bubblewrap_namespace'
    );

    // Trigger hash verification and confirm MISMATCH surfaces honestly as BLOCKED
    fireEvent.click(screen.getByTestId('verify-all-evidence-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('admin-miner-preflight-console')).toHaveTextContent('MISMATCH');
    });
  });
});
