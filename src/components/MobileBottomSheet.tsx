import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import { useVisualViewport } from '../lib/useVisualViewport';

interface MobileBottomSheetProps {
  open: boolean;
  title: string;
  subtitle?: string;
  ariaLabel?: string;
  closeLabel?: string;
  onClose: () => void;
  children: React.ReactNode;
}

export function MobileBottomSheet({
  open,
  title,
  subtitle,
  ariaLabel,
  closeLabel = 'ปิดหน้าต่าง',
  onClose,
  children,
}: MobileBottomSheetProps) {
  const viewport = useVisualViewport();

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.stopPropagation();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const sheetMaxHeight =
    viewport.height > 0 ? Math.max(260, Math.round(viewport.height * 0.78)) : undefined;

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center md:hidden">
      {/* Backdrop */}
      <div
        aria-hidden="true"
        onClick={onClose}
        className="fixed inset-0 bg-black/65 backdrop-blur-[1px]"
      />

      {/* Bottom Sheet Panel */}
      <section
        role="dialog"
        aria-modal="true"
        aria-label={ariaLabel || title}
        style={sheetMaxHeight ? { maxHeight: `${sheetMaxHeight}px` } : undefined}
        className="relative z-10 flex w-full max-w-lg flex-col overflow-hidden rounded-t-3xl border-t border-x border-[var(--color-border)] bg-[var(--color-surface-raised)] text-[var(--color-text)] shadow-2xl pb-safe"
      >
        {/* Drag Handle Indicator */}
        <div className="flex justify-center pt-2.5 pb-1">
          <span
            aria-hidden="true"
            className="h-1.5 w-10 rounded-full bg-[var(--color-border)]"
          />
        </div>

        {/* Header */}
        <div className="flex shrink-0 items-center justify-between gap-3 border-b border-[var(--color-border)]/80 px-4 py-2.5">
          <div className="min-w-0 flex-1">
            <h2 className="truncate font-display text-sm font-semibold text-[var(--color-text)]">
              {title}
            </h2>
            {subtitle && (
              <p className="mt-0.5 truncate text-[11px] text-[var(--color-text-secondary)]">
                {subtitle}
              </p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={closeLabel}
            className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl border border-[var(--color-border)]/70 bg-[var(--color-surface)] text-[var(--color-text-secondary)] transition-colors hover:border-[var(--color-accent)] hover:text-[var(--color-text)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Scrollable Sheet Body */}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-3">
          {children}
        </div>
      </section>
    </div>
  );
}
