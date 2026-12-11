import { useEffect } from 'react';
import { CheckCircle2, X, XCircle } from 'lucide-react';
import type { VerificationToastItem } from '../lib/verificationAlerts';

interface VerificationToastProps {
  toast: VerificationToastItem | null;
  onDismiss: () => void;
  autoDismissMs?: number;
}

export function VerificationToast({
  toast,
  onDismiss,
  autoDismissMs = 6000,
}: VerificationToastProps) {
  useEffect(() => {
    if (!toast || autoDismissMs <= 0) return undefined;
    const timer = window.setTimeout(() => {
      onDismiss();
    }, autoDismissMs);
    return () => {
      window.clearTimeout(timer);
    };
  }, [toast, autoDismissMs, onDismiss]);

  if (!toast) return null;

  const isPass = toast.outcome === 'pass';

  return (
    <div
      role="status"
      aria-live="polite"
      data-testid="verification-toast"
      className={`fixed right-4 bottom-4 z-50 w-[min(92vw,24rem)] rounded-2xl border p-3.5 shadow-lg ${
        isPass
          ? 'border-[var(--color-success)]/50 bg-[var(--color-surface-raised)] text-[var(--color-text)]'
          : 'border-[var(--color-danger)]/50 bg-[var(--color-surface-raised)] text-[var(--color-text)]'
      }`}
    >
      <div className="flex items-start gap-2.5">
        {isPass ? (
          <CheckCircle2
            className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-success)]"
            aria-hidden="true"
          />
        ) : (
          <XCircle
            className="mt-0.5 h-4 w-4 shrink-0 text-[var(--color-danger)]"
            aria-hidden="true"
          />
        )}
        <div className="min-w-0 flex-1">
          <p
            className={`text-xs font-semibold ${
              isPass ? 'text-[var(--color-success)]' : 'text-[var(--color-danger)]'
            }`}
          >
            {toast.title}
          </p>
          <p className="mt-0.5 text-xs text-[var(--color-text-secondary)]">{toast.detail}</p>
        </div>
        <button
          type="button"
          onClick={onDismiss}
          aria-label="ปิดการแจ้งเตือน"
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-transparent text-[var(--color-text-muted)] hover:border-[var(--color-border)] hover:text-[var(--color-text)]"
        >
          <X className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
