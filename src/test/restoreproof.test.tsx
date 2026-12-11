import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RestoreProofControlCenter } from '../components/RestoreProofControlCenter';
import { RestoreProofPanel } from '../components/RestoreProofPanel';
import type { RestoreProofUiPayload, RpControlOverview, User } from '../types';

const EMPTY_PAYLOAD: RestoreProofUiPayload = {
  schema_version: '1.0.0',
  product: 'RealityCheck — RestoreProof',
  source_mode: 'live_verification',
  is_demo: false,
  generated_at: '2026-11-26T06:00:00+00:00',
  summary: {
    total_runs: 0,
    runs_today: 0,
    passed_runs: 0,
    failed_runs: 0,
    pass_rate_pct: null,
    avg_duration_sec: null,
    avg_duration_label: null,
  },
  latest_run: null,
  steps: [],
  technical_details: null,
  history: [],
  reliability: {
    score_pct: null,
    score_label: null,
    computation_rule: 'no_verified_runs_yet',
    checks: [],
    verdict_text: 'ยังไม่มีหลักฐานการตรวจสอบจริง ไม่สามารถยืนยันความพร้อมใช้งานได้',
  },
};

const FAILED_SCENARIO_PAYLOAD: RestoreProofUiPayload = {
  schema_version: '1.0.0',
  product: 'RealityCheck — RestoreProof',
  source_mode: 'live_verification',
  is_demo: false,
  generated_at: '2026-11-26T06:10:00+00:00',
  summary: {
    total_runs: 1,
    runs_today: 1,
    passed_runs: 0,
    failed_runs: 1,
    pass_rate_pct: 0,
    avg_duration_sec: 0.04,
    avg_duration_label: '40 ms',
  },
  latest_run: {
    run_id: 'run_202611260610',
    status: 'failed',
    status_label: 'ไม่ผ่านการตรวจสอบ',
    headline: 'พบความคลาดเคลื่อนหรือการกู้คืนไม่สำเร็จตามหลักฐานจริง',
    checked_at: '2026-11-26T06:10:00+00:00',
    source_name: 'Tampered/Missing Manifest Probe (Failure Case 2)',
    data_size_bytes: 512,
    data_size_label: '512 B',
    duration_sec: 0.04,
    duration_label: '40 ms',
    discrepancies: [
      "Missing files after restore: ['app.sqlite']",
      "Hash mismatches after restore: ['config.json']",
    ],
  },
  steps: [
    {
      step_key: 'integrity_check',
      title: 'ตรวจสอบข้อมูล Backup (Integrity Check)',
      status: 'failed',
      duration_sec: 0.01,
      duration_label: '10 ms',
      detail: "พบไฟล์ที่ checksum ไม่ตรง: ['config.json']",
    },
    {
      step_key: 'isolated_restore',
      title: 'ทดลอง Restore ในระบบแยก',
      status: 'passed',
      duration_sec: 0.02,
      duration_label: '20 ms',
      detail: 'ทดลองแตกไฟล์และกู้คืนในพื้นที่แยกสำเร็จ',
    },
    {
      step_key: 'data_completeness',
      title: 'ตรวจสอบความครบถ้วนของข้อมูล',
      status: 'failed',
      duration_sec: 0.01,
      duration_label: '10 ms',
      detail: 'ข้อมูลหลังกู้คืนไม่ครบหรือไม่ตรงตาม manifest',
    },
    {
      step_key: 'service_health',
      title: 'ตรวจสอบการทำงานของบริการ',
      status: 'passed',
      duration_sec: 0.0,
      duration_label: '0 ms',
      detail: 'ผ่านการกู้คืน (ไม่ได้ระบุคำสั่ง health-cmd แยก)',
    },
  ],
  technical_details: {
    backup_type: 'SQLite + Config (.zip)',
    file_size_label: '512 B',
    checksum_sha256: 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',
    checksum_short: 'e3b0c44298....b855',
    restore_time_label: '20 ms',
    data_integrity_pct: 33.33,
    data_integrity_label: '33.33%',
    service_status: 'OK',
  },
  history: [
    { date: '2026-11-26', label: '26/11', passed_count: 0, failed_count: 1, pass_rate_pct: 0 },
  ],
  reliability: {
    score_pct: 0,
    score_label: '0%',
    computation_rule: 'min(historical_pass_rate_pct, latest_verified_subchecks_pct)',
    checks: [
      { key: 'restore_verified', label: 'Restore สำเร็จ', passed: true },
      { key: 'data_complete', label: 'ข้อมูลครบถ้วน', passed: false },
      { key: 'service_healthy', label: 'บริการทำงานปกติ', passed: true },
    ],
    verdict_text: 'ไม่ผ่านการตรวจสอบจริง — ห้ามถือว่า Backup พร้อมใช้งานจนกว่าจะแก้ไขข้อขัดแย้ง',
  },
};

