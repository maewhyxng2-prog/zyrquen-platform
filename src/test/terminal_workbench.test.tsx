import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TerminalWorkbench } from '../components/TerminalWorkbench';
import { formatCommandReport, getApprovalDecision, isApprovalReply, isCommandIntent } from '../lib/chatCommand';
import { ApiError, apiRequest } from '../lib/api';

vi.mock('../lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('../lib/api')>();
  return { ...actual, apiRequest: vi.fn() };
});

const apiRequestMock = vi.mocked(apiRequest);

describe('TerminalWorkbench', () => {
  beforeEach(() => {
    apiRequestMock.mockReset();
  });

  it('calls the registered read-only Git capability through the authenticated Tool Center API', async () => {
    apiRequestMock.mockResolvedValue({
      ok: true,
      status: 'COMPLETED',
      latency_ms: 14.2,
      output: { branch: 'feature/test', summary: 'Working tree clean' },
    });
    render(<TerminalWorkbench token="session-token" />);

    // Empty state before execution
    expect(screen.getByText('No command has been executed yet.')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));

    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          method: 'POST',
          token: 'session-token',
          body: {
            capabilityId: 'development.git_inspect',
            input: { limit: 8 },
          },
        })
      )
    );

    // Formatted JSON syntax-highlighted view displays tokens and status
    expect(await screen.findByText(/"feature\/test"/)).toBeInTheDocument();
    expect(screen.getAllByText('COMPLETED').length).toBeGreaterThan(0);

    // Raw tab exposes exact JSON string
    fireEvent.click(screen.getByRole('tab', { name: 'Raw' }));
    expect(screen.getByText(/"branch": "feature\/test"/)).toBeInTheDocument();

    // Readable tab shows structured output blocks
    fireEvent.click(screen.getByRole('tab', { name: 'Readable' }));
    expect(screen.getByText('Working tree clean')).toBeInTheDocument();

    // Output search counts real matches
    fireEvent.click(screen.getByRole('button', { name: 'Search output' }));
    fireEvent.change(screen.getByLabelText('Filter output text'), { target: { value: 'clean' } });
    expect(screen.getByText('1 match')).toBeInTheDocument();

    // Collapsible technical details hidden by default, reveals exact endpoint & latency
    fireEvent.click(screen.getByRole('button', { name: /Technical details/i }));
    expect(screen.getByText('POST /api/tool-center/execute')).toBeInTheDocument();
    expect(screen.getByText('14.2 ms')).toBeInTheDocument();
  });

  it('exposes read-only development capabilities through the existing Tool Center API', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { count: 3 } });
    render(<TerminalWorkbench token="session-token" />);

    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'symbol_search' } });
    fireEvent.change(screen.getByLabelText('คำค้นหา'), { target: { value: 'register_development_toolkit' } });
    fireEvent.change(screen.getByLabelText('Repository path'), { target: { value: 'python_core/tool_center' } });
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));

    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          method: 'POST',
          token: 'session-token',
          body: {
            capabilityId: 'development.symbol_search',
            input: {
              query: 'register_development_toolkit',
              target_path: 'python_core/tool_center',
            },
          },
        })
      )
    );
    expect(screen.getByText('development.symbol_search')).toBeInTheDocument();
  });

  it('does not call the API when symbol search has an empty query', () => {
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'symbol_search' } });
    expect(screen.getByRole('button', { name: /Run selected capability/i })).toBeDisabled();
    expect(apiRequestMock).not.toHaveBeenCalled();
  });

  it('sends a parsed JSON task to the read-only contract validator', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { valid: true } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'contract' } });
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.contract_validate',
            input: {
              kind: 'task',
              payload: {
                task_id: 'task-1',
                objective: 'Validate input strictly',
                language: 'python',
                requirements: ['Validate input strictly'],
              },
            },
          },
        })
      )
    );
  });

  it('sends traceback text to read-only error diagnosis', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { exception_type: 'ValueError' } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'diagnosis' } });
    fireEvent.change(screen.getByLabelText('Error / Traceback'), { target: { value: 'ValueError: bad input' } });
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.error_diagnosis',
            input: { stderr: 'ValueError: bad input' },
          },
        })
      )
    );
  });

  it('requires a successful dry-run preview before applying a sandbox code patch', async () => {
    apiRequestMock
      .mockResolvedValueOnce({ ok: true, status: 'COMPLETED', output: { dry_run: true, applied: false, changed_files: ['example.py'], diffs: { 'example.py': '--- before\\n+++ after' }, syntax_verified: true } })
      .mockResolvedValueOnce({ ok: true, status: 'COMPLETED', output: { dry_run: false, applied: true, changed_files: ['example.py'] } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'patch' } });
    fireEvent.change(screen.getByLabelText('Sandbox workspace'), { target: { value: 'safe-demo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview changes (Dry-run)' }));

    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenNthCalledWith(
        1,
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.code_patch_apply',
            input: {
              workspace: 'safe-demo',
              edits: { 'example.py': 'def answer():\n    return 42\n' },
              dry_run: true,
            },
          },
        })
      )
    );
    expect(await screen.findByText('Preview ผ่าน — ยังไม่มีไฟล์ถูกเปลี่ยน')).toBeInTheDocument();
    expect(apiRequestMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: 'ยืนยัน Apply ลง Sandbox' }));
    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenNthCalledWith(
        2,
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.code_patch_apply',
            input: {
              workspace: 'safe-demo',
              edits: { 'example.py': 'def answer():\n    return 42\n' },
              dry_run: false,
            },
          },
        })
      )
    );
  });

  it('does not report Sandbox Apply as successful without backend mutation confirmation', async () => {
    apiRequestMock
      .mockResolvedValueOnce({ ok: true, status: 'COMPLETED', output: { dry_run: true, applied: false, changed_files: ['example.py'], diffs: { 'example.py': '--- before\\n+++ after' }, syntax_verified: true } })
      .mockResolvedValueOnce({ ok: true, status: 'COMPLETED', output: { dry_run: false, applied: false, changed_files: [] } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'patch' } });
    fireEvent.change(screen.getByLabelText('Sandbox workspace'), { target: { value: 'safe-demo' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview changes (Dry-run)' }));
    expect(await screen.findByText('Preview ผ่าน — ยังไม่มีไฟล์ถูกเปลี่ยน')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'ยืนยัน Apply ลง Sandbox' }));
    expect(await screen.findByText(/Backend did not confirm that the requested Sandbox changes were applied/)).toBeInTheDocument();
    expect(screen.getAllByText('APPLY_UNVERIFIED').length).toBeGreaterThan(0);
  });

  it('does not offer Apply when a scaffold response does not confirm dry_run', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { files: ['new_module.py'], created: false } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'scaffold' } });
    fireEvent.click(screen.getByRole('button', { name: 'Preview changes (Dry-run)' }));
    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole('button', { name: 'ยืนยัน Apply ลง Sandbox' })).not.toBeInTheDocument();
  });

  it('requires explicit confirmation before running the real sandbox build', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { verified: true } });
    render(<TerminalWorkbench token="session-token" />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'build' } });
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
    expect(screen.getByText('ยืนยันการรัน Build / Lint / Tests')).toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalledWith('/api/tool-center/execute', expect.anything());
    fireEvent.click(screen.getByRole('button', { name: 'ยืนยันรัน Build' }));
    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.real_build_runner',
            input: { workspace: 'zyrquen-workspace', run_lint: true, run_tests: true, timeout_s: 180 },
          },
        })
      )
    );
  });

  it('requires a separate confirmation before writing a sandbox file', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED' });
    render(<TerminalWorkbench token={null} />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'write' } });
    fireEvent.change(screen.getByLabelText('ชื่อไฟล์ใน Sandbox'), { target: { value: 'notes.txt' } });
    fireEvent.change(screen.getByLabelText('เนื้อหาไฟล์'), { target: { value: 'safe workspace content' } });
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));

    expect(screen.getByText('ยืนยันการเขียนไฟล์ใน Sandbox')).toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'ยืนยันเขียนไฟล์' }));

    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.workspace_file',
            input: { action: 'write', filename: 'notes.txt', content: 'safe workspace content' },
          },
        })
      )
    );
  });

  it('shows honest BLOCKED (403) error state and allows retry', async () => {
    apiRequestMock
      .mockRejectedValueOnce(new ApiError('Permission denied by sandbox policy', 403))
      .mockResolvedValueOnce({ ok: true, status: 'COMPLETED', output: { files: ['app.py'] } });

    render(<TerminalWorkbench token="user-token" />);
    fireEvent.click(screen.getByRole('button', { name: 'Files' }));
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));

    expect(await screen.findByText('Execution blocked by backend policy')).toBeInTheDocument();
    expect(screen.getByText('Permission denied by sandbox policy')).toBeInTheDocument();
    expect(screen.getAllByText('BLOCKED').length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole('button', { name: 'Retry request' }));
    expect(await screen.findByText(/"app\.py"/)).toBeInTheDocument();
  });

  it('displays approval gate warning for PENDING_APPROVAL responses', async () => {
    apiRequestMock.mockResolvedValue({
      ok: true,
      status: 'PENDING_APPROVAL',
      output: { message: 'Held in approval gate' },
    });

    render(<TerminalWorkbench token="user-token" />);
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));

    expect(await screen.findByText('Approval required before execution')).toBeInTheDocument();
    expect(screen.getAllByText('PENDING_APPROVAL').length).toBeGreaterThan(0);
  });

  it('loads persisted server invocation history from /api/tool-center on demand and restores session entries', async () => {
    apiRequestMock.mockImplementation(async (path: string) => {
      if (path === '/api/tool-center/execute') {
        return { ok: true, status: 'COMPLETED', output: { branch: 'main' } };
      }
      if (path === '/api/tool-center') {
        return {
          ok: true,
          invocations: [
            {
              id: 'inv-1',
              capability_id: 'development.code_analysis',
              status: 'COMPLETED',
              created_at: '2026-12-24T01:00:00Z',
              latency_ms: 42.5,
            },
          ],
        };
      }
      return {};
    });

    render(<TerminalWorkbench token="session-token" />);

    // Execute git inspection and verify session history captures it
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
    expect(await screen.findByText(/"main"/)).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'This session (1)' })).toBeInTheDocument();

    // Clear output, then restore from session history without firing another API call
    fireEvent.click(screen.getByRole('button', { name: /Clear output/i }));
    expect(screen.getByText('No command has been executed yet.')).toBeInTheDocument();
    expect(apiRequestMock).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole('button', { name: /Git status/i }));
    expect(await screen.findByText(/"main"/)).toBeInTheDocument();
    expect(apiRequestMock).toHaveBeenCalledTimes(1);

    // Switch to Server log tab to fetch real persisted invocations from GET /api/tool-center
    fireEvent.click(screen.getByRole('tab', { name: 'Server log' }));
    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith('/api/tool-center', { token: 'session-token' })
    );
    expect(await screen.findByText('development.code_analysis')).toBeInTheDocument();
  });

  it('supports Ctrl+Enter execution shortcut in sandbox inputs and validates missing filename', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { content: 'hello' } });
    render(<TerminalWorkbench token="session-token" />);

    fireEvent.click(screen.getByRole('button', { name: 'Read' }));
    fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
    expect(await screen.findByText('กรุณาระบุชื่อไฟล์ก่อนดำเนินการ')).toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalled();

    const filenameInput = screen.getByLabelText('ชื่อไฟล์ใน Sandbox');
    fireEvent.change(filenameInput, { target: { value: 'hello.txt' } });
    fireEvent.keyDown(filenameInput, { key: 'Enter', ctrlKey: true });

    await waitFor(() =>
      expect(apiRequestMock).toHaveBeenCalledWith(
        '/api/tool-center/execute',
        expect.objectContaining({
          body: {
            capabilityId: 'development.workspace_file',
            input: { action: 'read', filename: 'hello.txt' },
          },
        })
      )
    );
  });

  it('displays N/A when performance.memory and server RAM are unavailable and measures real performance.now() duration for success and failure', async () => {
    const origMemory = Object.getOwnPropertyDescriptor(performance, 'memory');
    let now = 1000;
    const perfSpy = vi.spyOn(performance, 'now').mockImplementation(() => now);
    try {
      Object.defineProperty(performance, 'memory', { configurable: true, value: undefined });
      // Short command: 42.4 ms
      apiRequestMock.mockImplementationOnce(async () => {
        now = 1042.4;
        return { ok: true, status: 'COMPLETED', output: { ok: true } };
      });

      render(<TerminalWorkbench token="session-token" />);

      expect(screen.getByTestId('metric-browser-heap')).toHaveTextContent('N/A');
      expect(screen.getByTestId('metric-server-ram')).toHaveTextContent('N/A');
      expect(screen.getByTestId('metric-command-duration')).toHaveTextContent('N/A');

      // Responsive metrics bar container exists at 360px/390px
      const metricsBar = screen.getByLabelText('Terminal real-time metrics');
      expect(metricsBar.className).toContain('min-[340px]:grid-cols-2');

      fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
      await waitFor(() => expect(screen.getByTestId('metric-command-duration')).toHaveTextContent('42 ms'));
      expect(screen.getByText('Last run completed')).toBeInTheDocument();

      // Failed long command: 1.54 s
      now = 2000;
      apiRequestMock.mockImplementationOnce(async () => {
        now = 3540;
        throw new ApiError('Backend unavailable', 503);
      });
      fireEvent.click(screen.getByRole('button', { name: /Run selected capability/i }));
      await waitFor(() => expect(screen.getByTestId('metric-command-duration')).toHaveTextContent('1.54 s'));
      expect(screen.getByText('Last run failed')).toBeInTheDocument();
    } finally {
      perfSpy.mockRestore();
      if (origMemory) {
        Object.defineProperty(performance, 'memory', origMemory);
      } else {
        delete (performance as unknown as { memory?: unknown }).memory;
      }
    }
  });

  it('labels browser JS heap separately from Server host RAM loaded via /api/tool-center', async () => {
    const origMemory = Object.getOwnPropertyDescriptor(performance, 'memory');
    try {
      Object.defineProperty(performance, 'memory', {
        configurable: true,
        value: {
          usedJSHeapSize: 48 * 1024 * 1024,
          jsHeapSizeLimit: 256 * 1024 * 1024,
        },
      });
      apiRequestMock.mockResolvedValue({
        ok: true,
        invocations: [],
        resource_snapshot: {
          system: {
            mem_total_mb: 4096,
            mem_available_mb: 2596,
          },
        },
      });

      render(<TerminalWorkbench token="session-token" />);

      expect(screen.getByTestId('metric-browser-heap')).toHaveTextContent('48.0 / 256 MB');
      expect(screen.getByText('performance.memory (not server)')).toBeInTheDocument();
      expect(screen.getByTestId('metric-server-ram')).toHaveTextContent('N/A');

      fireEvent.click(screen.getByRole('button', { name: 'Refresh server memory metric' }));
      await waitFor(() => expect(screen.getByTestId('metric-server-ram')).toHaveTextContent('1500 / 4096 MB'));
      expect(screen.getByText('GET /api/tool-center (not browser)')).toBeInTheDocument();
    } finally {
      if (origMemory) {
        Object.defineProperty(performance, 'memory', origMemory);
      } else {
        delete (performance as unknown as { memory?: unknown }).memory;
      }
    }
  });
});


