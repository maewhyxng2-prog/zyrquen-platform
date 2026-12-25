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
      if (path === '/api/developer/overview') return { datasets: [] };
      if (path === '/api/developer/tools') return { ok: true, tools: [] };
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

    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(3));
    expect(apiRequestMock).toHaveBeenCalledWith('/api/intelligence-workflow/overview', { token: 'session-token' });
    expect(apiRequestMock).toHaveBeenCalledWith('/api/developer/overview', { token: 'session-token' });
    expect(apiRequestMock).toHaveBeenCalledWith('/api/developer/tools', { token: 'session-token' });

    fireEvent.change(screen.getByRole('combobox', { name: 'Evidence refresh interval' }), {
      target: { value: '15000' },
    });
    const timerCall = intervalSpy.mock.calls.find((call) => call[1] === 15000);
    expect(timerCall).toBeDefined();

    await act(async () => {
      (timerCall?.[0] as () => void)();
    });
    await waitFor(() => expect(apiRequestMock).toHaveBeenCalledTimes(6));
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
