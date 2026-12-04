import { useEffect } from 'react';
import { Moon, RotateCcw, SlidersHorizontal, Sun, X } from 'lucide-react';
import { useZyrquenTheme } from '../lib/theme';
import {
  ACCENT_PRESETS,
  type AccentPresetId,
  type UiDensity,
  type UiLanguage,
  type UiPreferences,
} from '../lib/uiPreferences';

interface UiCustomizerDrawerProps {
  open: boolean;
  onClose: () => void;
  preferences: UiPreferences;
  onUpdate: (patch: Partial<UiPreferences>) => void;
  onReset: () => void;
}

const PRESET_LIST: AccentPresetId[] = ['purple-blue', 'indigo-cyan', 'royal-violet'];

export function UiCustomizerDrawer({
  open,
  onClose,
  preferences,
  onUpdate,
  onReset,
}: UiCustomizerDrawerProps) {
  const { theme, setTheme } = useZyrquenTheme();

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <button
        type="button"
        aria-label="ปิดหน้าต่างปรับแต่ง UI"
        onClick={onClose}
        className="fixed inset-0 bg-black/60 backdrop-blur-[1px]"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label="ปรับแต่งหน้าตา UI"
        className="relative z-10 flex h-full w-full max-w-sm flex-col border-l border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text)] shadow-2xl pb-safe"
      >
        <div className="flex h-[56px] shrink-0 items-center justify-between border-b border-[var(--color-border)] px-4">
          <div className="flex items-center gap-2.5">
            <SlidersHorizontal className="h-4 w-4 text-[var(--color-accent)]" aria-hidden="true" />
            <h2 className="font-display text-sm font-semibold text-[var(--color-text)]">
              ปรับแต่งหน้าตา UI (Customize UI)
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="ปิดหน้าต่างปรับแต่ง"
            className="flex min-h-[44px] min-w-[44px] sm:min-h-[36px] sm:min-w-[36px] items-center justify-center rounded-xl text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto px-4 py-5">
          {/* Theme Mode */}
          <section className="space-y-2.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
              โหมดสีพื้นหลัง (Theme)
            </p>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setTheme('dark')}
                aria-pressed={theme === 'dark'}
                className={`flex min-h-[44px] items-center justify-center gap-2 rounded-xl border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                  theme === 'dark'
                    ? 'border-[var(--color-primary)] bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]'
                }`}
              >
                <Moon className="h-3.5 w-3.5 text-[var(--color-accent)]" aria-hidden="true" />
                <span>Dark Purple–Blue</span>
              </button>
              <button
                type="button"
                onClick={() => setTheme('light')}
                aria-pressed={theme === 'light'}
                className={`flex min-h-[44px] items-center justify-center gap-2 rounded-xl border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                  theme === 'light'
                    ? 'border-[var(--color-primary)] bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                    : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]'
                }`}
              >
                <Sun className="h-3.5 w-3.5 text-[var(--color-primary)]" aria-hidden="true" />
                <span>Light</span>
              </button>
            </div>
          </section>

          {/* Accent Color Preset */}
          <section className="space-y-2.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
              ชุดสีหลัก (Accent Palette)
            </p>
            <div className="space-y-2">
              {PRESET_LIST.map((presetId) => {
                const preset = ACCENT_PRESETS[presetId];
                const selected = preferences.accentPreset === presetId;
                return (
                  <button
                    key={presetId}
                    type="button"
                    onClick={() => onUpdate({ accentPreset: presetId })}
                    aria-pressed={selected}
                    className={`flex min-h-[44px] w-full items-center justify-between gap-3 rounded-xl border px-3 py-2 text-left text-xs font-medium transition-colors ${
                      selected
                        ? 'border-[var(--color-primary)] bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                        : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]'
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <span
                        className="h-4 w-4 shrink-0 rounded-full border border-white/20"
                        style={{ background: preset.swatch }}
                        aria-hidden="true"
                      />
                      <span>{preset.label}</span>
                    </span>
                    {selected && (
                      <span className="font-mono text-[10px] text-[var(--color-accent)]">ใช้งาน</span>
                    )}
                  </button>
                );
              })}
            </div>
          </section>

          {/* Language & Density */}
          <section className="grid grid-cols-1 gap-4">
            <div className="space-y-2">
              <label
                htmlFor="ui-custom-lang"
                className="block text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]"
              >
                ภาษาเมนู (Menu Language)
              </label>
              <select
                id="ui-custom-lang"
                value={preferences.language}
                onChange={(e) => onUpdate({ language: e.target.value as UiLanguage })}
                className="min-h-[44px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
              >
                <option value="bilingual">ค่าเริ่มต้น (English / ไทย)</option>
                <option value="th">ภาษาไทย</option>
                <option value="en">English</option>
              </select>
            </div>

            <div className="space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
                ความหนาแน่นพื้นที่ทำงาน (Layout Density)
              </p>
              <div className="grid grid-cols-2 gap-2">
                {(['comfortable', 'compact'] as UiDensity[]).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => onUpdate({ density: mode })}
                    aria-pressed={preferences.density === mode}
                    className={`min-h-[44px] rounded-xl border px-3 text-xs font-medium transition-colors whitespace-nowrap ${
                      preferences.density === mode
                        ? 'border-[var(--color-primary)] bg-[var(--color-surface-raised)] text-[var(--color-text)]'
                        : 'border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-text-secondary)] hover:bg-[var(--color-surface-hover)]'
                    }`}
                  >
                    {mode === 'comfortable' ? 'สบายตา' : 'กะทัดรัด'}
                  </button>
                ))}
              </div>
            </div>
          </section>

          {/* Editable Workspace Text */}
          <section className="space-y-3">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
              ข้อความหน้าหลักที่แก้ไขได้
            </p>
            <div className="space-y-1.5">
              <label htmlFor="ui-custom-title" className="block text-xs text-[var(--color-text-secondary)]">
                หัวข้อหลัก (Hero Title)
              </label>
              <input
                id="ui-custom-title"
                type="text"
                value={preferences.heroTitle}
                onChange={(e) => onUpdate({ heroTitle: e.target.value })}
                className="min-h-[42px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="ui-custom-subtitle" className="block text-xs text-[var(--color-text-secondary)]">
                คำโปรย (Tagline)
              </label>
              <input
                id="ui-custom-subtitle"
                type="text"
                value={preferences.heroSubtitle}
                onChange={(e) => onUpdate({ heroSubtitle: e.target.value })}
                className="min-h-[42px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="ui-custom-placeholder" className="block text-xs text-[var(--color-text-secondary)]">
                ข้อความแนะนำในช่องคำสั่ง
              </label>
              <input
                id="ui-custom-placeholder"
                type="text"
                value={preferences.composerPlaceholder}
                onChange={(e) => onUpdate({ composerPlaceholder: e.target.value })}
                className="min-h-[42px] w-full rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs text-[var(--color-text)] focus:border-[var(--color-focus)] focus:outline-none"
              />
            </div>
          </section>

          {/* Visibility & Sidebar Toggles */}
          <section className="space-y-2.5">
            <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">
              องค์ประกอบบนหน้าจอ
            </p>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>แสดงสัญลักษณ์ Infinity บนหน้าแรก</span>
              <input
                type="checkbox"
                checked={preferences.showHeroEmblem}
                onChange={(e) => onUpdate({ showHeroEmblem: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>แสดงแถบแสง Purple–Blue ด้านล่าง</span>
              <input
                type="checkbox"
                checked={preferences.ambientGlow}
                onChange={(e) => onUpdate({ ambientGlow: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>แสดงปุ่มลัดเพิ่มเติม (Quick Actions)</span>
              <input
                type="checkbox"
                checked={preferences.showQuickActions}
                onChange={(e) => onUpdate({ showQuickActions: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>ย่อแถบเมนูด้านซ้าย (Desktop)</span>
              <input
                type="checkbox"
                checked={preferences.sidebarCollapsed}
                onChange={(e) => onUpdate({ sidebarCollapsed: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>แสดงแถบเมนูด้านข้างในหน้าแชต (Workspace)</span>
              <input
                type="checkbox"
                checked={preferences.showWorkspaceSidebar}
                onChange={(e) => onUpdate({ showWorkspaceSidebar: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
            <label className="flex min-h-[44px] cursor-pointer items-center justify-between gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-3 text-xs">
              <span>แสดงแถบตัวเลือกเพิ่มเติมและตัวนับในหน้าแชต</span>
              <input
                type="checkbox"
                checked={preferences.showWorkspaceSecondaryBar}
                onChange={(e) => onUpdate({ showWorkspaceSecondaryBar: e.target.checked })}
                className="h-4 w-4 accent-[var(--color-primary)]"
              />
            </label>
          </section>
        </div>

        <div className="shrink-0 border-t border-[var(--color-border)] p-4">
          <button
            type="button"
            onClick={onReset}
            className="flex min-h-[44px] w-full items-center justify-center gap-2 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface-raised)] px-4 text-xs font-medium text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-text)]"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            <span>คืนค่าเริ่มต้น (Reset UI)</span>
          </button>
        </div>
      </aside>
    </div>
  );
}
