import { useEffect } from 'react';
import { AlertTriangle, X } from 'lucide-react';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = 'ยืนยัน',
  cancelLabel = 'ยกเลิก',
  destructive = false,
  onConfirm,
  onCancel,
}: ConfirmDialogProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCancel();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onCancel]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="alertdialog"
      aria-modal="true"
      aria-labelledby="confirm-title"
      aria-describedby="confirm-desc"
    >
      <div
        className="absolute inset-0 bg-[#04070d]/75 backdrop-blur-[2px]"
        onClick={onCancel}
      />
      <div className="relative w-full max-w-md rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.18)] shadow-2xl overflow-hidden">
        <div className="p-5">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-start gap-3">
              {destructive && (
                <div className="w-9 h-9 rounded-lg bg-[#d97373]/12 border border-[#d97373]/28 flex items-center justify-center text-[#d97373] shrink-0">
                  <AlertTriangle className="w-4 h-4" />
                </div>
              )}
              <div>
                <h2 id="confirm-title" className="text-[15px] font-semibold text-[#edf2f7]">
                  {title}
                </h2>
                <p id="confirm-desc" className="text-sm text-[#9aa7b8] mt-1.5 leading-relaxed">
                  {description}
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={onCancel}
              className="w-8 h-8 rounded-lg flex items-center justify-center text-[#8796a9] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors shrink-0"
              aria-label="ปิด"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
        <div className="px-5 py-3.5 border-t border-[rgba(148,163,184,0.12)] bg-[#0b111d] flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 rounded-lg text-sm font-medium text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors cursor-pointer"
          >
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={`px-4 py-2 rounded-lg text-sm font-semibold transition-colors cursor-pointer ${
              destructive
                ? 'bg-[#d97373] hover:bg-[#e08787] text-[#1a0909]'
                : 'bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c]'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
