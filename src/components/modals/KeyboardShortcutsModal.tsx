import { useEffect } from 'react';
import { Keyboard, X } from 'lucide-react';

interface KeyboardShortcutsModalProps {
  open: boolean;
  onClose: () => void;
}

interface ShortcutItem {
  keys: string[];
  separator?: 'then' | '+';
  label: string;
}

interface ShortcutGroup {
  title: string;
  items: ShortcutItem[];
}

const SHORTCUT_GROUPS: ShortcutGroup[] = [
  {
    title: 'ทั่วไปและหน้าต่าง',
    items: [
      { keys: ['?'], label: 'เปิดหรือปิดหน้าต่างคีย์ลัดนี้' },
      { keys: ['Ctrl', 'K'], separator: '+', label: 'ค้นหาด่วนทั่วทั้งระบบ (Mac: ⌘K)' },
      { keys: ['Esc'], label: 'ปิดหน้าต่างหรือเมนูที่เปิดอยู่' },
    ],
  },
  {
    title: 'นำทางด่วน (กด G แล้วตามด้วยปุ่ม)',
    items: [
      { keys: ['G', 'H'], separator: 'then', label: 'หน้าแรก (Dashboard)' },
      { keys: ['G', 'P'], separator: 'then', label: 'โปรเจกต์' },
      { keys: ['G', 'W'], separator: 'then', label: 'พื้นที่ทำงาน (Workspace)' },
      { keys: ['G', 'A'], separator: 'then', label: 'Agent Chat' },
      { keys: ['G', 'T'], separator: 'then', label: 'Agent Terminal' },
      { keys: ['G', 'R'], separator: 'then', label: 'ทรัพยากรและคลังข้อมูล' },
      { keys: ['G', 'O'], separator: 'then', label: 'เครื่องมือ (Tools)' },
      { keys: ['G', 'C'], separator: 'then', label: 'กิจกรรมและผลลัพธ์' },
      { keys: ['G', 'D'], separator: 'then', label: 'Datasets' },
      { keys: ['G', 'Y'], separator: 'then', label: 'สถานะระบบ (System)' },
      { keys: ['G', 'S'], separator: 'then', label: 'การตั้งค่า (Settings)' },
    ],
  },
  {
    title: 'การจัดการในพื้นที่ทำงานและ Agent Chat',
    items: [
      { keys: ['N'], label: 'สร้างโปรเจกต์ใหม่' },
      { keys: ['/'], label: 'เปิดเมนูคำสั่งลัดใน Agent Chat' },
      { keys: ['↑', '↓'], separator: '+', label: 'เลือกรายการคำสั่งลัดในแชต' },
      { keys: ['Enter'], label: 'ส่งข้อความหรือยืนยันคำสั่งที่เลือก' },
    ],
  },
];

export function KeyboardShortcutsModal({ open, onClose }: KeyboardShortcutsModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="keyboard-shortcuts-title"
    >
      <div
        className="absolute inset-0 bg-[#04070d]/75 backdrop-blur-[2px]"
        onClick={onClose}
      />

      <div className="relative w-full max-w-2xl max-h-[85vh] flex flex-col rounded-xl bg-[#0e1326] border border-[rgba(148,163,214,0.2)] shadow-[0_24px_64px_rgba(2,6,23,0.72)] overflow-hidden">
        <div className="px-5 py-4 border-b border-[rgba(148,163,214,0.14)] flex items-center justify-between gap-4 shrink-0">
          <div className="flex items-center gap-3 min-w-0">
            <span className="w-9 h-9 rounded-lg bg-[#7c5cff]/15 border border-[#7c5cff]/30 flex items-center justify-center shrink-0">
              <Keyboard className="w-4 h-4 text-[#a78bfa]" />
            </span>
            <div className="min-w-0">
              <h2
                id="keyboard-shortcuts-title"
                className="text-base font-semibold text-[#eef2ff]"
              >
                คีย์ลัดแป้นพิมพ์
              </h2>
              <p className="text-xs text-[#8f9bc2] mt-0.5">
                ใช้คีย์ลัดเหล่านี้เพื่อนำทางและทำงานได้รวดเร็วขึ้น (ปิดใช้งานอัตโนมัติขณะพิมพ์ในช่องข้อความ)
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-[#9aa7cc] hover:text-white hover:bg-[#192140] transition-colors shrink-0 cursor-pointer"
            aria-label="ปิดหน้าต่างคีย์ลัด"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 overflow-y-auto space-y-6">
          {SHORTCUT_GROUPS.map((group) => (
            <section key={group.title} className="space-y-2.5">
              <h3 className="text-xs font-semibold text-[#8f9bc2] tracking-wide">
                {group.title}
              </h3>
              <div className="rounded-lg bg-[#090d1b] border border-[rgba(148,163,214,0.12)] divide-y divide-[rgba(148,163,214,0.08)]">
                {group.items.map((item) => (
                  <div
                    key={`${group.title}-${item.label}`}
                    className="px-4 py-2.5 flex items-center justify-between gap-4"
                  >
                    <span className="text-sm text-[#dce4ff]">{item.label}</span>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {item.keys.map((key, idx) => (
                        <span key={`${key}-${idx}`} className="inline-flex items-center gap-1.5">
                          {idx > 0 && (
                            <span className="text-[11px] text-[#6f7c9e]">
                              {item.separator === 'then' ? 'แล้ว' : '+'}
                            </span>
                          )}
                          <kbd className="min-w-[26px] h-6 px-2 rounded-md bg-[#13192f] border border-[rgba(148,163,214,0.24)] border-b-[rgba(148,163,214,0.36)] text-[11px] font-semibold font-mono text-[#eef2ff] inline-flex items-center justify-center shadow-[0_1px_0_rgba(2,6,23,0.6)]">
                            {key}
                          </kbd>
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ))}
        </div>

        <div className="px-5 py-3 border-t border-[rgba(148,163,214,0.12)] bg-[#090d1b] flex items-center justify-between gap-3 text-xs text-[#7f8cb0] shrink-0">
          <span>
            กด{' '}
            <kbd className="px-1.5 py-0.5 rounded bg-[#13192f] border border-[rgba(148,163,214,0.2)] font-mono text-[#dce4ff]">
              ?
            </kbd>{' '}
            ได้ทุกเมื่อเพื่อดูรายการนี้
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-3.5 py-1.5 rounded-lg bg-[#192140] hover:bg-[#232e54] text-[#eef2ff] font-medium transition-colors cursor-pointer"
          >
            ปิด
          </button>
        </div>
      </div>
    </div>
  );
}
