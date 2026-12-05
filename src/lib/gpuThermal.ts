import type { GpuThermalDevice, GpuThermalSettings, GpuThermalToastItem } from '../types';

export const GPU_THERMAL_STORAGE_KEY = 'zyrquen_gpu_thermal_settings_v1';
export const DEFAULT_GPU_TEMP_THRESHOLD_C = 80;
export const MIN_GPU_TEMP_THRESHOLD_C = 45;
export const MAX_GPU_TEMP_THRESHOLD_C = 105;
export const DEFAULT_GPU_POLL_INTERVAL_MS = 5000;
export const GPU_THERMAL_COOLDOWN_MS = 30_000;

export function clampGpuTempThreshold(value: number): number {
  if (!Number.isFinite(value)) return DEFAULT_GPU_TEMP_THRESHOLD_C;
  return Math.min(MAX_GPU_TEMP_THRESHOLD_C, Math.max(MIN_GPU_TEMP_THRESHOLD_C, Math.round(value)));
}

export function loadGpuThermalSettings(): GpuThermalSettings {
  const defaults: GpuThermalSettings = {
    enabled: true,
    thresholdC: DEFAULT_GPU_TEMP_THRESHOLD_C,
    pollIntervalMs: DEFAULT_GPU_POLL_INTERVAL_MS,
  };
  if (typeof window === 'undefined' || !window.localStorage) {
    return defaults;
  }
  try {
    const raw = window.localStorage.getItem(GPU_THERMAL_STORAGE_KEY);
    if (!raw) return defaults;
    const parsed = JSON.parse(raw) as Partial<GpuThermalSettings>;
    return {
      enabled: typeof parsed.enabled === 'boolean' ? parsed.enabled : defaults.enabled,
      thresholdC:
        typeof parsed.thresholdC === 'number'
          ? clampGpuTempThreshold(parsed.thresholdC)
          : defaults.thresholdC,
      pollIntervalMs:
        typeof parsed.pollIntervalMs === 'number' && parsed.pollIntervalMs >= 1000
          ? Math.min(60_000, Math.round(parsed.pollIntervalMs))
          : defaults.pollIntervalMs,
    };
  } catch {
    return defaults;
  }
}

export function saveGpuThermalSettings(settings: GpuThermalSettings): void {
  if (typeof window === 'undefined' || !window.localStorage) return;
  try {
    window.localStorage.setItem(
      GPU_THERMAL_STORAGE_KEY,
      JSON.stringify({
        enabled: Boolean(settings.enabled),
        thresholdC: clampGpuTempThreshold(settings.thresholdC),
        pollIntervalMs: settings.pollIntervalMs,
      })
    );
  } catch {
    // Ignore storage quota errors cleanly
  }
}

export interface EvaluateGpuThermalParams {
  devices: GpuThermalDevice[];
  thresholdC: number;
  enabled: boolean;
  isTraining: boolean;
  lastAlertedAtByGpu: Record<number, number>;
  now?: number;
  cooldownMs?: number;
}

export interface EvaluateGpuThermalResult {
  overheatedDevices: GpuThermalDevice[];
  toastsToEmit: GpuThermalToastItem[];
  nextLastAlertedAt: Record<number, number>;
}

/**
 * Pure threshold evaluation for GPU temperature alerts during active model training.
 * Emits a toast notification only when `enabled && isTraining` and `temperature_c > thresholdC`,
 * respecting per-GPU cooldown so notifications stay actionable without flooding the UI.
 */
export function evaluateGpuThermalAlerts({
  devices,
  thresholdC,
  enabled,
  isTraining,
  lastAlertedAtByGpu,
  now = Date.now(),
  cooldownMs = GPU_THERMAL_COOLDOWN_MS,
}: EvaluateGpuThermalParams): EvaluateGpuThermalResult {
  const safeThreshold = clampGpuTempThreshold(thresholdC);
  const nextLastAlertedAt: Record<number, number> = { ...lastAlertedAtByGpu };
  const overheatedDevices: GpuThermalDevice[] = [];
  const toastsToEmit: GpuThermalToastItem[] = [];

  if (!enabled || !isTraining) {
    return { overheatedDevices, toastsToEmit, nextLastAlertedAt };
  }

  for (const gpu of devices) {
    if (typeof gpu.temperature_c !== 'number' || !Number.isFinite(gpu.temperature_c)) {
      continue;
    }
    if (gpu.temperature_c > safeThreshold) {
      overheatedDevices.push(gpu);
      const lastAlertedAt = nextLastAlertedAt[gpu.index];
      if (lastAlertedAt === undefined || now - lastAlertedAt >= cooldownMs) {
        nextLastAlertedAt[gpu.index] = now;
        toastsToEmit.push({
          id: `gpu-thermal-${gpu.index}-${now}`,
          gpuIndex: gpu.index,
          gpuName: gpu.name,
          temperatureC: gpu.temperature_c,
          thresholdC: safeThreshold,
          utilizationPct: gpu.utilization_pct,
          createdAt: now,
        });
      }
    }
  }

  return { overheatedDevices, toastsToEmit, nextLastAlertedAt };
}