describe('Chat command routing and approval language', () => {
  it.each(['ตรวจสอบโค้ด', 'เช็กสถานะโปรเจกต์', 'แก้บั๊กในไฟล์', 'รันทดสอบ', 'build', 'lint', 'typecheck'])(
    'routes engineering intent through Tool Center: %s',
    (message) => expect(isCommandIntent(message)).toBe(true),
  );

  it.each(['สวัสดี', 'ช่วยอธิบายแนวคิดนี้', 'ขอบคุณครับ'])(
    'keeps ordinary conversation out of engineering command routing: %s',
    (message) => expect(isCommandIntent(message)).toBe(false),
  );

  it.each([
    ['อนุมัติ', 'approve'],
    ['อนุมัติ!', 'approve'],
    ['approve', 'approve'],
    ['ยืนยัน', 'approve'],
    ['ปฏิเสธ', 'reject'],
    ['reject', 'reject'],
    ['deny', 'reject'],
  ] as const)('recognizes explicit approval reply %s', (message, expected) => {
    expect(getApprovalDecision(message)).toBe(expected);
    expect(isApprovalReply(message)).toBe(true);
  });

  it.each(['อนุมัติทั้งหมด', 'ไม่ต้องอนุมัติ', 'ช่วยอนุมัติคำขอ'])(
    'does not treat embedded approval wording as a decision: %s',
    (message) => {
      expect(getApprovalDecision(message)).toBeNull();
      expect(isApprovalReply(message)).toBe(false);
    },
  );

  it('reports executed steps separately from pending approvals', () => {
    const report = formatCommandReport({
      ok: true,
      status: 'COMPLETED',
      plan: { pending_approval: [{ capability_id: 'development.code_patch_apply', invocation_id: 'inv-1' }] },
      execution: { steps: [{ capability_id: 'development.symbol_search', status: 'COMPLETED' }] },
    }, true);
    expect(report).toContain('development.symbol_search: COMPLETED');
    expect(report).toContain('development.code_patch_apply (Invocation: inv-1)');
    expect(report).toContain('Admin สามารถพิมพ์');
  });
});
