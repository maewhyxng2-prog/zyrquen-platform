import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { TerminalWorkbench } from '../components/TerminalWorkbench';
import { apiRequest } from '../lib/api';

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
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED', output: { branch: 'feature/test' } });
    render(<TerminalWorkbench token="session-token" />);

    fireEvent.click(screen.getByRole('button', { name: /Run through Tool Center/i }));

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledWith(
      '/api/tool-center/execute',
      expect.objectContaining({
        method: 'POST',
        token: 'session-token',
        body: {
          capabilityId: 'development.git_inspect',
          input: { limit: 8 },
        },
      })
    ));
    expect(await screen.findByText(/"branch": "feature\/test"/)).toBeInTheDocument();
  });

  it('requires a separate confirmation before writing a sandbox file', async () => {
    apiRequestMock.mockResolvedValue({ ok: true, status: 'COMPLETED' });
    render(<TerminalWorkbench token={null} />);
    fireEvent.change(screen.getByLabelText('เลือกคำสั่ง'), { target: { value: 'write' } });
    fireEvent.change(screen.getByLabelText('ชื่อไฟล์ใน Sandbox'), { target: { value: 'notes.txt' } });
    fireEvent.change(screen.getByLabelText('เนื้อหาไฟล์'), { target: { value: 'safe workspace content' } });
    fireEvent.click(screen.getByRole('button', { name: /Run through Tool Center/i }));

    expect(screen.getByText('ยืนยันการเขียนไฟล์ใน Sandbox')).toBeInTheDocument();
    expect(apiRequestMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'ยืนยันเขียนไฟล์' }));

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledWith(
      '/api/tool-center/execute',
      expect.objectContaining({
        body: {
          capabilityId: 'development.workspace_file',
          input: { action: 'write', filename: 'notes.txt', content: 'safe workspace content' },
        },
      })
    ));
  });
});
