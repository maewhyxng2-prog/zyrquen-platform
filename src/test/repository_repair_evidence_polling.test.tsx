import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { RepositoryRepairView } from '../components/RepositoryRepairViews';
import { apiRequest } from '../lib/api';

vi.mock('../lib/api', () => ({
  apiRequest: vi.fn(),
  ApiError: class ApiError extends Error {},
}));

const apiRequestMock = vi.mocked(apiRequest);

describe('RepositoryRepairView live evidence polling', () => {
  beforeEach(() => {
    apiRequestMock.mockReset();
    apiRequestMock.mockImplementation(async (path: string) => {
      if (path === '/api/intelligence-workflow/overview') return { ok: true, runs: [], latest_run: null };
      if (path === '/api/developer/overview') return { datasets: [{ id: 'dataset-live-1', name: 'Live dataset', manifest_hash: 'abc', total_records: 10, train_count: 8, val_count: 1, test_count: 1, leakage_detected: 0, status: 'READY', created_at: '2026-12-25T00:00:00Z' }] };
      if (path === '/api/developer/tools') return { ok: true, tools: [] };\n      if (path === '/api/developer/datasets/dataset-live-1/verify') return { ok: true, dataset_id: 'dataset-live-1', verified: true, disk_verified: true, content_sha256: 'a'.repeat(64), manifest_sha256: 'b'.repeat(64) };
      return {};
    });
  });

  it('offers interval polling and refreshes only live read endpoints while enabled', async () => {
    const intervalSpy = vi.spyOn(window, 'setInterval');
    const onNavigate = vi.fn();
    render(
      <RepositoryRepairView
        screen="evidence"
        nativeReady={true}
        token="session-token"
        userRole="user"
        onNavigate={onNavigate}
      />
    );

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(4));
    expect(apiRequestMock).toHaveBeenCalledWith('/api/intelligence-workflow/overview', { token: 'session-token' });
    expect(apiRequestMock).toHaveBeenCalledWith('/api/developer/overview', { token: 'session-token' });
    expect(apiRequestMock).toHaveBeenCalledWith('/api/developer/tools', { token: 'session-token' });\n    expect(apiRequestMock).toHaveBeenCalledWith('/api/developer/datasets/dataset-live-1/verify', { token: 'session-token' });

    fireEvent.change(screen.getByRole('combobox', { name: 'Evidence refresh interval' }), {
      target: { value: '15000' },
    });
    const timerCall = intervalSpy.mock.calls.find((call) => call[1] === 15000);
    expect(timerCall).toBeDefined();

    await act(async () => {
      (timerCall?.[0] as () => void)();
    });
    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(8));
    expect(screen.getByText(/อัปเดตล่าสุด:/)).toBeInTheDocument();

    fireEvent.change(screen.getByRole('combobox', { name: 'Evidence refresh interval' }), {
      target: { value: '0' },
    });
    expect(screen.getByRole('combobox', { name: 'Evidence refresh interval' })).toHaveValue('0');
    intervalSpy.mockRestore();
  });

  it('does not start a timer when auto refresh is off', async () => {
    const intervalSpy = vi.spyOn(window, 'setInterval');
    render(
      <RepositoryRepairView
        screen="evidence"
        nativeReady={true}
        token="session-token"
        userRole="user"
        onNavigate={vi.fn()}
      />
    );
    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(3));
    expect(intervalSpy).not.toHaveBeenCalled();
    intervalSpy.mockRestore();
  });
});
