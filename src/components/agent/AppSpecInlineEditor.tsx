import { useState } from 'react';
import { Plus, Sparkles, Trash2 } from 'lucide-react';
import type { AppFieldType, AppSpec, AppSpecField } from '../../services/appBuilderApi';

interface AppSpecInlineEditorProps {
  initialSpec?: AppSpec | null;
  submitLabel?: string;
  busy?: boolean;
  onSubmitSpec: (spec: AppSpec) => void;
  onCancel?: () => void;
}

const EXPENSE_PRESET: AppSpec = {
  appName: 'จัดการรายรับรายจ่าย',
  workspaceId: 'expense-tracker-web',
  entityName: 'CashflowEntry',
  entityLabel: 'รายการรายรับ-รายจ่าย',
  views: { dashboard: true, list: true, form: true, search: true },
  fields: [
    { name: 'type', label: 'ประเภท', type: 'select', required: true, options: ['รายรับ', 'รายจ่าย'], summaryRole: 'category' },
    { name: 'title', label: 'ชื่อรายการ', type: 'text', required: true },
    { name: 'category', label: 'หมวดหมู่', type: 'select', required: true, options: ['อาหาร', 'เดินทาง', 'เงินเดือน', 'บิล', 'ทั่วไป'], summaryRole: 'category' },
    { name: 'amount', label: 'จำนวนเงิน (บาท)', type: 'number', required: true, summaryRole: 'sum' },
    { name: 'entryDate', label: 'วันที่', type: 'date', required: true },
    { name: 'note', label: 'หมายเหตุ', type: 'text', required: false },
  ],
};

const INVENTORY_PRESET: AppSpec = {
  appName: 'จัดการสินค้าในร้านค้า',
  workspaceId: 'shop-inventory-web',
  entityName: 'ProductItem',
  entityLabel: 'สินค้า',
  views: { dashboard: true, list: true, form: true, search: true },
  fields: [
    { name: 'sku', label: 'รหัสสินค้า (SKU)', type: 'text', required: true },
    { name: 'name', label: 'ชื่อสินค้า', type: 'text', required: true },
    { name: 'category', label: 'หมวดหมู่', type: 'select', required: true, options: ['เครื่องดื่ม', 'ขนม', 'ของใช้', 'ทั่วไป'], summaryRole: 'category' },
    { name: 'price', label: 'ราคาขาย (บาท)', type: 'number', required: true, summaryRole: 'sum' },
    { name: 'stock', label: 'จำนวนคงเหลือ', type: 'number', required: true, summaryRole: 'sum' },
    { name: 'available', label: 'เปิดขาย', type: 'boolean', required: false },
  ],
};

const SAFE_IDENT_RE = /^[a-zA-Z][a-zA-Z0-9_]{0,39}$/;

function slugifyWorkspaceId(text: string): string {
  const s = text
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40);
  return s.length >= 2 ? s : 'custom-web-app';
}

