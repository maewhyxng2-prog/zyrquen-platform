import { useEffect, useState, type FormEvent } from 'react';
import { X } from 'lucide-react';
import type { Project, ProjectStatus } from '../../types/zyrquen';

interface CreateProjectModalProps {
  open: boolean;
  editingProject?: Project | null;
  onClose: () => void;
  onSubmit: (payload: {
    name: string;
    description: string;
    category: string;
    owner: string;
    status: ProjectStatus;
  }) => void;
}

const CATEGORIES = [
  'ออกแบบผลิตภัณฑ์',
  'เอกสารและกระบวนการ',
  'วิจัยผู้ใช้',
  'จัดการข้อมูล',
  'แผนงานธุรกิจ',
  'ทั่วไป',
];

const STATUS_OPTIONS: { value: ProjectStatus; label: string }[] = [
  { value: 'draft', label: 'แบบร่าง' },
  { value: 'active', label: 'กำลังดำเนินการ' },
  { value: 'paused', label: 'พักชั่วคราว' },
  { value: 'completed', label: 'เสร็จสิ้น' },
];

export function CreateProjectModal({
  open,
  editingProject,
  onClose,
  onSubmit,
}: CreateProjectModalProps) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [category, setCategory] = useState(CATEGORIES[0]);
  const [owner, setOwner] = useState('ทีมผลิตภัณฑ์');
  const [status, setStatus] = useState<ProjectStatus>('active');
  const [error, setError] = useState('');

  useEffect(() => {
    if (!open) return;
    if (editingProject) {
      setName(editingProject.name);
      setDescription(editingProject.description);
      setCategory(editingProject.category);
      setOwner(editingProject.owner);
      setStatus(editingProject.status);
    } else {
      setName('');
      setDescription('');
      setCategory(CATEGORIES[0]);
      setOwner('ทีมผลิตภัณฑ์');
      setStatus('active');
    }
    setError('');
  }, [open, editingProject]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      setError('กรุณากรอกชื่อโปรเจกต์อย่างน้อย 2 ตัวอักษร');
      return;
    }
    onSubmit({
      name: trimmed,
      description: description.trim() || 'โปรเจกต์ใหม่ที่สร้างในพื้นที่ทำงาน ZYRQUEN',
      category,
      owner: owner.trim() || 'ผู้ใช้งานต้นแบบ',
      status,
    });
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="project-modal-title"
    >
      <div
        className="absolute inset-0 bg-[#04070d]/75 backdrop-blur-[2px]"
        onClick={onClose}
      />
      <form
        onSubmit={handleSubmit}
        className="relative w-full max-w-lg rounded-xl bg-[#0e1522] border border-[rgba(148,163,184,0.18)] shadow-2xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-[rgba(148,163,184,0.12)] flex items-center justify-between gap-4">
          <div>
            <h2 id="project-modal-title" className="text-base font-semibold text-[#edf2f7]">
              {editingProject ? 'แก้ไขรายละเอียดโปรเจกต์' : 'สร้างโปรเจกต์ใหม่'}
            </h2>
            <p className="text-xs text-[#8796a9] mt-0.5">
              ข้อมูลจะถูกเก็บไว้ในเบราว์เซอร์ของคุณ (Local Prototype Storage)
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-9 h-9 rounded-lg flex items-center justify-center text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors shrink-0"
            aria-label="ปิดหน้าต่าง"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          <div>
            <label htmlFor="proj-name" className="block text-xs font-medium text-[#cbd5e1] mb-1.5">
              ชื่อโปรเจกต์ <span className="text-[#d97373]">*</span>
            </label>
            <input
              id="proj-name"
              type="text"
              autoFocus
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (error) setError('');
              }}
              placeholder="เช่น โครงร่างระบบจัดการเอกสารภายใน"
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] placeholder:text-[#5c6b7e] focus:border-[#7aa7d9] focus:outline-none transition-colors"
            />
            {error && <p className="text-xs text-[#d97373] mt-1.5">{error}</p>}
          </div>

          <div>
            <label htmlFor="proj-desc" className="block text-xs font-medium text-[#cbd5e1] mb-1.5">
              รายละเอียดโดยย่อ
            </label>
            <textarea
              id="proj-desc"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="อธิบายเป้าหมายและขอบเขตงานที่ต้องการจัดเก็บในโปรเจกต์นี้"
              className="w-full p-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] placeholder:text-[#5c6b7e] focus:border-[#7aa7d9] focus:outline-none transition-colors resize-none"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="proj-category" className="block text-xs font-medium text-[#cbd5e1] mb-1.5">
                หมวดหมู่
              </label>
              <select
                id="proj-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none transition-colors"
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="proj-status" className="block text-xs font-medium text-[#cbd5e1] mb-1.5">
                สถานะ
              </label>
              <select
                id="proj-status"
                value={status}
                onChange={(e) => setStatus(e.target.value as ProjectStatus)}
                className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none transition-colors"
              >
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="proj-owner" className="block text-xs font-medium text-[#cbd5e1] mb-1.5">
              ผู้รับผิดชอบ
            </label>
            <input
              id="proj-owner"
              type="text"
              value={owner}
              onChange={(e) => setOwner(e.target.value)}
              className="w-full h-10 px-3 rounded-lg bg-[#080d16] border border-[rgba(148,163,184,0.18)] text-sm text-[#edf2f7] focus:border-[#7aa7d9] focus:outline-none transition-colors"
            />
          </div>
        </div>

        <div className="px-5 py-3.5 border-t border-[rgba(148,163,184,0.12)] bg-[#0b111d] flex items-center justify-end gap-2.5">
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-2 rounded-lg text-sm font-medium text-[#9aa7b8] hover:text-[#edf2f7] hover:bg-[#131c2c] transition-colors cursor-pointer whitespace-nowrap"
          >
            ยกเลิก
          </button>
          <button
            type="submit"
            className="px-4 py-2 rounded-lg text-sm font-semibold bg-[#7aa7d9] hover:bg-[#90b9e5] text-[#07101c] transition-colors cursor-pointer whitespace-nowrap"
          >
            {editingProject ? 'บันทึกการแก้ไข' : 'สร้างโปรเจกต์'}
          </button>
        </div>
      </form>
    </div>
  );
}
