import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { IntegrityMatchBadge } from '../components/EvidenceTierBadge';
import {
  EvidenceViewerPanel,
  WorkbenchEvidenceIntegrityCard,
} from '../components/EvidenceViewerPanel';
import { AdminMinerPreflightConsole } from '../components/MinerV8StatusCard';

const mockFetch = vi.fn();

beforeEach(() => {
  mockFetch.mockReset();
  vi.stubGlobal('fetch', mockFetch);
  if (!URL.createObjectURL) {
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn(() => 'blob:mock-audit'),
    });
  }
  if (!URL.revokeObjectURL) {
    Object.defineProperty(URL, 'revokeObjectURL', {
      configurable: true,
      value: vi.fn(),
    });
  }
});

describe('Read-Only Evidence Viewer & Signed Audit Export', () => {
  it('renders distinct strict SHA-256 MATCH, MISMATCH, MISSING, and UNVERIFIED badges', () => {
    render(
      <div>
        <IntegrityMatchBadge status="MATCH" />
        <IntegrityMatchBadge status="MISMATCH" />
        <IntegrityMatchBadge status="MISSING" />
        <IntegrityMatchBadge status="UNVERIFIED" />
      </div>
    );
    expect(screen.getByTestId('integrity-badge-match')).toHaveTextContent('MATCH');
    expect(screen.getByTestId('integrity-badge-mismatch')).toHaveTextContent('MISMATCH');
    expect(screen.getByTestId('integrity-badge-missing')).toHaveTextContent('MISSING');
    expect(screen.getByTestId('integrity-badge-unverified')).toHaveTextContent('UNVERIFIED');
  });

  it('previews evidence as safe plain text, runs read-only metadata sync, and exports signed audit JSON', async () => {
    mockFetch
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            read_only: true,
            checked_at: '2026-12-26T06:00:00Z',
            records: [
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
                integrity_status: 'MATCH',
                tier: 'UNVERIFIED',
                checked_at: '2026-12-26T06:00:00Z',
              },
            ],
            integrity_summary: { match: 1, mismatch: 0, missing: 0, unverified: 0 },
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
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            read_only: true,
            record: {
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
              integrity_status: 'MATCH',
              tier: 'UNVERIFIED',
              checked_at: '2026-12-26T06:00:00Z',
              line_count: 2,
              truncated: false,
              preview_bytes: 42,
              content: 'Baseline note <script>alert(1)</script>',
              environment: {
                node_version: 'v22.24.0',
                platform: 'linux',
                sandbox_isolation: 'docker_required_no_host_fallback',
              },
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            read_only: true,
            checked_at: '2026-12-26T06:01:00Z',
            connectors: {
              github: {
                repo: 'maewhyxng2-prog/zyrquen-platform',
                configured: false,
                mode: 'read_only_metadata_only',
                push_allowed: false,
                status: 'BLOCKED',
                reason: 'no_git_metadata_or_token',
                remote_checked: false,
                checked_at: '2026-12-26T06:01:00Z',
              },
              google_drive: {
                configured: false,
                mode: 'read_only_metadata_only',
                write_allowed: false,
                status: 'BLOCKED',
                reason: 'missing_google_drive_access_token',
                folder_id_present: false,
                checked_at: '2026-12-26T06:01:00Z',
              },
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            schema: 'zyrquen.audit_bundle.v1',
            read_only: true,
            exported_at: '2026-12-26T06:02:00Z',
            exported_by: { user_id: 'u-1', role: 'admin' },
            policy: {
              docker_required_for_mining: true,
              unsandboxed_host_fallback_allowed: false,
              training_allowed: false,
              push_allowed: false,
              approval_gate_mutated: false,
            },
            environment: {
              node_version: 'v22.24.0',
              platform: 'linux',
              sandbox_status: 'BLOCKED',
              sandbox_reason: 'docker_cli_not_found',
              isolation_tier: null,
              unsandboxed_host_fallback_allowed: false,
            },
            evidence_tiers: {
              docker_verified: 0,
              host_executed: 1,
              unverified: 2,
              blocked: 1,
              note: 'strict',
            },
            integrity_summary: { match: 1, mismatch: 0, missing: 0, unverified: 0 },
            records: [],
            connectors_snapshot: {
              github: {
                repo: 'maewhyxng2-prog/zyrquen-platform',
                configured: false,
                mode: 'read_only_metadata_only',
                push_allowed: false,
                status: 'BLOCKED',
                reason: 'no_git_metadata_or_token',
                remote_checked: false,
                checked_at: '2026-12-26T06:02:00Z',
              },
              google_drive: {
                configured: false,
                mode: 'read_only_metadata_only',
                write_allowed: false,
                status: 'BLOCKED',
                reason: 'missing_google_drive_access_token',
                folder_id_present: false,
                checked_at: '2026-12-26T06:02:00Z',
              },
            },
            manifest_sha256: '1111111111111111111111111111111111111111111111111111111111111111',
            signature: {
              algorithm: 'HMAC-SHA256',
              value: '2222222222222222222222222222222222222222222222222222222222222222',
              key_scope: 'server_ephemeral_memory',
              verifiable_externally: false,
              note: 'Signed with ephemeral in-memory server key for this session.',
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      );

    render(<EvidenceViewerPanel token="tok" />);

    await waitFor(() => {
      expect(screen.getByTestId('preview-evidence-evidence_update_20261224.md')).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId('preview-evidence-evidence_update_20261224.md'));
    await waitFor(() => {
      expect(screen.getByTestId('evidence-preview-content')).toHaveTextContent(
        'Baseline note <script>alert(1)</script>'
      );
    });
    expect(screen.getByTestId('evidence-preview-content').querySelector('script')).toBeNull();

    fireEvent.click(screen.getByTestId('evidence-sync-connectors-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('connector-metadata-sync-result')).toHaveTextContent(
        'missing_google_drive_access_token'
      );
    });

    fireEvent.click(screen.getByTestId('export-signed-audit-btn'));
    await waitFor(() => {
      expect(screen.getByTestId('signed-audit-summary')).toHaveTextContent('HMAC-SHA256');
    });
  });

  it('renders compact workbench card and navigates to evidence viewer', async () => {
    mockFetch.mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          ok: true,
          read_only: true,
          checked_at: '2026-12-26T06:00:00Z',
          records: [],
          integrity_summary: { match: 2, mismatch: 1, missing: 0, unverified: 0 },
          evidence_tiers: {
            docker_verified: 0,
            host_executed: 1,
            unverified: 2,
            blocked: 2,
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
      <WorkbenchEvidenceIntegrityCard
        token="tok"
        contextLabel="Datasets"
        onNavigate={onNavigate}
      />
    );

    await waitFor(() => {
      expect(screen.getByTestId('workbench-evidence-card-datasets')).toHaveTextContent('MATCH');
    });
    fireEvent.click(screen.getByRole('button', { name: /Open Viewer/i }));
    expect(onNavigate).toHaveBeenCalledWith('evidence');
  });

  it('sends valid non-double-stringified JSON body in Admin preflight request', async () => {
    mockFetch
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            sandbox: { ok: false, status: 'BLOCKED', reason: 'docker_cli_not_found' },
            evidence_records: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            ok: true,
            read_only: true,
            miner_started: false,
            preflight_exit_code: 2,
            checked_at: '2026-12-26T06:05:00Z',
            sandbox: { ok: false, status: 'BLOCKED', reason: 'docker_cli_not_found' },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        )
      );

    render(<AdminMinerPreflightConsole token="admin-tok" />);
    await waitFor(() => {
      expect(screen.getByTestId('run-sandbox-preflight-btn')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Docker image digest for preflight'), {
      target: { value: 'ghcr.io/example/miner@sha256:abc' },
    });
    fireEvent.click(screen.getByTestId('run-sandbox-preflight-btn'));

    await waitFor(() => {
      expect(mockFetch).toHaveBeenCalledTimes(2);
    });
    const [, reqInit] = mockFetch.mock.calls[1] as [string, RequestInit];
    const parsedBody = JSON.parse(String(reqInit.body));
    expect(typeof parsedBody).toBe('object');
    expect(parsedBody.image).toBe('ghcr.io/example/miner@sha256:abc');
  });
});