describe('RestoreProofPanel UI Fail-Closed & Interaction', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('starts strictly fail-closed when no runs exist and never fabricates PASS or 100%', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, ui_payload: EMPTY_PAYLOAD }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    );

    render(<RestoreProofPanel token="test-token" />);

    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
        'UNVERIFIED / NO DATA'
      );
    });
    expect(screen.getByTestId('restoreproof-reliability-score')).toHaveTextContent('—');
    expect(screen.queryByTestId('restoreproof-demo-banner')).not.toBeInTheDocument();
    expect(screen.getByText(/ยังไม่มีผลการตรวจสอบ Backup จริง/i)).toBeInTheDocument();
  });

  it('toggles Demo Fixture with explicit warning banner and returns cleanly to live fail-closed state', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, ui_payload: EMPTY_PAYLOAD }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    );

    render(<RestoreProofPanel token="test-token" />);
    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
        'UNVERIFIED / NO DATA'
      );
    });

    fireEvent.click(screen.getByRole('button', { name: /ดูตัวอย่าง \(Demo Fixture\)/i }));
    expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent('DEMO FIXTURE');
    expect(screen.getByTestId('restoreproof-demo-banner')).toBeInTheDocument();
    expect(screen.getByTestId('restoreproof-reliability-score')).toHaveTextContent('83.33%');

    fireEvent.click(screen.getByRole('button', { name: /ปิดโหมดตัวอย่าง/i }));
    expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
      'UNVERIFIED / NO DATA'
    );
    expect(screen.queryByTestId('restoreproof-demo-banner')).not.toBeInTheDocument();
  });

  it('executes failure scenario and renders live discrepancies accurately', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/restoreproof/status')) {
        return new Response(JSON.stringify({ ok: true, ui_payload: EMPTY_PAYLOAD }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/restoreproof/verify-scenario')) {
        return new Response(
          JSON.stringify({
            ok: true,
            reports: [{ overall_passed: false }],
            ui_payload: FAILED_SCENARIO_PAYLOAD,
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response('{}', { status: 404 });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<RestoreProofPanel token="test-token" />);
    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
        'UNVERIFIED / NO DATA'
      );
    });

    fireEvent.click(screen.getByRole('button', { name: /Case 2: ไฟล์หาย/i }));

    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent('LIVE VERIFICATION');
    });
    expect(screen.getByTestId('restoreproof-reliability-score')).toHaveTextContent('0%');
    const discBox = screen.getByTestId('restoreproof-discrepancies');
    expect(discBox).toHaveTextContent('app.sqlite');
    expect(discBox).toHaveTextContent('config.json');
  });

  it('rejects malformed uploaded JSON file without crashing', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(JSON.stringify({ ok: true, ui_payload: EMPTY_PAYLOAD }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    );

    render(<RestoreProofPanel token="test-token" />);
    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
        'UNVERIFIED / NO DATA'
      );
    });

    const input = screen.getByLabelText(/อัปโหลดไฟล์ restoreproof_ui_payload\.json/i);
    const badFile = new File(['{invalid_json'], 'bad.json', { type: 'application/json' });
    fireEvent.change(input, { target: { files: [badFile] } });

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/ไม่สามารถอ่านไฟล์/i);
    });
  });

  it('shows toast alert on verification failure, toggles sound mute, and enables JSON/PDF export', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/restoreproof/status')) {
        return new Response(JSON.stringify({ ok: true, ui_payload: EMPTY_PAYLOAD }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      if (url.includes('/api/restoreproof/verify-scenario')) {
        return new Response(
          JSON.stringify({
            ok: true,
            reports: [{ overall_passed: false }],
            ui_payload: FAILED_SCENARIO_PAYLOAD,
          }),
          { status: 201, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response('{}', { status: 404 });
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<RestoreProofPanel token="test-token" />);
    await waitFor(() => {
      expect(screen.getByTestId('restoreproof-mode-badge')).toHaveTextContent(
        'UNVERIFIED / NO DATA'
      );
    });

    const jsonBtn = screen.getByRole('button', { name: /Export JSON/i });
    const pdfBtn = screen.getByRole('button', { name: /Export PDF/i });
    expect(jsonBtn).toBeDisabled();
    expect(pdfBtn).toBeDisabled();

    const soundBtn = screen.getByRole('button', { name: /ปิดเสียงแจ้งเตือน|เปิดเสียงแจ้งเตือน/i });
    const initialPressed = soundBtn.getAttribute('aria-pressed');
    fireEvent.click(soundBtn);
    expect(soundBtn.getAttribute('aria-pressed')).not.toBe(initialPressed);

    fireEvent.click(screen.getByRole('button', { name: /Case 2: ไฟล์หาย/i }));

    await waitFor(() => {
      expect(screen.getByTestId('verification-toast')).toHaveTextContent(
        /ตรวจพบปัญหาการกู้คืน Backup/i
      );
    });

    expect(jsonBtn).toBeEnabled();
    expect(pdfBtn).toBeEnabled();
    fireEvent.click(jsonBtn);
    expect(screen.getByText(/ส่งออกรายงาน JSON/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /ปิดการแจ้งเตือน/i }));
    expect(screen.queryByTestId('verification-toast')).not.toBeInTheDocument();
  });

  it('filters Verification Run History in real time by keyword and status and emits toast on verify', async () => {
    const mockUser: User = {
      id: 'u1',
      email: 'admin@zyrquen.local',
      display_name: 'Admin',
      role: 'admin',
      created_at: '2026-12-11T00:00:00Z',
    };
    const mockOverview: RpControlOverview = {
      ok: true,
      monitor: {
        service: 'restoreproof-v1',
        version: '1.0.0',
        checked_at: '2026-12-11T10:00:00Z',
        host: {
          platform: 'linux',
          cpu_count: 4,
          load_avg: [0.1, 0.1, 0.1],
          ram: { total_mb: 8192, available_mb: 4096, used_pct: 50 },
          disk: { total_gb: 100, free_gb: 50, used_pct: 50 },
        },
        binaries: { sqlite3: { available: true } },
        isolated_pg_ready: false,
        isolated_sqlite_ready: true,
        run_counts: {
          total: 2,
          running: 0,
          queued: 0,
          passed: 1,
          failed: 1,
          blocked: 0,
          cancelled: 0,
        },
        workers: [],
        alerts: [],
      },
      backups: [
        {
          id: 'bkp_1',
          name: 'SQLite Ledger Backup',
          backup_format: 'sqlite_dump',
          uri: '/tmp/bkp_1.sqlite',
          size_bytes: 1024,
          sha256: 'abc123',
          baseline_sha256: 'abc123',
          file_count: 1,
          manifest_hashes: {},
          created_at: '2026-12-11T09:00:00Z',
          last_checked_at: '2026-12-11T09:05:00Z',
          last_check_status: 'PASS',
          last_discrepancies: [],
          notes: '',
        },
      ],
      targets: [
        {
          id: 'tgt_1',
          name: 'SQLite Sandbox',
          engine: 'sqlite',
          isolation_mode: 'sqlite_sandbox',
          target_dbname: 'rp_verify_sandbox',
          host: '127.0.0.1',
          port: 0,
          user: 'sandbox',
          drop_after_verify: true,
          created_at: '2026-12-11T09:00:00Z',
        },
      ],
      workers: [],
      policies: {
        require_sha256_match: true,
        auto_cleanup_ephemeral: true,
        reserved_db_blocklist: ['postgres'],
        default_timeout_sec: 120,
        default_max_retries: 2,
        alert_on_fail: true,
        alert_on_blocked: true,
        require_approval_for_assistant_mutations: true,
      },
      runs: [
        {
          run_id: 'run_pass_001',
          source_name: 'Ledger Primary Snapshot',
          backup_format: 'sqlite_dump',
          backup_uri: '/tmp/ledger.sqlite',
          target_dbname: 'rp_verify_sandbox',
          min_total_rows: 1,
          required_tables: ['accounts'],
          expected_sha256: 'abc123def456',
          status: 'PASS',
          started_at: '2026-12-11T09:50:00Z',
          isolation_mode: 'sqlite_sandbox',
          drop_after_verify: true,
          finished_at: '2026-12-11T09:50:02Z',
          duration_sec: 2,
          steps: [],
          discrepancies: [],
          report: null,
          priority: 'normal',
          worker_id: 'worker-alpha',
          operator: 'ops-alice',
          attempt: 1,
          max_retries: 2,
          parent_run_id: null,
          timeout_sec: 120,
          logs_tail: [],
          backup_source_id: 'bkp_1',
          target_id: 'tgt_1',
        },
        {
          run_id: 'run_fail_002',
          source_name: 'Corrupt Billing Archive',
          backup_format: 'tar_gz',
          backup_uri: '/tmp/billing.tar.gz',
          target_dbname: 'rp_billing_test',
          min_total_rows: 10,
          required_tables: ['invoices'],
          expected_sha256: 'fff999',
          status: 'FAIL',
          started_at: '2026-12-11T09:55:00Z',
          isolation_mode: 'archive_sandbox',
          drop_after_verify: true,
          finished_at: '2026-12-11T09:55:01Z',
          duration_sec: 1,
          steps: [],
          discrepancies: ['SHA-256 mismatch on invoices.db'],
          report: null,
          priority: 'high',
          worker_id: 'worker-beta',
          operator: 'ops-bob',
          attempt: 1,
          max_retries: 2,
          parent_run_id: null,
          timeout_sec: 120,
          logs_tail: [],
          backup_source_id: 'bkp_1',
          target_id: 'tgt_1',
        },
      ],
      audit: [],
      assistant_history: [],
    };

    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = typeof input === 'string' ? input : input.toString();
        if (url.includes('/api/restoreproof/control/overview')) {
          return new Response(JSON.stringify(mockOverview), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          });
        }
        if (url.includes('/api/restoreproof/control/verifications')) {
          return new Response(
            JSON.stringify({ ok: true, run: mockOverview.runs[0] }),
            { status: 201, headers: { 'Content-Type': 'application/json' } }
          );
        }
        return new Response('{}', { status: 404 });
      })
    );

    render(<RestoreProofControlCenter token="test-token" user={mockUser} initialTab="jobs" />);

    await waitFor(() => {
      expect(screen.getByText('Ledger Primary Snapshot')).toBeInTheDocument();
      expect(screen.getByText('Corrupt Billing Archive')).toBeInTheDocument();
    });

    const jobSearchInput = screen.getByLabelText(/ค้นหาประวัติ Verification Run/i);
    fireEvent.change(jobSearchInput, { target: { value: 'billing' } });
    expect(screen.queryByText('Ledger Primary Snapshot')).not.toBeInTheDocument();
    expect(screen.getByText('Corrupt Billing Archive')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /^PASS$/i }));
    expect(screen.getByText(/ไม่พบงานที่ตรงกับตัวกรองสถานะ PASS/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /ล้างคำค้นหา/i }));
    expect(screen.getByText('Ledger Primary Snapshot')).toBeInTheDocument();
    expect(screen.queryByText('Corrupt Billing Archive')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /หน้าหลัก/i }));
    fireEvent.click(screen.getByRole('button', { name: /สั่ง SQLite Restore Verify ทันที/i }));

    await waitFor(() => {
      expect(screen.getByTestId('verification-toast')).toHaveTextContent(
        /SQLite Restore Verification ผ่าน \(PASS\)/i
      );
    });
  });
});

