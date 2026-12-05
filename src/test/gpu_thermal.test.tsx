import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { GpuThermalGuardSection } from '../components/GpuThermalGuardSection';
import {
  GpuThermalProvider,
  GpuThermalToastHost,
  useGpuThermalMonitor,
} from '../components/GpuThermalToastHost';
import {
  clampGpuTempThreshold,
  evaluateGpuThermalAlerts,
  GPU_THERMAL_STORAGE_KEY,
} from '../lib/gpuThermal';

function TrainingHarness() {
  const { setTrainingSourceActive, triggerPreviewToast } = useGpuThermalMonitor();
  return (
    <div>
      <button
        type="button"
        onClick={() => setTrainingSourceActive('unit-test-training', true)}
      >
        เริ่มฝึกทดสอบ
      </button>
      <button
        type="button"
        onClick={() => setTrainingSourceActive('unit-test-training', false)}
      >
        หยุดฝึกทดสอบ
      </button>
      <button type="button" onClick={triggerPreviewToast}>
        Preview
      </button>
    </div>
  );
}

describe('GPU Thermal Monitor & Toast Notification', () => {
  beforeEach(() => {
    window.localStorage.removeItem(GPU_THERMAL_STORAGE_KEY);
    vi.restoreAllMocks();
  });

  it('evaluates GPU temperature threshold only while training is active and enforces cooldown', () => {
    const hotGpu = [
      {
        index: 0,
        name: 'Tesla T4',
        temperature_c: 85,
        utilization_pct: 98,
        memory_used_mb: 10240,
        memory_total_mb: 15360,
        power_watts: 68,
        driver_version: '550.54',
      },
    ];

    const idleResult = evaluateGpuThermalAlerts({
      devices: hotGpu,
      thresholdC: 80,
      enabled: true,
      isTraining: false,
      lastAlertedAtByGpu: {},
      now: 1000,
    });
    expect(idleResult.toastsToEmit).toHaveLength(0);

    const activeResult = evaluateGpuThermalAlerts({
      devices: hotGpu,
      thresholdC: 80,
      enabled: true,
      isTraining: true,
      lastAlertedAtByGpu: {},
      now: 10_000,
    });
    expect(activeResult.toastsToEmit).toHaveLength(1);
    expect(activeResult.toastsToEmit[0]).toMatchObject({
      gpuIndex: 0,
      gpuName: 'Tesla T4',
      temperatureC: 85,
      thresholdC: 80,
    });

    const cooldownBlocked = evaluateGpuThermalAlerts({
      devices: hotGpu,
      thresholdC: 80,
      enabled: true,
      isTraining: true,
      lastAlertedAtByGpu: activeResult.nextLastAlertedAt,
      now: 20_000,
    });
    expect(cooldownBlocked.toastsToEmit).toHaveLength(0);

    const afterCooldown = evaluateGpuThermalAlerts({
      devices: hotGpu,
      thresholdC: 80,
      enabled: true,
      isTraining: true,
      lastAlertedAtByGpu: activeResult.nextLastAlertedAt,
      now: 45_000,
    });
    expect(afterCooldown.toastsToEmit).toHaveLength(1);
    expect(clampGpuTempThreshold(150)).toBe(105);
    expect(clampGpuTempThreshold(10)).toBe(45);
  });

  it('shows a Toast alert on the UI when GPU temperature exceeds threshold during training and allows dismissing it', async () => {
    globalThis.fetch = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === 'string' ? input : input.toString();
      if (url.includes('/api/developer/gpu-thermal')) {
        return new Response(
          JSON.stringify({
            ok: true,
            available: true,
            devices: [
              {
                index: 0,
                name: 'NVIDIA L4',
                temperature_c: 86,
                utilization_pct: 94,
                memory_used_mb: 12000,
                memory_total_mb: 24576,
                power_watts: 65,
                driver_version: '550.54',
              },
            ],
            checked_at: '2026-11-29T13:45:00.000Z',
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } }
        );
      }
      return new Response(JSON.stringify({ error: 'Not found' }), { status: 404 });
    }) as unknown as typeof fetch;

    render(
      <GpuThermalProvider token="test-token">
        <GpuThermalToastHost />
        <GpuThermalGuardSection />
        <TrainingHarness />
      </GpuThermalProvider>
    );

    // 1. Checking while NOT training must NOT emit a thermal toast alert
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /ตรวจอุณหภูมิ GPU/i }));
    });
    expect(await screen.findByText(/GPU 0 · NVIDIA L4/)).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();

    // 2. Activate model training -> 86°C > 80°C must immediately render Toast alert
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'เริ่มฝึกทดสอบ' }));
    });

    const alertToast = await screen.findByRole('alert');
    expect(alertToast).toHaveTextContent('คำเตือน: GPU อุณหภูมิเกินกำหนดขณะฝึกโมเดล');
    expect(alertToast).toHaveTextContent('NVIDIA L4');
    expect(alertToast).toHaveTextContent('86°C');
    expect(alertToast).toHaveTextContent('ขีดจำกัด 80°C');

    // 3. Dismiss button removes the toast
    fireEvent.click(screen.getByRole('button', { name: 'ปิดการแจ้งเตือนอุณหภูมิ GPU' }));
    await waitFor(() => {
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });
  });

  it('renders honest unavailable state when server has no GPU and respects threshold adjustments', async () => {
    globalThis.fetch = vi.fn(async () =>
      new Response(
        JSON.stringify({
          ok: true,
          available: false,
          devices: [],
          reason: 'ไม่พบ GPU NVIDIA หรือคำสั่ง nvidia-smi ในเครื่องเซิร์ฟเวอร์นี้',
          checked_at: '2026-11-29T13:45:00.000Z',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    ) as unknown as typeof fetch;

    render(
      <GpuThermalProvider token="test-token">
        <GpuThermalToastHost />
        <GpuThermalGuardSection />
      </GpuThermalProvider>
    );

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: /ตรวจอุณหภูมิ GPU/i }));
    });

    expect(
      await screen.findByText('ไม่พบ GPU NVIDIA หรือคำสั่ง nvidia-smi ในเครื่องเซิร์ฟเวอร์นี้')
    ).toBeInTheDocument();

    const thresholdInput = screen.getByLabelText('ขีดจำกัดอุณหภูมิ GPU (°C)') as HTMLInputElement;
    fireEvent.change(thresholdInput, { target: { value: '75' } });
    expect(thresholdInput.value).toBe('75');

    fireEvent.click(screen.getByRole('button', { name: /ทดสอบ Toast แจ้งเตือน/i }));
    const previewToast = await screen.findByRole('alert');
    expect(previewToast).toHaveTextContent('79°C');
    expect(previewToast).toHaveTextContent('ขีดจำกัด 75°C');
  });
});
