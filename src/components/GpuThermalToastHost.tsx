import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { AlertTriangle, Thermometer, X } from 'lucide-react';
import { apiRequest } from '../lib/api';
import {
  clampGpuTempThreshold,
  evaluateGpuThermalAlerts,
  loadGpuThermalSettings,
  saveGpuThermalSettings,
} from '../lib/gpuThermal';
import type { GpuThermalSettings, GpuThermalStatus, GpuThermalToastItem } from '../types';

export interface GpuThermalMonitorContextValue {
  settings: GpuThermalSettings;
  isTraining: boolean;
  manualTrainingActive: boolean;
  activeTrainingSources: string[];
  status: GpuThermalStatus | null;
  checking: boolean;
  toasts: GpuThermalToastItem[];
  updateSettings: (partial: Partial<GpuThermalSettings>) => void;
  setTrainingSourceActive: (sourceId: string, active: boolean) => void;
  setManualTrainingActive: (active: boolean) => void;
  checkNow: (overrideTraining?: boolean) => Promise<GpuThermalStatus | null>;
  dismissToast: (id: string) => void;
  triggerPreviewToast: () => void;
}

const NOOP_CONTEXT: GpuThermalMonitorContextValue = {
  settings: loadGpuThermalSettings(),
  isTraining: false,
  manualTrainingActive: false,
  activeTrainingSources: [],
  status: null,
  checking: false,
  toasts: [],
  updateSettings: () => undefined,
  setTrainingSourceActive: () => undefined,
  setManualTrainingActive: () => undefined,
  checkNow: async () => null,
  dismissToast: () => undefined,
  triggerPreviewToast: () => undefined,
};

const GpuThermalContext = createContext<GpuThermalMonitorContextValue>(NOOP_CONTEXT);

export function useGpuThermalMonitor(): GpuThermalMonitorContextValue {
  return useContext(GpuThermalContext);
}

interface GpuThermalProviderProps {
  token: string;
  children: React.ReactNode;
}