export function AppSpecInlineEditor({
  initialSpec,
  submitLabel = 'สร้างแผนจาก Spec นี้ (PLAN)',
  busy = false,
  onSubmitSpec,
  onCancel,
}: AppSpecInlineEditorProps) {
  const seed = initialSpec ?? EXPENSE_PRESET;
  const [appName, setAppName] = useState(seed.appName);
  const [workspaceId, setWorkspaceId] = useState(seed.workspaceId);
  const [entityName, setEntityName] = useState(seed.entityName);
  const [entityLabel, setEntityLabel] = useState(seed.entityLabel);
  const [views, setViews] = useState(seed.views);
  const [fields, setFields] = useState<Array<AppSpecField & { optionsText: string }>>(
    seed.fields.map((f) => ({ ...f, optionsText: (f.options ?? []).join(', ') })),
  );
  const [formError, setFormError] = useState<string | null>(null);

  const applyPreset = (preset: AppSpec) => {
    setAppName(preset.appName);
    setWorkspaceId(preset.workspaceId);
    setEntityName(preset.entityName);
    setEntityLabel(preset.entityLabel);
    setViews(preset.views);
    setFields(preset.fields.map((f) => ({ ...f, optionsText: (f.options ?? []).join(', ') })));
    setFormError(null);
  };

  const addField = () => {
    setFields((prev) => [
      ...prev,
      { name: `field${prev.length + 1}`, label: 'ฟิลด์ใหม่', type: 'text', required: false, optionsText: '' },
    ]);
  };

  const handleSubmit = () => {
    const nameTrim = appName.trim();
    const entityTrim = entityName.trim();
    if (!nameTrim) {
      setFormError('กรุณาระบุชื่อแอป');
      return;
    }
    if (!SAFE_IDENT_RE.test(entityTrim)) {
      setFormError('Entity ต้องขึ้นต้นด้วยตัวอักษรภาษาอังกฤษและไม่มีเว้นวรรค (เช่น OrderItem)');
      return;
    }
    if (fields.length === 0) {
      setFormError('ต้องมีอย่างน้อย 1 ฟิลด์');
      return;
    }
    const seen = new Set<string>();
    const normalizedFields: AppSpecField[] = [];
    for (const f of fields) {
      const fn = f.name.trim();
      if (!SAFE_IDENT_RE.test(fn) || seen.has(fn)) {
        setFormError(`ชื่อฟิลด์ "${fn || '(ว่าง)'}" ไม่ถูกต้องหรือซ้ำ`);
        return;
      }
      seen.add(fn);
      const opts =
        f.type === 'select'
          ? f.optionsText
              .split(',')
              .map((o) => o.trim())
              .filter(Boolean)
          : undefined;
      normalizedFields.push({
        name: fn,
        label: f.label.trim() || fn,
        type: f.type,
        required: f.required === true,
        ...(f.type === 'select' ? { options: opts && opts.length > 0 ? opts : ['ทั่วไป'] } : {}),
        summaryRole: f.type === 'number' ? 'sum' : f.type === 'select' ? 'category' : 'none',
      });
    }
    setFormError(null);
    onSubmitSpec({
      appName: nameTrim,
      workspaceId: slugifyWorkspaceId(workspaceId.trim() || entityTrim),
      entityName: entityTrim,
      entityLabel: entityLabel.trim() || nameTrim,
      views,
      fields: normalizedFields,
    });
  };

  return (
    <div className="rounded-xl border border-violet-400/30 bg-[#080d1a] p-3 space-y-2.5 text-[11px]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-violet-200 flex items-center gap-1.5">
          <Sparkles className="w-3.5 h-3.5" />
          <span>ปรับแต่ง AppSpec ก่อนสร้างไฟล์</span>
        </span>
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => applyPreset(EXPENSE_PRESET)}
            className="rounded-md border border-[rgba(148,163,214,0.22)] bg-[#13192f] px-2 py-0.5 text-[10px] text-[#dce4ff] hover:border-violet-400/50 cursor-pointer"
          >
            ตัวอย่าง: รายรับรายจ่าย
          </button>
          <button
            type="button"
            onClick={() => applyPreset(INVENTORY_PRESET)}
            className="rounded-md border border-[rgba(148,163,214,0.22)] bg-[#13192f] px-2 py-0.5 text-[10px] text-[#dce4ff] hover:border-violet-400/50 cursor-pointer"
          >
            ตัวอย่าง: สินค้าในร้าน
          </button>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
        <label className="space-y-0.5">
          <span className="text-[#9aa7cc]">ชื่อแอป</span>
          <input
            value={appName}
            onChange={(e) => setAppName(e.target.value)}
            className="w-full rounded-md border border-[rgba(148,163,214,0.22)] bg-[#0c1224] px-2 py-1 text-white"
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-[#9aa7cc]">Workspace ID (a-z, 0-9, -)</span>
          <input
            value={workspaceId}
            onChange={(e) => setWorkspaceId(e.target.value)}
            className="w-full rounded-md border border-[rgba(148,163,214,0.22)] bg-[#0c1224] px-2 py-1 text-white"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-[#9aa7cc]">Entity (อังกฤษ)</span>
          <input
            value={entityName}
            onChange={(e) => setEntityName(e.target.value)}
            className="w-full rounded-md border border-[rgba(148,163,214,0.22)] bg-[#0c1224] px-2 py-1 text-white"
            style={{ fontFamily: 'var(--font-mono)' }}
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-[#9aa7cc]">ชื่อเรียกข้อมูล (ไทย)</span>
          <input
            value={entityLabel}
            onChange={(e) => setEntityLabel(e.target.value)}
            className="w-full rounded-md border border-[rgba(148,163,214,0.22)] bg-[#0c1224] px-2 py-1 text-white"
          />
        </label>
      </div>

      {/* Views toggle */}
      <div className="flex flex-wrap gap-2.5 text-[10.5px] text-[#cbd5e1]">
        {(
          [
            ['dashboard', 'Dashboard'],
            ['form', 'ฟอร์มเพิ่ม/แก้'],
            ['list', 'รายการ'],
            ['search', 'ค้นหา/กรอง'],
          ] as const
        ).map(([key, label]) => (
          <label key={key} className="inline-flex items-center gap-1 cursor-pointer">
            <input
              type="checkbox"
              checked={views[key]}
              onChange={(e) => setViews((prev) => ({ ...prev, [key]: e.target.checked }))}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>

      {/* Fields */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="font-medium text-[#cbd5e1]">ฟิลด์ข้อมูล ({fields.length})</span>
          <button
            type="button"
            onClick={addField}
            className="inline-flex items-center gap-1 rounded-md border border-violet-400/35 bg-violet-950/35 px-2 py-0.5 text-[10px] text-violet-200 hover:bg-violet-900/45 cursor-pointer"
          >
            <Plus className="w-3 h-3" />
            <span>เพิ่มฟิลด์</span>
          </button>
        </div>
        <div className="max-h-48 overflow-y-auto space-y-1.5 pr-0.5">
          {fields.map((f, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-[rgba(148,163,214,0.14)] bg-[#0c1224] p-2 space-y-1.5"
            >
              <div className="grid grid-cols-[1fr_1fr_92px_auto] gap-1.5 items-center">
                <input
                  value={f.name}
                  placeholder="name"
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, name: e.target.value } : row)),
                    )
                  }
                  className="rounded border border-[rgba(148,163,214,0.2)] bg-[#080c18] px-1.5 py-1 text-[10.5px] text-white min-w-0"
                  style={{ fontFamily: 'var(--font-mono)' }}
                />
                <input
                  value={f.label}
                  placeholder="ป้ายชื่อ"
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((row, i) => (i === idx ? { ...row, label: e.target.value } : row)),
                    )
                  }
                  className="rounded border border-[rgba(148,163,214,0.2)] bg-[#080c18] px-1.5 py-1 text-[10.5px] text-white min-w-0"
                />
                <select
                  value={f.type}
                  onChange={(e) =>
                    setFields((prev) =>
                      prev.map((row, i) =>
                        i === idx ? { ...row, type: e.target.value as AppFieldType } : row,
                      ),
                    )
                  }
                  className="rounded border border-[rgba(148,163,214,0.2)] bg-[#080c18] px-1 py-1 text-[10.5px] text-white"
                >
                  <option value="text">text</option>
                  <option value="number">number</option>
                  <option value="date">date</option>
                  <option value="select">select</option>
                  <option value="boolean">boolean</option>
                </select>
                <button
                  type="button"
                  onClick={() => setFields((prev) => prev.filter((_, i) => i !== idx))}
                  className="p-1 text-[#8f9bc2] hover:text-red-300 cursor-pointer"
                  aria-label="ลบฟิลด์"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-[10px] text-[#9aa7cc]">
                <label className="inline-flex items-center gap-1 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(f.required)}
                    onChange={(e) =>
                      setFields((prev) =>
                        prev.map((row, i) => (i === idx ? { ...row, required: e.target.checked } : row)),
                      )
                    }
                  />
                  <span>จำเป็นต้องกรอก</span>
                </label>
                {f.type === 'select' && (
                  <input
                    value={f.optionsText}
                    placeholder="ตัวเลือกคั่นด้วย comma เช่น ปกติ, ด่วน"
                    onChange={(e) =>
                      setFields((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, optionsText: e.target.value } : row,
                        ),
                      )
                    }
                    className="flex-1 min-w-[140px] rounded border border-[rgba(148,163,214,0.2)] bg-[#080c18] px-1.5 py-0.5 text-[10px] text-white"
                  />
                )}
              </div>
            </div>
          ))}
        </div>
      </div>

      {formError && <p className="text-red-300 text-[10.5px]">{formError}</p>}

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button
          type="button"
          disabled={busy}
          onClick={handleSubmit}
          className="inline-flex items-center gap-1.5 rounded-lg bg-gradient-to-r from-[#7c4dff] to-[#5b4ce8] px-3 py-1.5 text-[11px] font-semibold text-white hover:brightness-110 disabled:opacity-45 cursor-pointer"
        >
          <span>{submitLabel}</span>
        </button>
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg border border-[rgba(148,163,214,0.22)] px-2.5 py-1.5 text-[11px] text-[#cbd5e1] hover:text-white cursor-pointer"
          >
            ยกเลิก
          </button>
        )}
      </div>
    </div>
  );
}
