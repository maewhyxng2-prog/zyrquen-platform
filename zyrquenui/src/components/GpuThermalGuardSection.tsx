import { Bell, RefreshCw, Thermometer } from 'lucide-react';
import { MAX_GPU_TEMP_THRESHOLD_C, MIN_GPU_TEMP_THRESHOLD_C } from '../lib/gpuThermal';
import { useGpuThermalMonitor } from './GpuThermalToastHost';

export function GpuThermalGuardSection() {
  const {
    settings,
    isTraining,
    manualTrainingActive,
    activeTrainingSources,
    status,
    checking,
    updateSettings,
    setManualTrainingActive,
    checkNow,
    triggerPreviewToast,
  } = useGpuThermalMonitor();

  const devices = status?.devices ?? [];
  const hasAnyOverheated =
    isTraining &&
    settings.enabled &&
    devices.some(
      (gpu) => typeof gpu.temperature_c === 'number' && gpu.temperature_c > settings.thresholdC
    );

  return (
    <section className="rounded-3xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] p-5 sm:p-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <Thermometer className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
            <h3 className="text-base font-semibold text-[var(--color-text)]">
              แจ้งเตือนอุณหภูมิ GPU ขณะฝึกโมเดล (Thermal Toast Alert)
            </h3>
          </div>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            ตรวจวัดอุณหภูมิ NVIDIA GPU จริงจากเครื่องแม่ข่ายระหว่างฝึกโมเดล และแสดง Toast แจ้งเตือนทันทีเมื่อสูงเกินขีดจำกัดที่กำหนด
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={checking}
            onClick={() => void checkNow()}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 text-xs font-medium text-[var(--color-text)] transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-accent)] disabled:opacity-50 whitespace-nowrap shrink-0"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${checking ? 'animate-spin' : ''}`} aria-hidden="true" />
            <span>{checking ? 'กำลังอ่านค่า GPU...' : 'ตรวจอุณหภูมิ GPU'}</span>
          </button>
          <button
            type="button"
            onClick={triggerPreviewToast}
            className="inline-flex min-h-[38px] items-center gap-1.5 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-3.5 text-xs font-medium text-[var(--color-accent)] transition-colors hover:border-[var(--color-accent)] whitespace-nowrap shrink-0"
          >
            <Bell className="h-3.5 w-3.5" aria-hidden="true" />
            <span>ทดสอบ Toast แจ้งเตือน</span>
          </button>
        </div>
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-3">
        <label className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
          <div className="min-w-0">
            <span className="block font-semibold text-[var(--color-text)]">เปิดแจ้งเตือน Toast</span>
            <span className="mt-0.5 block text-[11px] text-[var(--color-text-secondary)]">
              แจ้งเตือนอัตโนมัติขณะฝึกโมเดล
            </span>
          </div>
          <input
            type="checkbox"
            aria-label="เปิดแจ้งเตือนอุณหภูมิ GPU ขณะฝึกโมเดล"
            checked={settings.enabled}
            onChange={(e) => updateSettings({ enabled: e.target.checked })}
            className="h-4 w-4 shrink-0 accent-[var(--color-primary)]"
          />
        </label>

        <div className="flex items-center justify-between gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
          <label htmlFor="gpu-temp-threshold-input" className="min-w-0">
            <span className="block font-semibold text-[var(--color-text)]">ขีดจำกัดอุณหภูมิ (°C)</span>
            <span className="mt-0.5 block text-[11px] text-[var(--color-text-secondary)] tabular-nums">
              แจ้งเตือนเมื่อ &gt; {settings.thresholdC}°C
            </span>
          </label>
          <input
            id="gpu-temp-threshold-input"
            aria-label="ขีดจำกัดอุณหภูมิ GPU (°C)"
            type="number"
            min={MIN_GPU_TEMP_THRESHOLD_C}
            max={MAX_GPU_TEMP_THRESHOLD_C}
            value={settings.thresholdC}
            onChange={(e) => {
              const nextVal = Number(e.target.value);
              if (Number.isFinite(nextVal)) {
                updateSettings({ thresholdC: nextVal });
              }
            }}
            className="h-9 w-20 shrink-0 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-2.5 text-right font-mono text-xs font-semibold text-[var(--color-text)] tabular-nums focus:border-[var(--color-focus)] focus:outline-none"
          />
        </div>

        <label className="flex cursor-pointer items-center justify-between gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
          <div className="min-w-0">
            <span className="block font-semibold text-[var(--color-text)]">ติดตามการฝึกต่อเนื่อง</span>
            <span className="mt-0.5 block text-[11px] text-[var(--color-text-secondary)]">
              {activeTrainingSources.length > 0
                ? `กำลังฝึกในระบบ (${activeTrainingSources.length} งาน)`
                : manualTrainingActive
                  ? 'เปิดติดตามงานฝึก CLI / Colab'
                  : 'ติดตามอัตโนมัติเมื่อกดฝึกใน UI'}
            </span>
          </div>
          <input
            type="checkbox"
            aria-label="เปิดโหมดติดตามอุณหภูมิ GPU ระหว่างฝึกโมเดล"
            checked={manualTrainingActive}
            onChange={(e) => setManualTrainingActive(e.target.checked)}
            className="h-4 w-4 shrink-0 accent-[var(--color-primary)]"
          />
        </label>
      </div>

      <div className="mt-4 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-xs">
        {!status ? (
          <p className="text-[var(--color-text-secondary)]">
            กด &ldquo;ตรวจอุณหภูมิ GPU&rdquo; หรือเริ่มฝึกโมเดลเพื่ออ่านอุณหภูมิ GPU ล่าสุดจากเซิร์ฟเวอร์
          </p>
        ) : !status.available || devices.length === 0 ? (
          <div className="flex flex-wrap items-center justify-between gap-2 text-[var(--color-text-secondary)]">
            <span>{status.reason || 'ไม่พบ GPU NVIDIA ในเครื่องเซิร์ฟเวอร์นี้'}</span>
            <span className="font-mono text-[11px] text-[var(--color-text-muted)] tabular-nums">
              ตรวจล่าสุด {new Date(status.checked_at).toLocaleTimeString('th-TH')}
            </span>
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span
                className={`font-semibold ${
                  hasAnyOverheated ? 'text-[var(--color-danger)]' : 'text-[var(--color-success)]'
                }`}
              >
                {hasAnyOverheated
                  ? `พบ GPU อุณหภูมิเกิน ${settings.thresholdC}°C`
                  : `อุณหภูมิ GPU อยู่ในเกณฑ์ปกติ (≤ ${settings.thresholdC}°C)`}
              </span>
              <span className="font-mono text-[11px] text-[var(--color-text-muted)] tabular-nums">
                ตรวจล่าสุด {new Date(status.checked_at).toLocaleTimeString('th-TH')}
              </span>
            </div>
            <div className="divide-y divide-[var(--color-border)]">
              {devices.map((gpu) => {
                const isOver =
                  typeof gpu.temperature_c === 'number' && gpu.temperature_c > settings.thresholdC;
                return (
                  <div
                    key={gpu.index}
                    className="flex flex-wrap items-center justify-between gap-2 py-2 font-mono text-[11px] tabular-nums"
                  >
                    <span className="font-semibold text-[var(--color-text)]">
                      GPU {gpu.index} · {gpu.name}
                    </span>
                    <div className="flex flex-wrap items-center gap-2 text-[var(--color-text-secondary)]">
                      <span
                        className={`font-semibold ${
                          isOver ? 'text-[var(--color-danger)]' : 'text-[var(--color-text)]'
                        }`}
                      >
                        {gpu.temperature_c !== null ? `${gpu.temperature_c}°C` : 'N/A'}
                      </span>
                      <span aria-hidden="true">·</span>
                      <span>
                        Load {gpu.utilization_pct !== null ? `${gpu.utilization_pct}%` : '-'}
                      </span>
                      <span aria-hidden="true">·</span>
                      <span>
                        VRAM{' '}
                        {gpu.memory_used_mb !== null && gpu.memory_total_mb !== null
                          ? `${gpu.memory_used_mb}/${gpu.memory_total_mb} MB`
                          : '-'}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