export function GpuThermalProvider({ token, children }: GpuThermalProviderProps) {
  const [settings, setSettings] = useState<GpuThermalSettings>(() => loadGpuThermalSettings());
  const [activeSources, setActiveSources] = useState<string[]>([]);
  const [manualTrainingActive, setManualTrainingActive] = useState(false);
  const [status, setStatus] = useState<GpuThermalStatus | null>(null);
  const [checking, setChecking] = useState(false);
  const [toasts, setToasts] = useState<GpuThermalToastItem[]>([]);

  const lastAlertedAtRef = useRef<Record<number, number>>({});
  const settingsRef = useRef(settings);
  useEffect(() => {
    settingsRef.current = settings;
  }, [settings]);

  const isTraining = manualTrainingActive || activeSources.length > 0;
  const isTrainingRef = useRef(isTraining);
  useEffect(() => {
    isTrainingRef.current = isTraining;
  }, [isTraining]);

  const updateSettings = useCallback((partial: Partial<GpuThermalSettings>) => {
    setSettings((prev) => {
      const next: GpuThermalSettings = {
        enabled: partial.enabled !== undefined ? partial.enabled : prev.enabled,
        thresholdC:
          partial.thresholdC !== undefined
            ? clampGpuTempThreshold(partial.thresholdC)
            : prev.thresholdC,
        pollIntervalMs:
          partial.pollIntervalMs !== undefined
            ? Math.max(1000, Math.min(60_000, Math.round(partial.pollIntervalMs)))
            : prev.pollIntervalMs,
      };
      saveGpuThermalSettings(next);
      return next;
    });
  }, []);

  const setTrainingSourceActive = useCallback((sourceId: string, active: boolean) => {
    setActiveSources((prev) => {
      const exists = prev.includes(sourceId);
      if (active && !exists) return [...prev, sourceId];
      if (!active && exists) return prev.filter((item) => item !== sourceId);
      return prev;
    });
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const evaluateStatusForAlerts = useCallback(
    (nextStatus: GpuThermalStatus, forceTraining?: boolean) => {
      const { enabled, thresholdC } = settingsRef.current;
      const trainingActive = forceTraining !== undefined ? forceTraining : isTrainingRef.current;
      const evaluation = evaluateGpuThermalAlerts({
        devices: nextStatus.devices || [],
        thresholdC,
        enabled,
        isTraining: trainingActive,
        lastAlertedAtByGpu: lastAlertedAtRef.current,
      });
      lastAlertedAtRef.current = evaluation.nextLastAlertedAt;
      if (evaluation.toastsToEmit.length > 0) {
        setToasts((prev) => [...evaluation.toastsToEmit, ...prev].slice(0, 4));
      }
    },
    []
  );

  const checkNow = useCallback(
    async (overrideTraining?: boolean): Promise<GpuThermalStatus | null> => {
      if (!token) return null;
      setChecking(true);
      try {
        const nextStatus = await apiRequest<GpuThermalStatus>('/api/developer/gpu-thermal', {
          token,
        });
        setStatus(nextStatus);
        evaluateStatusForAlerts(nextStatus, overrideTraining);
        return nextStatus;
      } catch {
        return null;
      } finally {
        setChecking(false);
      }
    },
    [evaluateStatusForAlerts, token]
  );

  // Re-evaluate already-loaded GPU temperature immediately if threshold or training state changes
  useEffect(() => {
    if (!status) return;
    evaluateStatusForAlerts(status);
  }, [evaluateStatusForAlerts, isTraining, settings.enabled, settings.thresholdC, status]);

  // Poll GPU thermal sensor automatically while model training is active
  useEffect(() => {
    if (!token || !settings.enabled || !isTraining) return undefined;
    const initialTimer = window.setTimeout(() => {
      void checkNow();
    }, 0);
    const timer = window.setInterval(() => {
      void checkNow();
    }, settings.pollIntervalMs);
    return () => {
      window.clearTimeout(initialTimer);
      window.clearInterval(timer);
    };
  }, [checkNow, isTraining, settings.enabled, settings.pollIntervalMs, token]);

  // Auto-dismiss toasts after 12s so they don't linger indefinitely
  useEffect(() => {
    if (toasts.length === 0) return undefined;
    const timer = window.setTimeout(() => {
      const cutoff = Date.now() - 12_000;
      setToasts((prev) => prev.filter((item) => item.createdAt > cutoff));
    }, 12_000);
    return () => window.clearTimeout(timer);
  }, [toasts]);

  const triggerPreviewToast = useCallback(() => {
    const firstGpu = status?.devices?.[0];
    const thresholdC = settingsRef.current.thresholdC;
    const previewTemp =
      firstGpu?.temperature_c != null && firstGpu.temperature_c > thresholdC
        ? firstGpu.temperature_c
        : thresholdC + 4;
    const previewToast: GpuThermalToastItem = {
      id: `gpu-thermal-preview-${Date.now()}`,
      gpuIndex: firstGpu?.index ?? 0,
      gpuName: firstGpu?.name || 'NVIDIA GPU (ตัวอย่างทดสอบการแจ้งเตือน)',
      temperatureC: previewTemp,
      thresholdC,
      utilizationPct: firstGpu?.utilization_pct ?? null,
      createdAt: Date.now(),
      isPreview: true,
    };
    setToasts((prev) => [previewToast, ...prev].slice(0, 4));
  }, [status]);

  const value = useMemo<GpuThermalMonitorContextValue>(
    () => ({
      settings,
      isTraining,
      manualTrainingActive,
      activeTrainingSources: activeSources,
      status,
      checking,
      toasts,
      updateSettings,
      setTrainingSourceActive,
      setManualTrainingActive,
      checkNow,
      dismissToast,
      triggerPreviewToast,
    }),
    [
      activeSources,
      checking,
      checkNow,
      dismissToast,
      isTraining,
      manualTrainingActive,
      setTrainingSourceActive,
      settings,
      status,
      toasts,
      triggerPreviewToast,
      updateSettings,
    ]
  );

  return <GpuThermalContext.Provider value={value}>{children}</GpuThermalContext.Provider>;
}

export function GpuThermalToastHost() {
  const { toasts, dismissToast } = useGpuThermalMonitor();

  if (toasts.length === 0) return null;

  return (
    <div
      aria-label="การแจ้งเตือนอุณหภูมิ GPU"
      className="pointer-events-none fixed right-4 top-4 z-50 flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2.5"
    >
      {toasts.map((toast) => (
        <div
          key={toast.id}
          role="alert"
          aria-live="assertive"
          className="pointer-events-auto rounded-2xl border border-[var(--color-danger)]/50 bg-[var(--color-surface-raised)] p-4 shadow-xl transition-opacity duration-150"
        >
          <div className="flex items-start gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[var(--color-danger)]/35 bg-[var(--color-danger-bg)] text-[var(--color-danger)]">
              <AlertTriangle className="h-4 w-4" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-start justify-between gap-2">
                <p className="text-xs font-semibold text-[var(--color-danger)]">
                  คำเตือน: GPU อุณหภูมิเกินกำหนดขณะฝึกโมเดล
                  {toast.isPreview ? ' (ตัวอย่างทดสอบ)' : ''}
                </p>
                <button
                  type="button"
                  onClick={() => dismissToast(toast.id)}
                  aria-label="ปิดการแจ้งเตือนอุณหภูมิ GPU"
                  className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
                >
                  <X className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
              <p className="mt-1 truncate text-xs font-medium text-[var(--color-text)]">
                GPU {toast.gpuIndex}: {toast.gpuName}
              </p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2 font-mono text-xs text-[var(--color-text)] tabular-nums">
                <span className="inline-flex items-center gap-1 font-semibold text-[var(--color-danger)]">
                  <Thermometer className="h-3.5 w-3.5" aria-hidden="true" />
                  {toast.temperatureC}°C
                </span>
                <span aria-hidden="true" className="text-[var(--color-text-muted)]">
                  ·
                </span>
                <span className="text-[var(--color-text-secondary)]">
                  ขีดจำกัด {toast.thresholdC}°C
                </span>
                {toast.utilizationPct !== null && (
                  <>
                    <span aria-hidden="true" className="text-[var(--color-text-muted)]">
                      ·
                    </span>
                    <span className="text-[var(--color-text-secondary)]">
                      Load {toast.utilizationPct}%
                    </span>
                  </>
                )}
              </div>
              <p className="mt-1.5 text-[11px] leading-relaxed text-[var(--color-text-secondary)]">
                แนะนำให้ลด batch size ชั่วคราวหรือหยุดพักเพื่อระบายความร้อนก่อนฝึก Step ถัดไป
              </p>
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
