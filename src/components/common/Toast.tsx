import { CheckCircle2, Info, X } from 'lucide-react';

export interface ToastMessage {
  id: string;
  text: string;
  tone?: 'default' | 'success';
}

interface ToastProps {
  toast: ToastMessage | null;
  onDismiss: () => void;
}

export function Toast({ toast, onDismiss }: ToastProps) {
  if (!toast) return null;
  const isSuccess = toast.tone === 'success';
  return (
    <div
      role="status"
      aria-live="polite"
      className="fixed bottom-5 right-4 sm:right-6 z-50 max-w-sm rounded-lg bg-[#131c2c] border border-[rgba(148,163,184,0.22)] shadow-xl px-4 py-3 flex items-center gap-3 text-sm text-[#edf2f7]"
    >
      {isSuccess ? (
        <CheckCircle2 className="w-4 h-4 text-[#64b891] shrink-0" />
      ) : (
        <Info className="w-4 h-4 text-[#7aa7d9] shrink-0" />
      )}
      <span className="flex-1 leading-snug">{toast.text}</span>
      <button
        type="button"
        onClick={onDismiss}
        className="text-[#8796a9] hover:text-[#edf2f7] transition-colors shrink-0"
        aria-label="ปิดการแจ้งเตือน"
      >
        <X className="w-4 h-4" />
      </button>
    </div>
  );
}
