import React, { useRef, useState } from 'react';
import { ArrowUp, Paperclip, X } from 'lucide-react';
import type { ReasoningMode } from '../types';

interface PersistentComposerProps {
  placeholder?: string;
  disabled?: boolean;
  sending?: boolean;
  mode?: ReasoningMode;
  onSend: (prompt: string, mode: ReasoningMode, attachment?: string) => void;
}

export function PersistentComposer({
  placeholder = 'สั่งงาน ZYRQUEN หรือถามอะไรก็ได้...',
  disabled = false,
  sending = false,
  mode = 'auto',
  onSend,
}: PersistentComposerProps) {
  const [text, setText] = useState('');
  const [attachment, setAttachment] = useState<{ name: string; content: string } | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const canSend = !disabled && !sending && (text.trim().length > 0 || attachment !== null);

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!canSend) return;
    const content = text.trim() || `วิเคราะห์และสรุปไฟล์ ${attachment?.name || 'ที่แนบมา'}`;
    onSend(content, mode, attachment?.content);
    setText('');
    setAttachment(null);
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  }

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const value = typeof reader.result === 'string' ? reader.result : '';
      setAttachment({ name: file.name, content: value.slice(0, 8000) });
    };
    reader.readAsText(file);
    e.target.value = '';
  }

  return (
    <div className="shrink-0 border-t border-[var(--color-border)] bg-[var(--color-bg)] px-3 py-2 sm:px-5">
      <form onSubmit={handleSubmit} className="mx-auto w-full max-w-3xl">
        <div className="zyrq-composer-glow overflow-hidden rounded-2xl">
          {attachment && (
            <div className="flex items-center justify-between gap-2 border-b border-[var(--color-border)] px-3.5 py-1.5 text-xs">
              <div className="flex min-w-0 items-center gap-2 text-[var(--color-text-secondary)]">
                <Paperclip className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate">{attachment.name}</span>
              </div>
              <button
                type="button"
                onClick={() => setAttachment(null)}
                aria-label="ลบไฟล์แนบ"
                className="flex h-7 w-7 items-center justify-center rounded-md text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          <div className="flex items-end gap-1.5 px-2 py-1.5">
            <input
              ref={fileInputRef}
              type="file"
              accept=".txt,.md,.json,.csv,.py,.ts,.tsx,.js"
              onChange={handleFileChange}
              className="hidden"
            />
            <button
              type="button"
              disabled={disabled || sending}
              onClick={() => fileInputRef.current?.click()}
              aria-label="แนบไฟล์"
              className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl text-[var(--color-text-secondary)] transition-colors hover:bg-[var(--color-surface-hover)] hover:text-[var(--color-text)] disabled:opacity-40"
            >
              <Paperclip className="h-4 w-4" aria-hidden="true" />
            </button>

            <textarea
              ref={textareaRef}
              rows={1}
              value={text}
              disabled={disabled || sending}
              onChange={(e) => {
                setText(e.target.value);
                e.target.style.height = 'auto';
                e.target.style.height = `${Math.min(e.target.scrollHeight, 132)}px`;
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit(e);
                }
              }}
              placeholder={placeholder}
              aria-label="พิมพ์ข้อความถึง ZYRQUEN Agent"
              className="max-h-[132px] min-h-[44px] w-full resize-none overflow-y-auto bg-transparent py-2.5 text-[15px] leading-snug text-[var(--color-text)] placeholder:text-[var(--color-text-muted)] focus:outline-none disabled:opacity-50"
            />

            <button
              type="submit"
              disabled={!canSend}
              aria-label="ส่งข้อความ"
              className="flex min-h-[44px] min-w-[44px] shrink-0 items-center justify-center rounded-xl bg-[var(--color-primary)] text-white transition-colors hover:bg-[var(--color-primary-hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--color-focus)] disabled:bg-[var(--color-surface-hover)] disabled:text-[var(--color-text-muted)]"
            >
              <ArrowUp className="h-4 w-4" aria-hidden="true" />
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
